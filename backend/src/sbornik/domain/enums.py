"""Перечисления контракта (docs/contract.md, раздел 2)."""

from enum import StrEnum


class DocType(StrEnum):
    NORMATIVE = "normative"
    STANDARD = "standard"
    REGULATION = "regulation"
    INSTRUCTION = "instruction"
    NOTICE = "notice"
    DRAWING = "drawing"
    OTHER = "other"


class DocStatus(StrEnum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


class FileFormat(StrEnum):
    TXT = "txt"
    MD = "md"
    DOCX = "docx"
    PDF = "pdf"
    XLSX = "xlsx"


class ClaimKind(StrEnum):
    QUANTITY = "quantity"
    REQUIREMENT = "requirement"
    DEFINITION = "definition"
    REFERENCE = "reference"
    METADATA = "metadata"


class Dimension(StrEnum):
    LENGTH = "length"
    MASS = "mass"
    PRESSURE = "pressure"
    TEMPERATURE = "temperature"
    TORQUE = "torque"
    SPEED = "speed"
    RATIO = "ratio"
    CALENDAR_TIME = "calendar_time"
    FLIGHT_HOURS = "flight_hours"
    FLIGHT_CYCLES = "flight_cycles"
    LANDINGS = "landings"
    COUNT = "count"
    DATE = "date"
    NONE = "none"


class ValueKind(StrEnum):
    EXACT = "exact"
    RANGE = "range"
    DATE = "date"
    TEXT = "text"


class Force(StrEnum):
    MUST = "must"
    MUST_NOT = "must_not"
    MAY = "may"
    SHOULD = "should"
    UNKNOWN = "unknown"


class Polarity(StrEnum):
    POSITIVE = "positive"
    NEGATIVE = "negative"


class Verdict(StrEnum):
    CONFLICT = "conflict"
    COMPATIBLE = "compatible"
    VERSION = "version"
    INSUFFICIENT_DATA = "insufficient_data"
    ANOMALY = "anomaly"


class Subtype(StrEnum):
    INCOMPATIBLE = "incompatible"
    LIMITS_DIFFER = "limits_differ"
    MODALITY_CLASH = "modality_clash"
    DEFINITION_DIFFERS = "definition_differs"
    EQUAL_AFTER_CONVERSION = "equal_after_conversion"
    DISJOINT_SCOPE = "disjoint_scope"
    SPECIAL_SCOPE = "special_scope"
    MODALITY_COMPATIBLE = "modality_compatible"
    EDITION_CHANGE = "edition_change"
    OUTDATED_REFERENCE = "outdated_reference"
    UNRESOLVED_SCOPE = "unresolved_scope"
    INCOMPARABLE_BASIS = "incomparable_basis"
    EXTERNAL_REFERENCE = "external_reference"
    MISSING_METADATA = "missing_metadata"
    DIMENSION_ERROR = "dimension_error"


SUBTYPES_BY_VERDICT: dict[Verdict, frozenset[Subtype]] = {
    Verdict.CONFLICT: frozenset(
        {
            Subtype.INCOMPATIBLE,
            Subtype.LIMITS_DIFFER,
            Subtype.MODALITY_CLASH,
            Subtype.DEFINITION_DIFFERS,
        }
    ),
    Verdict.COMPATIBLE: frozenset(
        {
            Subtype.EQUAL_AFTER_CONVERSION,
            Subtype.DISJOINT_SCOPE,
            Subtype.SPECIAL_SCOPE,
            Subtype.MODALITY_COMPATIBLE,
        }
    ),
    Verdict.VERSION: frozenset(
        {Subtype.EDITION_CHANGE, Subtype.OUTDATED_REFERENCE}
    ),
    Verdict.INSUFFICIENT_DATA: frozenset(
        {
            Subtype.UNRESOLVED_SCOPE,
            Subtype.INCOMPARABLE_BASIS,
            Subtype.EXTERNAL_REFERENCE,
            Subtype.MISSING_METADATA,
        }
    ),
    Verdict.ANOMALY: frozenset({Subtype.DIMENSION_ERROR}),
}


class ContradictionType(StrEnum):
    NUMERIC = "numeric"
    UNITS = "units"
    DATES = "dates"
    TERMINOLOGY = "terminology"
    REFERENCE = "reference"
    MODALITY = "modality"


class Severity(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class RuleId(StrEnum):
    ACTIVE_EDITION = "active_edition"
    EXPLICIT_SUPERSEDE = "explicit_supersede"
    SPECIAL_SCOPE = "special_scope"
    HIERARCHY = "hierarchy"
    EXPLICIT_LINK = "explicit_link"
    EXPERT = "expert"
    NEWER_VERSION = "newer_version"


class DecisionAction(StrEnum):
    ACCEPT = "accept"
    REJECT = "reject"
    EDIT = "edit"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class LlmMode(StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"
    OFF = "off"


class LlmTask(StrEnum):
    EXTRACTION_ASSIST = "extraction_assist"
    SAME_SUBJECT = "same_subject"
    DEFINITION_EQUIVALENCE = "definition_equivalence"
    EXPLANATION = "explanation"
    HELP_ANSWER = "help_answer"


class HelpSource(StrEnum):
    LLM = "llm"
    FAQ = "faq"
    RUN = "run"
    NONE = "none"


class Stage(StrEnum):
    PARSE = "parse"
    EXTRACT = "extract"
    PAIR = "pair"
    CHECK = "check"
    RESOLVE = "resolve"
    EXPLAIN = "explain"
    EXPORT = "export"


class TraceOutcome(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    INFO = "info"
