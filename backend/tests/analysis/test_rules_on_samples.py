"""Обязательный тест 4: R3 (частное требование) раньше иерархии — S10.

Работает на contracts/claims.sample.json, без парсера.
"""

import datetime as dt

from sbornik.domain.analysis import analyze
from sbornik.domain.models import AnalysisSettings
from sbornik.samples import sample_claims, sample_documents


def test_special_scope_is_checked_before_hierarchy():
    settings = AnalysisSettings(
        run_id="RUN-TEST", analysis_date=dt.date(2026, 12, 6)
    )
    findings = analyze(sample_documents(), sample_claims(), settings, None)
    s10 = [
        f
        for f in findings
        if {f.claim_a.claim_id, f.claim_b.claim_id} == {"CLM-0007", "CLM-0027"}
    ]
    assert len(s10) == 1
    assert s10[0].verdict == "compatible"
    assert s10[0].subtype == "special_scope"
    assert s10[0].resolution.rule == "special_scope"
