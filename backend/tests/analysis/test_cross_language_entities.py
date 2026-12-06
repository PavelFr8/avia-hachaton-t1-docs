from tests.conftest import analyze, upload

HEADER = (
    "created_for_testing: true\n"
    "Обозначение: {code}\n"
    "Наименование: {title}\n"
    "Тип документа: {kind}\n\n"
)


def test_english_unit_name_pairs_with_russian_requirement(client, tmp_path):
    russian = tmp_path / "norm.txt"
    russian.write_text(
        HEADER.format(code="НТО-90", title="Норматив ТО", kind="норматив")
        + "1 Требования\n"
        "1.1 Зазор в шарнирном соединении штока цилиндра ЦУ-9 — "
        "не более 0,5 мм.\n"
        "1.2 Давление азота в амортизаторе АМ-6 должно составлять "
        "3,0 МПа.\n"
    )
    english = tmp_path / "manual.txt"
    english.write_text(
        HEADER.format(code="РТО-90", title="Регламент ТО", kind="регламент")
        + "1 Requirements\n"
        "1.1 The clearance in the rod joint of cylinder ЦУ-9 shall not "
        "exceed 0.7 mm.\n"
        "1.2 The nitrogen pressure in shock absorber АМ-6 shall be "
        "3.4 MPa.\n"
    )
    upload(client, [russian, english])
    job = analyze(client)
    findings = client.get(
        f"/api/analyses/{job['run_id']}/findings"
    ).json()
    subjects = {
        (f["claim_a"]["entity_key"], f["claim_a"]["attribute_key"])
        for f in findings
        if f["verdict"] == "conflict"
    }
    assert subjects == {
        ("цилиндр цу-9", "зазор в шарнирном соединении"),
        ("амортизатор ам-6", "давление"),
    }
    for finding in findings:
        assert finding["resolution"]["rule"] == "hierarchy"
