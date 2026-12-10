import re
from datetime import datetime, date, timezone, timedelta

DHAKA = timezone(timedelta(hours=6))
_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_ts(s):
    """Return an aware datetime in Dhaka time, or None if malformed."""
    if not isinstance(s, str) or not _TS.match(s):
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(DHAKA)
    except ValueError:
        return None


def parse_date(s):
    if not isinstance(s, str) or not _DATE.match(s):
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None
