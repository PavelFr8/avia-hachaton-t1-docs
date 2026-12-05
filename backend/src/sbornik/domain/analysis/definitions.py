"""Conservative comparison of definitions with an auditable reason."""

from decimal import Decimal
from functools import lru_cache
import re

from sbornik.domain.extraction.context import _morphology

_TOKEN = re.compile(r"\d+(?:[.,]\d+)?|\w+(?:[-‑]\w+)*|[^\s\w]")
_CONNECTIVES = {"и", "или"}
# Keep case endings, word order, operators, numbers and their signs.
_ALIASES = {"либо": "или"}
for _ending in ("ь", "и", "ью", "ей", "ям", "ями", "ях"):
    _ALIASES["длительност" + _ending] = "продолжительност" + _ending
_TIMING = {"до", "перед", "после"}
_PHASES = {"начало": 0, "окончание": 1, "завершение": 1}
_OPPOSITIONS = [
    (r"\bбумаг\w*\b", r"\bметалл\w*\b", "материал"),
    (r"\bбумажн\w*\b", r"\bэлектронн\w*\b", "вид носителя"),
    (r"\bизготовлен\w*\b", r"\bсписани\w*\b", "этап жизненного цикла"),
]


def _tokens(text):
    return [
        _ALIASES.get(w, w)
        for w in _TOKEN.findall(text.casefold().replace("ё", "е").strip(" ."))
    ]


def _difference(left, right):
    """Remove only matching tokens at the two ends of the definitions."""
    start = 0
    stop = min(len(left), len(right))
    while start < stop and left[start] == right[start]:
        start += 1
    end = 0
    while end < stop - start and left[-1 - end] == right[-1 - end]:
        end += 1
    return left[start : len(left) - end], right[start : len(right) - end]


@lru_cache(maxsize=1024)
def _nominal_word(word):
    return _morphology().parse(word)[0].tag.POS in {"NOUN", "ADJF"}


def _reordered_list(left, right):
    # A swap is safe only for coordinated noun phrases under the same
    # connective. Sorting all tokens would erase roles and negations.
    for i, word in enumerate(left):
        if word in _CONNECTIVES and 0 < i < len(left) - 1:
            if right == left[i + 1 :] + [word] + left[:i]:
                return all(_nominal_word(w) for w in left if w != word)
    return False


def _timed_event(tokens):
    positions = [i for i, word in enumerate(tokens) if word in _TIMING]
    if len(positions) != 1:
        return None
    i = positions[0]
    event = []
    for word in tokens[i + 1 :]:
        parsed = _morphology().parse(word)[0]
        if parsed.tag.POS not in {"NOUN", "ADJF", "PRTF"}:
            break
        event.append(parsed.normal_form)
    after = tokens[i] == "после"
    # Without an explicit boundary, before/after refer to the whole event.
    boundary = int(after)
    if len(event) > 1 and event[0] in _PHASES:
        boundary = _PHASES[event.pop(0)]
    return (after, boundary, event) if event else None


def _condition_phrase(words, case):
    """Keep the criterion, its modifiers and its complement's direction."""
    head = None
    modifiers = []
    complement = []
    for word in words:
        if head and word == "к" and not complement:
            complement.append("к")
            continue
        noun_case = (
            case if not head else ("datv" if complement == ["к"] else "gent")
        )
        parses = _morphology().parse(word)
        noun = next(
            (
                p
                for p in parses
                if p.tag.POS == "NOUN" and p.tag.case == noun_case
            ),
            None,
        )
        if noun and head:
            complement.append(noun.normal_form)
        elif noun:
            head = noun.normal_form
        else:
            modifier = next(
                (
                    p
                    for p in parses
                    if p.tag.POS in {"ADJF", "PRTF"} and p.tag.case == case
                ),
                None,
            )
            if head or not modifier:
                return None
            modifiers.append(modifier.normal_form)
    if not head or complement == ["к"]:
        return None
    # «привязка к карточке» and «привязка карточки» describe the same
    # link. Other nouns may distinguish roles, e.g. «заявка к мастеру».
    if head == "привязка" and complement[:1] == ["к"]:
        complement = complement[1:]
    return head, modifiers, complement


def _allows_excluded_condition(absent, present):
    """A definition excludes a state that the other explicitly classifies."""
    if "без" not in absent or "при" not in present:
        return False
    neg = absent.index("без")
    pos = present.index("при")
    genus = absent[:neg]
    if not genus or not all(
        _morphology().parse(w)[0].tag.POS in {"ADJF", "ADVB", "NOUN", "PRTF"}
        for w in genus
    ):
        return False
    lead = present[:pos]
    if lead[-1:] == ["даже"]:
        lead = lead[:-1]
    # Conditions in subordinate clauses, negative statements or incidental
    # descriptions do not establish eligibility under the condition.
    classified = (
        len(lead) >= 3 and lead[-2] == "считается" and lead[-3] != "не"
    )
    if lead != genus and not classified:
        return False
    allowed = present[pos + 1 :]
    explicit_presence = allowed[:1] == ["наличии"]
    a = _condition_phrase(absent[neg + 1 :], "gent")
    b = _condition_phrase(
        allowed[1:] if explicit_presence else allowed,
        "gent" if explicit_presence else "loct",
    )
    if not a or not b or a[:2] != b[:2]:
        return False
    if a[2] == b[2]:
        return True
    # An unqualified permission for a linked card includes cards of the
    # subtype explicitly excluded by the other definition.
    return (
        a[0] == "привязка"
        and len(b[2]) == 1
        and len(a[2]) == 2
        and a[2][:1] == b[2]
    )


def definition_difference(first: str, second: str) -> str | None:
    """Return '' for an equivalent form, a proven difference, or None."""
    left, right = _tokens(first), _tokens(second)
    a, b = _difference(left, right)
    if a == b or _reordered_list(a, b):
        return ""
    if (set(a) | set(b)) == _CONNECTIVES and len(a) == len(b) == 1:
        return "Требуются оба признака или достаточно одного."
    if (a, b) in [(["не"], []), ([], ["не"])]:
        return "В одном определении признак прямо отрицается."
    if (a, b) in [(["только"], []), ([], ["только"])]:
        return "В одном определении перечень прямо ограничен."
    if _allows_excluded_condition(left, right) or _allows_excluded_condition(
        right, left
    ):
        return (
            "Одно определение требует отсутствия признака, "
            "а другое применяет термин и при его наличии."
        )
    x, y = " ".join(a), " ".join(b)
    if _TIMING.intersection(a) and _TIMING.intersection(b):
        timed = [_timed_event(tokens) for tokens in (left, right)]
        if all(timed):
            before, after = sorted(timed, key=lambda event: event[0])
            if (
                before[0] != after[0]
                and before[2] == after[2]
                and before[1] <= after[1]
            ):
                return (
                    "Один источник требует признак до события, другой — после."
                )
    for former, latter, label in _OPPOSITIONS:
        if (re.search(former, x) and re.search(latter, y)) or (
            re.search(former, y) and re.search(latter, x)
        ):
            return f"В определениях различается {label}."
    if (
        a
        and b
        and len(a) == len(b) == 1
        and a[0][0].isdigit()
        and b[0][0].isdigit()
    ):
        if Decimal(a[0].replace(",", ".")) != Decimal(b[0].replace(",", ".")):
            return "Для одного признака указаны разные числовые критерии."
        return ""
    # A constitutive criterion and a subsequent consequence identify different
    # events even when the opening generic noun is the same.
    forms = [first.casefold(), second.casefold()]
    if ("заключающе" in forms[0] and "после котор" in forms[1]) or (
        "заключающе" in forms[1] and "после котор" in forms[0]
    ):
        return (
            "Один источник определяет событие по признаку, "
            "другой — по его последствию."
        )
    for measured, other in (forms, forms[::-1]):
        if re.search(r"измеряем\w* при ", measured) and not re.search(
            r"\b(?:при|когда|если|без|под)\b", other
        ):
            return (
                "Только один источник задаёт условие измерения в определении."
            )
    return None
