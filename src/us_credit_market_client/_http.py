"""Shared HTTP transport for the Quotelinks access functions."""

from contextlib import suppress
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
from os import getenv
from pathlib import Path
from threading import Lock
from time import monotonic, sleep, time
from typing import Any

import requests

from ._storage import write_bytes_atomically


_session = requests.Session()
_session_lock = Lock()
_next_request_at = 0.0
_cache_ttl_seconds = 3600


def _cache_path(url: str) -> Path:
    directory = Path(getenv("QUOTELINKS_CACHE_DIR", ".quotelinks-cache")).expanduser()
    filename = sha256(url.encode("utf-8")).hexdigest() + ".json"
    return directory / filename


def _read_cached_json(path: Path) -> dict[str, Any] | None:
    try:
        age = time() - path.stat().st_mtime
        if not 0 <= age < _cache_ttl_seconds:
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _request_once(url: str, api_key: str) -> requests.Response:
    """Space outbound requests from this process by at least half a second."""
    global _next_request_at

    with _session_lock:
        delay = _next_request_at - monotonic()
        if delay > 0:
            sleep(delay)
        _next_request_at = monotonic() + 0.5
        if not api_key:
            return _session.get(url, timeout=10)
        try:
            return _session.get(
                url, timeout=10, params={"api_token": api_key}, allow_redirects=False
            )
        except requests.RequestException as error:
            raise requests.RequestException(
                f"Quotelinks request failed ({type(error).__name__})"
            ) from None


def _retry_delay(retry_after: str | None, fallback: float) -> float:
    if retry_after is None:
        return fallback
    value = retry_after.strip()
    if value.isascii() and value.isdecimal():
        return float(value)
    try:
        retry_at = parsedate_to_datetime(value)
    except ValueError:
        return fallback
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=UTC)
    return max(0.0, (retry_at - datetime.now(UTC)).total_seconds())


def get_json(url: str) -> dict[str, Any]:
    """Fetch a JSON object, retrying a rate-limited response at most twice."""
    api_key = ""
    cache_path = None
    if url.startswith("https://api.quotelinks.com/"):
        api_key = getenv("QUOTELINKS_API_KEY", "").strip()
        if not api_key:
            cache_path = _cache_path(url)
            cached = _read_cached_json(cache_path)
            if cached is not None:
                return cached
    for attempt in range(3):
        response = _request_once(url, api_key)
        if response.status_code != 429 or attempt == 2:
            break
        fallback = 0.5 * (attempt + 1)
        sleep(_retry_delay(response.headers.get("Retry-After"), fallback))
    if api_key and response.status_code >= 300:
        raise requests.HTTPError(f"Quotelinks returned HTTP {response.status_code}")
    response.raise_for_status()
    payload = response.json()
    if cache_path is not None and isinstance(payload, dict):
        with suppress(OSError):
            write_bytes_atomically(cache_path, json.dumps(payload).encode("utf-8"))
    return payload
