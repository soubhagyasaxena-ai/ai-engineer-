
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from bs4 import BeautifulSoup
from dateutil import parser as dateutil_parser

_RELATIVE_RE = re.compile(
    r"(\d+)\s*(second|minute|hour|day|week)s?\s+ago", re.IGNORECASE
)

_UNIT_TO_DELTA = {
    "second": lambda n: timedelta(seconds=n),
    "minute": lambda n: timedelta(minutes=n),
    "hour": lambda n: timedelta(hours=n),
    "day": lambda n: timedelta(days=n),
    "week": lambda n: timedelta(weeks=n),
}


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_relative(text: str, now: Optional[datetime] = None) -> Optional[datetime]:
    """'2 hours ago' -> now - 2h. Returns None if no relative pattern matches."""
    now = now or datetime.now(timezone.utc)
    match = _RELATIVE_RE.search(text)
    if not match:
        return None
    amount, unit = int(match.group(1)), match.group(2).lower()
    return now - _UNIT_TO_DELTA[unit](amount)


def extract_date_from_html(html: str) -> Optional[str]:
    """Pull a raw date string out of HTML via the metadata waterfall:
    <meta property=article:published_time> -> <meta name=date> -> JSON-LD
    datePublished -> <time datetime=...>. Returns the raw string, unparsed."""
    soup = BeautifulSoup(html, "html.parser")

    for attrs in (
        {"property": "article:published_time"},
        {"name": "date"},
        {"name": "publish-date"},
        {"property": "og:updated_time"},
    ):
        tag = soup.find("meta", attrs=attrs)
        if tag and tag.get("content"):
            return tag["content"]

    for script in soup.find_all("script", {"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "{}")
        except (json.JSONDecodeError, TypeError):
            continue
        candidates = data if isinstance(data, list) else [data]
        for item in candidates:
            if not isinstance(item, dict):
                continue
            for key in ("datePublished", "dateCreated", "uploadDate"):
                if item.get(key):
                    return item[key]

    time_tag = soup.find("time")
    if time_tag and (time_tag.get("datetime") or time_tag.text.strip()):
        return time_tag.get("datetime") or time_tag.text.strip()

    return None


def normalize_date(raw: Optional[str], now: Optional[datetime] = None) -> Optional[datetime]:
    """Best-effort: raw date string (absolute, relative, or ISO) -> aware datetime."""
    if not raw or not raw.strip():
        return None
    now = now or datetime.now(timezone.utc)
    raw = raw.strip()

    relative = parse_relative(raw, now)
    if relative:
        return relative

    try:
        return _as_utc(dateutil_parser.parse(raw))
    except (ValueError, OverflowError, dateutil_parser.ParserError):
        return None


def is_fresh(dt: datetime, now: Optional[datetime] = None, hours: int = 24) -> bool:
    """The Phase II gate: reject anything older than `hours`."""
    now = now or datetime.now(timezone.utc)
    return (now - _as_utc(dt)) <= timedelta(hours=hours)
