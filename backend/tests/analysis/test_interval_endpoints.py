import pytest

from tests.conftest import analyze, upload


@pytest.mark.parametrize(
    ("a", "b", "subtype", "finding_type"),
    [
        ("менее 5 мм", "не более 0,5 см", "limits_differ", "units"),
        ("более 5 мм", "не более 0,5 см", "incompatible", "units"),
        ("не менее 5 мм", "не более 0,5 см", "limits_differ", "units"),
        ("0,5 см", "5 мм", "equal_after_conversion", "units"),
        ("1 МПа", "1 мПа", "incompatible", "units"),
        ("от 10 до 20 мм", "от 15 до 25 мм", "limits_differ", "numeric"),
    ],
)
def test_normalized_bounds(client, tmp_path, a, b, subtype, finding_type):
    paths = []
    for index, value in enumerate((a, b)):
        path = tmp_path / f"spec-{index}.txt"
        attribute = "Давление" if "Па" in value else "Длина"
        path.write_text(f"1 Привод ПР-77\n1.1 {attribute} — {value}.")
        paths.append(path)
    upload(client, paths)
    run = analyze(client)
    (finding,) = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    assert finding["type"] == finding_type
    assert finding["subtype"] == subtype
    if a.startswith("от ") or a == "не менее 5 мм":
        assert "более строгое" not in finding["decisive_condition"].lower()
