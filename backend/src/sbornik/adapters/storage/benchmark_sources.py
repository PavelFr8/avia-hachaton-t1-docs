"""Read checksum-named demonstration files from the configured directory."""

from hashlib import sha256
import os
from pathlib import Path
import re
import stat

from sbornik.application.data_policy import (
    check_upload_text,
    RestrictedDocumentError,
)

_NAME = re.compile(r"([a-f0-9]{64})\.md")


def verified_bytes(directory: Path | None, name: str) -> bytes | None:
    match = _NAME.fullmatch(name)
    if directory is None or match is None:
        return None
    try:
        root = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            fd = os.open(name, flags, dir_fd=root)
        finally:
            os.close(root)
        with os.fdopen(fd, "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                return None
            data = source.read()
    except OSError:
        return None
    if sha256(data).hexdigest() != match[1]:
        return None
    try:
        check_upload_text(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, RestrictedDocumentError):
        return None
    return data
