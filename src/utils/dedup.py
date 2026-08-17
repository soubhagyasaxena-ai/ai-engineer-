
import hashlib
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode

# Tracking params that don't change what page it is -- strip before hashing
# so ?utm_source=twitter and no query string collide to the same record.
_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "ref", "fbclid", "gclid", "source",
}


def canonicalize_url(url: str) -> str:
    """Normalize a URL so equivalent URLs produce identical strings."""
    parsed = urlparse(url.strip().lower())
    netloc = parsed.netloc[4:] if parsed.netloc.startswith("www.") else parsed.netloc
    path = parsed.path.rstrip("/") or "/"
    kept_qs = [(k, v) for k, v in parse_qsl(parsed.query) if k not in _TRACKING_PARAMS]
    query = urlencode(sorted(kept_qs))
    return urlunparse((parsed.scheme or "https", netloc, path, "", query, ""))


def url_hash(url: str) -> str:
    """Stable content-addressed id for a source URL. This is what workers
    check against storage before inserting -- 'ABC already exists -> SKIP'."""
    return hashlib.sha256(canonicalize_url(url).encode("utf-8")).hexdigest()
