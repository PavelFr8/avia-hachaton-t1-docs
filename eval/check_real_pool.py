"""Verify the registered Rosaviatsiya originals locally by SHA-256 and pages."""

import argparse
import csv
from hashlib import file_digest, sha256
import json
from pathlib import Path

import pdfplumber


def backend_digest():
    """Fingerprint parser, rules and API actually used for the replay."""
    backend = Path(__file__).resolve().parents[1] / "backend"
    files = [
        *backend.joinpath("src").rglob("*.py"),
        *backend.joinpath("lexicons").rglob("*.yaml"),
        *backend.joinpath("config").rglob("*.yaml"),
    ]
    digest = sha256()
    for path in sorted(files):
        digest.update(path.relative_to(backend).as_posix().encode() + b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def verify(rows, directory, column):
    files = []
    for row in rows:
        path = (directory / row[column]).resolve()
        if not path.is_relative_to(directory.resolve()):
            raise ValueError(
                f"Outside the registered directory: {row[column]}"
            )
        with path.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        if digest != row["SHA-256"]:
            raise ValueError(f"PDF digest mismatch: {path.name}")
        with pdfplumber.open(path) as original:
            pages = len(original.pages)
        if pages != int(row["Страниц"]):
            raise ValueError(f"PDF page count mismatch: {path.name}")
        files.append({"file": path.name, "sha256": digest, "pages": pages})
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--registry", type=Path)
    parser.add_argument(
        "--pool", action="store_true", help="verify all registry files"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    registry = args.registry or args.folder / "Реестр.csv"
    with registry.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    selected = [r for r in rows if r["Файл в выборке"]]
    if len(selected) != 7:
        raise ValueError("Expected seven selected originals")
    if len({r["SHA-256"] for r in rows}) != len(rows):
        raise ValueError("Duplicate pool digests")
    if args.pool:
        files = verify(rows, args.folder, "Файл в пуле")
    else:
        files = verify(
            selected, args.folder / "Выборка — 7 PDF", "Файл в выборке"
        )
    report = {
        "registry_sha256": sha256(registry.read_bytes()).hexdigest(),
        "verified_files": len(files),
        "files": files,
    }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    )
    print(f"Verified identity and page count of {len(files)} local PDF files")


if __name__ == "__main__":
    main()
