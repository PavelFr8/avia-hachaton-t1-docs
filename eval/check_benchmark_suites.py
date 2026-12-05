"""Replay the four nested Rosaviatsiya release packages via the local API."""

import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from corpus_api import brief, run, session, upload


def verify_package(archive, suite, records, extracted):
    with archive.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != suite["zip_sha256"]:
            raise ValueError(f"{archive.name}: wrong archive checksum")
    paths = []
    with ZipFile(archive) as source:
        expected = [record["name"] for record in records]
        if sorted(source.namelist()) != sorted(expected):
            raise ValueError(f"{archive.name}: archive membership changed")
        for record in records:
            name = record["name"]
            if Path(name).name != name or not name.lower().endswith(".pdf"):
                raise ValueError(f"Unexpected document name: {name}")
            data = source.read(name)
            if (
                len(data) != record["bytes"]
                or sha256(data).hexdigest() != record["sha256"]
            ):
                raise ValueError(
                    f"{archive.name}: checksum mismatch for {name}"
                )
            path = extracted / name
            if not path.exists():
                path.write_bytes(data)
            paths.append(path)
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="directory with the four release ZIPs"
    )
    parser.add_argument(
        "manifest", type=Path, help="packages.json from the data branch"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--suite",
        choices=("quick-2", "golden-7", "medium-25", "full-107"),
        help="run a single release package (default: all four)",
    )
    args = parser.parse_args()
    catalog = json.loads(args.manifest.read_text())
    suites = catalog["suites"]
    if args.suite:
        suites = {args.suite: suites[args.suite]}
    args.output.mkdir(parents=True, exist_ok=True)
    stats = {}
    with TemporaryDirectory() as temp, session() as client:
        for name, suite in sorted(
            suites.items(), key=lambda entry: entry[1]["count"]
        ):
            records = catalog["documents"][: suite["count"]]
            paths = verify_package(
                args.folder / f"{name}.zip", suite, records, Path(temp)
            )
            docs = []
            for start in range(0, len(paths), 7):
                docs.extend(upload(client, paths[start : start + 7]))
            result = run(client, docs)
            if result["line_errors"]:
                raise AssertionError(f"{name}: incorrect evidence coordinates")
            stats[name] = {**brief(result), "zip_sha256": suite["zip_sha256"]}
            for label, payload in (
                (name + "-judge", result["judge"]),
                ("summary", stats),
            ):
                (args.output / (label + ".json")).write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
                )
            if name == "golden-7":
                # Keep the full seven-document diagnostics for the independent
                # gold comparison. The reproducible public report is compact.
                (args.output / "golden-7-evidence.json").write_text(
                    json.dumps(
                        {
                            key: result[key]
                            for key in ("docs", "claims", "findings")
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n"
                )
            print(
                f"{name}: {len(docs)} documents, "
                f"{result['judge_rows']} findings",
                flush=True,
            )


if __name__ == "__main__":
    main()
