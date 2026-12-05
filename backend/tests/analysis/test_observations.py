import pytest

from tests.conftest import analyze, upload


def check(client, tmp_path, *paragraphs):
    files = []
    for i, paragraph in enumerate(paragraphs):
        path = tmp_path / f"source-{i}.txt"
        path.write_text(f"1 Контроль\n1.1 {paragraph}")
        files.append(path)
    upload(client, files)
    url = "/api/analyses/" + analyze(client)["run_id"]
    full = client.get(url + "/export", params={"format": "full"}).json()
    return full["claims"], client.get(url + "/findings").json()


@pytest.mark.parametrize(
    ("limit", "instrument", "verdict"),
    [
        ("не менее", "ФС-7", "compatible"),
        ("более", "ФС-7", "conflict"),
        ("не менее", "ФС-8", None),
    ],
)
def test_observed_exposure(client, tmp_path, limit, instrument, verdict):
    requirement = (
        "Выдержка после включения осветителя ФС-7 до первого рабочего кадра "
        f"— {limit} 120 секунд."
    )
    observation = (
        f"Осветитель {instrument} включили перед началом съёмки. "
        "От включения до первого рабочего кадра прошло две минуты."
    )
    _, findings = check(client, tmp_path, requirement, observation)
    if verdict is None:
        assert not findings
        return
    (finding,) = findings
    assert finding["verdict"] == verdict
    quotes = {finding[k]["span"]["quote"] for k in ("claim_a", "claim_b")}
    assert requirement in quotes
    assert observation.split(". ", 1)[1] in quotes
    assert finding["proposal"] is None


@pytest.mark.parametrize(("width", "conflict"), [(1920, False), (1599, True)])
def test_original_width_vs_copy(client, tmp_path, width, conflict):
    limit = "Ширина исходного обзорного изображения — не менее 1600 px."
    measured = (
        f"Свойства обзорных исходников показали ширину {width} пикселей."
    )
    reduced = "Для терминала выпущены уменьшенные копии шириной 800 px."
    claims, findings = check(client, tmp_path, limit, measured, reduced)
    roles = {
        c["attribute"]: c["constraint"]
        for c in claims
        if c["entity"] == "исходное обзорное изображение"
    }
    assert roles["измеренная ширина"]["base_low"] == width
    assert roles["допустимая ширина"]["base_low"] == 1600
    assert all(v["base_unit"] == "px" for v in roles.values())
    copies = [
        c for c in claims if c["entity"] == "уменьшенная копия изображения"
    ]
    assert [c["normalized"]["low"] for c in copies] == [800]
    assert len(findings) == int(conflict)
    if conflict:
        assert findings[0]["subtype"] == "incompatible"
        assert findings[0]["resolution"]["requires_expert"]
        assert not findings[0]["proposal"]
