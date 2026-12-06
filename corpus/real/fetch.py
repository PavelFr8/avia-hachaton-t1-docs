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


DEMO_ENGINE_DIRECTIVE = "ДЛГ № 2020-16-Д-12"
DEMO_ENGINE_NAME = "2020-16-Д-12_стр-2_фрагмент.txt"


def _excerpt_with_source(row: dict[str, str], body: str, page: int) -> bytes:
    """Supply the parser with metadata while preserving quoted text."""
    number = row["number"].removeprefix("ДЛГ № ")
    title = f"{row['number']} {row['title']}".replace(";", " —")
    return (
        f"Наименование: {title}\n"
        f"Обозначение: {number}\n"
        f"Источник: {row['url']}#page={page}\n"
        f"Дата получения: {row['retrieved_at']}\n\n"
        f"{body}"
    ).encode("utf-8")


def _engine_excerpt(pdf: Path) -> str:
    import pdfplumber

    # Page 2, point 5 is a single printed line. The rest of the page may
    # contain names or restricted annex references and is not included.
    with pdfplumber.open(pdf) as source:
        if len(source.pages) < 2:
            raise ValueError("В директиве ПС-90А отсутствует страница 2")
        lines = (source.pages[1].extract_text() or "").splitlines()
    points = [
        line.strip() for line in lines if line.lstrip().startswith("5. ")
    ]
    if len(points) != 1:
        raise ValueError("В директиве ПС-90А не найден однозначный пункт 5")
    return points[0] + "\n"


def prepare_demo(
    records: list[dict[str, str]],
    demo: Path,
    originals: Path,
) -> None:
    """Build the eight TXT files, extracting the fifth directive locally."""
    from sbornik.application.data_policy import check_upload_text

    sources = {}
    engine = next(
        (row for row in records if row["number"] == DEMO_ENGINE_DIRECTIVE),
        None,
    )
    if engine is None:
        raise ValueError("В реестре отсутствует директива ПС-90А для демо")
    for row in records:
        name = row["transcript"]
        if not name:
            continue
        if Path(name).name != name or Path(name).suffix != ".txt":
            raise ValueError(f"Некорректное имя выписки для {row['number']}")
        body = (HERE / "transcripts" / name).read_text(encoding="utf-8")
        sources[name] = _excerpt_with_source(row, body, page=1)

    originals.mkdir(parents=True, exist_ok=True)
    pdf, _ = download_file(engine, originals)
    engine_body = _engine_excerpt(pdf)
    sources[DEMO_ENGINE_NAME] = _excerpt_with_source(
        engine, engine_body, page=2
    )
    for data in sources.values():
        check_upload_text(data.decode("utf-8"))

    synthetic = HERE.parent / "synthetic"
    for path in (
        synthetic / "demo" / "demo1_normativ.txt",
        synthetic / "demo" / "demo2_reglament.txt",
        synthetic / "set_A" / "doc1_normy_to.txt",
    ):
        sources["учебный_" + path.name] = path.read_bytes()
    demo.mkdir(parents=True, exist_ok=True)
    visible = {p.name for p in demo.iterdir() if not p.name.startswith(".")}
    unexpected = visible - sources.keys()
    if unexpected:
        raise ValueError(
            f"Посторонние файлы в {demo}: {', '.join(sorted(unexpected))}"
        )
    for name, data in sources.items():
        target = demo / name
        if target.exists() and target.read_bytes() != data:
            raise ValueError(
                f"Файл в демонстрационной папке изменён: {target}"
            )
    for name, data in sources.items():
        target = demo / name
        if not target.exists():
            _publish(target, data)


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "directory", nargs="?", type=Path, default=HERE / "data" / "checkpoint"
    )
    cli.add_argument(
        "--demo-dir",
        type=Path,
        help="Собрать пять выписок и три учебных файла",
    )
    args = cli.parse_args()
    directory = args.directory
    with (HERE / "sources.csv").open(encoding="utf-8", newline="") as source:
        rows = [r for r in csv.DictReader(source) if r["checkpoint"] == "1"]
    if args.demo_dir:
        try:
            prepare_demo(rows, args.demo_dir, directory)
        except (OSError, ValueError) as error:
            print(error, file=sys.stderr)
            return 1
        print(f"Демонстрационный комплект: {args.demo_dir}")
        return 0
    directory.mkdir(parents=True, exist_ok=True)
    failures = 0
    for row in rows:
        try:
            path, source_url = download_file(row, directory)
        except OSError as error:
            print(f"{row['number']}: {error}", file=sys.stderr, flush=True)
            failures += 1
            continue
        origin = urlsplit(source_url).netloc or source_url
        print(f"{path.name} — SHA-256 OK ({origin})", flush=True)
    if failures:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
