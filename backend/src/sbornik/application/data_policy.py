"""Recognise explicit access markings and personal details in upload text."""

from functools import cache
from pathlib import Path
import re
import unicodedata
from zipfile import ZipFile

from lxml import etree

from sbornik.adapters.parsers import UnsupportedFormatError


class RestrictedDocumentError(ValueError):
    """The document must be replaced with a publishable extract."""


_ACCESS = re.compile(
    r"(?im)(?:^|[\n\t|])\s*(?:гриф(?:\s+доступа)?\s*[:–-]?\s*)?"
    r"(?:для служебного пользования|строго конфиденциально|конфиденциально|"
    r"коммерческая тайна|секретно|совершенно секретно|дсп|"
    r"(?:только )?для внутреннего (?:использования|пользования)|"
    r"confidential|internal use only)(?=\s*(?:$|[|.,;:№#-]))"
)
_PERSON = re.compile(
    r"(?<![А-Яа-яЁё])(?:"
    r"[А-ЯЁ]\.[ \t]*[А-ЯЁ]\.[ \t]*[А-ЯЁа-яё][А-ЯЁа-яё-]{2,}|"
    r"[А-ЯЁа-яё][А-ЯЁа-яё-]{2,}[ \t]+[А-ЯЁ]\.[ \t]*[А-ЯЁ]\.|"
    r"[А-ЯЁ][а-яё-]+[ \t]+[А-ЯЁ][а-яё-]+[ \t]+"
    r"[А-ЯЁ][а-яё-]+(?:ович|евич|овна|евна|ична))"
)
_CONTACT = re.compile(
    r"(?i)(?:\b[\w.%+-]+@[\w.-]+\.[a-zа-я]{2,}\b|"
    r"(?<![\w])\+7[ (.-]*\d{3}[ )-]*\d{3}[- ]*\d{2}[- ]*\d{2}(?!\d)|"
    r"\bснилс\s*[:№-]?\s*\d{3}[- ]?\d{3}[- ]?\d{3}[- ]?\d{2}\b)"
)


@cache
def _fictional_identity_digests() -> frozenset[str]:
    path = Path(__file__).with_name("fictional_identities.txt")
    return frozenset(
        line.split()[0]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    )


def check_upload_text(text: str, *, digest: str | None = None) -> None:
    text = unicodedata.normalize("NFKC", text)
    if _ACCESS.search(text):
        raise RestrictedDocumentError(
            "Обнаружена пометка об ограниченном доступе. "
            "Для анализа нужен открытый документ."
        )
    if _CONTACT.search(text) or (
        _PERSON.search(text) and digest not in _fictional_identity_digests()
    ):
        raise RestrictedDocumentError(
            "Обнаружены признаки персональных или контактных данных. "
            "Загрузите обезличенную выписку."
        )


def check_office_notes(path: Path) -> None:
    """Check properties, Word margins/notes and spreadsheet comments."""
    if path.suffix.lower() not in {".docx", ".xlsx"}:
        return
    with ZipFile(path) as archive:
        for name in archive.namelist():
            if not name.endswith(".xml") or not name.startswith(
                (
                    "docProps/core.",
                    "word/header",
                    "word/footer",
                    "word/comments",
                    "word/footnotes",
                    "word/endnotes",
                    "xl/comments",
                )
            ):
                continue
            try:
                with archive.open(name) as part:
                    root = etree.parse(
                        part, etree.XMLParser(resolve_entities=False)
                    )
            except etree.XMLSyntaxError as error:
                raise UnsupportedFormatError(
                    "Не удалось прочитать свойства или примечания документа"
                ) from error
            if name.startswith("docProps/"):
                for value in root.getroot().itertext():
                    check_upload_text(value)
            else:
                for paragraph in root.xpath(
                    "//*[local-name()='p' or local-name()='comment']"
                ):
                    check_upload_text("".join(paragraph.itertext()))
