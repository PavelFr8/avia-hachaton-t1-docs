import pytest


@pytest.mark.parametrize(
    ("header", "expect"),
    [
        (
            "Дирекция городских ярмарок «Север»\n"
            "Внутренний регламент ВКЯ 4-17. Работа смотрителя ряда",
            ("Работа смотрителя ряда", "regulation", 3, "ВКЯ 4-17"),
        ),
        (
            "Бюро приёмки\nНорматив НРЯ 2-17. Порядок передачи торговых мест",
            ("Порядок передачи торговых мест", "normative", 1, "НРЯ 2-17"),
        ),
        (
            "Музей техники «Сигнал»\nНорматив НП-27. Приём кассет",
            ("Приём кассет", "normative", 1, "НП-27"),
        ),
        (
            "created_for_testing: true\nСтандарт оформления комплектов "
            "учебных макетов\nОбозначение: СТП УМ-47",
            (
                "Стандарт оформления комплектов учебных макетов",
                "standard",
                2,
                "СТП УМ-47",
            ),
        ),
        (
            "created_for_testing: true\nРегламент контрольной печати и учёта "
            "макетов\nОбозначение: РГ УМ-31",
            (
                "Регламент контрольной печати и учёта макетов",
                "regulation",
                3,
                "РГ УМ-31",
            ),
        ),
    ],
)
def test_upload_keeps_cover_identity(client, header, expect):
    (doc,) = client.post(
        "/api/documents",
        files=[
            (
                "files",
                (
                    "note.txt",
                    (header + "\n1.1 Узлы сверяют со списком.").encode(),
                ),
            )
        ],
    ).json()
    assert (
        doc["title"],
        doc["doc_type"],
        doc["priority_level"],
        doc["designation"],
    ) == expect


def test_foreign_standard_in_body_or_cover_note_is_not_own_type(client):
    text = (
        "Справка о порядке применения документов\n"
        "1.1 Норматив РНЯ 2-17. Порядок передачи заявок.\n"
        "1.2 Стандарт оформления комплектов учебных макетов."
    )
    (doc,) = client.post(
        "/api/documents", files=[("files", ("s.txt", text.encode()))]
    ).json()
    assert doc["doc_type"] is None and doc["priority_level"] is None
