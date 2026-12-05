from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path
import re
from typing import Any

from pymorphy3 import MorphAnalyzer
import yaml


@dataclass(frozen=True)
class NameRule:
    name: str
    pattern: re.Pattern[str]
    action: str | None = None
    keep_surface: bool = False


@dataclass(frozen=True)
class ContextLexicon:
    entities: tuple[NameRule, ...]
    attributes: tuple[NameRule, ...]
    actions: tuple[NameRule, ...]
    variant: re.Pattern[str]
    uncoded_object: re.Pattern[str]
    coded_entity: re.Pattern[str]
    non_entity_nouns: frozenset[str]
    object_code: re.Pattern[str]
    aircraft_reference_prefix: re.Pattern[str]
    conditions: dict[str, re.Pattern[str]]
    delegated_types: dict[str, str]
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
        object_code=re.compile(config["object_code"]),
        aircraft_reference_prefix=re.compile(
            config["aircraft_reference_prefix"]
        ),
        conditions={
            field: re.compile(pattern, re.IGNORECASE)
            for field, pattern in config["conditions"].items()
        },
        delegated_types=config["delegated_types"],
        generic_action=(
            re.compile(config["generic_action"], re.IGNORECASE)
            if "generic_action" in config
            else None
        ),
    )


def _scope_in(
    text: str, lexicon: ContextLexicon
) -> list[tuple[str, re.Match[str]]]:
    results: list[tuple[str, re.Match[str]]] = []
    for field, pattern in lexicon.conditions.items():
        for match in pattern.finditer(text):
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
            results.append((field, match))
    return results


def _normalized_code(value: str) -> str:
    return value.upper().replace("‑", "-").replace("–", "-")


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
                    value = "ночной" if "ночн" in raw.casefold() else "дневной"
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
    if action_match is not None:
        action = action_match[0].name
    elif attribute is not None:
        action = attribute.action
    else:
        action = _generic_action(text, excluded, lexicon)
    entity = _entity(text, parents, excluded, lexicon, action)
    attribute_name = (
        attribute_match[1].expand(attribute.name).casefold()
        if attribute is not None
        else None
    )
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
        attribute_key=attribute_name,
        action=action,
        scope=_collect_scope(levels, lexicon),
        excluded_spans=excluded,
    )
