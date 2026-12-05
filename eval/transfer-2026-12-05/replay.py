"""Run two archived backends against a frozen local six-document manifest."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[2]
VERSIONS = {
    "before": "7e96fdf495b4acd54723b19f5b6f96c9f1782d29",
    "after": "d9c51c2f7074b673d0459b9d37ec827b6898f020",
}
DRIVERS = [
    "eval/" + n
    for n in ("replay_holdout.py", "corpus_api.py", "check_real_pool.py")
]
ROOTS = [
    "backend/src",
    "backend/config",
    "backend/lexicons",
    "backend/uv.lock",
    "backend/pyproject.toml",
]


def checksum(data):
    return sha256(data).hexdigest()


def write_json(path, obj):
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def archive(ref, paths):
    return subprocess.check_output(
        ["git", "-C", str(REPO), "archive", "--format=tar", ref, "--", *paths]
    )


def members(blob):
    with tarfile.open(fileobj=BytesIO(blob), mode="r:") as source:
        for member in source:
            if member.isfile():
                yield member.name, source.extractfile(member).read()


def materialize(work):
    versions = {}
    harness = dict(members(archive(VERSIONS["after"], DRIVERS)))
    for name, commit in VERSIONS.items():
        dest = work / "snapshots" / name
        bundle = archive(commit, ROOTS)
        expected = dict(members(bundle)) | harness
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=dest.parent) as temp:
                staged = Path(temp) / "root"
                for relative, data in expected.items():
                    path = staged / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                staged.rename(dest)
        present = {
            p.relative_to(dest).as_posix()
            for p in dest.rglob("*")
            if p.is_file()
        }
        if present != expected.keys():
            raise ValueError(
                f"{name}: unexpected or missing files in snapshot"
            )
        for relative, data in expected.items():
            path = dest / relative
            if path.is_symlink() or path.read_bytes() != data:
                raise ValueError(
                    f"{name}: snapshot differs from Git: {relative}"
                )
        versions[name] = {
            "commit": commit,
            "archive_sha256": checksum(bundle),
            "backend_lock_sha256": checksum(expected["backend/uv.lock"]),
            "eval_drivers": {k: checksum(v) for k, v in harness.items()},
        }
    if (
        versions["before"]["backend_lock_sha256"]
        != versions["after"]["backend_lock_sha256"]
    ):
        raise ValueError("The snapshots need separate Python environments")
    return versions


def snapshot_probe(snapshot, report, replay_args):
    # The parent launches this same file with -I -B. Installed dependencies
    # are shared, but every sbornik module and packaged rule belongs to Git.
    paths = [snapshot / "backend" / "src", snapshot / "eval"]
    sys.path[0:0] = [str(p) for p in paths]
    from check_real_pool import backend_digest
    import replay_holdout
    import sbornik
    from sbornik.settings import AppSettings

    def identities():
        modules = {}
        for n, m in list(sys.modules.items()):
            if n == "sbornik" or n.startswith("sbornik."):
                p = Path(m.__file__).resolve()
                if not p.is_relative_to(paths[0]):
                    raise ValueError(f"Live source imported: {n} at {p}")
                modules[n] = p.relative_to(snapshot).as_posix()
        for n in ("replay_holdout", "corpus_api", "check_real_pool"):
            p = Path(sys.modules[n].__file__).resolve()
            if p.parent != paths[1]:
                raise ValueError(f"Different evaluation driver imported: {p}")
        settings = AppSettings()
        if (
            settings.config_dir.resolve() != snapshot / "backend/config"
            or settings.lexicons_dir.resolve() != snapshot / "backend/lexicons"
        ):
            raise ValueError("Live rules loaded")
        return {
            "backend_sha256": backend_digest(),
            "import_count": len(modules),
            "package": str(Path(sbornik.__file__).resolve()),
            "parser": modules["sbornik.domain.extraction"],
            "api": modules["sbornik.api.main"],
        }

    meta = identities()
    if replay_args:
        sys.argv = ["replay_holdout.py", *replay_args]
        if replay_holdout.main():
            raise ValueError("Evidence line verification failed")
        if identities()["backend_sha256"] != meta["backend_sha256"]:
            raise ValueError("Parser sources changed while running")
    write_json(report, meta)


def worker(args, name, extra, output):
    snapshot = (args.work / "snapshots" / name).resolve()
    exe = Path(args.tesseract).resolve(strict=True)
    data = Path(args.tessdata).resolve(strict=True)
    with TemporaryDirectory(prefix="worker-", dir=args.work) as temp:
        job = Path(temp)
        for folder in ("cache", "tmp", "data"):
            (job / folder).mkdir()
        env = {
            "PATH": os.environ.get("PATH", os.defpath),
            "TMPDIR": str(job / "tmp"),
            "XDG_CACHE_HOME": str(job / "cache"),
            "DATA_DIR": str(job / "data"),
            "TESSERACT_CMD": str(exe),
            "TESSDATA_PREFIX": str(data),
            "OMP_THREAD_LIMIT": "1",
            "LLM_MODE": "off",
            "LC_ALL": "C",
            "TZ": "UTC",
        }
        command = [
            sys.executable,
            "-I",
            "-B",
            str(Path(__file__).resolve()),
            "_probe",
            str(snapshot),
            str(output / f"{name}-import.json"),
            *extra,
        ]
        with (output / f"{name}.log").open("w") as log:
            subprocess.run(
                command,
                cwd=snapshot,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
            )
    return json.loads((output / f"{name}-import.json").read_text())


def main():
    if sys.argv[1:2] == ["_probe"]:
        snapshot_probe(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4:])
        return
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work", type=Path)
    cli.add_argument("--tesseract", type=Path, required=True)
    cli.add_argument("--tessdata", type=Path, required=True)
    cli.add_argument("--gold", type=Path)
    cli.add_argument("--inputs", type=Path)
    cli.add_argument("--frozen-sha")
    cli.add_argument(
        "--output", type=Path, help="Local directory for the two full exports"
    )
    args = cli.parse_args()
    args.work = args.work.resolve()
    args.work.mkdir(exist_ok=True, parents=True)
    requested = [args.gold, args.inputs, args.frozen_sha, args.output]
    if any(requested) and not all(requested):
        cli.error(
            "A replay requires --gold, --inputs, --frozen-sha and --output"
        )
    out = (args.output or args.work / "preflight").resolve()
    out.mkdir(exist_ok=True, parents=True)
    versions = materialize(args.work)
    recognized = args.tesseract.resolve(strict=True)
    tessdata = args.tessdata.resolve(strict=True)
    provenance = {
        "versions": versions,
        "python": sys.version,
        "tesseract_version": subprocess.check_output(
            [recognized, "--version"], text=True
        ).splitlines()[0],
        "tesseract_sha256": checksum(recognized.read_bytes()),
        "traineddata": {
            lang: checksum((tessdata / (lang + ".traineddata")).read_bytes())
            for lang in ("rus", "eng", "osd")
        },
        "protocol_sha256": checksum(
            Path(__file__).with_name("protocol.md").read_bytes()
        ),
        "launcher_sha256": checksum(Path(__file__).read_bytes()),
    }
    if args.gold:
        frozen = args.gold.read_bytes()
        if checksum(frozen) != args.frozen_sha:
            raise ValueError(
                "Manifest differs from the authorized frozen SHA-256"
            )
        inputs = args.inputs.resolve(strict=True)
        for row in json.loads(frozen)["documents"]:
            path = (inputs / row["file"]).resolve(strict=True)
            if (
                not path.is_relative_to(inputs)
                or checksum(path.read_bytes()) != row["sha256"].lower()
            ):
                raise ValueError(f"Input differs from frozen key: {row['id']}")
        provenance["gold_sha256"] = args.frozen_sha
    for name, metadata in versions.items():
        extra = []
        if args.gold:
            extra = [
                str(args.gold.resolve()),
                str(inputs),
                "--output",
                str(out / f"{name}.json"),
                "--summary",
                str(out / f"{name}-summary.json"),
            ]
        proof = worker(args, name, extra, out)
        metadata["imports"] = proof
        if args.gold:
            summary = json.loads((out / f"{name}-summary.json").read_text())
            if (
                summary["backend_sha256"] != proof["backend_sha256"]
                or summary["gold_sha256"] != args.frozen_sha
            ):
                raise ValueError(f"{name}: inconsistent identity or inputs")
    write_json(out / "environment.json", provenance)


if __name__ == "__main__":
    main()
