"""Упаковка: одна папка в ZIP, сколько бы файлов в ней ни было."""

import io
import zipfile

from sbornik_exporter.parts import ArchiveFile


def pack(folder: str, files: list[ArchiveFile]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{folder}/", b"")
        for file in files:
            archive.writestr(f"{folder}/{file.path}", file.content)
    return buffer.getvalue()
