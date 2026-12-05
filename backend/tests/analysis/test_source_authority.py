from tests.conftest import analyze, upload


def check(client, tmp_path, texts):
    paths = []
    for index, content in enumerate(texts):
        path = tmp_path / f"source-{index}.txt"
        path.write_text(content)
        paths.append(path)
    docs = upload(client, paths)
    run = analyze(client)
    return docs, client.get(f"/api/analyses/{run['run_id']}/findings").json()


def test_explicit_parameter_source_with_positive_and_negative_controls(
    client, tmp_path
):
    docs, findings = check(
        client,
        tmp_path,
        [
            "ПАСПОРТ ИЗМЕРИТЕЛЬНОГО СТЕНДА\n"
            "3 Привод ПР-77\n3.1 Номинальная длина привода ПР-77 — 90 мм.\n"
            "3.2 Масса привода ПР-77 — 8 кг.",
            "МАРШРУТ ПЕРЕНОСА ПАРАМЕТРОВ\n"
            "Номиналы и цены деления берут из паспорта и утверждённой карты.\n"
            "4 Привод ПР-77\n4.1 Номинальная длина привода ПР-77 — 2 см.\n"
            "4.2 Масса привода ПР-77 — 2 кг.",
        ],
    )
    assert len(findings) == 2
    length, weight = sorted(
        findings, key=lambda f: f["claim_a"]["span"]["clause"]
    )
    assert length["resolution"]["rule"] == "explicit_link"
    assert length["resolution"]["winner_doc_id"] == docs[0]["doc_id"]
    assert length["proposal"]["target_doc_id"] == docs[1]["doc_id"]
    assert any(
        "берут из паспорта" in s["quote"] for s in length["supporting_spans"]
    )
    assert length["proposal"]["replace_to"] == "9 см"
    assert weight["resolution"]["requires_expert"]


def test_named_source_limits_apply_only_to_the_cited_document(
    client, tmp_path
):
    docs, findings = check(
        client,
        tmp_path,
        [
            "Распоряжение начальника участка РП-88 от 20 октября 2026 г.\n"
            "1 Привод ПР-11\n1.1 Длина — 8 мм.",
            "Справочник персонала\n"
            "Указания применяются в пределах РП-88.\n"
            "1 Привод ПР-11\n1.1 Длина — 7 мм.",
        ],
    )
    (finding,) = findings
    assert finding["resolution"]["winner_doc_id"] == docs[0]["doc_id"]
    assert finding["proposal"]["target_doc_id"] == docs[1]["doc_id"]
    assert any(
        "в пределах РП-88" in s["quote"] for s in finding["supporting_spans"]
    )


def test_order_and_concordant_source_support_one_change(client, tmp_path):
    docs, findings = check(
        client,
        tmp_path,
        [
            "ПРИКАЗ № 88 от 25 ноября 2026 года\n"
            "2 Привод ПР-11\n2.2 Длина — не более 8 мм.\n"
            "4.1 Порядок ПС-15 и рабочая инструкция АР-8 имеют равную силу. "
            "При несовпадении прямых предписаний исполнитель "
            "руководствуется настоящим приказом.",
            "Обозначение: ПС-15\n1 Привод ПР-11\n1.1 Длина — не более 8 мм.",
            "Обозначение: АР-8\n3 Привод ПР-11\n3.1 Длина — не менее 11 мм.",
        ],
    )
    (finding,) = findings
    assert finding["resolution"]["winner_doc_id"] == docs[0]["doc_id"]
    assert finding["proposal"]["target_doc_id"] == docs[2]["doc_id"]
    assert any(
        s["doc_id"] == docs[1]["doc_id"] for s in finding["supporting_spans"]
    )
    assert any(
        "руководствуется настоящим приказом" in s["quote"]
        for s in finding["supporting_spans"]
    )


def test_deadline_order_preserves_upper_bound(client, tmp_path):
    docs, findings = check(
        client,
        tmp_path,
        [
            "ПРИКАЗ № 88 от 25 ноября 2026 года\n"
            "2.1 Устанавливаю предельный срок подтверждения приема полного "
            "комплекта — три рабочих дня после приема.\n"
            "4.1 Порядок ПС-15 и рабочая инструкция АР-8 имеют равную силу. "
            "При несовпадении прямых предписаний исполнитель руководствуется "
            "настоящим приказом.",
            "Обозначение: ПС-15\n"
            "5.2 Архив выдает участку подтверждение приема комплекта "
            "не позднее третьего рабочего дня после приема.",
            "Обозначение: АР-8\n"
            "3.2 Подтверждение приема полного комплекта выдавайте "
            "на пятый рабочий день после приема.",
        ],
    )
    conflicts = [f for f in findings if f["verdict"] == "conflict"]
    (finding,) = conflicts
    assert finding["resolution"]["winner_doc_id"] == docs[0]["doc_id"]
    assert finding["proposal"]["target_doc_id"] == docs[2]["doc_id"]
    assert (
        finding["proposal"]["replace_to"] == "не позднее третьего рабочего дня"
    )
    assert any(
        s["doc_id"] == docs[1]["doc_id"] for s in finding["supporting_spans"]
    )
    export = client.get("/api/analyses/RUN-0001/export?format=json").json()
    assert any(
        "руководствуется" in f["rule_applied"] for f in export["findings"]
    )
