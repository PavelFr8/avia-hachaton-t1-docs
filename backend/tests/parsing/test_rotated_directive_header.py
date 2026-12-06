from PIL import Image
import pytest

from sbornik.adapters.parsers.ocr import _read_lines


@pytest.mark.parametrize(
    "title,printed,shape,readings,expected,should_retry",
    [
        (
            True,
            "2024-ЕАТА-28001А-42",
            (40, 300),
            ("2024-FATA-28001A-42",) * 2,
            "2024-FATA-28001A-42",
            True,
        ),
        (
            True,
            "2024-ЕАТА-28001А-42",
            (40, 300),
            ("2024-FATA-28001A-41",) * 2,
            "2024-ЕАТА-28001А-42",
            True,
        ),
        (
            True,
            "2024-ЕАТА-28001А-42",
            (40, 300),
            ("2024-FATA-28001A-42", "2024-EATA-28001A-42"),
            "2024-ЕАТА-28001А-42",
            True,
        ),
        (
            False,
            "2024-ЕАТА-28001А-42",
            (40, 300),
            (),
            "2024-ЕАТА-28001А-42",
            False,
        ),
        (
            True,
            "2024-FATA-28001A-42",
            (40, 300),
            (),
            "2024-FATA-28001A-42",
            False,
        ),
        (
            True,
            "2024-ЕАТА-28001А-42",
            (300, 40),
            ("2024-FATA-28001A-42",) * 2,
            "2024-FATA-28001A-42",
            True,
        ),
    ],
)
def test_rereads_suspect_number_under_printed_directive_title(
    title, printed, shape, readings, expected, should_retry
):
    words = [
        ["ДИРЕКТИВА", "ЛЕТНОЙ", "ГОДНОСТИ"] if title else ["Применимость"],
        ["02", "июня", "2024", "года", "№", printed],
    ]
    rows = [
        "level\tblock_num\tpar_num\tline_num\tleft\ttop"
        "\twidth\theight\tconf\ttext"
    ]
    for i, line in enumerate(words):
        for word in line:
            rows.append(
                f"5\t1\t1\t{i}\t15\t15\t{shape[0]}\t{shape[1]}\t93\t{word}"
            )
    expected_text = "\n".join(" ".join(line) for line in words).replace(
        printed, expected
    )
    calls = []

    def read(crop, lang, layout):
        assert crop.width > crop.height
        assert lang == "eng"
        calls.append(layout)
        return (
            readings[min(len(calls) - 1, len(readings) - 1)]
            if readings
            else ""
        )

    page = Image.new("L", (500, 500), 255)
    assert _read_lines("\n".join(rows), page, read_word=read) == expected_text
    assert bool(calls) == should_retry
