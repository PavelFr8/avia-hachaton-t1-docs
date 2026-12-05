"""Run an upload folder offline and write the curator's JSON to stdout."""

import argparse
from datetime import date
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from sbornik.adapters.parsers import SUPPORTED_SUFFIXES
from sbornik.api.container import build_container
from sbornik.api.main import create_app
from sbornik.domain.enums import LlmMode
from sbornik.settings import AppSettings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    if not args.folder.is_dir():
        parser.error(f"Нет папки {args.folder}")
    files = sorted(
        p
        for p in args.folder.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES
    )
    if not files:
        parser.error("В папке нет документов поддерживаемых форматов")
    with TemporaryDirectory() as temp:
        settings = AppSettings(data_dir=Path(temp), llm_mode=LlmMode.OFF)
        container = build_container(settings)
        with TestClient(create_app(container)) as client:
            response = client.post(
                "/api/documents",
                files=[("files", (p.name, p.read_bytes())) for p in files],
            )
            response.raise_for_status()
            docs = response.json()
            response = client.post(
                "/api/analyses",
                json={
                    "doc_ids": list(dict.fromkeys(d["doc_id"] for d in docs)),
                    "llm_mode": "off",
                    "analysis_date": args.date.isoformat(),
                },
            )
            response.raise_for_status()
            url = f"/api/analyses/{response.json()['run_id']}"
            run = client.get(url).json()
            if run["status"] != "done":
                parser.exit(
                    1,
                    f"Анализ завершился со статусом {run['status']}: {run.get('error')}\n",
                )
            response = client.get(url + "/export", params={"format": "json"})
            response.raise_for_status()
            print(json.dumps(response.json(), ensure_ascii=False, indent=2))
            counts = run["counts"]
            print(
                f"Документов: {counts['documents']}. "
                f"Утверждений: {counts['claims']}. "
                f"Записей в findings: {len(response.json()['findings'])}.",
                file=sys.stderr,
            )
            for doc in docs:
                for warning in doc["warnings"]:
                    print(f"{doc['file_name']} — {warning}", file=sys.stderr)


if __name__ == "__main__":
    main()
