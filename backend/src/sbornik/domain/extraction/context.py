from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path
import re
from typing import Any

from pymorphy3 import MorphAnalyzer
import yaml

from sbornik.domain.extraction import operating_conditions


@dataclass(frozen=True)
class NameRule:
    name: str
    pattern: re.Pattern[str]
    action: str | None = None
    keep_surface: bool = False
    qualifier: re.Pattern[str] | None = None
    qualified_name: str | None = None


@dataclass(frozen=True)
class ContextLexicon:
    entities: tuple[NameRule, ...]
    attributes: tuple[NameRule, ...]
    actions: tuple[NameRule, ...]
    variant: re.Pattern[str]
    uncoded_object: re.Pattern[str]
    coded_entity: re.Pattern[str]
    non_entity_nouns: frozenset[str]
    # English unit name -> Russian key, so «cylinder ЦУ-9» and
    # «цилиндр ЦУ-9» describe the same unit.
    english_unit_names: dict[str, str]
    object_code: re.Pattern[str]
    aircraft_reference_prefix: re.Pattern[str]
    applicability_header: re.Pattern[str]
    next_model: dict[str, re.Pattern[str]]
    specific_model: dict[str, re.Pattern[str]]
    conditions: dict[str, re.Pattern[str]]
    delegated_types: dict[str, str]
    timed_event: re.Pattern[str]
    deadline_anchor: re.Pattern[str]
    generic_action: re.Pattern[str] | None = None


@dataclass(frozen=True)
class ContextMatch:
    entity: str | None
    entity_key: str | None
    attribute: str | None
    attribute_key: str | None
    action: str | None
    scope: dict[str, Any]
    excluded_spans: tuple[tuple[int, int], ...]


def load_context_lexicon(path: Path) -> ContextLexicon:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))

    def load_rules(key: str) -> tuple[NameRule, ...]:
        return tuple(
            NameRule(
                rule["name"],
                re.compile(rule["pattern"], re.IGNORECASE),
                rule.get("action"),
                rule.get("keep_surface", False),
                (
                    re.compile(rule["qualifier"], re.IGNORECASE)
                    if "qualifier" in rule
                    else None
                ),
                rule.get("qualified_name"),
            )
            for rule in config[key]
        )

    return ContextLexicon(
        entities=load_rules("entities"),
        attributes=load_rules("attributes"),
        actions=load_rules("actions"),
        variant=re.compile(config["variant"], re.IGNORECASE),
        uncoded_object=re.compile(config["uncoded_object"], re.IGNORECASE),
        coded_entity=re.compile(config["coded_entity"]),
        non_entity_nouns=frozenset(config["non_entity_nouns"]),
        english_unit_names=config["english_unit_names"],
        object_code=re.compile(config["object_code"]),
        aircraft_reference_prefix=re.compile(
            config["aircraft_reference_prefix"]
        ),
        applicability_header=re.compile(config["applicability_header"], re.I),
        next_model={
            field: re.compile(
                rf"\s*(?:,|и\b|или\b|/)\s*(?P<value>{code})\b", re.I
            )
            for field, code in config["model_codes"].items()
        },
        specific_model={
            field: re.compile(
                rf"\s*\(\s*(?:модель|модификация)\s+(?P<value>{code})\s*\)",
                re.I,
            )
            for field, code in config["model_codes"].items()
        },
        conditions={
            field: re.compile(
                pattern.replace(
                    "{code}", config["model_codes"].get(field, "")
                ),
                re.IGNORECASE,
            )
            for field, pattern in config["conditions"].items()
        },
        delegated_types=config["delegated_types"],
        timed_event=re.compile(config["timed_event"], re.IGNORECASE),
        deadline_anchor=re.compile(config["deadline_anchor"], re.IGNORECASE),
        generic_action=(
            re.compile(config["generic_action"], re.IGNORECASE)
            if "generic_action" in config
            else None
        ),
    )


def _listed_models(text, field, first, lexicon):
    # Outside an applicability header only expand a bare continuation of
    # the same family. A document code can have the shape of an aircraft ID.
    header = lexicon.applicability_header.match(text)
    family = _normalized_code(first["value"]).split("-", 1)[0]
    item = first
    while item:
        qualifier = lexicon.specific_model[field].match(text, item.end())
        model = qualifier or item
        yield field, model
        item = lexicon.next_model[field].match(text, model.end())
        if item and not header:
            if _normalized_code(item["value"]).split("-", 1)[0] != family:
                break


_COLUMN_START = re.compile(
    r"\n[ \t]*(?:(?:приказ|закон|постановление|распоряжение|письмо)"
    r"\s*(?:№|N\b|от\s+\d)|(?:таблица|глава|статья|приложение|раздел)"
    r"\s+(?:№\s*)?\d|(?:наименование|обозначение|примечание)"
    r"[ \t]*(?=[:\n]|$))",
    re.I,
)
_RELATIVE = re.compile(
    r",\s*(?:[а-яё-]+\s+){0,5}?(?P<pronoun>котор[а-яё]+)\b", re.I
)
_LAST_WORD = re.compile(r"\b([а-яё-]+)\s*$", re.I)
_BEFORE_EXCEPTION = re.compile(r"\b([а-яё-]+)\s*,\s*$", re.I)


@lru_cache(maxsize=256)
def _agreement(word, pos):
    return {
        (p.tag.number, p.tag.gender if p.tag.number == "sing" else None)
        for p in _morphology().parse(word.casefold())
        if p.tag.POS == pos and p.tag.number
    }


def _exception_span(match, text):
    start, end = match.span()
    column = _COLUMN_START.search(text, start, end)
    if column:
        end = column.start()
    outside = _BEFORE_EXCEPTION.search(text, max(0, start - 60), start)
    for relative in _RELATIVE.finditer(text, start, end):
        noun = _LAST_WORD.search(text, start, relative.start())
        pronoun = _agreement(relative["pronoun"], "ADJF")
        if not noun or not pronoun & _agreement(noun[1], "NOUN"):
            end = relative.start()
            break
        # A parenthetical exception can interrupt the main subject and its
        # relative clause. Preserve the short phrase if both nouns agree.
        if outside and pronoun & _agreement(outside[1], "NOUN"):
            end = relative.start()
            break
    if end == match.end():
        return match
    return match.re.match(text, start, end)


def _scope_in(
    text: str, lexicon: ContextLexicon
) -> list[tuple[str, re.Match[str]]]:
    exceptions = [
        limited
        for match in lexicon.conditions["exception"].finditer(text)
        if (limited := _exception_span(match, text)) is not None
    ]

    def excluded(match):
        return any(e.start() <= match.start() < e.end() for e in exceptions)

    # A qualifier inside «кроме …» belongs only to the exception.
    results = [
        (field, match)
        for field, match in operating_conditions.matches(text)
        if not excluded(match)
    ]
    for field, pattern in lexicon.conditions.items():
        if field == "exception":
            results.extend((field, match) for match in exceptions)
            continue
        for match in pattern.finditer(text):
            if excluded(match) or any(
                other == field and known.span() == match.span()
                for other, known in results
            ):
                continue
            if (
                field == "aircraft"
                and lexicon.aircraft_reference_prefix.search(
                    text, 0, match.start()
                )
            ):
                continue
            if field == "unresolved" and any(
                match.start() < known.end() and known.start() < match.end()
                for _, known in results
            ):
                continue
            if field in lexicon.next_model:
                results.extend(_listed_models(text, field, match, lexicon))
            else:
                results.append((field, match))
    results.extend(
        ("unresolved", match)
        for match in operating_conditions.trailing_unknown(
            text, [m for _, m in results]
        )
        if not excluded(match)
    )
    return results


def _normalized_code(value: str) -> str:
    code = "".join(value.upper().split()).translate(
        str.maketrans("‐‑–", "---")
    )
    if re.fullmatch(r"[АA][НH][СC][АA][ТT](?:-[А-ЯЁA-Z]+)?", code):
        code = code.translate(str.maketrans("AHCTK", "АНСТК"))
    return code


def _collect_scope(
    levels: tuple[list[tuple[str, re.Match[str]]], ...],
    lexicon: ContextLexicon,
) -> dict[str, Any]:
    scope: dict[str, Any] = {"raw": []}
    for matches in levels:
        applicability: dict[str, dict[str, str]] = {}
        for field, match in matches:
            raw = match.group()
            if raw not in scope["raw"]:
                scope["raw"].append(raw)
            if field == "delegation":
                delegated_type = lexicon.delegated_types[
                    match["value"].casefold()
                ]
                scope.setdefault(
                    "delegation",
                    {"raw": raw, "to_doc_types": [delegated_type]},
                )
            elif field == "exception":
                scope.setdefault("exception", raw)
            elif field in {"aircraft", "engine"}:
                code = _normalized_code(match["value"])
                applicability.setdefault(field, {})[code] = raw
            else:
                value = match.groupdict().get("value", raw)
                if field == "mode":
                    if match.groupdict().get("value"):
                        value = (
                            _morphology()
                            .parse(value.casefold())[0]
                            .normal_form
                        )
                        if value == "дневный":
                            value = "дневной"
                    else:
                        value = (
                            "ночной" if "ноч" in raw.casefold() else "дневной"
                        )
                if field == "phase":
                    value = value[:1].lower() + value[1:]
                values = scope.setdefault(field, [])
                if value not in values:
                    values.append(value)
        for field, mentions in applicability.items():
            known = scope.setdefault(field, list(mentions))
            overlap = [code for code in known if code in mentions]
            if overlap:
                scope[field] = overlap
            else:
                scope.setdefault("unresolved", []).extend(mentions.values())
    return scope


def _first_rule(
    text: str,
    rules: tuple[NameRule, ...],
    excluded: tuple[tuple[int, int], ...] = (),
) -> tuple[NameRule, re.Match[str]] | None:
    for start, end in reversed(excluded):
        text = text[:start] + "|" * (end - start) + text[end:]
    for rule in rules:
        for match in rule.pattern.finditer(text):
            if all(
                match.end() <= start or match.start() >= end
                for start, end in excluded
            ):
                return rule, match
    return None


@cache
def _morphology() -> MorphAnalyzer:
    return MorphAnalyzer()


@lru_cache(maxsize=1024)
def _subject_noun(word: str) -> str | None:
    if word.isascii():
        return word.casefold()
    parsed = _morphology().parse(word.casefold())[0]
    return parsed.normal_form if parsed.tag.POS == "NOUN" else None


def _with_variant(entity, text, end, lexicon):
    variant = lexicon.variant.match(text, end)
    if variant:
        label = variant["label"].casefold()
        if label.startswith("исполнени"):
            label = "исполнение"
        elif label.startswith("модификаци"):
            label = "модификация"
        return f"{entity}, {label} {variant['id']}"
    return entity


def _coded_entity(text, excluded, lexicon):
    for match in lexicon.coded_entity.finditer(text):
        if any(a < match.end() and match.start() < b for a, b in excluded):
            continue
        noun = _subject_noun(match["noun"])
        if noun in lexicon.english_unit_names:
            noun = lexicon.english_unit_names[noun]
        if noun and noun not in lexicon.non_entity_nouns:
            entity = f"{noun} {_normalized_code(match['code'])}"
            return _with_variant(entity, text, match.end(), lexicon)
    return None


def _attribute_object(text, excluded, lexicon):
    attribute = _first_rule(text, lexicon.attributes, excluded)
    if attribute is None:
        return None
    match = lexicon.uncoded_object.match(text, attribute[1].end())
    if not match:
        return None
    word = _morphology().parse(match["noun"])[0]
    if word.tag.POS == "NOUN" and word.tag.case == "gent":
        return word.normal_form
    return None


def _entity(
    text: str,
    parents: tuple[str, ...],
    excluded: tuple[tuple[int, int], ...],
    lexicon: ContextLexicon,
    action: str | None,
) -> str | None:
    for index, candidate in enumerate((text, *parents)):
        protected = (
            excluded
            if index == 0
            else tuple(
                match.span() for _, match in _scope_in(candidate, lexicon)
            )
        )
        result = _first_rule(candidate, lexicon.entities, protected)
        if result is not None:
            rule, match = result
            return _entity_name(candidate, rule, match, lexicon)
        coded = _coded_entity(candidate, protected, lexicon)
        if coded:
            return coded
        noun = _attribute_object(candidate, protected, lexicon)
        if noun:
            return noun
    # Use a unique equipment abbreviation only in a technical noun phrase.
    names = re.findall(
        r"\b(?:стенд|панел|табло|корпус|макет|щит|индикатор|экран|"
        r"указател|пульт)[а-яё]*\s+(?:[а-яё]+\s+){0,5}([А-ЯЁ]{2,6})\b",
        text,
    )
    if len(set(names)) == 1:
        return names[0]
    if action is not None:
        result = _first_rule(text, lexicon.entities)
        if result is not None:
            rule, match = result
            return _entity_name(text, rule, match, lexicon)
    return None


def _generic_action(
    text: str,
    excluded: tuple[tuple[int, int], ...],
    lexicon: ContextLexicon,
) -> str | None:
    """«Проверку затяжки хомутов…» → «проверка затяжки».

    Срабатывает, только если словарь не дал ни параметра, ни действия.
    """
    if lexicon.generic_action is None:
        return None
    match = lexicon.generic_action.match(text)
    if match is None:
        return None
    if any(a < match.end() and match.start() < b for a, b in excluded):
        return None
    verb = _morphology().parse(match["verb"].casefold())[0].normal_form
    return f"{verb} {match['object'].casefold()}"


def _entity_name(
    text: str, rule: NameRule, match: re.Match[str], lexicon: ContextLexicon
) -> str:
    if rule.keep_surface:
        return f"{rule.name} {match.group().split()[-1]}"
    code = lexicon.object_code.match(text, match.end())
    if code is not None:
        entity = f"{rule.name} {_normalized_code(code['code'])}"
        return _with_variant(entity, text, code.end(), lexicon)
    return rule.name


def _event_name(word: str) -> str:
    word = word.casefold().replace("ё", "е")
    return "приема" if word == "приемки" else word


def _genitive(word: str, part: str):
    return next(
        (
            form
            for form in _morphology().parse(word)
            if form.tag.POS == part and form.tag.case == "gent"
        ),
        None,
    )


def _deadline_context(text: str, lexicon: ContextLexicon, scope):
    event = lexicon.timed_event.search(text)
    anchor = lexicon.deadline_anchor.search(text)
    if not event or not anchor:
        return None
    subject = _genitive(event["first"], "NOUN")
    if event["second"]:
        modifier = _genitive(event["first"], "ADJF")
        following = _genitive(event["second"], "NOUN")
        if modifier and following:
            subject = following
            scope.setdefault("mode", []).append(modifier.normal_form)
    if not subject:
        return None
    action = _morphology().parse(event["action"])[0].inflect({"gent"})
    if not action:
        return None
    scope.setdefault("phase", []).append(
        "после " + _event_name(anchor["event"])
    )
    scope["raw"].append(anchor[0])
    attribute = f"срок {action.word} {_event_name(event['event'])}"
    return subject.normal_form, attribute


def recognize_context(
    text: str,
    parents: tuple[str, ...] = (),
    *,
    lexicon: ContextLexicon,
) -> ContextMatch:
    """Use nearest-first parent text while preserving local source offsets."""
    levels = tuple(_scope_in(part, lexicon) for part in (text, *parents))
    excluded = tuple(sorted({match.span() for _, match in levels[0]}))
    attribute_match = _first_rule(text, lexicon.attributes, excluded)
    if attribute_match is None:
        for parent in parents:
            attribute_match = _first_rule(parent, lexicon.attributes)
            if attribute_match is not None:
                break
    action_match = _first_rule(text, lexicon.actions, excluded)
    attribute = attribute_match[0] if attribute_match is not None else None
    attribute_name = (
        attribute_match[1].expand(attribute.name).casefold()
        if attribute is not None
        else None
    )
    if attribute and attribute.qualifier and attribute.qualified_name:
        qualifier = attribute.qualifier.search(attribute_match[1].string)
        if qualifier:
            attribute_name = attribute.qualified_name.format(
                value=" ".join(qualifier["value"].casefold().split())
            )
    if action_match is not None:
        action = action_match[0].name
    elif attribute is not None:
        action = attribute.action
    else:
        action = _generic_action(text, excluded, lexicon)
    entity = _entity(text, parents, excluded, lexicon, action)
    scope = _collect_scope(levels, lexicon)
    if attribute_name is None:
        deadline = _deadline_context(text, lexicon, scope)
        if deadline:
            entity, attribute_name = deadline
    if entity and not action and not attribute_name:
        directive = re.search(
            r"\b(?:запрещается|разрешается|допускается)\s+"
            r"(?P<operation>[а-яё]+ть\s+[^.;!?]+)[.]?$",
            text,
            re.I,
        )
        if directive:
            # Keep the actor and conditions in the action key.
            action = (
                text[: directive.start()] + directive["operation"]
            ).casefold()
    if entity is None:
        # Keep the entire object phrase so different records cannot match
        # merely because both have a retention period.
        subject_text = text
        for start, end in reversed(excluded):
            subject_text = subject_text[:start] + " " + subject_text[end:]
        subject_text = subject_text.strip(" ,")
        measured = re.match(
            r"(?P<attribute>срок\s+\w+|продолжительность|длительность|"
            r"число|количество)\s+(?P<object>[^.;:!?]+?)\s+"
            r"(?=составляет\b|должн\w*\s+составлять\b|рав\w*\b)",
            subject_text,
            re.I,
        )
        instruction = re.fullmatch(
            r"(?:запрещается|разрешается|допускается)\s+"
            r"(?P<action>[а-яё]+ть)\s+(?P<object>[^.;!?]+)[.]?",
            subject_text,
            re.I,
        )
        retained = re.match(
            r"(?:для\s+(?P<genitive>.+?)\s+установлен\s+срок\s+хранения|"
            r"(?P<nominative>.+?)\s+хранится)\b",
            subject_text,
            re.I,
        )
        mass = re.match(
            r"(?:предельная\s+)?масса\s+(?P<object>.+?)\s+"
            r"(?:составляет|не\s+должна\s+превышать)\b",
            subject_text,
            re.I,
        )
        if retained:
            phrase = retained["genitive"] or retained["nominative"]
            words = phrase.split()
            words[0] = _subject_noun(words[0]) or words[0]
            entity = " ".join(words).casefold()
            attribute_name = "срок хранения"
        elif mass:
            entity = mass["object"].casefold()
            attribute_name = "масса"
        elif measured:
            entity = measured["object"].casefold()
            attribute_name = measured["attribute"].casefold()
        elif instruction:
            entity = instruction["object"].casefold()
            action = instruction["action"].casefold()
    return ContextMatch(
        entity=entity,
        entity_key=entity.casefold() if entity is not None else None,
        attribute=attribute_name,
        attribute_key=attribute_name.casefold() if attribute_name else None,
        action=action,
        scope=scope,
        excluded_spans=excluded,
    )
