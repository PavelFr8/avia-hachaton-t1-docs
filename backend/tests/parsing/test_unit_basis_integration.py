import pytest

from tests.conftest import analyze, upload


@pytest.mark.parametrize(
    "left,right",
    [
        ("1 месяц", "1 день"),
        ("3 рабочих дня", "3 календарных дня"),
        ("3 мм", "3 кг"),
    ],
)
def test_unconvertible_bases_are_reported_for_review(
    client, tmp_path, left, right
):
    paths = []
    for i, value in enumerate([left, right]):
        path = tmp_path / f"requirement-{i}.txt"
        path.write_text(f"1 Привод ПР-77\n1.1 Ресурс — {value}.")
        paths.append(path)
    upload(client, paths)
    run = analyze(client)
    (finding,) = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    assert finding["verdict"] in {"insufficient_data", "anomaly"}
    assert finding["subtype"] in {"incomparable_basis", "dimension_error"}
