from tests.conftest import analyze, upload


def test_repeated_instruction_keeps_tool_range_and_ruler_limit_separate(
    client, tmp_path
):
    wording = (
        "Для осмотра используйте набор щупов от 0.05 mm (0.002 in) "
        "до 0.3 mm (0.01 in) и линейку [длина линейки не более "
        "100 mm (3.93 in)]"
    )
    paths = []
    for i, body in enumerate((wording, wording.replace(")]", "))"))):
        path = tmp_path / f"guide-{i}.txt"
        path.write_text(f"{i + 1}.1 {body}.")
        paths.append(path)
    upload(client, paths)
    job = analyze(client)
    url = f"/api/analyses/{job['run_id']}"
    claims = client.get(url + "/export?format=full").json()["claims"]
    for doc in {c["doc_id"] for c in claims}:
        numbers = [c for c in claims if c["doc_id"] == doc and c["value"]]
        assert len(numbers) == 2
        limits = {c["normalized"]["high"]: c for c in numbers}
        assert limits[0.3]["normalized"]["low"] == 0.05
        assert limits[0.3]["entity"] != "линейка"
        assert limits[100]["entity"] == "линейка"
        assert limits[100]["normalized"]["low"] is None
    assert not client.get(url + "/findings").json()
