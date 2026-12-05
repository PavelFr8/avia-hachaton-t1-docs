"""Printed Russian dates in headers and references."""

from datetime import date, datetime
import re

MONTHS = (
    "января февраля марта апреля мая июня июля августа сентября октября "
    "ноября декабря"
).split()
MONTH = "(?:" + "|".join(MONTHS) + ")"
DATE = rf"(?:\d{{1,2}}\.\d{{1,2}}\.\d{{4}}|\d{{1,2}}\s+{MONTH}\s+\d{{4}})"


def written_date(text):
    match = re.fullmatch(rf"(\d{{1,2}})\s+({MONTH})\s+(\d{{4}})", text, re.I)
    if not match:
        return None
    try:
        return date(
            int(match[3]), MONTHS.index(match[2].lower()) + 1, int(match[1])
        )
    except ValueError:
        return None


def source_date(raw):
    """Read the printed Russian, dotted or ISO date."""
    fmt = "%d.%m.%Y" if "." in raw else "%Y-%m-%d"
    try:
        return datetime.strptime(raw, fmt).date()
    except ValueError:
        return written_date(raw)
