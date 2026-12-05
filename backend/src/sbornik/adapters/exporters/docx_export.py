"""Экспорт отчёта в DOCX (python-docx). Владелец — Максим."""

import io

from docx import Document as WordDocument
from docx.shared import Pt, RGBColor

from sbornik.adapters.exporters.report import FindingView, ReportView

_MUTED = RGBColor(0x4B, 0x5D, 0x70)


def _muted(paragraph, text: str) -> None:
    run = paragraph.add_run(text)
    run.font.color.rgb = _MUTED
    run.font.size = Pt(9)


def _labelled(document, label: str, text: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.add_run(f"{label}: ").bold = True
    paragraph.add_run(text)


def _finding(document, finding: FindingView) -> None:
    heading = f"{finding.finding_id} · {finding.verdict}: {finding.title}"
    document.add_heading(heading, level=2)
    meta = [finding.subtype, finding.type]
    if finding.severity:
        meta.append(f"критичность {finding.severity}")
    _muted(document.add_paragraph(), " · ".join(meta))

    table = document.add_table(rows=1, cols=len(finding.quotes))
    table.style = "Table Grid"
    for cell, quote in zip(table.rows[0].cells, finding.quotes):
        cell.paragraphs[0].add_run(
            f"{quote.caption} · {quote.file_name}"
        ).bold = True
        _muted(cell.add_paragraph(), f"{quote.document} · {quote.location}")
        cell.add_paragraph(quote.quote)

    _labelled(document, "Решающее условие", finding.decisive_condition)
    _labelled(document, "Правило", finding.rule or "—")
    if finding.winner:
        _labelled(document, "Приоритет", finding.winner)
    llm = "с участием LLM" if finding.llm_used else "без LLM"
    _labelled(document, "Уверенность", f"{finding.confidence} · {llm}")

    if finding.requires_expert:
        _labelled(
            document, "Требуется решение эксперта", finding.expert_reason
        )
        for hint in finding.hints:
            document.add_paragraph(hint, style="List Bullet")
        if finding.missing_data:
            _labelled(document, "Не хватает", "; ".join(finding.missing_data))
    if finding.proposal:
        if finding.replace_from and finding.replace_to:
            _labelled(
                document,
                "Замена",
                f"«{finding.replace_from}» → «{finding.replace_to}»",
            )
        _labelled(document, "Предложенная правка", finding.proposal)

    _labelled(document, "Путь решения", finding.explanation)
    for mark, title, detail in finding.trace:
        document.add_paragraph(
            f"{mark} {title}. {detail}", style="List Number"
        )
    _labelled(
        document, "Решение эксперта", finding.decision or "ещё не принято"
    )


def export_docx(report: ReportView) -> bytes:
    document = WordDocument()
    document.add_heading("Отчёт по сверке документов", level=0)
    _muted(
        document.add_paragraph(),
        f"Запуск {report.run_id} · дата анализа {report.analysis_date} · "
        f"сформирован {report.generated_at} · LLM: {report.llm_mode}, "
        f"вердикты с LLM и без — {report.llm_invariance}",
    )
    document.add_paragraph().add_run(report.disclaimer).italic = True

    document.add_heading("Документы", level=1)
    table = document.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    for cell, title in zip(
        table.rows[0].cells,
        ("Файл", "Обозначение", "Тип и уровень", "Дата редакции"),
    ):
        cell.paragraphs[0].add_run(title).bold = True
    for row in report.documents:
        cells = table.add_row().cells
        for cell, value in zip(cells, row):
            cell.text = value

    if report.sources:
        document.add_heading("Источники документов", level=2)
        for name, details in report.sources:
            _labelled(document, name, details)

    document.add_heading("Итог", level=1)
    for label, count in report.counts or [("Находок нет", 0)]:
        document.add_paragraph(f"{label}: {count}", style="List Bullet")

    if report.groups:
        document.add_heading("Сводка по требованиям", level=1)
    for group in report.groups:
        document.add_heading(group.subject, level=2)
        document.add_paragraph(group.reason)
        table = document.add_table(rows=0, cols=4)
        table.style = "Table Grid"
        for row in [
            ("Файл и пункт", "Уровень", "Значение", "Действие"),
            *group.rows,
        ]:
            for cell, value in zip(table.add_row().cells, row):
                cell.text = value
    document.add_heading("Находки", level=1)
    for finding in report.findings:
        _finding(document, finding)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
