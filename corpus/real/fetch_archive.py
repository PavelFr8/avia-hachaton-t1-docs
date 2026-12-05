"""Restore PDFs from the Rosaviatsiya archive register dated 2026-12-05."""

import argparse
import base64
from collections.abc import Callable
import csv
from dataclasses import dataclass
import hashlib
from http.client import HTTPException
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

from fetch import _publish, retrieve_pdf

ARCHIVE = Path(__file__).resolve().parent / "archive-2026-12-05"
POOL = "Все скачанные PDF"
SAMPLE = "Выборка — 7 PDF"
WAYBACK = re.compile(
    r"(https://web\.archive\.org/web/\d{14})(id_)?/(https?://.+)"
)


@dataclass(frozen=True)
class ArchivePDF:
    pool: Path
    sample: str
    size: int
    sha256: str
    sha1: str
    origin: str
    snapshot: str


def _favt(url: str) -> bool:
    parts = urlsplit(url)
    return (
        parts.scheme in {"http", "https"}
        and parts.hostname is not None
        and (
            parts.hostname == "favt.gov.ru"
            or parts.hostname.endswith(".favt.gov.ru")
        )
        and parts.username is None
        and parts.password is None
    )


def read_register(path: Path) -> list[ArchivePDF]:
    records = []
    with path.open(encoding="utf-8-sig", newline="") as file:
        for i, row in enumerate(csv.DictReader(file), 2):
            entry = ArchivePDF(
                pool=Path(row["Файл в пуле"]),
                sample=row["Файл в выборке"],
                size=int(row["Байт"]),
                sha256=row["SHA-256"],
                sha1=row["Подтверждённый архивным индексом SHA-1 (base32)"],
                origin=row["Исходный URL файла"],
                snapshot=row["URL получения копии"],
            )
            snap = WAYBACK.fullmatch(entry.snapshot)
            if (
                len(entry.pool.parts) != 3
                or entry.pool.parts[0] != POOL
                or ".." in entry.pool.parts
                or entry.pool.suffix.lower() != ".pdf"
                or entry.sample
                and (
                    Path(entry.sample).name != entry.sample
                    or Path(entry.sample).suffix.lower() != ".pdf"
                )
                or entry.size < 1
                or not re.fullmatch(r"[a-f0-9]{64}", entry.sha256)
                or not re.fullmatch(r"[A-Z2-7]{32}", entry.sha1)
                or not _favt(entry.origin)
                or not snap
                or not _favt(snap[3])
            ):
                raise ValueError(
                    f"Недопустимая запись в строке {i} файла {path}"
                )
            records.append(entry)
    selected = [r.sample for r in records if r.sample]
    if (
        len(records) != 107
        or len({r.pool for r in records}) != 107
        or len({r.sha256 for r in records}) != 107
        or len(selected) != 7
        or len(set(selected)) != 7
    ):
        raise ValueError(
            "В реестре должны быть 107 разных PDF и семь выбранных файлов"
        )
    return records


def verify(entry: ArchivePDF, data: bytes) -> None:
    if len(data) != entry.size:
        raise ValueError(f"получено {len(data)} байт, ожидается {entry.size}")
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
        raise ValueError("отсутствует заголовок или окончание PDF")
    if hashlib.sha256(data).hexdigest() != entry.sha256:
        raise ValueError("SHA-256 не совпадает с реестром")
    if base64.b32encode(hashlib.sha1(data).digest()).decode() != entry.sha1:
        raise ValueError("SHA-1 не совпадает с архивным индексом")


def _verified_file(entry: ArchivePDF, path: Path) -> bytes:
    with path.open("rb") as file:
        data = file.read(entry.size + 1)
    verify(entry, data)
    return data


def _destination(root: Path, relative: Path) -> Path:
    path = root / relative
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Путь выходит за пределы каталога: {relative}")
    return path


def _local_paths(entry: ArchivePDF, source: Path):
    if source.name == POOL:
        yield source / entry.pool.relative_to(POOL)
    else:
        yield source / entry.pool
    if entry.sample:
        if source.name == SAMPLE:
            yield source / entry.sample
        else:
            yield source / SAMPLE / entry.sample


def materialize(
    entry: ArchivePDF,
    output: Path,
    source: Path | None,
    offline: bool,
    retrieve: Callable[[str, int], bytes] = retrieve_pdf,
) -> tuple[Path, str]:
    dest = _destination(output, entry.pool)
    errors = []
    if dest.exists():
        try:
            _verified_file(entry, dest)
            return dest, "cache"
        except (ValueError, OSError) as exc:
            errors.append(f"кэш: {exc}")
    if source:
        for path in _local_paths(entry, source):
            if not path.is_file():
                continue
            try:
                data = _verified_file(entry, path)
            except (ValueError, OSError) as exc:
                errors.append(f"{path}: {exc}")
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            _publish(dest, data)
            return dest, "local"
    if not offline:
        snap = WAYBACK.fullmatch(entry.snapshot)
        urls = [entry.origin, entry.snapshot]
        # Some catalogue captures only resolve in one Wayback replay mode.
        raw = "" if snap[2] else "id_"
        urls.append(f"{snap[1]}{raw}/{snap[3]}")
        for url in urls:
            try:
                data = retrieve(url, entry.size)
                verify(entry, data)
            except (ValueError, HTTPException, OSError) as exc:
                errors.append(f"{url}: {exc}")
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            _publish(dest, data)
            return dest, url
    if not errors:
        errors.append("проверенная локальная копия отсутствует")
    raise OSError(" | ".join(errors))


def publish_sample(records: list[ArchivePDF], output: Path) -> None:
    # Validate the entire selection before creating any sample file.
    selected = {
        record.sample: _verified_file(
            record, _destination(output, record.pool)
        )
        for record in records
        if record.sample
    }
    directory = _destination(output, Path(SAMPLE))
    directory.mkdir(parents=True, exist_ok=True)
    extra = {
        p.name for p in directory.iterdir() if not p.name.startswith(".")
    } - selected.keys()
    if extra:
        raise ValueError(
            f"Посторонние файлы в выборке: {', '.join(sorted(extra))}"
        )
    for name, data in selected.items():
        dest = _destination(output, Path(SAMPLE, name))
        if (
            not dest.is_file()
            or dest.stat().st_size != len(data)
            or dest.read_bytes() != data
        ):
            _publish(dest, data)


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=ARCHIVE)
    cli.add_argument("--local-root", type=Path, help="Каталог с готовыми PDF")
    cli.add_argument(
        "--offline",
        action="store_true",
        help="Использовать только локальные файлы",
    )
    selection = cli.add_mutually_exclusive_group()
    selection.add_argument(
        "--all", action="store_true", help="Восстановить весь пул"
    )
    selection.add_argument(
        "--sha256", help="Получить один PDF с данным SHA-256"
    )
    args = cli.parse_args()
    records = read_register(ARCHIVE / "Реестр.csv")
    if args.sha256:
        records = [r for r in records if r.sha256 == args.sha256.lower()]
        if not records:
            cli.error("SHA-256 отсутствует в реестре")
    elif not args.all:
        records = [r for r in records if r.sample]
    ok = 0
    for entry in records:
        try:
            _, origin = materialize(
                entry, args.output, args.local_root, args.offline
            )
        except (ValueError, OSError) as exc:
            print(f"{entry.pool}: {exc}", file=sys.stderr, flush=True)
            continue
        print(f"{entry.pool} — OK ({origin})", flush=True)
        ok += 1
    print(f"Проверено {ok} из {len(records)} PDF.")
    if ok != len(records):
        return 1
    if not args.sha256:
        try:
            publish_sample(records, args.output)
        except (OSError, ValueError) as exc:
            print(exc, file=sys.stderr)
            return 1
        print(args.output / SAMPLE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
