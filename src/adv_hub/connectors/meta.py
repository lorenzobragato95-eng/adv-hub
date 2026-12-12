"""Connettore Meta Ads: legge gli Insights giornalieri a livello di annuncio
tramite la Marketing API (Graph API) e li restituisce come dizionari JSON."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable, Iterator

import httpx

GRAPH_URL = "https://graph.facebook.com"

INSIGHTS_FIELDS = [
    "date_start",
    "date_stop",
    "account_id",
    "account_currency",
    "campaign_id",
    "campaign_name",
    "objective",
    "adset_id",
    "adset_name",
    "ad_id",
    "ad_name",
    "spend",
    "impressions",
    "reach",
    "frequency",
    "clicks",
    "inline_link_clicks",
    "actions",
    "action_values",
    "video_play_actions",
]

ACCOUNT_FIELDS = ["account_id", "name", "currency", "timezone_name", "account_status"]

# Codici di errore Meta legati a limiti di chiamate o problemi temporanei
RATE_LIMIT_CODES = {4, 17, 32, 613, 80000, 80003, 80004, 80014}
TRANSIENT_CODES = {1, 2}

MAX_DAYS_PER_REQUEST = 7


class MetaApiError(RuntimeError):
    def __init__(self, status: int, error: dict):
        self.status = status
        self.error = error
        self.code = error.get("code")
        super().__init__(f"Meta API {status}: [{self.code}] {error.get('message', error)}")

    @property
    def retryable(self) -> bool:
        return (
            self.status >= 500
            or self.code in RATE_LIMIT_CODES
            or self.code in TRANSIENT_CODES
            or bool(self.error.get("is_transient"))
        )

    @property
    def too_much_data(self) -> bool:
        msg = str(self.error.get("message", "")).lower()
        return "reduce the amount of data" in msg


@dataclass
class MetaClient:
    access_token: str
    api_version: str = "v25.0"
    http: httpx.Client = field(default_factory=lambda: httpx.Client(timeout=60))
    max_retries: int = 5
    sleep: Callable[[float], None] = time.sleep

    def _get(self, url: str, params: dict | None = None) -> dict:
        # Senza params l'URL è già completo (link "next" della paginazione):
        # passare params a httpx sostituirebbe la query string e perderebbe il cursore.
        if params is not None:
            params = {**params, "access_token": self.access_token}
        for attempt in range(self.max_retries + 1):
            try:
                resp = self.http.get(url, params=params)
            except httpx.TransportError:
                if attempt == self.max_retries:
                    raise
                self.sleep(min(2 ** attempt * 5, 300))
                continue
            body = resp.json() if resp.content else {}
            if resp.status_code == 200 and "error" not in body:
                return body
            err = MetaApiError(resp.status_code, body.get("error", {"message": resp.text}))
            if not err.retryable or attempt == self.max_retries:
                raise err
            # I limiti di Meta si azzerano in genere entro qualche minuto
            wait = 60 * (attempt + 1) if err.code in RATE_LIMIT_CODES else 2 ** attempt * 5
            self.sleep(min(wait, 300))
        raise AssertionError("non raggiungibile")

    def _paginate(self, url: str, params: dict) -> Iterator[dict]:
        body = self._get(url, params)
        while True:
            yield from body.get("data", [])
            nxt = body.get("paging", {}).get("next")
            if not nxt:
                return
            # L'URL "next" contiene già tutti i parametri, token compreso
            body = self._get(nxt)

    def account(self, account_id: str) -> dict:
        url = f"{GRAPH_URL}/{self.api_version}/act_{account_id}"
        return self._get(url, {"fields": ",".join(ACCOUNT_FIELDS)})

    def daily_ad_insights(self, account_id: str, since: date, until: date) -> list[dict]:
        """Insights giornalieri per annuncio tra since e until (inclusi)."""
        rows: list[dict] = []
        for start, end in date_chunks(since, until, MAX_DAYS_PER_REQUEST):
            rows.extend(self._insights_range(account_id, start, end))
        return rows

    def _insights_range(self, account_id: str, since: date, until: date) -> list[dict]:
        url = f"{GRAPH_URL}/{self.api_version}/act_{account_id}/insights"
        params = {
            "level": "ad",
            "time_increment": 1,
            "time_range": f'{{"since":"{since.isoformat()}","until":"{until.isoformat()}"}}',
            "fields": ",".join(INSIGHTS_FIELDS),
            "limit": 500,
        }
        try:
            return list(self._paginate(url, params))
        except MetaApiError as err:
            # Troppi dati in una richiesta: si divide il periodo a metà
            if err.too_much_data and since < until:
                mid = since + (until - since) // 2
                return self._insights_range(account_id, since, mid) + self._insights_range(
                    account_id, mid + timedelta(days=1), until
                )
            raise


def date_chunks(since: date, until: date, days: int) -> Iterator[tuple[date, date]]:
    if since > until:
        raise ValueError("La data di inizio è successiva alla data di fine")
    start = since
    while start <= until:
        end = min(start + timedelta(days=days - 1), until)
        yield start, end
        start = end + timedelta(days=1)
