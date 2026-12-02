import requests


def test_arxiv_retry_wait_respects_retry_after_header():
    from scripts.sync import _arxiv_retry_wait

    response = requests.Response()
    response.status_code = 429
    response.headers["Retry-After"] = "17"
    error = requests.HTTPError("rate limited", response=response)

    assert _arxiv_retry_wait(error, 0) == 17


def test_arxiv_retry_wait_uses_longer_backoff_for_429(monkeypatch):
    from scripts.sync import _arxiv_retry_wait

    monkeypatch.setenv("ARXIV_429_BACKOFF_SECONDS", "12")
    response = requests.Response()
    response.status_code = 429
    error = requests.HTTPError("rate limited", response=response)

    assert _arxiv_retry_wait(error, 1) == 24


def test_arxiv_retry_wait_respects_http_date(monkeypatch):
    from datetime import datetime, timezone
    from scripts import sync

    class Clock:
        @staticmethod
        def now(tz):
            return datetime(2026, 12, 3, 0, 0, 0, tzinfo=timezone.utc)

    monkeypatch.setattr(sync, "datetime", Clock)
    response = requests.Response()
    response.status_code = 503
    response.headers["Retry-After"] = "Thu, 03 Dec 2026 00:01:30 GMT"
    assert sync._arxiv_retry_wait(requests.HTTPError(response=response), 0) == 90


def test_arxiv_fetch_by_id_waits_for_rate_limit_before_retry(monkeypatch):
    from scripts import sync

    calls, waits = [], []
    def get(*args, **kwargs):
        calls.append(kwargs)
        response = requests.Response()
        response.status_code = 429 if len(calls) == 1 else 200
        response.headers["Retry-After"] = "17"
        response._content = b"<feed><entry><title>Recovered paper</title><summary>Test</summary></entry></feed>"
        return response
    monkeypatch.setattr(sync.requests, "get", get)
    monkeypatch.setattr(sync.time, "sleep", waits.append)
    result = sync.fetch_arxiv_by_id("2601.00001")
    assert result["title"] == "Recovered paper"
    assert len(calls) == 2
    assert waits == [17]


def test_arxiv_search_spaces_keyword_batches(monkeypatch):
    from scripts import sync

    events = []
    def get(*args, **kwargs):
        events.append("request")
        response = requests.Response()
        response.status_code = 200
        response._content = b"<feed></feed>"
        return response
    monkeypatch.setattr(sync.requests, "get", get)
    monkeypatch.setattr(sync.time, "sleep", events.append)
    assert sync.search_arxiv([f"keyword-{i}" for i in range(11)], []) == []
    assert events == ["request", 3, "request", 3]
