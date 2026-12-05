"""Find lowercase Russian surnames where the text identifies a person."""

from functools import lru_cache
import re

from sbornik.domain.extraction.context import _morphology

SURNAME_METHOD = "rule:surname_case"
_SPACE = r"[^\S\n]+"
_WORD = r"[А-ЯЁа-яё]+(?:[-‑][А-ЯЁа-яё]+)*"
_SURNAME = rf"(?P<surname>{_WORD})"
_INITIALS = r"(?:[А-ЯЁ]\.[ \t\u00a0]*){1,2}"
_NAME = r"(?P<name>[А-ЯЁ][а-яё]+)"
_PATRONYMIC = r"(?P<patronymic>[А-ЯЁ][а-яё]+)"
_FIELD = re.compile(rf"\b(?i:фамилия|ф\.?и\.?о\.?)\s*[:=][ \t]*{_SURNAME}\b")
_PLACEHOLDER = re.compile(
    r"(?:не\s+(?:указан|заполнен|предоставлен|примен)|нет\b|"
    r"отсутству|неизвест|неразборчив|подпись\b|прочерк\b)",
    re.I,
)
_PERSON = [
    re.compile(rf"\b{_INITIALS}{_SURNAME}\b"),
    re.compile(rf"\b{_SURNAME}{_SPACE}{_INITIALS}"),
    re.compile(rf"\b(?={_NAME}{_SPACE}{_PATRONYMIC}{_SPACE}{_SURNAME}\b)"),
    re.compile(rf"\b(?={_SURNAME}{_SPACE}{_NAME}{_SPACE}{_PATRONYMIC}\b)"),
]


@lru_cache(maxsize=2048)
def _tagged(word, tag):
    return any(tag in entry.tag for entry in _morphology().parse(word))


def _correct_spelling(value):
    return re.sub(r"(^|[-‑])([а-яё])", lambda m: m[0].upper(), value)


def surname_cell_error(raw):
    name = raw.strip()
    if not re.fullmatch(_WORD, name) or _PLACEHOLDER.match(name):
        return None
    corrected = _correct_spelling(name)
    if corrected == name or not any(
        _tagged(part, "Surn") for part in re.split("[-‑]", name)
    ):
        return None
    start = raw.index(name)
    return (start, start + len(name)), corrected


def surname_errors(text):
    errors = {}
    for pattern in [_FIELD, *_PERSON]:
        for match in pattern.finditer(text):
            if pattern is _FIELD and _PLACEHOLDER.match(
                text, match.start("surname")
            ):
                continue
            original = match["surname"]
            corrected = _correct_spelling(original)
            if corrected == original:
                continue
            if pattern is not _FIELD:
                if not any(
                    _tagged(part, "Surn")
                    for part in re.split("[-‑]", original)
                ):
                    continue
                groups = match.groupdict()
                if "name" in groups and not (
                    _tagged(groups["name"], "Name")
                    and _tagged(groups["patronymic"], "Patr")
                ):
                    continue
            errors[match.span("surname")] = corrected
    return sorted(errors.items())
