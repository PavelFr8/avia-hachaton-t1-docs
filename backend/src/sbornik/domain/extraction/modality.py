"""Recognize the force and action polarity of an explicit source phrase."""

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any


@dataclass(frozen=True)
class ModalityRule:
    rule_id: str
    pattern: re.Pattern[str]
    force: str
    polarity: str
    explicit: bool


ModalityRules = tuple[ModalityRule, ...]


@dataclass(frozen=True)
class ModalMatch:
    start: int
    end: int
    rule_id: str
    force: str
    polarity: str
    explicit: bool
    raw: str

    def modality_fields(self) -> dict[str, object]:
        return {
            "force": self.force,
            "polarity": self.polarity,
            "explicit": self.explicit,
            "raw": self.raw,
        }


def compile_modality_rules(data: Mapping[str, Any]) -> ModalityRules:
    """Compile an already loaded modality lexicon in specificity order."""
    return tuple(
        ModalityRule(
            rule_id=entry["id"],
            pattern=re.compile(rf"\b(?:{entry['pattern']})", re.IGNORECASE),
            force=entry["force"],
            polarity=entry.get("polarity", "positive"),
            explicit=entry.get("explicit", True),
        )
        for entry in data["rules"]
    )


def find_modality(text: str, *, rules: ModalityRules) -> ModalMatch | None:
    """Prefer explicit phrases and preserve longest matches at a position."""
    candidates = (
        (rule, match)
        for rule in rules
        for match in rule.pattern.finditer(text)
    )
    best = min(
        candidates,
        key=lambda pair: (
            not pair[0].explicit,
            pair[1].start(),
            -len(pair[1][0]),
        ),
        default=None,
    )
    if best is None:
        return None
    rule, match = best
    return ModalMatch(
        start=match.start(),
        end=match.end(),
        rule_id=rule.rule_id,
        force=rule.force,
        polarity=rule.polarity,
        explicit=rule.explicit,
        raw=match[0],
    )
