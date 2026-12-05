"""Generate contracts/*.json and set_A/gold.json from set_A texts.

Offsets are computed from the real files, so every quote is an exact
slice of the source text. Run from the repo root:

    python contracts/generate_samples.py .
"""
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(sys.argv[1])
SET_A = REPO / "corpus/synthetic/set_A"
OUT = REPO / "contracts"
RUN_ID = "RUN-0001"
ANALYSIS_DATE = "2026-12-06"

FILES = {
    "DOC-001": "doc1_normy_to.txt",
    "DOC-002": "doc2_sto_red2.txt",
    "DOC-003": "doc3_sto_red1.txt",
    "DOC-004": "doc4_reglament_rrj95.txt",
    "DOC-005": "doc5_reglament_uchastka.txt",
}
TEXT = {d: (SET_A / f).read_text(encoding="utf-8") for d, f in FILES.items()}

DOCS = [
    dict(doc_id="DOC-001", title="Нормы технического обслуживания агрегатов "
         "планера и гидросистемы", designation="НТО-01",
         doc_type="normative", priority_level=1, edition="1",
         version_date="2026-01-15", supersedes=[], status="active"),
    dict(doc_id="DOC-002", title="Стандарт организации. Техническое "
         "обслуживание агрегатов гидросистемы", designation="СТО-ТО-02",
         doc_type="standard", priority_level=2, edition="2",
         version_date="2026-03-01", supersedes=["СТО-ТО-02 ред. 1"],
         status="active"),
    dict(doc_id="DOC-003", title="Стандарт организации. Техническое "
         "обслуживание агрегатов гидросистемы", designation="СТО-ТО-02",
         doc_type="standard", priority_level=2, edition="1",
         version_date="2024-05-10", supersedes=[], status="superseded"),
    dict(doc_id="DOC-004", title="Регламент технического обслуживания "
         "агрегатов самолётов RRJ-95", designation="РТО-95-04",
         doc_type="regulation", priority_level=3, edition="1",
         version_date="2026-02-01", supersedes=[], status="active"),
    dict(doc_id="DOC-005", title="Регламент участка технического "
         "обслуживания гидросистемы и шасси", designation="РУ-05",
         doc_type="regulation", priority_level=3, edition="1",
         version_date="2026-04-20", supersedes=[], status="active"),
]
DOC_BY_ID = {d["doc_id"]: d for d in DOCS}


def line_span(doc_id, prefix):
    text = TEXT[doc_id]
    offset = 0
    for number, line in enumerate(text.split("\n"), start=1):
        if line.startswith(prefix):
            return number, offset, line
        offset += len(line) + 1
    raise KeyError((doc_id, prefix))


def span(doc_id, clause):
    """Span of a clause body (without its number) or of a header line."""
    if clause.startswith("header:"):
        field = clause.split(":", 1)[1]
        number, start, line = line_span(doc_id, field + ":")
        end = start + len(line)
        result = dict(doc_id=doc_id, clause="header",
                      clause_label="шапка документа", page=None,
                      line=number, start=start, end=end,
                      quote=TEXT[doc_id][start:end])
    else:
        number, start, line = line_span(doc_id, clause + " ")
        start += len(clause) + 1
        end = start + len(line) - len(clause) - 1
        result = dict(doc_id=doc_id, clause=clause,
                      clause_label=f"п. {clause}", page=None, line=number,
                      start=start, end=end, quote=TEXT[doc_id][start:end])
    assert TEXT[doc_id][result["start"]:result["end"]] == result["quote"]
    return result


def scope(**kw):
    base = dict(aircraft=[], engine=[], mode=[], environment=[], phase=[],
                exception=None, delegation=None, unresolved=[], raw=[])
    base.update(kw)
    return base


def qty(kind, low, high, unit, base_low, base_high, base_unit, raw,
        periodic=False, approximate=False):
    return dict(kind=kind, low=low, high=high, low_inclusive=True,
                high_inclusive=True, unit=unit, base_low=base_low,
                base_high=base_high, base_unit=base_unit, periodic=periodic,
                approximate=approximate, date_value=None, text=None, raw=raw)


def text_value(text, raw):
    return dict(kind="text", low=None, high=None, low_inclusive=True,
                high_inclusive=True, unit=None, base_low=None,
                base_high=None, base_unit=None, periodic=False,
                approximate=False, date_value=None, text=text, raw=raw)


LB = 0.45359237
CLAIMS_SPEC = [
    # id, doc, clause, kind, entity, attribute, action, dimension, value,
    # modality, scope, references, term, method, confidence
    ("CLM-0001", "DOC-001", "2.1", "definition", None, None, None, "none",
     text_value("событие, заключающееся в нарушении работоспособного "
                "состояния изделия", "Отказ — событие, заключающееся в "
                "нарушении работоспособного состояния изделия"),
     None, scope(), [], "отказ", "rule:definition_dash", 1.0),
    ("CLM-0002", "DOC-001", "5.1", "quantity", "кронштейн КК-7",
     "зазор в шарнирном соединении", None, "length",
     qty("range", None, 0.5, "мм", None, 0.5, "mm", "не более 0,5 мм"),
     None, scope(), [], None, "rule:qty_upper_bound", 1.0),
    ("CLM-0003", "DOC-001", "5.2", "quantity",
     "уплотнительное кольцо УК-25", "внутренний диаметр", None, "length",
     qty("exact", 25.4, 25.4, "мм", 25.4, 25.4, "mm", "25,4 мм"),
     None, scope(), [], None, "rule:qty_exact", 1.0),
    ("CLM-0004", "DOC-001", "5.3", "quantity", "тормозной диск ТД-4",
     "периодичность проверки на износ", None, "flight_hours",
     qty("exact", 1500, 1500, "лётный час", 1500, 1500, "FH",
         "каждые 1500 лётных часов", periodic=True),
     None, scope(), [], None, "rule:qty_periodic", 1.0),
    ("CLM-0005", "DOC-001", "5.4", "quantity",
     "шины колёс основной опоры", "давление", None, "pressure",
     qty("exact", 0.9, 0.9, "МПа", 900000, 900000, "Pa", "0,9 МПа"),
     None, scope(), [], None, "rule:qty_exact", 1.0),
    ("CLM-0006", "DOC-001", "6.1", "requirement", "гидроаккумулятор ГА-12",
     None, "проверка герметичности соединений", "none", None,
     dict(force="must", polarity="positive", explicit=True,
          raw="обязательна"),
     scope(phase=["после замены гидроаккумулятора ГА-12"],
           raw=["После замены гидроаккумулятора ГА-12"]),
     [], None, "rule:modality_must", 1.0),
    ("CLM-0007", "DOC-001", "6.2", "quantity", "шарниры створки",
     "периодичность смазки", None, "flight_hours",
     qty("exact", 600, 600, "лётный час", 600, 600, "FH",
         "каждые 600 лётных часов", periodic=True),
     None,
     scope(delegation=dict(raw="если иное не установлено регламентом "
                           "технического обслуживания типа ВС",
                           to_doc_types=["regulation"]),
           raw=["если иное не установлено регламентом технического "
                "обслуживания типа ВС"]),
     [], None, "rule:qty_periodic", 1.0),
    ("CLM-0008", "DOC-002", "4.1", "quantity", "блок клапанов БК-2", "масса",
     None, "mass", qty("range", None, 12, "кг", None, 12, "kg",
                       "не более 12 кг"),
     None, scope(), [], None, "rule:qty_upper_bound", 1.0),
    ("CLM-0009", "DOC-002", "4.2", "quantity", "гидроаккумулятор ГА-12",
     "периодичность осмотра", None, "calendar_time",
     qty("range", None, 12, "месяц", None, 360, "day",
         "не реже одного раза в 12 месяцев", periodic=True,
         approximate=True),
     None, scope(), [], None, "rule:qty_not_less_often", 1.0),
    ("CLM-0010", "DOC-002", "4.3", "quantity", "фильтроэлемент ФГ-3",
     "ресурс", None, "flight_hours",
     qty("exact", 400, 400, "лётный час", 400, 400, "FH",
         "400 лётных часов"),
     None, scope(), [], None, "rule:qty_exact", 1.0),
    ("CLM-0011", "DOC-002", "4.4", "quantity", "гидроаккумулятор ГА-12",
     "давление зарядки", None, "pressure",
     qty("exact", 3.0, 3.0, "МПа", 3000000, 3000000, "Pa", "3,0 МПа"),
     None, scope(aircraft=["RRJ-95B"], raw=["Для самолётов RRJ-95B"]),
     [], None, "rule:qty_exact", 1.0),
    ("CLM-0012", "DOC-002", "4.5", "quantity", "болты кронштейна КК-7",
     "момент затяжки", None, "torque",
     qty("exact", 45, 45, "Н·м", 45, 45, "N*m", "45 Н·м"),
     None, scope(), [], None, "rule:qty_exact", 1.0),
    ("CLM-0013", "DOC-002", "header:Взамен", "metadata", None, None, None,
     "none", text_value("СТО-ТО-02 редакция 1", "Взамен: СТО-ТО-02 "
                        "редакция 1"),
     None, scope(),
     [dict(designation="СТО-ТО-02", edition="1", date=None,
           raw="СТО-ТО-02 редакция 1", target_doc_id="DOC-003")],
     None, "rule:header_supersedes", 1.0),
    ("CLM-0014", "DOC-003", "4.1", "quantity", "блок клапанов БК-2", "масса",
     None, "mass", qty("range", None, 12, "кг", None, 12, "kg",
                       "не более 12 кг"),
     None, scope(), [], None, "rule:qty_upper_bound", 1.0),
    ("CLM-0015", "DOC-003", "4.3", "quantity", "фильтроэлемент ФГ-3",
     "ресурс", None, "flight_hours",
     qty("exact", 500, 500, "лётный час", 500, 500, "FH",
         "500 лётных часов"),
     None, scope(), [], None, "rule:qty_exact", 1.0),
    ("CLM-0016", "DOC-004", "1.2", "reference", None, None, None, "none",
     None, None, scope(),
     [dict(designation="СТО-ТО-02", edition="1", date=None,
           raw="СТО-ТО-02 (редакция 1)", target_doc_id="DOC-003")],
     None, "rule:reference_edition", 1.0),
    ("CLM-0017", "DOC-004", "2.1", "definition", None, None, None, "none",
     text_value("событие, после которого изделие снимается с эксплуатации",
                "Отказ — событие, после которого изделие снимается с "
                "эксплуатации"),
     None, scope(), [], "отказ", "rule:definition_dash", 1.0),
    ("CLM-0018", "DOC-004", "3.1", "quantity", "кронштейн КК-7",
     "зазор в шарнирном соединении", None, "length",
     qty("range", None, 0.8, "мм", None, 0.8, "mm", "не более 0,8 мм"),
     None, scope(), [], None, "rule:qty_upper_bound", 1.0),
    ("CLM-0019", "DOC-004", "3.2", "quantity", "блок клапанов БК-2", "масса",
     None, "mass",
     qty("range", None, 28, "фунт", None, round(28 * LB, 4), "kg",
         "не должна превышать 28 фунтов"),
     None, scope(), [], None, "rule:qty_upper_bound", 1.0),
    ("CLM-0020", "DOC-004", "3.3", "quantity",
     "уплотнительное кольцо УК-25", "внутренний диаметр", None, "length",
     qty("exact", 1, 1, "дюйм", 25.4, 25.4, "mm", "1 дюйм"),
     None, scope(), [], None, "rule:qty_exact", 1.0),
    ("CLM-0021", "DOC-004", "3.4", "quantity", "фильтроэлемент ФГ-3",
     "ресурс", None, "flight_hours",
     qty("exact", 500, 500, "лётный час", 500, 500, "FH",
         "по выработке 500 лётных часов"),
     None, scope(), [], None, "rule:qty_exact", 1.0),
    ("CLM-0022", "DOC-004", "3.5", "quantity", "гидроаккумулятор ГА-12",
     "давление зарядки", None, "pressure",
     qty("exact", 3.2, 3.2, "МПа", 3200000, 3200000, "Pa", "3,2 МПа"),
     None, scope(aircraft=["RRJ-95LR"], raw=["Для самолётов RRJ-95LR"]),
     [], None, "rule:qty_exact", 1.0),
    ("CLM-0023", "DOC-004", "3.6", "quantity", "тормозной диск ТД-4",
     "толщина", None, "length",
     qty("range", 18, None, "мм", 18, None, "mm", "не менее 18 мм"),
     None, scope(), [], None, "rule:qty_lower_bound", 1.0),
    ("CLM-0024", "DOC-004", "3.7", "quantity", "уплотнения блока клапанов "
     "БК-2", "интервал замены", None, "flight_hours",
     qty("exact", 2000, 2000, "лётный час", 2000, 2000, "FH",
         "2000 лётных часов", periodic=True),
     None, scope(), [], None, "rule:qty_periodic", 1.0),
    ("CLM-0025", "DOC-004", "3.8", "quantity", "тормозной диск ТД-4",
     "периодичность проверки на износ", None, "calendar_time",
     qty("exact", 6, 6, "месяц", 180, 180, "day", "каждые 6 месяцев",
         periodic=True, approximate=True),
     None, scope(), [], None, "rule:qty_periodic", 1.0),
    ("CLM-0026", "DOC-004", "3.9", "quantity",
     "шины колёс основной опоры", "давление", None, "pressure",
     qty("exact", 0.9, 0.9, "МПа", 900000, 900000, "Pa", "0,9 МПа"),
     None, scope(), [], None, "rule:qty_exact", 1.0),
    ("CLM-0027", "DOC-004", "4.1", "quantity", "шарниры створки",
     "периодичность смазки", None, "flight_hours",
     qty("exact", 300, 300, "лётный час", 300, 300, "FH",
         "каждые 300 лётных часов", periodic=True),
     None,
     scope(environment=["температура наружного воздуха ниже минус 40 °C"],
           raw=["При эксплуатации при температуре наружного воздуха ниже "
                "минус 40 °C"]),
     [], None, "rule:qty_periodic", 1.0),
    ("CLM-0028", "DOC-005", "2.1", "quantity", "гидроаккумулятор ГА-12",
     "периодичность осмотра", None, "calendar_time",
     qty("exact", 24, 24, "месяц", 720, 720, "day", "каждые 24 месяца",
         periodic=True, approximate=True),
     None, scope(), [], None, "rule:qty_periodic", 1.0),
    ("CLM-0029", "DOC-005", "2.2", "requirement", "гидроаккумулятор ГА-12",
     None, "проверка герметичности соединений", "none", None,
     dict(force="may", polarity="negative", explicit=True,
          raw="допускается не выполнять"),
     scope(phase=["после замены гидроаккумулятора ГА-12"],
           raw=["После замены гидроаккумулятора ГА-12"]),
     [], None, "rule:modality_may_not", 1.0),
    ("CLM-0030", "DOC-005", "2.3", "quantity", "болты кронштейна КК-7",
     "момент затяжки", None, "torque",
     qty("exact", 50, 50, "Н·м", 50, 50, "N*m", "50 Н·м"),
     None, scope(), [], None, "rule:qty_exact", 1.0),
    ("CLM-0031", "DOC-005", "2.4", "quantity", "тормозной диск ТД-4",
     "толщина", None, "length",
     qty("range", 16, None, "мм", 16, None, "mm",
         "Минимально допустимая толщина тормозного диска ТД-4 — 16 мм"),
     None, scope(), [], None, "rule:qty_min_allowed", 1.0),
    ("CLM-0032", "DOC-005", "2.5", "quantity", "уплотнения блока клапанов "
     "БК-2", "интервал замены", None, "none",
     text_value("согласно таблице 3 руководства РЭ-77",
                "согласно таблице 3 руководства РЭ-77"),
     None, scope(),
     [dict(designation="РЭ-77", edition=None, date=None,
           raw="таблице 3 руководства РЭ-77", target_doc_id=None)],
     None, "rule:value_by_reference", 1.0),
]


def lemma_key(value):
    return None if value is None else value.lower()


CLAIMS = {}
for (cid, doc, clause, kind, entity, attribute, action, dim, value,
     modality, sc, refs, term, method, conf) in CLAIMS_SPEC:
    CLAIMS[cid] = dict(
        claim_id=cid, doc_id=doc, span=span(doc, clause), kind=kind,
        entity=entity, entity_key=lemma_key(entity), attribute=attribute,
        attribute_key=lemma_key(attribute), action=action, dimension=dim,
        value=value, modality=modality, scope=sc, references=refs,
        term=term, extraction_method=method, extraction_confidence=conf,
        warnings=[])


def step(code, title, detail, outcome):
    return dict(code=code, title=title, detail=detail, outcome=outcome)


def same(detail):
    return step("same_subject", "Один предмет сравнения", detail, "pass")


def docs_differ(a, b):
    da, db = DOC_BY_ID[a], DOC_BY_ID[b]
    return step("edition", "Редакции", f"Разные документы: "
                f"{da['designation']} и {db['designation']}", "info")


NO_SCOPE = step("scope", "Условия применения", "Условия не указаны ни в "
                "одном пункте — требования считаются общими", "info")


def hierarchy(winner, loser):
    w, lo = DOC_BY_ID[winner], DOC_BY_ID[loser]
    names = {"normative": "норматив", "standard": "стандарт",
             "regulation": "регламент"}
    return step("resolve", "Выбор варианта",
                f"R4 иерархия: {w['designation']} ({names[w['doc_type']]}, "
                f"уровень {w['priority_level']}) выше {lo['designation']} "
                f"({names[lo['doc_type']]}, уровень {lo['priority_level']})",
                "pass")


def resolution(rule, winner=None, expert=False, reason="", hints=(),
               missing=(), winner_claim=None):
    return dict(rule=rule, winner_doc_id=winner,
                winner_claim_id=winner_claim, requires_expert=expert,
                reason=reason, hints=list(hints), missing_data=list(missing))


def proposal(claim_id, replace_from, replace_to, text):
    claim = CLAIMS[claim_id]
    assert replace_from in claim["span"]["quote"], (claim_id, replace_from)
    return dict(text=text, target_doc_id=claim["doc_id"],
                target_clause=claim["span"]["clause"],
                replace_from=replace_from, replace_to=replace_to,
                source="template")


def parts(extraction, scope_, check):
    return dict(extraction=extraction, scope=scope_, check=check)


F = []


def finding(sid, a, b, verdict, subtype, type_, severity, decisive, trace,
            res, conf_parts, prop, explanation, supporting=(),
            stale_of=None, llm=False):
    conf = round(conf_parts["extraction"] * conf_parts["scope"]
                 * conf_parts["check"], 2)
    F.append(dict(
        scenario=sid,
        body=dict(
            finding_id=f"FND-{len(F) + 1:04d}", run_id=RUN_ID,
            verdict=verdict, subtype=subtype, type=type_, severity=severity,
            claim_a=CLAIMS[a], claim_b=CLAIMS[b],
            supporting_spans=[span(d, c) for d, c in supporting],
            decisive_condition=decisive, rule_trace=trace, resolution=res,
            confidence=conf, confidence_parts=conf_parts, proposal=prop,
            explanation=explanation,
            explanation_source="llm" if llm else "template", llm_used=llm,
            stale_edition_of=stale_of, decision=None)))


finding(
    "S01", "CLM-0002", "CLM-0018", "conflict", "limits_differ", "numeric",
    "high", "НТО-01 — норматив (уровень 1), РТО-95-04 — регламент "
    "(уровень 3)",
    [same("Объект «кронштейн КК-7», параметр «зазор в шарнирном "
          "соединении», размерность — длина"),
     docs_differ("DOC-001", "DOC-004"), NO_SCOPE,
     step("compare", "Сравнение значений", "(−∞; 0,5] мм и (−∞; 0,8] мм: "
          "пределы различаются, строже 0,5 мм. Зазор 0,6 мм проходит по "
          "РТО-95-04 и бракуется по НТО-01", "fail"),
     hierarchy("DOC-001", "DOC-004")],
    resolution("hierarchy", "DOC-001", winner_claim="CLM-0002",
               reason="Норматив выше регламента"),
    parts(1.0, 0.9, 1.0),
    proposal("CLM-0018", "не более 0,8 мм", "не более 0,5 мм",
             "В РТО-95-04 п. 3.1 заменить «не более 0,8 мм» на «не более "
             "0,5 мм» в соответствии с НТО-01 п. 5.1."),
    "Пункты задают разный предельный зазор для одного соединения. "
    "Приоритет у НТО-01 как у документа более высокого уровня.", llm=True)

finding(
    "S02", "CLM-0008", "CLM-0019", "conflict", "limits_differ", "units",
    "medium", "СТО-ТО-02 — стандарт (уровень 2), РТО-95-04 — регламент "
    "(уровень 3)",
    [same("Объект «блок клапанов БК-2», параметр «масса»"),
     docs_differ("DOC-002", "DOC-004"), NO_SCOPE,
     step("compare", "Сравнение значений", "не более 12 кг и не более 28 "
          "фунтов (≈ 12,70 кг): после пересчёта пределы различаются, "
          "строже 12 кг", "fail"),
     hierarchy("DOC-002", "DOC-004")],
    resolution("hierarchy", "DOC-002", winner_claim="CLM-0008",
               reason="Стандарт выше регламента"),
    parts(1.0, 0.9, 1.0),
    proposal("CLM-0019", "не должна превышать 28 фунтов",
             "не должна превышать 12 кг",
             "В РТО-95-04 п. 3.2 указать «не должна превышать 12 кг» в "
             "соответствии с СТО-ТО-02 п. 4.1."),
    "После пересчёта 28 фунтов ≈ 12,70 кг: предел больше, чем в "
    "СТО-ТО-02. Приоритет у стандарта.")

finding(
    "S03", "CLM-0003", "CLM-0020", "compatible", "equal_after_conversion",
    "units", None, "1 дюйм = 25,4 мм",
    [same("Объект «уплотнительное кольцо УК-25», параметр «внутренний "
          "диаметр»"),
     docs_differ("DOC-001", "DOC-004"), NO_SCOPE,
     step("compare", "Сравнение значений", "25,4 мм и 1 дюйм (= 25,4 мм): "
          "значения совпадают после пересчёта", "pass")],
    resolution(None), parts(1.0, 0.9, 1.0), None,
    "Значения записаны в разных единицах, но совпадают после пересчёта. "
    "Противоречия нет, правка не нужна.")

finding(
    "S04", "CLM-0009", "CLM-0028", "conflict", "incompatible", "dates",
    "high", "СТО-ТО-02 — стандарт (уровень 2), РУ-05 — регламент "
    "(уровень 3)",
    [same("Объект «гидроаккумулятор ГА-12», параметр «периодичность "
          "осмотра»"),
     docs_differ("DOC-002", "DOC-005"), NO_SCOPE,
     step("compare", "Сравнение значений", "не реже 1 раза в 12 месяцев "
          "(интервал ≤ 12 мес.) и каждые 24 месяца: интервалы не "
          "пересекаются", "fail"),
     hierarchy("DOC-002", "DOC-005")],
    resolution("hierarchy", "DOC-002", winner_claim="CLM-0009",
               reason="Стандарт выше регламента",
               hints=["РУ-05 новее (20.04.2026), но дата между разными "
                      "документами приоритета не даёт"]),
    parts(1.0, 0.9, 1.0),
    proposal("CLM-0028", "каждые 24 месяца",
             "не реже одного раза в 12 месяцев",
             "В РУ-05 п. 2.1 заменить «каждые 24 месяца» на «не реже "
             "одного раза в 12 месяцев» в соответствии с СТО-ТО-02 "
             "п. 4.2."),
    "Осмотр раз в 24 месяца нарушает требование «не реже раза в 12 "
    "месяцев». Приоритет у стандарта.")

finding(
    "S05", "CLM-0006", "CLM-0029", "conflict", "modality_clash", "modality",
    "high", "НТО-01 — норматив (уровень 1), РУ-05 — регламент (уровень 3)",
    [same("Объект «гидроаккумулятор ГА-12», действие «проверка "
          "герметичности соединений»"),
     docs_differ("DOC-001", "DOC-005"),
     step("scope", "Условия применения", "Одинаковое условие: после замены "
          "гидроаккумулятора ГА-12", "info"),
     step("compare", "Сравнение требований", "НТО-01: обязательно (must); "
          "РУ-05: допускается не выполнять (may + отрицание) — "
          "несовместимо", "fail"),
     hierarchy("DOC-001", "DOC-005")],
    resolution("hierarchy", "DOC-001", winner_claim="CLM-0006",
               reason="Норматив выше регламента"),
    parts(1.0, 1.0, 1.0),
    proposal("CLM-0029", "допускается не выполнять проверку герметичности "
             "соединений", "проверка герметичности соединений обязательна",
             "В РУ-05 п. 2.2 удалить разрешение и указать: «После замены "
             "гидроаккумулятора ГА-12 проверка герметичности соединений "
             "обязательна»."),
    "Норматив требует проверку, регламент разрешает её пропустить. "
    "Приоритет у норматива.")

finding(
    "S06", "CLM-0001", "CLM-0017", "conflict", "definition_differs",
    "terminology", "medium", "НТО-01 — норматив (уровень 1), РТО-95-04 — "
    "регламент (уровень 3)",
    [same("Термин «отказ»"), docs_differ("DOC-001", "DOC-004"),
     step("compare", "Сравнение определений", "«нарушение работоспособного "
          "состояния» против «снятие с эксплуатации»: сходство TF-IDF 0,21 "
          "ниже порога 0,5", "fail"),
     hierarchy("DOC-001", "DOC-004")],
    resolution("hierarchy", "DOC-001", winner_claim="CLM-0001",
               reason="Норматив выше регламента"),
    parts(1.0, 0.9, 0.7),
    proposal("CLM-0017", "событие, после которого изделие снимается с "
             "эксплуатации", "событие, заключающееся в нарушении "
             "работоспособного состояния изделия",
             "В РТО-95-04 п. 2.1 привести определение термина «отказ» к "
             "НТО-01 п. 2.1."),
    "Документы по-разному определяют «отказ»: по НТО-01 это нарушение "
    "работоспособного состояния, по РТО-95-04 — снятие с эксплуатации. "
    "Приоритет у норматива.", llm=True)

finding(
    "S07", "CLM-0016", "CLM-0013", "version", "outdated_reference",
    "reference", "medium", "Шапка СТО-ТО-02 ред. 2: «Взамен: СТО-ТО-02 "
    "редакция 1»",
    [same("Ссылка на СТО-ТО-02 редакции 1"),
     step("edition", "Редакции", "СТО-ТО-02 ред. 2 от 01.03.2026 введена "
          "взамен ред. 1", "fail"),
     step("resolve", "Выбор варианта", "R2 явная замена: «Взамен: "
          "СТО-ТО-02 редакция 1»", "pass")],
    resolution("explicit_supersede", "DOC-002",
               reason="Редакция 1 заменена редакцией 2"),
    parts(1.0, 1.0, 1.0),
    proposal("CLM-0016", "СТО-ТО-02 (редакция 1)", "СТО-ТО-02 (редакция 2)",
             "В РТО-95-04 п. 1.2 заменить ссылку на «СТО-ТО-02 (редакция "
             "2)»."),
    "РТО-95-04 ссылается на редакцию 1, которая заменена редакцией 2.",
    supporting=[("DOC-002", "header:Редакция")])

finding(
    "S08", "CLM-0015", "CLM-0010", "version", "edition_change", "reference",
    None, "СТО-ТО-02 ред. 2 (01.03.2026) введена взамен ред. 1",
    [same("Объект «фильтроэлемент ФГ-3», параметр «ресурс»"),
     step("edition", "Редакции", "Редакции одного документа СТО-ТО-02: "
          "ред. 1 (10.05.2024) и ред. 2 (01.03.2026, взамен ред. 1)",
          "info"),
     step("resolve", "Выбор варианта", "R1 действующая редакция на "
          "06.12.2026 — ред. 2: 400 лётных часов", "pass")],
    resolution("active_edition", "DOC-002", winner_claim="CLM-0010",
               reason="Действует редакция 2",
               hints=["РТО-95-04 п. 3.4 всё ещё содержит 500 лётных часов "
                      "— см. каскад правок"]),
    parts(1.0, 0.9, 1.0), None,
    "Это не противоречие, а смена редакции: ресурс ФГ-3 снижен с 500 до "
    "400 лётных часов. Действует редакция 2.",
    supporting=[("DOC-002", "header:Взамен")])

finding(
    "S08b", "CLM-0010", "CLM-0021", "conflict", "incompatible", "numeric",
    "high", "СТО-ТО-02 — стандарт (уровень 2), РТО-95-04 — регламент "
    "(уровень 3)",
    [same("Объект «фильтроэлемент ФГ-3», параметр «ресурс»"),
     docs_differ("DOC-002", "DOC-004"), NO_SCOPE,
     step("compare", "Сравнение значений", "400 и 500 лётных часов: "
          "значения различаются", "fail"),
     hierarchy("DOC-002", "DOC-004")],
    resolution("hierarchy", "DOC-002", winner_claim="CLM-0010",
               reason="Стандарт выше регламента",
               hints=["Значение РТО-95-04 совпадает с утратившей силу "
                      "ред. 1 СТО-ТО-02 (п. 4.3): документ не "
                      "актуализирован"]),
    parts(1.0, 0.9, 1.0),
    proposal("CLM-0021", "500 лётных часов", "400 лётных часов",
             "В РТО-95-04 п. 3.4 заменить «500 лётных часов» на «400 "
             "лётных часов» в соответствии с СТО-ТО-02 ред. 2 п. 4.3."),
    "РТО-95-04 не обновлён после выхода редакции 2 СТО-ТО-02.",
    stale_of="DOC-003")

finding(
    "S09", "CLM-0011", "CLM-0022", "compatible", "disjoint_scope", "numeric",
    None, "Разные модификации: RRJ-95B и RRJ-95LR",
    [same("Объект «гидроаккумулятор ГА-12», параметр «давление зарядки»"),
     docs_differ("DOC-002", "DOC-004"),
     step("scope", "Условия применения", "Условия не пересекаются: "
          "RRJ-95B и RRJ-95LR", "pass")],
    resolution(None), parts(1.0, 1.0, 1.0), None,
    "Требования относятся к разным модификациям самолёта, поэтому не "
    "противоречат друг другу.")

finding(
    "S10", "CLM-0007", "CLM-0027", "compatible", "special_scope", "dates",
    None, "НТО-01 п. 6.2: «если иное не установлено регламентом "
    "технического обслуживания типа ВС»; РТО-95-04 — регламент ТО типа "
    "RRJ-95 с условием «ниже минус 40 °C»",
    [same("Объект «шарниры створки», параметр «периодичность смазки»"),
     docs_differ("DOC-001", "DOC-004"),
     step("scope", "Условия применения", "Условие РТО-95-04 уже общего "
          "(температура ниже минус 40 °C), а НТО-01 разрешает регламенту "
          "типа ВС устанавливать иное", "pass"),
     step("resolve", "Выбор варианта", "R3 частное требование: применяется "
          "в своей области, проверено до иерархии", "pass")],
    resolution("special_scope", reason="Частное требование в области, "
               "которую делегировал норматив"),
    parts(1.0, 1.0, 1.0), None,
    "Норматив сам допускает иное значение в регламенте типа ВС. При "
    "температуре ниже минус 40 °C действует 300 лётных часов, в остальных "
    "случаях — 600.")

finding(
    "S11", "CLM-0012", "CLM-0030", "conflict", "incompatible", "numeric",
    "high", "СТО-ТО-02 — стандарт (уровень 2), РУ-05 — регламент "
    "(уровень 3)",
    [same("Объект «болты кронштейна КК-7», параметр «момент затяжки»"),
     docs_differ("DOC-002", "DOC-005"), NO_SCOPE,
     step("compare", "Сравнение значений", "45 Н·м и 50 Н·м: значения "
          "различаются", "fail"),
     hierarchy("DOC-002", "DOC-005")],
    resolution("hierarchy", "DOC-002", winner_claim="CLM-0012",
               reason="Стандарт выше регламента",
               hints=["РУ-05 новее (20.04.2026), но дата между разными "
                      "документами приоритета не даёт"]),
    parts(1.0, 0.9, 1.0),
    proposal("CLM-0030", "50 Н·м", "45 Н·м",
             "В РУ-05 п. 2.3 заменить «50 Н·м» на «45 Н·м» в соответствии "
             "с СТО-ТО-02 п. 4.5."),
    "Иерархия важнее даты: стандарт выше регламента, хотя регламент "
    "новее.")

finding(
    "S12", "CLM-0023", "CLM-0031", "conflict", "limits_differ", "numeric",
    "high", "Оба документа — регламенты уровня 3, явной связи нет",
    [same("Объект «тормозной диск ТД-4», параметр «толщина»"),
     docs_differ("DOC-004", "DOC-005"), NO_SCOPE,
     step("compare", "Сравнение значений", "[18; +∞) мм и [16; +∞) мм: "
          "нижние пределы различаются, строже 18 мм", "fail"),
     step("resolve", "Выбор варианта", "R1–R5 не применимы: один уровень, "
          "нет замены, исключения и явной связи → R6 эксперт", "fail")],
    resolution("expert", expert=True, reason="Один уровень иерархии, "
               "явной связи между документами нет",
               hints=["РУ-05 новее (20.04.2026)", "18 мм строже 16 мм"],
               missing=["Связь РТО-95-04 и РУ-05 или указание, какой "
                        "регламент приоритетнее"]),
    parts(1.0, 0.9, 1.0), None,
    "Требуется решение эксперта: правила не дают однозначного ответа.")

finding(
    "S13", "CLM-0024", "CLM-0032", "insufficient_data", "external_reference",
    "dates", None, "Значение РУ-05 п. 2.5 задано ссылкой на РЭ-77",
    [same("Объект «уплотнения блока клапанов БК-2», параметр «интервал "
          "замены»"),
     docs_differ("DOC-004", "DOC-005"),
     step("compare", "Сравнение значений", "В РУ-05 значение задано "
          "ссылкой на таблицу 3 РЭ-77, которого нет в комплекте", "info")],
    resolution(None, expert=True, reason="Нечего сравнивать: значение "
               "во внешнем документе",
               missing=["Таблица 3 руководства РЭ-77 — документа нет в "
                        "комплекте"]),
    parts(1.0, 0.9, 1.0), None,
    "Чтобы сравнить интервалы, нужна таблица 3 руководства РЭ-77.")

finding(
    "S14", "CLM-0004", "CLM-0025", "insufficient_data",
    "incomparable_basis", "dates", None, "Наработка (лётные часы) и "
    "календарный срок (месяцы) несравнимы",
    [same("Объект «тормозной диск ТД-4», параметр «периодичность проверки "
          "на износ»"),
     docs_differ("DOC-001", "DOC-004"), NO_SCOPE,
     step("compare", "Сравнение значений", "1500 лётных часов и 6 месяцев: "
          "разные основания отсчёта", "info")],
    resolution(None, expert=True, reason="Разные основания отсчёта",
               missing=["Правило «что наступит раньше» или соответствие "
                        "наработки календарному сроку"]),
    parts(1.0, 0.9, 1.0), None,
    "Наработку и календарный срок нельзя сравнить без дополнительного "
    "правила.")

# one accepted decision, to show the journal
F[0]["body"]["decision"] = dict(
    decision_id="DEC-0001", run_id=RUN_ID,
    finding_id=F[0]["body"]["finding_id"],
    action="accept", final_text=F[0]["body"]["proposal"]["text"],
    original_text=F[0]["body"]["proposal"]["text"], comment=None,
    user="expert", at="2026-12-06T10:15:00+03:00")


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


documents = []
for d in DOCS:
    raw = (SET_A / FILES[d["doc_id"]]).read_bytes()
    documents.append(dict(
        doc_id=d["doc_id"], file_name=FILES[d["doc_id"]], format="txt",
        title=d["title"], designation=d["designation"],
        doc_type=d["doc_type"], priority_level=d["priority_level"],
        edition=d["edition"], version_date=d["version_date"],
        effective_date=None, supersedes=d["supersedes"], status=d["status"],
        source_url=None, retrieved_at=None,
        sha256=hashlib.sha256(raw).hexdigest(), created_for_testing=True,
        header_span=dict(doc_id=d["doc_id"], clause="header",
                         clause_label="шапка документа", page=None, line=1,
                         start=0, end=TEXT[d["doc_id"]].index("\n\n"),
                         quote=TEXT[d["doc_id"]][
                             :TEXT[d["doc_id"]].index("\n\n")]),
        metadata_edited=False, warnings=[]))

write(OUT / "documents.sample.json", documents)
write(OUT / "claims.sample.json", list(CLAIMS.values()))
write(OUT / "findings.sample.json", [f["body"] for f in F])

FILE_OF = {d: f for d, f in FILES.items()}
gold = []
for f in F:
    body = f["body"]
    res = body["resolution"]
    gold.append(dict(
        scenario=f["scenario"], verdict=body["verdict"],
        subtype=body["subtype"], type=body["type"],
        severity=body["severity"],
        claims=[dict(file=FILE_OF[c["doc_id"]], clause=c["span"]["clause"])
                for c in (body["claim_a"], body["claim_b"])],
        rule=res["rule"],
        winner=FILE_OF.get(res["winner_doc_id"])))
write(SET_A / "gold.json", gold)

verdicts = {}
for f in F:
    verdicts[f["body"]["verdict"]] = verdicts.get(f["body"]["verdict"], 0) + 1
print("findings:", len(F), verdicts)
print("claims:", len(CLAIMS))
