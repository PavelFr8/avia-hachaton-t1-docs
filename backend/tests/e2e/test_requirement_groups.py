from datetime import date

import pytest

from sbornik.application.requirement_groups import build_requirement_groups
from sbornik.domain.models import FindingFilters
from tests.conftest import analyze, upload


@pytest.fixture
def snapshot(client, container, tmp_path):
    def run(rows, subject="Зазор кронштейна КК-7", sentences=None):
        paths = []
        for i, (level, value, extra_header) in enumerate(rows):
            path = tmp_path / f"clearance-{i}.txt"
            authority = f"Уровень документа: {level}\n" if level else ""
            sentence = sentences[i] if sentences else f"{subject} — {value}."
            path.write_text(
                f"{authority}{extra_header}\n2.4. {sentence}\n",
                encoding="utf-8",
            )
            paths.append(path)
        upload(client, paths)
        run_id = analyze(client)["run_id"]
        documents, claims = container.repository.get_run_sources(run_id)
        findings = container.repository.list_findings(run_id, FindingFilters())
        return documents, claims, findings, date(2026, 12, 6)

    return run


def test_group_selects_direct_edits_and_includes_agreement(snapshot):
    args = snapshot(
        [(3, "9 мм", ""), (1, "7 мм", ""), (2, "0,7 см", ""), (3, "11 мм", "")]
    )
    docs, _, findings, _ = args
    (group,) = build_requirement_groups(*args)
    assert group.actionable and not group.accepted
    assert [m.status for m in group.members] == [
        "source",
        "agrees",
        "change",
        "change",
    ]
    assert group.members[0].doc_id == docs[1].doc_id
    lookup = {f.finding_id: f for f in findings}
    for member in group.members[2:]:
        finding = lookup[member.finding_id]
        assert finding.resolution.winner_doc_id == docs[1].doc_id
        assert finding.proposal.target_doc_id == member.doc_id
        assert member.replace_to == "7 мм"
        assert member.replace_from in member.span.quote
    assert (
        group.group_id
        == build_requirement_groups(
            list(reversed(docs)), list(reversed(args[1])), findings, args[3]
        )[0].group_id
    )


@pytest.mark.parametrize("levels", [(1, 1, 3), (None, 2, 3)])
def test_unknown_or_disputed_top_blocks_entire_group(snapshot, levels):
    args = snapshot(
        [
            (level, value, "")
            for level, value in zip(levels, ["7 мм", "8 мм", "9 мм"])
        ]
    )
    (group,) = build_requirement_groups(*args)
    assert not group.actionable
    assert all(m.status == "review" for m in group.members)
    assert all(m.finding_id is None for m in group.members)


def test_old_and_future_norms_are_not_selected(snapshot):
    args = snapshot(
        [
            (1, "99 мм", "Статус: отменён"),
            (1, "88 мм", "Дата введения: 2028-01-01"),
            (2, "7 мм", ""),
            (3, "9 мм", ""),
        ]
    )
    (group,) = build_requirement_groups(*args)
    assert {m.value for m in group.members} == {"7 мм", "9 мм"}
    assert group.actionable


def test_measured_duration_uses_direct_time_comparison(snapshot):
    args = snapshot(
        [(1, "7 месяцев", ""), (2, "9 месяцев", "")],
        subject="Периодичность осмотра стенда",
    )
    (group,) = build_requirement_groups(*args)
    assert group.actionable
    assert group.members[1].replace_to == "7 месяцев"


def test_scope_and_bound_direction_separate_groups(snapshot):
    docs, claims, findings, day = snapshot([(1, "7 мм", ""), (3, "9 мм", "")])
    counts = [c.model_copy(deep=True) for c in claims if c.value]
    counts[0].scope.mode = ["ночной"]
    assert build_requirement_groups(docs, counts, findings, day) == []
    counts[0].scope.mode = []
    counts[0].value.kind = counts[1].value.kind = "range"
    counts[0].value.base_low = None
    counts[1].value.base_high = None
    assert build_requirement_groups(docs, counts, findings, day) == []


def test_confirmed_phrasings_group_only_without_new_qualifiers(snapshot):
    docs, claims, findings, day = snapshot(
        [(1, "", ""), (2, "", ""), (3, "", "")],
        sentences=[
            "Толщина покрытия — 7 мм.",
            "Толщина покрытия составляет 9 мм.",
            "Толщина покрытия сверху составляет 5 мм.",
        ],
    )
    (group,) = build_requirement_groups(docs, claims, findings, day)
    assert group.actionable and len(group.members) == 2
    assert group.members[1].replace_to == "7 мм"
    assert not build_requirement_groups(docs, claims, [], day)
