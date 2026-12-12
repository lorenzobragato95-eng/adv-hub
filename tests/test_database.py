"""Test sul database reale. Richiede TEST_DATABASE_URL (un database vuoto di prova)."""
import os
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from adv_hub import db
from adv_hub.sync import sync_meta

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL non impostata")


@pytest.fixture
def conn():
    with psycopg.connect(URL) as c:
        c.execute("DROP SCHEMA IF EXISTS raw, core, unified CASCADE")
        c.execute("DROP TABLE IF EXISTS public.schema_migrations")
        c.commit()
        db.migrate(c)
        yield c


def insight(ad_id, day, spend, actions=None, values=None):
    return {
        "date_start": day, "date_stop": day, "account_id": "111",
        "campaign_id": "c1", "campaign_name": "Saldi", "objective": "OUTCOME_SALES",
        "adset_id": "s1", "adset_name": "Italia 25-44", "ad_id": ad_id, "ad_name": f"Annuncio {ad_id}",
        "spend": spend, "impressions": "1000", "clicks": "20", "inline_link_clicks": "15",
        "actions": actions or [], "action_values": values or [],
    }


class FakeClient:
    def __init__(self, rows, currency="EUR"):
        self.rows, self.currency = rows, currency

    def account(self, account_id):
        return {"account_id": account_id, "name": "Negozio", "currency": self.currency,
                "timezone_name": "Europe/Rome"}

    def daily_ad_insights(self, account_id, since, until):
        return self.rows


def test_migrations_are_idempotent(conn):
    assert db.migrate(conn) == []


def test_fact_daily_counts_purchase_once(conn):
    rows = [insight("a1", "2026-12-01", "50.00",
                    actions=[{"action_type": "purchase", "value": "3"},
                             {"action_type": "omni_purchase", "value": "4"},
                             {"action_type": "link_click", "value": "15"}],
                    values=[{"action_type": "purchase", "value": "90"},
                            {"action_type": "omni_purchase", "value": "120"}])]
    sync_meta(conn, FakeClient(rows), ["111"], date(2026, 12, 1), date(2026, 12, 1))
    r = conn.execute("SELECT spend, conversions, conversion_value, spend_eur, currency"
                     " FROM unified.fact_daily").fetchone()
    assert r == (Decimal("50.00"), Decimal("4"), Decimal("120"), Decimal("50.00"), "EUR")
    n = conn.execute("SELECT count(*) FROM unified.fact_conversions").fetchone()[0]
    assert n == 3


def test_resync_replaces_period(conn):
    sync_meta(conn, FakeClient([insight("a1", "2026-12-01", "10"), insight("a2", "2026-12-01", "5")]),
              ["111"], date(2026, 12, 1), date(2026, 12, 1))
    sync_meta(conn, FakeClient([insight("a1", "2026-12-01", "12")]),
              ["111"], date(2026, 12, 1), date(2026, 12, 1))
    rows = conn.execute("SELECT ad_id, spend FROM unified.fact_daily ORDER BY ad_id").fetchall()
    assert rows == [("a1", Decimal("12"))]
    runs = conn.execute("SELECT status, rows_loaded FROM raw.sync_runs ORDER BY id").fetchall()
    assert runs == [("ok", 2), ("ok", 1)]


def test_currency_conversion_uses_latest_rate(conn):
    conn.execute("INSERT INTO core.fx_rates VALUES ('2026-11-30', 'USD', 0.9)")
    conn.commit()
    sync_meta(conn, FakeClient([insight("a1", "2026-12-01", "100")], currency="USD"),
              ["111"], date(2026, 12, 1), date(2026, 12, 1))
    spend_eur = conn.execute("SELECT spend_eur FROM unified.fact_daily").fetchone()[0]
    assert spend_eur == Decimal("90.0")


def test_failed_account_is_logged(conn):
    class Broken(FakeClient):
        def daily_ad_insights(self, *a):
            raise RuntimeError("token scaduto")

    with pytest.raises(RuntimeError):
        sync_meta(conn, Broken([]), ["111"], date(2026, 12, 1), date(2026, 12, 1))
    status, err = conn.execute("SELECT status, error FROM raw.sync_runs").fetchone()
    assert status == "error" and "token scaduto" in err
