"""Метрики качества на set_A и set_B (docs/contract.md, раздел 7).

Запуск из корня репозитория: make eval. Пишет eval/results/latest.json
как list[QualityReport] — его показывает дашборд админки.
"""

import argparse
import datetime as dt
import json
import logging
from pathlib import Path
import subprocess
import sys
import tempfile

from sbornik.application.clock import SystemClock
from sbornik.application.evaluation import run_dataset
from sbornik.domain.enums import LlmMode
from sbornik.domain.models import QualityReport

REPO_DIR = Path(__file__).resolve().parents[1]
DATASETS = {
    "set_A": REPO_DIR / "corpus" / "synthetic" / "set_A",
    "set_B": REPO_DIR / "corpus" / "synthetic" / "set_B",
}
RESULTS = REPO_DIR / "eval" / "results" / "latest.json"
# Дата защиты: на неё рассчитаны эталоны (действующие редакции в set_A)
DEFAULT_ANALYSIS_DATE = dt.date(2026, 12, 6)
TARGET = 0.8


def _commit() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_DIR,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip() or None


def _format(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"


def _summary(report: QualityReport) -> str:
    overall = report.overall
    lines = [
        f"{report.dataset}: P={_format(overall.precision)} "
        f"R={_format(overall.recall)} F1={_format(overall.f1)} "
        f"(tp={overall.tp}, fp={overall.fp}, fn={overall.fn}); "
        f"цитаты={_format(report.citation_exactness)}, "
        f"не конфликт={_format(report.compatible_accuracy)}, "
        f"редакции={_format(report.version_accuracy)}"
    ]
    for quality in report.per_type:
        lines.append(
            f"  {quality.type}: P={_format(quality.precision)} "
            f"R={_format(quality.recall)} "
            f"(tp={quality.tp}, fp={quality.fp}, fn={quality.fn})"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--analysis-date",
        type=dt.date.fromisoformat,
        default=DEFAULT_ANALYSIS_DATE,
    )
    parser.add_argument(
        "--llm-mode",
        type=LlmMode,
        choices=list(LlmMode),
        default=LlmMode.OFF,
    )
    parser.add_argument("--output", type=Path, default=RESULTS)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)

    commit = _commit()
    reports = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, folder in DATASETS.items():
            reports.append(
                run_dataset(
                    name,
                    folder,
                    data_dir=Path(tmp) / name,
                    clock=SystemClock(),
                    analysis_date=args.analysis_date,
                    commit=commit,
                    llm_mode=args.llm_mode,
                )
            )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(
            [report.model_dump(mode="json") for report in reports],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    sys.stdout.write(
        "Регрессионные наборы команды: set_A и set_B. По ошибкам set_B "
        "уже настраивали правила. Общие P и R учитывают все виды "
        "эталонных карточек, включая совместимость.\n"
    )
    for report in reports:
        sys.stdout.write(_summary(report) + "\n")
        overall = report.overall
        below = [
            name
            for name, value in (
                ("precision", overall.precision),
                ("recall", overall.recall),
            )
            if value is None or value < TARGET
        ]
        if below:
            sys.stdout.write(f"  ниже порога {TARGET}: {', '.join(below)}\n")
    sys.stdout.write(f"Записано: {args.output}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
