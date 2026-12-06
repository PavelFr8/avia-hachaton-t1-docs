"""Read checksum-named demonstration files from the configured directory."""

from hashlib import sha256
import os
from pathlib import Path
import re
import stat

_NAME = re.compile(r"([a-f0-9]{64})\.(pdf|md)")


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
    return data if sha256(data).hexdigest() == match[1] else None
