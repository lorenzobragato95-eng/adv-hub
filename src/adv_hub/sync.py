from __future__ import annotations

from datetime import date

from adv_hub import db
from adv_hub.connectors.meta import MetaClient


def sync_meta(conn, client: MetaClient, account_ids: list[str], since: date, until: date) -> dict[str, int]:
    """Scarica anagrafica e insights per ogni account e li salva nelle tabelle grezze.
    Un errore su un account viene registrato e non blocca gli altri."""
    results: dict[str, int] = {}
    errors: list[str] = []
    for account_id in account_ids:
        run_id = db.start_run(conn, "meta", account_id, since, until)
        try:
            db.upsert_meta_account(conn, account_id, client.account(account_id))
            rows = client.daily_ad_insights(account_id, since, until)
            n = db.replace_meta_insights(conn, account_id, since, until, rows)
            conn.commit()
            db.finish_run(conn, run_id, n)
            results[account_id] = n
        except Exception as exc:  # noqa: BLE001 - registriamo qualsiasi errore nel log dei caricamenti
            conn.rollback()
            db.finish_run(conn, run_id, 0, error=str(exc)[:2000])
            errors.append(f"act_{account_id}: {exc}")
    if errors:
        raise RuntimeError("Caricamento Meta non riuscito per: " + "; ".join(errors))
    return results
