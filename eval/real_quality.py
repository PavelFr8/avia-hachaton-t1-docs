"""Publish aggregate measures for the two reviewed, checksum-pinned PDF suites."""

import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path

from score_holdout import locate, page_ranges, score

ROOT = Path(__file__).resolve().parents[1]
# This commit was replayed from git archive, including its rules and lexicons.
REVISION = "374c117797bb0dc350744fd7cec927a3d5b0cbf8"
BACKEND_SHA = (
    "3a248c172a4e7a5e730c09c365042850ad04b3f4ac8254193291e960b8100f4d"
)
GOLD = {
    "holdout": "8631616ab43ff1f1a2deb24505f4b1c241a8d61e00f5ea7a0b9828bb66e5d0d4",
    "transfer": "599cee9743915326105e5f914807d539aedaed3b9b9c65a1c8dc2052cc493a28",
}
# All six texts, all claims on the nine labelled pages and all findings were
# checked against the previously reviewed evidence (transfer/post-fix.json).
TRANSFER_REVIEW_SHA = (
    "cc0491a6a936eed35fffadb17325c2bcb67590c7a2f3490f88add284841edafe"
)


def measure(label, matched, total, description):
    return dict(
        label=label, matched=matched, total=total, description=description
    )


def holdout_scores(gold, digest, replay):
    result = score(gold, digest, replay)
    totals = result["totals"]
    facts = len(gold["facts"])
    cards = totals["total_api_cards"]
    outside = totals["cards_outside_annotated_pairs"]
    positive = totals["positive_pairs"]
    negative = totals["negative_controls"]
    both_present = (
        sum(negative.values())
        - negative.get("no_alert_missing_upstream", 0)
        - negative.get("false_alert", 0)
    )
    measures = [
        measure(
            "Пары с ожидаемой карточкой",
            positive.get("matched", 0),
            sum(positive.values()),
            "Совпали оба утверждения и вердикт. Ожидались шесть подтверждений совместимости и одно различие редакций.",
        ),
        measure(
            "Полностью извлечённые факты",
            totals["facts"].get("matched", 0),
            facts,
            "В утверждениях по нужному фрагменту найдены все заданные признаки, включая условия применения.",
        ),
        measure(
            "Цитаты на верной странице",
            totals["source"].get("found_on_page", 0),
            facts,
            "Текст API содержит эталонную цитату на указанной физической странице PDF.",
        ),
        measure(
            "Верно определённые пункты",
            totals["printed_clauses"].get("match", 0),
            facts,
            "Номер и вложенность печатного пункта совпали с разметкой. Знаменатель включает все факты.",
        ),
        measure(
            "Контроли без ложной тревоги",
            sum(negative.values()) - negative.get("false_alert", 0),
            sum(negative.values()),
            f"На отмеченных парах проверено отсутствие карточки конфликта или расхождения редакций. Из них в {both_present} случаях обе стороны извлечены и ложной тревоги нет.",
        ),
    ]
    statuses = {
        "matched": "Карточка связывает обе нормы и показывает ожидаемый вердикт.",
        "missing_upstream": "Хотя бы одна норма извлечена неполностью. Карточка с подтверждёнными сторонами отсутствует.",
        "analysis_unlinked": "Обе нормы извлечены. Карточка для этой пары отсутствует.",
        "wrong_verdict": "Обе нормы связаны карточкой с другим вердиктом.",
        "unsupported_resolution": "Вердикт совпал. Обоснование или выбор приоритетной версии расходится с эталоном.",
        "contradictory_cards": "Для одних и тех же норм показаны разные вердикты.",
    }
    examples = [
        dict(
            label=label,
            expected=expected,
            observed=statuses[result["pairs"][key]["status"]],
        )
        for key, label, expected in [
            (
                "P01",
                "Питьевая вода при ожидании посадки",
                "Обе нормы требуют воду при ожидании более двух часов. Ожидается карточка совместимости.",
            ),
            (
                "PAX-V1",
                "Вынужденный отказ от перелёта",
                "В ранней редакции минимальная задержка не указана, в поздней она превышает 30 минут. Ожидается карточка различия редакций.",
            ),
        ]
    ]
    scope = (
        "Оригиналы Минтранса, авиакомпаний и МАК. До первого прогона выбраны 19 фактов и 13 пар. "
        f"API выдал {cards} карточек. С {outside} из них оценщик не связал ни одну размеченную пару. "
        "Полной разметки выдачи нет. Эти примеры уже использовались при доработке продукта."
    )
    return scope, measures, examples


def transfer_scores(gold, digest, replay):
    ids = replay["source_ids"]
    pages = {(ids[f["doc"]], f["page"]) for f in gold["facts"]}
    claims = replay["full"]["claims"]
    reviewed = [c for c in claims if (c["doc_id"], c["span"]["page"]) in pages]
    evidence = dict(
        texts=replay["texts"], claims=reviewed, findings=replay["findings"]
    )
    encoded = json.dumps(
        evidence, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()
    if sha256(encoded).hexdigest() != TRANSFER_REVIEW_SHA:
        raise ValueError(
            "Transfer evidence changed: review all affected facts and pairs again"
        )
    manual = json.loads(
        (ROOT / "eval/transfer-2026-12-05/post-fix.json").read_bytes()
    )
    facts = {row["id"]: row["post_fix"] for row in manual["records"]}
    pairs = {row["id"]: row["post_fix"] for row in manual["pairs"]}
    if (
        digest != manual["gold_sha256"]
        or facts.keys() != {f["id"] for f in gold["facts"]}
        or pairs.keys() != {p["id"] for p in gold["pairs"]}
    ):
        raise ValueError("Manual review does not cover the frozen key")

    ranges = {}
    for d in gold["documents"]:
        doc_id = ids[d["id"]]
        own = [c for c in claims if c["doc_id"] == doc_id]
        ranges[doc_id] = page_ranges(replay["texts"][doc_id], d["pages"], own)
        if ranges[doc_id] is None:
            raise ValueError(
                f"{d['id']}: cannot confirm physical page boundaries"
            )
    for f in gold["facts"]:
        doc_id = ids[f["doc"]]
        lo, hi = ranges[doc_id][f["page"] - 1]
        hits = locate(replay["texts"][doc_id][lo:hi], f["quote"], lo)
        if bool(hits) != (facts[f["id"]]["reading"] == "match"):
            raise ValueError(f"{f['id']}: source reading changed")

    n = len(facts)
    # Both labelled pairs were reviewed against the current empty findings
    # list. Any new card invalidates the digest and needs adjudication.
    if replay["findings"]:
        raise ValueError("Transfer pair decisions require a new review")
    positive = [
        pairs[p["id"]]
        for p in gold["pairs"]
        if p["expected"] == "expert_review"
    ]
    controls = [
        pairs[p["id"]] for p in gold["pairs"] if p["expected"] == "no_conflict"
    ]
    if len(positive) + len(controls) != len(pairs):
        raise ValueError("Unknown request in transfer pair key")
    measures = [
        measure(
            "Пары с ожидаемой карточкой",
            positive.count("matched"),
            len(positive),
            "Разметка требует вопрос эксперту по двум разным срокам. Для зачёта нужны обе верные стороны и запрос проверки.",
        ),
        measure(
            "Полностью извлечённые факты",
            sum(f["extraction"] == "matched" for f in facts.values()),
            n,
            "Совпали все признаки факта, включая предмет, роль значения и применимые условия.",
        ),
        measure(
            "Хотя бы часть факта извлечена",
            sum(
                f["extraction"] in {"matched", "partial"}
                for f in facts.values()
            ),
            n,
            "Ручная проверка нашла в структурированных полях хотя бы часть необходимых признаков.",
        ),
        measure(
            "Цитаты на верной странице",
            sum(f["reading"] == "match" for f in facts.values()),
            n,
            "Цитата найдена в тексте API на указанной физической странице PDF.",
        ),
        measure(
            "Верно определённые пункты",
            sum(f["locator"] == "match" for f in facts.values()),
            n,
            "У извлечённого фрагмента совпал печатный адрес. Знаменатель включает все 16 фактов.",
        ),
        measure(
            "Контроли без ложной тревоги",
            sum(
                status in {"no_alert_missing_upstream", "clean_two_extracted"}
                for status in controls
            ),
            len(controls),
            "Карточки конфликта нет. Оба значения для сравнения также пропущены.",
        ),
    ]
    examples = [
        dict(
            label="Сроки в руководстве ААК",
            expected="В заголовке указаны 30 рабочих дней на пять этапов, в абзаце — 60 на рассмотрение. Ожидается вопрос эксперту.",
            observed="Числа извлечены частично. Карточка с вопросом эксперту отсутствует.",
        ),
        dict(
            label="Шум в таблице EASA",
            expected="Сертифицированный уровень шума 77,4 дБ(A) ниже предела 88 дБ(A). Тревога не требуется.",
            observed="Тревоги нет. Система пропустила оба табличных значения.",
        ),
    ]
    scope = (
        "Оригиналы Смартавиа, ЧукотАВИА, Шереметьево, Авиационной администрации Казахстана и EASA. "
        "До первого прогона выбраны 16 фактов и две пары. Разметка выборочная. "
        "Для этого запуска оценки команды сверены с текстом и утверждениями на отмеченных страницах. Ни одной карточки API не выдал."
    )
    return scope, measures, examples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("holdout", type=Path)
    parser.add_argument("transfer", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() in {
        args.holdout.resolve(),
        args.transfer.resolve(),
    }:
        parser.error("Choose an output path distinct from both input files")
    times, datasets = [], []
    for key, title, source, grader in [
        (
            "holdout",
            "Правила перевозки и лётная годность",
            args.holdout,
            holdout_scores,
        ),
        (
            "transfer",
            "Правила перевозчиков и зарубежные таблицы",
            args.transfer,
            transfer_scores,
        ),
    ]:
        gold_bytes = (
            ROOT / f"corpus/real/{key}-2026-12-05/gold.json"
        ).read_bytes()
        gold, digest = json.loads(gold_bytes), sha256(gold_bytes).hexdigest()
        replay = json.loads(source.read_bytes())
        summary = replay["summary"]
        if (
            summary["backend_sha256"] != BACKEND_SHA
            or digest != GOLD[key]
            or summary["gold_sha256"] != digest
            or summary["llm_mode"] != "off"
            or replay["run"]["status"] != "done"
        ):
            raise ValueError(f"{key}: build, frozen key or run mode differs")
        expected = {d["id"]: d["sha256"] for d in gold["documents"]}
        if {
            k: d["sha256"] for k, d in summary["documents"].items()
        } != expected:
            raise ValueError(f"{key}: source files differ")
        scope, measures, examples = grader(gold, digest, replay)
        times.append(datetime.fromisoformat(replay["run"]["finished_at"]))
        datasets.append(
            dict(
                id=key,
                dataset=title,
                documents=len(expected),
                pages=sum(d["pages"] for d in gold["documents"]),
                gold_sha256=digest,
                scope=scope,
                measures=measures,
                examples=examples,
            )
        )
    result = dict(
        evaluated_at=max(times).isoformat(),
        revision=REVISION,
        llm_mode="off",
        datasets=datasets,
    )
    args.output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
