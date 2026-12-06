"""Локальные ответы по снимку проверки, её находкам и решениям."""

from collections import Counter
from functools import lru_cache
import re

from sbornik.adapters.exporters.report import (
    DECISION_LABELS,
    RULE_LABELS,
    source_location,
    TYPE_LABELS,
    VERDICT_LABELS,
)
from sbornik.application.directive_pairs import is_direct_repeal
from sbornik.application.evaluation import evaluate_snapshot, type_quality
from sbornik.domain.enums import (
    ContradictionType,
    DecisionAction,
    RunStatus,
    Severity,
    Verdict,
)
from sbornik.domain.extraction.context import _morphology
from sbornik.domain.models import (
    AnalysisRun,
    Claim,
    Document,
    Finding,
    FindingFilters,
    HelpQuestion,
    PairBenchmark,
)
from sbornik.domain.ports import Repository

RUN_ID = re.compile(r"\bRUN-\d+\b", re.I)
FINDING_ID = re.compile(r"\bFND-\d+\b", re.I)
FOLLOW_UP = re.compile(
    r"^(?:а\b|почему\b|поясни|подробнее|объясни|приведи цитат|"
    r"откуда\b|на каком основании|чем обоснован|"
    r"что (?:предлага|замен|исправ))",
    re.I,
)
DOCUMENT_LIST = re.compile(
    r"(?:каки\w*|сколько|перечисл\w*|список|назови|покажи)"
    r".{0,40}?(?:файл|документ)|(?:файл|документ)\w*\s+(?:вошл|участв|загруж)",
    re.I,
)
SUMMARY = re.compile(
    r"итог|сводк|резюм|результат проверк|результат анализ|результаты$|"
    r"обнаружил|обнаружил[аи]?сь|что (?:вы )?(?:наш|выяв|нашл|показ)|"
    r"что (?:обнаруж|получил)|статус проверк|метрик|"
    r"(?:сколько|количество|число) (?:было )?(?:наход|блок|утвержден|пар)",
    re.I,
)
CONFLICTS = re.compile(r"конфликт|противореч|расхождени", re.I)
BREAKDOWN = re.compile(
    r"статистик|сводк|сводн\w*\s+(?:отч[её]т|таблиц)|разбивк|"
    r"распределени|по\s+(?:вердиктам|категориям|типам)|итоги?\b|"
    r"разобрать пары|в разборе пар",
    re.I,
)
PENDING = re.compile(
    r"нереш[её]н|неразобран|осталось (?:разобрать|решить)|без решения|"
    r"требуют решения|ещ[её] (?:не |требуют)|жд[её]т решения",
    re.I,
)
FINDING_QUESTION = re.compile(
    r"основани|цитат|предла[гж]|предлож|правк|исправ|поменя|замен|"
    r"решени[еяю]|побед|пункт.{0,15}сравн|вердикт|"
    r"приоритет|выбр|расхожден|рекоменд|услови.{0,15}решающ|"
    r"^(?:а )?(?:подробнее|почему|объясни|поясни|откуда)(?: это| так)?$",
    re.I,
)
DECISION_TERMS = {
    DecisionAction.ACCEPT: "принят",
    DecisionAction.REJECT: "отклон",
    DecisionAction.EDIT: "измен",
}
# Common question and reporting words describe the request, not the subject.
SUBJECT_STOP = frozenset(
    "какой каков что как который где сколько здесь там этот тот он я "
    "быть должный исходя документ текст пункт проверка анализ прогон "
    "написать указать определяться определять пониматься означать говорить "
    "говориться сказанный сказать задать задавать рассказать объяснить "
    "показывать показать найти хотеть подсказать пожалуйста".split()
)


def _identifier(pattern: re.Pattern, text: str) -> str | None:
    match = pattern.search(text)
    return match[0].upper() if match else None


def question_context(question: HelpQuestion) -> tuple[str | None, str | None]:
    """Выбрать проверку и карточку по вопросу, странице и истории."""
    explicit_run = _identifier(RUN_ID, question.question)
    run_id = explicit_run or question.run_id
    finding_id = _identifier(FINDING_ID, question.question)
    if not explicit_run or explicit_run == question.run_id:
        finding_id = finding_id or question.finding_id
    if not finding_id and FOLLOW_UP.search(question.question.strip()):
        for turn in reversed(question.history):
            previous_run = _identifier(RUN_ID, turn.text)
            if previous_run:
                if not run_id or previous_run == run_id:
                    run_id = previous_run
                    mentioned = set(FINDING_ID.findall(turn.text.upper()))
                    if len(mentioned) == 1:
                        finding_id = mentioned.pop()
                break
    return run_id, finding_id


def _sources(text: str, documents: list[Document]) -> list[Document]:
    """Если назван документ, учитывать только его источники."""
    return [
        doc
        for doc in documents
        if any(
            term
            and re.search(rf"(?<!\w){re.escape(term)}(?![\w-])", text, re.I)
            for term in (doc.doc_id, doc.file_name, doc.designation)
        )
    ]


@lru_cache(maxsize=16384)
def _subject_word(word: str) -> str | None:
    if re.search(r"[a-z0-9]", word):
        return word
    parsed = _morphology().parse(word)[0]
    lemma = parsed.normal_form.replace("ё", "е")
    if (
        parsed.tag.POS in {"PREP", "CONJ", "PRCL", "NPRO"}
        or lemma in SUBJECT_STOP
    ):
        return None
    return lemma


def _terms(text: str) -> set[str]:
    words = re.findall(
        r"[\w]+(?:[-.][\w]+)*", text.casefold().replace("ё", "е")
    )
    return {term for word in words if (term := _subject_word(word))}


def _passages(
    repository: Repository, run_id: str, doc: Document, claims: list[Claim]
):
    parsed = repository.get_run_parsed(run_id, doc.doc_id)
    if parsed is None:
        for claim in claims:
            if claim.doc_id == doc.doc_id:
                yield source_location(claim.span), claim.span.quote
        return
    for block in parsed.blocks:
        quote = parsed.source_text[block.start : block.end].strip()
        if block.page:
            location = f"стр. {block.page}"
        elif block.line:
            location = f"строка {block.line}"
        else:
            location = f"символ {block.start}"
        yield location, quote


def _source_answer(
    repository: Repository,
    run_id: str,
    text: str,
    documents: list[Document],
    selected: list[Document],
    claims: list[Claim],
) -> str | None:
    for doc in selected:
        for name in (doc.file_name, doc.designation, doc.doc_id):
            if name:
                text = re.sub(re.escape(name), " ", text, flags=re.I)
    query = _terms(text)
    if not query:
        if selected:
            return "\n".join(
                f"{d.file_name} — {d.title or d.doc_id}" for d in selected
            )
        return None
    # Rank original passages, including prose that did not become a claim.
    # Require at least half the question's content terms in a single passage.
    hits = []
    for doc in selected or documents:
        for location, quote in _passages(repository, run_id, doc, claims):
            # Section numbers and headings such as "1. Ширина" add no
            # information to a width question. Keep headings with values.
            content = re.sub(r"^\s*#*\s*(?:\d+(?:\.\d+)*[.)]?\s+)?", "", quote)
            terms = _terms(content)
            if terms <= query and not re.search(r"\d", content):
                continue
            matched = len(query & terms)
            if matched and matched * 2 >= len(query):
                hits.append(
                    (
                        matched,
                        matched / len(terms),
                        doc.file_name,
                        location,
                        quote,
                    )
                )
    hits.sort(key=lambda hit: hit[:2], reverse=True)
    if not hits:
        return None
    passages = [
        f"{name}, {loc} — «{quote}»"
        for matched, _, name, loc, quote in hits[:3]
        if matched == hits[0][0]
    ]
    return "По тексту документов:\n" + "\n".join(passages)


def _explain(finding: Finding, documents: list[Document]) -> str:
    names = {doc.doc_id: doc.file_name for doc in documents}
    resolution = finding.resolution
    lines = [
        f"{finding.finding_id} — {VERDICT_LABELS[finding.verdict]}.",
        finding.explanation,
    ]
    if resolution.rule:
        lines.append(RULE_LABELS[resolution.rule])
    if resolution.reason and resolution.reason not in finding.explanation:
        lines.append(resolution.reason)
    for span in (
        finding.claim_a.span,
        finding.claim_b.span,
        *finding.supporting_spans,
    ):
        name = names.get(span.doc_id, span.doc_id)
        lines.append(f"{name}, {source_location(span)} — «{span.quote}»")
    if finding.proposal:
        lines.append(finding.proposal.text)
    if finding.decision:
        lines.append(
            f"Решение эксперта: {DECISION_LABELS[finding.decision.action]}."
        )
    return "\n".join(lines)


def _list_findings(label: str, findings: list[Finding]) -> str:
    lines = [f"{label}: {len(findings)}."]
    for item in findings[:5]:
        claim = item.claim_a
        subject = (
            claim.attribute
            or claim.term
            or claim.action
            or TYPE_LABELS[item.type]
        )
        lines.append(
            f"{item.finding_id} — {subject}, "
            f"{VERDICT_LABELS[item.verdict].lower()}."
        )
    if len(findings) > 5:
        lines.append(
            "Показаны первые пять. Остальные доступны в списке находок."
        )
    return "\n".join(lines)


def _summary(
    repository: Repository, run: AnalysisRun, documents: list[Document]
) -> str:
    findings = repository.list_findings(run.run_id, FindingFilters())
    conflicts = [f for f in findings if f.verdict == Verdict.CONFLICT]
    counts = Counter(f.verdict for f in findings)
    stats = [
        f"Документов: {len(run.doc_ids)}.",
        f"Находок: {len(findings)}.",
        f"Противоречий: {len(conflicts)}.",
    ]
    stats.extend(
        f"{VERDICT_LABELS[verdict]} — {counts[verdict]}."
        for verdict in Verdict
        if verdict != Verdict.CONFLICT and counts[verdict]
    )
    if not conflicts and counts[Verdict.VERSION]:
        stats.append(
            "В строку «Противоречия» входят несовместимые требования, "
            "действующие одновременно. Замена или отмена прежнего "
            "документа учитывается в строке «Редакция»."
        )
    _, benchmark = evaluate_snapshot(
        repository,
        run,
        findings,
        run.finished_at or run.created_at,
        documents=documents,
    )
    if benchmark is not None:
        stats.append(
            benchmark.title
            + ". "
            + _benchmark_counts(
                benchmark,
                findings,
                repeals=benchmark.source_kind == "original_pdf",
            )
        )
        stats.append(
            f"Строк в разделе «Разобрать пары» — {len(benchmark.cases)} "
            f"(выдано {benchmark.tp + benchmark.fp}, "
            f"пропущено {benchmark.fn})."
        )
    stats.append(
        f"Без решения эксперта: {sum(f.decision is None for f in findings)}."
    )
    if run.counts:
        stats.append(f"Извлечено утверждений: {run.counts.claims}.")
        if run.counts.candidate_pairs is not None:
            stats.append(f"Кандидатных пар: {run.counts.candidate_pairs}.")
    types = Counter(f.type for f in conflicts)
    stats.extend(
        f"{TYPE_LABELS[kind]}: {count}." for kind, count in types.items()
    )
    return "\n".join(stats)


def _percent(value: float | None) -> str:
    if value is None:
        return "не определено"
    return f"{value * 100:.2f}".rstrip("0").rstrip(".") + "%"


def _benchmark_counts(
    benchmark: PairBenchmark | None, findings: list[Finding], *, repeals: bool
) -> str:
    if benchmark is None and not repeals:
        total = sum(
            f.verdict == Verdict.CONFLICT
            and f.type == ContradictionType.NUMERIC
            for f in findings
        )
        return (
            f"Карточек типа «числовой конфликт» — {total}. Для этого прогона "
            "нет подходящей разметки числовых расхождений. "
            "Число подтверждённых, лишних и пропущенных неизвестно."
        )
    if benchmark is None:
        total = sum(
            is_direct_repeal(f.verdict, f.subtype, f.resolution.rule)
            for f in findings
        )
        return (
            f"Карточек с прямой отменой — {total}. Для этого прогона нет "
            "подходящей разметки прямых отмен. Число подтверждённых, лишних "
            "и пропущенных неизвестно."
        )
    label = "Карточек с прямой отменой" if repeals else "Карточек конфликта"
    return (
        f"{label} — {benchmark.tp + benchmark.fp}. "
        f"По разметке подтверждено {benchmark.tp}, "
        f"лишних карточек — {benchmark.fp}. "
        f"Пропущено {benchmark.fn} из {benchmark.tp + benchmark.fn}."
    )


def _benchmark_quality(benchmark: PairBenchmark, text: str) -> str:
    tp, fp, fn = benchmark.tp, benchmark.fp, benchmark.fn
    quality = type_quality(None, tp, fp, fn)
    expected = (
        "отмен"
        if benchmark.source_kind == "original_pdf"
        else "числовых расхождений"
    )
    precision = f"Точность — {_percent(quality.precision)}."
    recall = f"Полнота — {_percent(quality.recall)}."
    if tp + fp:
        precision += (
            f" Среди выданных карточек подтвердилось {tp} из {tp + fp}."
        )
    else:
        precision = (
            "Значение точности не определено. Для этой оценки нет карточек."
        )
    if tp + fn:
        recall += f" Среди размеченных {expected} найдено {tp} из {tp + fn}."
    else:
        recall = f"Значение полноты не определено. В разметке нет {expected}."
    lines = [benchmark.title + ".", precision, recall]
    if re.search(r"\bf1\b", text, re.I):
        lines.append(f"F1 — {_percent(quality.f1)}.")
    lines.append(f"TP = {tp}, FP = {fp}, FN = {fn}.")
    return " ".join(lines)


def run_answer(
    repository: Repository, run: AnalysisRun, finding_id: str | None, text: str
) -> str | None:
    explicit_finding = FINDING_ID.search(text)
    text = RUN_ID.sub("", FINDING_ID.sub("", text)).strip(" \n\t—–-,.:?!")
    if run.status != RunStatus.DONE:
        status = {
            RunStatus.QUEUED: "в очереди",
            RunStatus.RUNNING: "выполняется",
            RunStatus.FAILED: "завершилась ошибкой",
        }[run.status]
        return f"Проверка {status}. Итоговые результаты недоступны."
    if re.search(
        r"(?:времени|длительн|долго|сколько (?:длил|занял|секунд|минут))"
        r".{0,45}(?:проверк|анализ|прогон|обработк)|"
        r"(?:проверк|анализ|прогон).{0,30}(?:времени|секунд|минут|длил)",
        text,
        re.I,
    ):
        if run.finished_at is None:
            return "Время окончания проверки не записано."
        seconds = (run.finished_at - run.created_at).total_seconds()
        duration = f"{seconds:.3f}".rstrip("0").rstrip(".")
        return f"От запуска до завершения проверки прошло {duration} с."
    documents, claims = repository.get_run_sources(run.run_id)
    selected = _sources(text, documents)
    count_request = re.search(
        r"сколько|количество|\bчисло\b|какие (?:правки|решения)", text, re.I
    )
    repeal = re.search(r"\bотмен(?:а|ы|у|е|ой|ам|ами|ах)?\b", text, re.I)
    repeal_count = (
        repeal
        and count_request
        and re.search(
            r"(?:сколько|количество|число) (?:всего |было |прямых |явных |"
            r"карточек |случаев )*отмен|пропущ|пропуст|лишн|нашл|найден|"
            r"выда[нл]|подтвержд|обнаруж|выяв",
            text,
            re.I,
        )
    )
    numeric = re.search(
        r"\bчислов\w*\s+(?:расхожден|конфликт|противореч)", text, re.I
    )
    numeric_count = numeric and count_request
    quality_request = re.search(
        r"точност.{0,30}полнот|"
        r"(?:точност|полнот).{0,30}"
        r"(?:проверк|анализ|находок|поиск|отмен|обнаружен|расхождени)|"
        r"(?:точность|полнота)$|\b(?:precision|recall|f1)\b",
        text,
        re.I,
    )
    source_question = re.search(
        r"\b(?:в (?:тексте|пункте|директиве|документе)|"
        r"по (?:тексту|пункту)|согласно директиве)\b",
        text,
        re.I,
    )
    if (
        not selected
        and not source_question
        and (quality_request or repeal_count or numeric_count)
    ):
        findings = repository.list_findings(run.run_id, FindingFilters())
        report, benchmark = evaluate_snapshot(
            repository,
            run,
            findings,
            run.finished_at or run.created_at,
            documents=documents,
        )
        if repeal and benchmark and benchmark.source_kind != "original_pdf":
            benchmark = None
        if numeric and benchmark and benchmark.source_kind != "organizer_pack":
            benchmark = None
        if (repeal_count or numeric_count) and not quality_request:
            return _benchmark_counts(benchmark, findings, repeals=bool(repeal))
        if benchmark is not None:
            return _benchmark_quality(benchmark, text)
        if repeal or numeric:
            subject = "прямых отмен" if repeal else "числовых расхождений"
            return (
                f"Для этого прогона нет подходящей разметки {subject}. "
                "Точность и полнота их поиска неизвестны."
            )
        if report is None:
            return (
                "Для этого комплекта отсутствует подходящая эталонная "
                "разметка. Точность и полнота неизвестны."
            )
        quality = report.overall
        return (
            f"Сверка с учебным эталоном {report.dataset}. "
            f"Точность: {_percent(quality.precision)}. "
            f"Полнота: {_percent(quality.recall)}. "
            f"F1: {_percent(quality.f1)}. "
            f"TP = {quality.tp}, FP = {quality.fp}, FN = {quality.fn}."
        )
    if PENDING.search(text):
        findings = repository.list_findings(run.run_id, FindingFilters())
        return _list_findings(
            "Без решения эксперта", [f for f in findings if not f.decision]
        )
    if count_request:
        actions = [
            action
            for action, term in DECISION_TERMS.items()
            if term in text.lower()
        ]
        if actions:
            findings = repository.list_findings(run.run_id, FindingFilters())
            return "\n".join(
                _list_findings(
                    DECISION_LABELS[action],
                    [
                        f
                        for f in findings
                        if f.decision and f.decision.action == action
                    ],
                )
                for action in actions
            )
    breakdown = BREAKDOWN.search(text)
    if finding_id and (
        explicit_finding
        or not text
        or (
            not count_request
            and not breakdown
            and FINDING_QUESTION.search(text)
        )
    ):
        finding = repository.get_finding(run.run_id, finding_id)
        if finding is None:
            return f"Находка {finding_id} в этой проверке не найдена."
        return _explain(finding, documents)
    if not selected and not source_question:
        critical = re.search(r"высок|критич|опасн|серь[её]зн", text, re.I)
        if breakdown and not critical:
            return _summary(repository, run, documents)
        if CONFLICTS.search(text) or re.search(
            r"находк[иа]|находок", text, re.I
        ):
            filters = FindingFilters(
                verdict=Verdict.CONFLICT if CONFLICTS.search(text) else None,
                severity=Severity.HIGH if critical else None,
            )
            findings = repository.list_findings(run.run_id, filters)
            if filters.verdict and not critical and not findings:
                return _summary(repository, run, documents)
            return _list_findings(
                "Противоречий" if filters.verdict else "Находок", findings
            )
        if DOCUMENT_LIST.search(text):
            return f"Документов: {len(documents)}.\n" + "\n".join(
                f"{d.doc_id} — {d.file_name}" for d in documents
            )
        if not text or SUMMARY.search(text):
            return _summary(repository, run, documents)
    return _source_answer(
        repository, run.run_id, text, documents, selected, claims
    )
