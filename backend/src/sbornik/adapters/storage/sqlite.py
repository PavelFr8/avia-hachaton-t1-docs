"""Transactional storage for the analysis history and decision journal."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
import sqlite3

from pydantic import TypeAdapter

from sbornik.adapters.storage.memory import _matches, finding_sort_key
from sbornik.domain.analysis.phrasing import restore_legacy_finding
from sbornik.domain.enums import DecisionAction, LlmMode
from sbornik.domain.models import (
    AnalysisRun,
    Claim,
    Decision,
    Document,
    DocumentPatch,
    Finding,
    FindingFilters,
    ParsedDocument,
)

_DOCUMENTS = TypeAdapter(list[Document])
_CLAIMS = TypeAdapter(list[Claim])

_SCHEMA = """
CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value INTEGER);
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY, sha TEXT UNIQUE NOT NULL, parsed BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, payload BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS sources (
    run TEXT PRIMARY KEY, documents BLOB NOT NULL, claims BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS snapshots (
    run TEXT NOT NULL, doc TEXT NOT NULL, parsed BLOB NOT NULL,
    PRIMARY KEY (run, doc)
);
CREATE TABLE IF NOT EXISTS findings (
    run TEXT NOT NULL, id TEXT NOT NULL, payload BLOB NOT NULL,
    PRIMARY KEY (run, id)
);
CREATE TABLE IF NOT EXISTS decisions (
    id TEXT PRIMARY KEY, run TEXT NOT NULL, finding TEXT NOT NULL,
    payload BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS decisions_by_run ON decisions(run, finding);
"""

# The journal keeps every action. A finding displays the last action committed
# for its own run and ID, including decisions made on a group.
_FINDINGS = """
SELECT f.payload, (
    SELECT d.payload FROM decisions d
    WHERE d.run = f.run AND d.finding = f.id
    ORDER BY d.rowid DESC LIMIT 1
) FROM findings f WHERE f.run = ?
"""


def _number(identifier: str, prefix: str) -> int:
    name, sep, suffix = identifier.partition("-")
    return int(suffix) if sep and name == prefix and suffix.isdecimal() else 0


def _legacy_counters(folder: Path) -> list[tuple[str, int]]:
    # Earlier releases kept uploaded files and drafts, but their counters
    # were in RAM. Never allocate an ID that could overwrite an existing file.
    docs = max(
        (_number(p.name, "DOC") for p in (folder / "uploads").glob("DOC-*")),
        default=0,
    )
    runs = max(
        (_number(p.name, "RUN") for p in (folder / "drafts").glob("RUN-*")),
        default=0,
    )
    stages = folder / "telemetry" / "stages.jsonl"
    if stages.exists():
        with stages.open(encoding="utf-8") as lines:
            for line in lines:
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(record, dict):
                    runs = max(runs, _number(str(record.get("run_id")), "RUN"))
    return [("DOC", docs), ("RUN", runs), ("DEC", 0)]


class SQLiteRepository:
    def __init__(self, data_dir: Path):
        data_dir.mkdir(parents=True, exist_ok=True)
        self._path = data_dir / "review.sqlite3"
        with self._connection() as db:
            db.executescript(_SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM counters LIMIT 1").fetchone() is None:
                db.executemany(
                    "INSERT INTO counters VALUES (?, ?)",
                    _legacy_counters(data_dir),
                )

    @contextmanager
    def _connection(
        self, *, write: bool = False
    ) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self._path, timeout=30)
        try:
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    @staticmethod
    def _allocate(db, prefix, width):
        (number,) = db.execute(
            "UPDATE counters SET value=value+1 WHERE name=? RETURNING value",
            (prefix,),
        ).fetchone()
        return f"{prefix}-{number:0{width}d}"

    def next_doc_id(self) -> str:
        with self._connection(write=True) as db:
            return self._allocate(db, "DOC", 3)

    def next_run_id(self) -> str:
        with self._connection(write=True) as db:
            return self._allocate(db, "RUN", 4)

    def next_decision_id(self) -> str:
        with self._connection(write=True) as db:
            return self._allocate(db, "DEC", 4)

    def save_document(self, parsed: ParsedDocument) -> Document:
        doc = parsed.document
        with self._connection(write=True) as db:
            added = db.execute(
                "INSERT INTO documents VALUES (?, ?, ?) "
                "ON CONFLICT(sha) DO NOTHING",
                (doc.doc_id, doc.sha256, parsed.model_dump_json()),
            )
            if added.rowcount:
                return doc
            (payload,) = db.execute(
                "SELECT parsed FROM documents WHERE sha=?", (doc.sha256,)
            ).fetchone()
            return ParsedDocument.model_validate_json(payload).document

    def find_by_sha256(self, sha256: str) -> Document | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT parsed FROM documents WHERE sha=?", (sha256,)
            ).fetchone()
        return (
            ParsedDocument.model_validate_json(row[0]).document
            if row
            else None
        )

    def get_parsed(self, doc_id: str) -> ParsedDocument | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT parsed FROM documents WHERE id=?", (doc_id,)
            ).fetchone()
        return ParsedDocument.model_validate_json(row[0]) if row else None

    def get_document(self, doc_id: str) -> Document | None:
        parsed = self.get_parsed(doc_id)
        return parsed.document if parsed else None

    def update_document(
        self, doc_id: str, patch: DocumentPatch
    ) -> Document | None:
        with self._connection(write=True) as db:
            row = db.execute(
                "SELECT parsed FROM documents WHERE id=?", (doc_id,)
            ).fetchone()
            if row is None:
                return None
            parsed = ParsedDocument.model_validate_json(row[0])
            updated = patch.apply_to(parsed.document)
            if updated is parsed.document:
                return updated
            parsed.document = updated
            db.execute(
                "UPDATE documents SET parsed=? WHERE id=?",
                (parsed.model_dump_json(), doc_id),
            )
            return parsed.document

    def delete_document(self, doc_id: str) -> bool:
        with self._connection(write=True) as db:
            return bool(
                db.execute(
                    "DELETE FROM documents WHERE id=?", (doc_id,)
                ).rowcount
            )

    def list_documents(self) -> list[Document]:
        with self._connection() as db:
            return [
                ParsedDocument.model_validate_json(payload).document
                for (payload,) in db.execute(
                    "SELECT parsed FROM documents ORDER BY rowid"
                )
            ]

    def save_run(self, run: AnalysisRun) -> None:
        with self._connection(write=True) as db:
            db.execute(
                "INSERT INTO runs VALUES (?, ?) ON CONFLICT(id) "
                "DO UPDATE SET payload=excluded.payload",
                (run.run_id, run.model_dump_json()),
            )

    def get_run(self, run_id: str) -> AnalysisRun | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT payload FROM runs WHERE id=?", (run_id,)
            ).fetchone()
            return self._read_run(db, row[0]) if row else None

    @staticmethod
    def _read_run(db: sqlite3.Connection, payload: str) -> AnalysisRun:
        run = AnalysisRun.model_validate_json(payload)
        if run.llm_invariance is None:
            return run
        # Older releases compared the rules engine with itself when a gateway
        # was configured but no model response was used in a finding.
        used = (
            run.llm_mode == LlmMode.ONLINE
            and db.execute(
                "SELECT 1 FROM findings WHERE run=? "
                "AND json_extract(payload, '$.llm_used') = 1 LIMIT 1",
                (run.run_id,),
            ).fetchone()
        )
        if not used:
            run.llm_invariance = None
        return run

    def list_runs(self) -> list[AnalysisRun]:
        with self._connection() as db:
            return [
                self._read_run(db, payload)
                for (payload,) in db.execute(
                    "SELECT payload FROM runs "
                    "ORDER BY length(id) DESC, id DESC"
                )
            ]

    def save_results(
        self,
        run_id: str,
        documents: list[Document],
        claims: list[Claim],
        findings: list[Finding],
        parsed_documents: list[ParsedDocument] | None = None,
    ) -> None:
        with self._connection(write=True) as db:
            db.execute(
                "INSERT OR REPLACE INTO sources VALUES (?, ?, ?)",
                (
                    run_id,
                    _DOCUMENTS.dump_json(documents),
                    _CLAIMS.dump_json(claims),
                ),
            )
            db.execute("DELETE FROM snapshots WHERE run=?", (run_id,))
            if parsed_documents is None:
                db.executemany(
                    "INSERT INTO snapshots SELECT ?, id, parsed "
                    "FROM documents WHERE id=?",
                    [(run_id, d.doc_id) for d in documents],
                )
            else:
                db.executemany(
                    "INSERT INTO snapshots VALUES (?, ?, ?)",
                    [
                        (run_id, p.document.doc_id, p.model_dump_json())
                        for p in parsed_documents
                    ],
                )
            db.execute("DELETE FROM findings WHERE run=?", (run_id,))
            db.executemany(
                "INSERT INTO findings VALUES (?, ?, ?)",
                [
                    (run_id, f.finding_id, f.model_dump_json())
                    for f in findings
                ],
            )

    def get_run_sources(
        self, run_id: str
    ) -> tuple[list[Document], list[Claim]]:
        with self._connection() as db:
            row = db.execute(
                "SELECT documents, claims FROM sources WHERE run=?", (run_id,)
            ).fetchone()
        if row is None:
            return [], []
        return _DOCUMENTS.validate_json(row[0]), _CLAIMS.validate_json(row[1])

    def get_run_parsed(
        self, run_id: str, doc_id: str
    ) -> ParsedDocument | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT parsed FROM snapshots WHERE run=? AND doc=?",
                (run_id, doc_id),
            ).fetchone()
        return ParsedDocument.model_validate_json(row[0]) if row else None

    @staticmethod
    def _finding(row) -> Finding:
        finding = Finding.model_validate_json(row[0])
        finding = restore_legacy_finding(finding)
        if row[1]:
            finding.decision = Decision.model_validate_json(row[1])
        return finding

    def list_findings(
        self, run_id: str, filters: FindingFilters
    ) -> list[Finding]:
        with self._connection() as db:
            findings = [
                self._finding(row) for row in db.execute(_FINDINGS, (run_id,))
            ]
        return sorted(
            (f for f in findings if _matches(f, filters)), key=finding_sort_key
        )

    def get_finding(self, run_id: str, finding_id: str) -> Finding | None:
        with self._connection() as db:
            row = db.execute(
                _FINDINGS + " AND f.id=?", (run_id, finding_id)
            ).fetchone()
        return self._finding(row) if row else None

    @staticmethod
    def _record(db, decision: Decision) -> None:
        db.execute(
            "INSERT INTO decisions VALUES (?, ?, ?, ?)",
            (
                decision.decision_id,
                decision.run_id,
                decision.finding_id,
                decision.model_dump_json(),
            ),
        )

    def save_decision(self, decision: Decision) -> None:
        with self._connection(write=True) as db:
            self._record(db, decision)

    def list_decisions(self, run_id: str | None) -> list[Decision]:
        query = "SELECT payload FROM decisions"
        params = ()
        if run_id is not None:
            query += " WHERE run=?"
            params = (run_id,)
        with self._connection() as db:
            return [
                Decision.model_validate_json(payload)
                for (payload,) in db.execute(query + " ORDER BY rowid", params)
            ]

    def accept_group(
        self,
        run_id: str,
        group_findings: list[str],
        target_findings: list[str],
        at: datetime,
    ) -> bool:
        with self._connection(write=True) as db:
            items = {}
            for fid in dict.fromkeys(group_findings + target_findings):
                row = db.execute(
                    _FINDINGS + " AND f.id=?", (run_id, fid)
                ).fetchone()
                items[fid] = self._finding(row)
            if any(
                items[fid].decision
                and items[fid].decision.action != DecisionAction.ACCEPT
                for fid in group_findings
            ):
                return False
            for fid in dict.fromkeys(target_findings):
                finding = items[fid]
                if finding.decision is None:
                    self._record(
                        db,
                        Decision(
                            run_id=run_id,
                            finding_id=fid,
                            decision_id=self._allocate(db, "DEC", 4),
                            action=DecisionAction.ACCEPT,
                            at=at,
                            original_text=finding.proposal.text,
                        ),
                    )
            return True
