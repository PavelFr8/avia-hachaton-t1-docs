"""Имя архива и папки в нём: по документам проверки и дате анализа."""

from pathlib import Path
import re
from urllib.parse import quote

MAX_NAMED_DOCUMENTS = 3
MAX_STEM_LENGTH = 40
# пробелы, управляющие символы и то, что запрещено в именах файлов Windows
_UNSAFE = re.compile(r'[\s\\/:*?"<>|\x00-\x1f]+')


def _clean(text: str) -> str:
    return _UNSAFE.sub("_", text).strip("_")


def archive_name(file_names: list[str], analysis_date: str) -> str:
    """«Сверка_<документы>_<дата>», не длиннее трёх имён документов."""
    stems = [
        _clean(Path(name).stem[:MAX_STEM_LENGTH])
        for name in file_names[:MAX_NAMED_DOCUMENTS]
    ]
    parts = ["Сверка", *filter(None, stems)]
    hidden = len(file_names) - MAX_NAMED_DOCUMENTS
    if hidden > 0:
        parts.append(f"и_ещё_{hidden}")
    parts.append(_clean(analysis_date))
    return "_".join(parts)


def content_disposition(run_id: str, name: str) -> str:
    """ASCII-имя для старых клиентов и русское имя по RFC 6266."""
    fallback = f"sbornik_{_clean(run_id)}.zip"
    russian = quote(f"{name}.zip", safe="")
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{russian}"
