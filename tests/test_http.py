from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from unittest.mock import Mock, call

import pytest
from requests import ConnectionError, HTTPError, RequestException

from us_credit_market_client import _http


@pytest.fixture
def clock_wait(monkeypatch):
    current = 0.0

    def advance(seconds):
        nonlocal current
        current += seconds

    wait = Mock(side_effect=advance)
    monkeypatch.setattr(_http, "_next_request_at", 0.0)
    monkeypatch.setattr(_http, "monotonic", lambda: current)
    monkeypatch.setattr(_http, "sleep", wait)
    return wait


def test_retries_429_using_delay_seconds_and_http_date(monkeypatch, clock_wait):
    now = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)
    retry_at = format_datetime(now + timedelta(seconds=3), usegmt=True)
    responses = [
        Mock(status_code=429, headers={"Retry-After": "2"}),
        Mock(status_code=429, headers={"Retry-After": retry_at}),
        Mock(status_code=200),
    ]
    responses[-1].json.return_value = {"dataset": "synthetic"}
    get = Mock(side_effect=responses)
    monkeypatch.setattr(_http, "datetime", Mock(now=Mock(return_value=now)))
    monkeypatch.setattr(_http._session, "get", get)

    assert _http.get_json("https://example.test") == {"dataset": "synthetic"}
    assert get.call_args_list == [call("https://example.test", timeout=10)] * 3
    assert clock_wait.call_args_list == [call(2), call(3)]
    responses[0].json.assert_not_called()
    responses[1].json.assert_not_called()


def test_raises_after_two_retries_without_waiting_again(monkeypatch, clock_wait):
    response = Mock(status_code=429, headers={"Retry-After": "invalid"})
    response.raise_for_status.side_effect = HTTPError("429 Too Many Requests")
    get = Mock(return_value=response)
    monkeypatch.setattr(_http._session, "get", get)

    with pytest.raises(HTTPError, match="429"):
        _http.get_json("https://example.test")

    assert get.call_count == 3
    assert clock_wait.call_args_list == [call(0.5), call(1.0)]
    response.json.assert_not_called()


def test_spaces_requests_and_zero_delay_retry(monkeypatch, clock_wait):
    started = []

    def get(*args, **kwargs):
        started.append(_http.monotonic())
        if len(started) == 2:
            return Mock(status_code=429, headers={"Retry-After": "0"})
        return Mock(status_code=200)

    monkeypatch.setattr(_http._session, "get", get)
    for _ in range(3):
        _http.get_json("https://example.test")

    assert started == [0.0, 0.5, 1.0, 1.5]


def test_api_key_is_sent_only_to_quotelinks(monkeypatch, clock_wait):
    monkeypatch.setenv("QUOTELINKS_API_KEY", "synthetic+key")
    get = Mock(return_value=Mock(status_code=200))
    monkeypatch.setattr(_http._session, "get", get)
    source = "https://api.quotelinks.com/v1/credit/"
    other = "https://api.quotelinks.com.example.test/v1/credit/"

    _http.get_json(source)
    _http.get_json(other)

    assert get.call_args_list == [
        call(source, timeout=10, params={"api_token": "synthetic+key"}, allow_redirects=False),
        call(other, timeout=10),
    ]


def test_authenticated_errors_omit_the_key(monkeypatch, clock_wait):
    key = "synthetic+key"
    monkeypatch.setenv("QUOTELINKS_API_KEY", key)
    response = Mock(status_code=401)
    response.raise_for_status.side_effect = HTTPError(f"401, api_token={key}")
    get = Mock(side_effect=[response, ConnectionError(f"Failed at api_token={key}")])
    monkeypatch.setattr(_http._session, "get", get)
    url = "https://api.quotelinks.com/v1/credit/"

    with pytest.raises(HTTPError, match="HTTP 401") as http_error:
        _http.get_json(url)
    with pytest.raises(RequestException, match="ConnectionError") as connection_error:
        _http.get_json(url)

    assert key not in str(http_error.value)
    assert key not in str(connection_error.value)


def test_caches_successful_anonymous_response_only(monkeypatch, tmp_path, clock_wait):
    monkeypatch.delenv("QUOTELINKS_API_KEY", raising=False)
    monkeypatch.setenv("QUOTELINKS_CACHE_DIR", str(tmp_path))
    missing = Mock(status_code=404)
    missing.raise_for_status.side_effect = HTTPError("404")
    success = Mock(status_code=200)
    success.json.return_value = {"dataset": "synthetic"}
    get = Mock(side_effect=[missing, success])
    monkeypatch.setattr(_http._session, "get", get)
    url = "https://api.quotelinks.com/v1/credit/"

    with pytest.raises(HTTPError, match="404"):
        _http.get_json(url)
    assert not list(tmp_path.iterdir())
    assert _http.get_json(url) == {"dataset": "synthetic"}
    assert _http.get_json(url) == {"dataset": "synthetic"}
    assert get.call_count == 2
    assert [path.suffix for path in tmp_path.iterdir()] == [".json"]
