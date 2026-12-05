"""Upload one verified PDF suite to the service and save its JSON export."""

import argparse
import hashlib
import json
import sys
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from build_packages import CATALOG, check_archive


def request(url, data=None, content_type=None, timeout=600):
    headers = {"Accept": "application/json"}
    if content_type:
        headers["Content-Type"] = content_type
    try:
        with urlopen(Request(url, data=data, headers=headers), timeout=timeout) as response:
            return json.load(response)
    except HTTPError as error:
        detail = error.read(2048).decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {error.code} {url}: {detail}") from error


def upload(api, filename, data, timeout):
    boundary = uuid.uuid4().hex
    header = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="files"; '
        f'filename="{filename}"\r\nContent-Type: application/pdf\r\n\r\n'
    ).encode()
    body = header + data + f"\r\n--{boundary}--\r\n".encode()
    result = request(api + "/documents", body,
                     f"multipart/form-data; boundary={boundary}", timeout)
    doc, = result
    if doc["sha256"] != hashlib.sha256(data).hexdigest():
        raise ValueError(f"{filename} — сервер вернул другой SHA-256")
    return doc["doc_id"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--api", default="http://localhost:8080/api")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=3600,
                        help="Seconds per upload and for analysis completion")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Выберите новый путь для JSON результата")
    if args.timeout <= 0:
        parser.error("--timeout должен быть положительным")
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    suite = catalog["suites"].get(args.archive.stem)
    if not suite:
        parser.error("Сохраните исходное имя ZIP из релиза")
    docs = catalog["documents"][:suite["count"]]
    check_archive(args.archive, docs, suite)
    api = args.api.rstrip("/")
    ids = []
    with ZipFile(args.archive) as archive:
        for i, record in enumerate(docs, 1):
            name = record["name"]
            ids.append(upload(api, name, archive.read(name), args.timeout))
            print(f"{i}/{len(docs)}  {name}", file=sys.stderr, flush=True)
    if len(set(ids)) != len(docs):
        raise ValueError("Разные PDF сопоставились с одинаковым doc_id")
    payload = {"doc_ids": ids, "llm_mode": "off", "analysis_date": "2026-12-05"}
    run = request(api + "/analyses", json.dumps(payload).encode(),
                  "application/json", args.timeout)
    url = f"{api}/analyses/{run['run_id']}"
    print(url, file=sys.stderr, flush=True)
    deadline = time.monotonic() + args.timeout
    while run["status"] not in ("done", "failed"):
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError(f"Истекло время ожидания анализа {url}")
        run = request(url, timeout=left)
        if run["status"] not in ("done", "failed"):
            time.sleep(1)
    if run["status"] != "done":
        raise RuntimeError(f"{url}: {run.get('error')}")
    result = request(url + "/export?format=json", timeout=args.timeout)
    if not isinstance(result.get("findings"), list):
        raise ValueError("В экспорте отсутствует массив findings")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(f"{run['run_id']} — {len(result['findings'])} находок, {args.output}")


if __name__ == "__main__":
    main()
