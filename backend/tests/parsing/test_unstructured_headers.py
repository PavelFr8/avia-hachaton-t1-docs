from datetime import date

from sbornik.adapters.parsers import parse_document


def test_favt_heading_has_its_own_number_and_issue_date(tmp_path):
    p = tmp_path / "renamed.txt"
    p.write_text(
        "ФЕДЕРАЛЬНОЕ АГЕНТСТВО ВОЗДУШНОГО ТРАНСПОРТА\n"
        "ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ\n"
        "04 августа 2020 года № 2020-16-Д-12\n"
        "Применимость - двигатели типа ПС-90 А\n"
        "1. Выполнить осмотр.\n"
        "Данные из директивы от 03 февраля 2021 года № 2021-FATA-01020A-01."
    )
    parsed = parse_document(p, "DOC-001")
    doc = parsed.document
    assert doc.designation == "2020-16-Д-12"
    assert doc.doc_type == "normative" and doc.priority_level == 1
    assert doc.version_date == date(2020, 8, 4)
    assert doc.effective_date is None
    assert doc.header_span.quote in parsed.source_text
    assert [c.clause_id for c in parsed.clauses] == ["1"]


def test_free_form_revision_and_provenance_after_body(tmp_path):
    p = tmp_path / "renamed.txt"
    p.write_text(
        "Архив наземных средств\n"
        "ПС-27. Порядок выдачи паспортов\n"
        "Редакция 2 / выпуск от 05 ноября 2026 года\n"
        "1. Выдача\n"
        "1.1. Позднее 02.12.2026 направить паспорт в архив.\n"
        "Поля выгрузки: lang=ru | created_for_testing: true | view=station"
    )
    parsed = parse_document(p, "DOC-001")
    doc = parsed.document
    assert (doc.designation, doc.edition) == ("ПС-27", "2")
    assert doc.version_date == date(2026, 11, 5)
    assert doc.title == "Порядок выдачи паспортов"
    assert doc.effective_date is None
    assert doc.created_for_testing


def test_running_text_date_is_never_a_clause(tmp_path):
    p = tmp_path / "log.txt"
    p.write_text("5 декабря 2026 года, закрытие смены.\n5. Условия выдачи.")
    assert [c.clause_id for c in parse_document(p, "DOC-001").clauses] == ["5"]


def test_passive_omission_is_permission_to_skip(tmp_path, container):
    from sbornik.domain.extraction import extract_claims

    p = tmp_path / "check.txt"
    p.write_text(
        "1 Check of the seal may be omitted if the lid is closed.\n"
        "2 The signature is required before dispatch."
    )
    parsed = parse_document(p, "DOC-001")
    first, second = extract_claims(parsed, container.analysis.lexicons, None)
    assert (first.modality.force, first.modality.polarity) == (
        "may",
        "negative",
    )
    assert second.modality.force == "must"


def test_directive_numbers_preserve_spaces_and_aircraft_lists(tmp_path):
    for number in ("2020-АНСАТ, АНСАТ-К-09", "2021- АНСАТ-СК-05"):
        path = tmp_path / "copy.txt"
        path.write_text(
            f"ДИРЕКТИВА ЛЁТНОЙ ГОДНОСТИ\n09 июля 2020 года № {number}\n"
            "Применимость – вертолеты типа АНСАТ"
        )
        parsed = parse_document(path, "DOC-001")
        assert parsed.document.designation == number
        assert parsed.blocks[-1].kind == "header_field"


def test_references_to_editions_and_revoked_directives(tmp_path, container):
    from sbornik.domain.extraction import extract_claims

    path = tmp_path / "references.txt"
    path.write_text(
        "1.1 Свободный лист выдавайте по пункту 4.3 редакции 1 ПС-27.\n"
        "1.2 С выходом директивы № 2026-ФА-07 считать утратившей силу "
        "Директиву летной годности № 2018-322-04 от 08.10.2018."
    )
    parsed = parse_document(path, "DOC-001")
    claims = extract_claims(parsed, container.analysis.lexicons, None)
    a, b = claims
    assert a.references[0].designation == "ПС-27"
    assert a.references[0].edition == "1"
    assert "4.3" in a.references[0].raw
    assert b.references[0].designation == "2018-322-04"
    assert b.references[0].date == date(2018, 10, 8)
    assert b.kind == "metadata"
    assert any("2018-322-04" in item for item in parsed.document.supersedes)


def test_order_extracts_effective_dates_and_temporary_exception(
    tmp_path, container
):
    from sbornik.domain.extraction import extract_claims

    path = tmp_path / "order.txt"
    path.write_text(
        "1.1 Ввести ПС-27 редакции 2 с 01.12.2026.\n"
        "1.2 До 14.01.2027 включительно сохранить раздел 7 "
        "и приложение Д редакции 1.\n"
        "1.3 С 15.01.2027 ввести ПС-27 редакции 3, выпущенную 20 ноября.\n"
        "2.1 Не вводить ПС-27 редакции 4 с 31.12.2027."
    )
    parsed = parse_document(path, "DOC-001")
    claims = extract_claims(parsed, container.analysis.lexicons, None)
    a, b = [
        c for c in claims if c.extraction_method == "rule:edition_effective"
    ]
    assert parsed.document.effective_date is None
    assert (a.references[0].designation, a.references[0].edition) == (
        "ПС-27",
        "2",
    )
    assert a.value.date_value == date(2026, 12, 1)
    assert b.references[0].edition == "3" and b.value.date_value == date(
        2027, 1, 15
    )
    (exception,) = [
        c for c in claims if c.extraction_method == "rule:edition_exception"
    ]
    assert exception.value.date_value == date(2027, 1, 14)
    assert "раздел 7 и приложение Д редакции 1" in exception.scope.exception
    for claim in [a, b, exception]:
        assert (
            parsed.source_text[claim.span.start : claim.span.end]
            == claim.span.quote
        )


def test_published_edition_with_future_start_is_not_active(client, tmp_path):
    from tests.conftest import upload

    texts = {
        "order.txt": (
            "ПРИКАЗ № 88 от 25 ноября 2026 года\n"
            "1.1 С 15.01.2027 ввести ПС-27 редакции 3."
        ),
        "future.txt": (
            "Копия с подписанного макета. Шифр ПС-27. Редакция 3\n"
            "Выпущен для тиражирования 20.11.2026\n"
            "3 Привод ПР-77\n3.1 Длина — 15 мм."
        ),
        "other.txt": "3 Привод ПР-77\n3.1 Длина — 10 мм.",
    }
    paths = []
    for name, text in texts.items():
        path = tmp_path / name
        path.write_text(text)
        paths.append(path)
    order, future, _ = upload(client, paths)
    assert (order["designation"], order["version_date"]) == (
        "88",
        "2026-11-25",
    )
    assert future["designation"] == "ПС-27"
    for day, expected in [("2026-12-05", 0), ("2027-01-15", 1)]:
        run = client.post(
            "/api/analyses", json={"analysis_date": day, "llm_mode": "off"}
        ).json()
        url = f"/api/analyses/{run['run_id']}/export?format=full"
        report = client.get(url).json()
        assert report["documents"][1]["effective_date"] == "2027-01-15"
        assert len(report["conflicts"]) == expected


def test_edition_mentions_in_body_do_not_replace_document_properties(tmp_path):
    p = tmp_path / "note.txt"
    p.write_text(
        "В архиве хранится редакция 2 регламента.\n"
        "1.1 С 01.01.2027 действует редакция 3."
    )
    parsed = parse_document(p, "DOC-001")
    assert parsed.document.edition is None
    assert [clause.clause_id for clause in parsed.clauses] == ["1.1"]


def test_prescribed_designations_in_referenced_clauses(tmp_path, container):
    from sbornik.domain.extraction import extract_claims

    path = tmp_path / "forms.txt"
    path.write_text(
        "4.3 Свободный лист выдавать под обозначением ЛВ-1.\n"
        "4.4 Свободный лист имеет обозначение ЛВ-2.\n"
        "4.5 Старый лист не имеет обозначения ЛВ-3."
    )
    parsed = parse_document(path, "DOC-001")
    claims = extract_claims(parsed, container.analysis.lexicons, None)
    a, b = [
        c for c in claims if c.extraction_method == "rule:assigned_designation"
    ]
    assert a.entity_key == b.entity_key == "свободный лист"
    assert (a.value.text, b.value.text) == ("ЛВ-1", "ЛВ-2")
    assert a.span.clause == "4.3" and b.span.clause == "4.4"


def _cited_directive(path, number_line):
    path.write_text(
        "ФЕДЕРАЛЬНОЕ АГЕНТСТВО ВОЗДУШНОГО ТРАНСПОРТА\n"
        "ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ\n"
        + number_line
        + "Применимость — самолёты\n"
        "Работы выполнены в соответствии с директивой от\n"
        "28.12.2018 № 2018-777-03.\n"
        "1. Выполнить осмотр."
    )
    return parse_document(path, "DOC-001")


def test_dated_reference_before_first_clause_cannot_identify_directive(
    tmp_path,
):
    for line, expected in [
        (
            "03 марта 2019 года № 2019-777-01\n",
            ("2019-777-01", date(2019, 3, 3)),
        ),
        ("", (None, None)),
    ]:
        parsed = _cited_directive(tmp_path / "renamed.txt", line)
        doc = parsed.document
        assert (doc.designation, doc.version_date) == expected
        assert "2018-777-03" not in doc.header_span.quote


def test_new_run_restores_legacy_header_without_changing_original_or_edits(
    tmp_path, client, container
):
    from tests.conftest import analyze

    parsed = _cited_directive(
        tmp_path / "renamed.txt", "03 марта 2019 года № 2019-777-01\n"
    )
    # Emulate an upload from the reader that classified the body date as a
    # header. The source and its character offsets have been retained.
    parsed.document.designation = "2018-777-03."
    parsed.document.version_date = date(2018, 12, 28)
    end = parsed.source_text.index("2018-777-03.") + len("2018-777-03.")
    span = parsed.document.header_span
    span.end = end
    span.quote = parsed.source_text[span.start : end]
    saved = container.repository.save_document(parsed)
    run_id = analyze(client)["run_id"]
    result = container.repository.get_run_parsed(run_id, saved.doc_id)
    assert (result.document.designation, result.document.version_date) == (
        "2019-777-01",
        date(2019, 3, 3),
    )
    assert result.document.header_span.quote in parsed.source_text
    assert "2018-777-03" not in result.document.header_span.quote
    assert result.source_text == parsed.source_text
    assert (
        container.repository.get_document(saved.doc_id).designation
        == "2018-777-03."
    )

    patched = client.patch(
        f"/api/documents/{saved.doc_id}",
        json={"designation": "Правка эксперта"},
    )
    assert patched.status_code == 200 and patched.json()["metadata_edited"]
    later = analyze(client)["run_id"]
    later_doc = container.repository.get_run_parsed(
        later, saved.doc_id
    ).document
    assert later_doc.designation == "Правка эксперта"
    assert container.repository.get_run_parsed(run_id, saved.doc_id) == result


def test_unreadable_original_title_number_does_not_clear_saved_metadata(
    tmp_path,
):
    from sbornik.adapters.parsers.headers import restore_directive_header

    parsed = _cited_directive(tmp_path / "unnamed.txt", "")
    parsed.document.designation = "2018-777-03."
    parsed.document.version_date = date(2018, 12, 28)
    span = parsed.document.header_span
    span.end = parsed.source_text.index("2018-777-03.") + len("2018-777-03.")
    span.quote = parsed.source_text[span.start : span.end]
    assert restore_directive_header(parsed) is parsed
