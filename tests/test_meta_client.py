from datetime import date

import httpx
import pytest

from adv_hub.connectors.meta import MetaApiError, MetaClient, date_chunks


def make_client(handler, **kw):
    return MetaClient("TOKEN", "v25.0", http=httpx.Client(transport=httpx.MockTransport(handler)),
                      sleep=lambda s: None, **kw)


def test_date_chunks_splits_in_blocks():
    chunks = list(date_chunks(date(2026, 1, 1), date(2026, 1, 16), 7))
    assert chunks == [
        (date(2026, 1, 1), date(2026, 1, 7)),
        (date(2026, 1, 8), date(2026, 1, 14)),
        (date(2026, 1, 15), date(2026, 1, 16)),
    ]


def test_pagination_follows_next_link():
    def handler(request):
        if "after=abc" in str(request.url):
            return httpx.Response(200, json={"data": [{"ad_id": "2"}]})
        assert request.url.params["level"] == "ad"
        assert request.url.params["access_token"] == "TOKEN"
        return httpx.Response(200, json={
            "data": [{"ad_id": "1"}],
            "paging": {"next": "https://graph.facebook.com/v25.0/act_1/insights?after=abc&access_token=TOKEN"},
        })

    rows = make_client(handler).daily_ad_insights("1", date(2026, 1, 1), date(2026, 1, 2))
    assert [r["ad_id"] for r in rows] == ["1", "2"]


def test_retries_on_rate_limit_then_succeeds():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(400, json={"error": {"code": 17, "message": "User request limit reached"}})
        return httpx.Response(200, json={"data": [{"ad_id": "1"}]})

    rows = make_client(handler).daily_ad_insights("1", date(2026, 1, 1), date(2026, 1, 1))
    assert len(rows) == 1 and calls["n"] == 3


def test_permission_error_is_not_retried():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(400, json={"error": {"code": 200, "message": "Permissions error"}})

    with pytest.raises(MetaApiError):
        make_client(handler).account("1")
    assert calls["n"] == 1


def test_too_much_data_splits_range():
    seen = []

    def handler(request):
        tr = request.url.params["time_range"]
        seen.append(tr)
        if '"since":"2026-01-01","until":"2026-01-04"' in tr:
            return httpx.Response(500, json={"error": {"code": 1, "message": "Please reduce the amount of data you're asking for, then retry your request"}})
        return httpx.Response(200, json={"data": [{"ad_id": tr}]})

    rows = make_client(handler, max_retries=0).daily_ad_insights("1", date(2026, 1, 1), date(2026, 1, 4))
    assert len(rows) == 2
    assert any('"until":"2026-01-02"' in s for s in seen)
    assert any('"since":"2026-01-03"' in s for s in seen)
