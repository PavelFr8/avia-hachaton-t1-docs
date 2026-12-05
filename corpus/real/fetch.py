"""Download the seven checkpoint directives from the source register."""

import argparse
from collections.abc import Callable
import csv
import hashlib
from http.client import HTTPException
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent


def retrieve_pdf(url: str, expected_bytes: int | None = None) -> bytes:
    with urlopen(url, timeout=15) as response:
        return response.read(
            -1 if expected_bytes is None else expected_bytes + 1
        )


def _publish(path: Path, data: bytes) -> None:
    tmp = NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with tmp:
            tmp.write(data)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def download_file(
    row: dict[str, str],
    directory: Path,
    retrieve: Callable[[str], bytes] = retrieve_pdf,
) -> tuple[Path, str]:
    """Publish a verified PDF, retaining earlier files if both sources fail."""
    path = directory / Path(unquote(urlsplit(row["url"]).path)).name
    expected = row["sha256"]
    if (
        path.is_file()
        and hashlib.sha256(path.read_bytes()).hexdigest() == expected
    ):
        return path, "cache"

    errors = []
    for key in ("url", "archive_url"):
        url = row[key]
        try:
            data = retrieve(url)
            if not data.startswith(b"%PDF-"):
                raise ValueError("ответ не содержит PDF")
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError("SHA-256 отличается от реестра")
        except (HTTPException, OSError, ValueError) as error:
            errors.append(f"{urlsplit(url).netloc}: {error}")
            continue
        _publish(path, data)
        return path, url
    raise OSError("; ".join(errors))


def prepare_demo(
    records: list[tuple[dict[str, str], Path]], demo: Path
) -> None:
    """Copy one readable file per directive into the demo folder."""
    sources = [
        HERE / "transcripts" / row["transcript"] if row["transcript"] else pdf
        for row, pdf in records
    ]
    demo.mkdir(parents=True, exist_ok=True)
    visible = {p.name for p in demo.iterdir() if not p.name.startswith(".")}
    unexpected = visible - {p.name for p in sources}
    if unexpected:
        raise ValueError(
            f"Посторонние файлы в {demo}: {', '.join(sorted(unexpected))}"
        )
    for source in sources:
        target = demo / source.name
        data = source.read_bytes()
        if target.exists():
            if target.read_bytes() != data:
                raise ValueError(
                    f"Файл в демонстрационной папке изменён: {target}"
                )
            continue
        _publish(target, data)


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "directory", nargs="?", type=Path, default=HERE / "data" / "checkpoint"
    )
    cli.add_argument(
        "--demo-dir", type=Path, help="Собрать семь файлов для загрузки"
    )
    args = cli.parse_args()
    directory = args.directory
    directory.mkdir(parents=True, exist_ok=True)
    records = []
    failures = 0
    with (HERE / "sources.csv").open(encoding="utf-8", newline="") as source:
        rows = [r for r in csv.DictReader(source) if r["checkpoint"] == "1"]
    for row in rows:
        try:
            path, source_url = download_file(row, directory)
        except OSError as error:
            print(f"{row['number']}: {error}", file=sys.stderr, flush=True)
            failures += 1
            continue
        records.append((row, path))
        origin = urlsplit(source_url).netloc or source_url
        print(f"{path.name} — SHA-256 OK ({origin})", flush=True)
    if failures:
        return 1
    if args.demo_dir:
        try:
            prepare_demo(records, args.demo_dir)
        except (OSError, ValueError) as error:
            print(error, file=sys.stderr)
            return 1
        print(f"Демонстрационный комплект: {args.demo_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
