"""Printed Russian dates in headers and references."""

from datetime import date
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
