from __future__ import annotations

import argparse
from datetime import date, timedelta

from adv_hub import config, db
from adv_hub.connectors.meta import MetaClient
from adv_hub.sync import sync_meta


def _parse_args(argv=None):
    p = argparse.ArgumentParser(prog="adv-hub", description="Piattaforma ADV unificata")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("migrate", help="Crea o aggiorna le tabelle del database")

    s = sub.add_parser("sync", help="Scarica i dati di una piattaforma")
    s.add_argument("platform", choices=["meta"])
    s.add_argument("--days", type=int, default=3,
                   help="Giorni da rileggere, fino a ieri compreso (default 3)")
    s.add_argument("--since", type=date.fromisoformat, help="Data di inizio AAAA-MM-GG")
    s.add_argument("--until", type=date.fromisoformat, help="Data di fine AAAA-MM-GG (default: oggi)")
    return p.parse_args(argv)


def resolve_range(days: int, since: date | None, until: date | None, today: date | None = None):
    today = today or date.today()
    until = until or today
    since = since or (until - timedelta(days=days - 1))
    return since, until


def main(argv=None) -> int:
    args = _parse_args(argv)
    with db.connect(config.database_url()) as conn:
        if args.command == "migrate":
            applied = db.migrate(conn)
            print("Migrazioni applicate: " + (", ".join(applied) if applied else "nessuna, database aggiornato"))
            return 0
        if args.command == "sync" and args.platform == "meta":
            cfg = config.meta_config()
            since, until = resolve_range(args.days, args.since, args.until)
            client = MetaClient(cfg.access_token, cfg.api_version)
            results = sync_meta(conn, client, cfg.ad_account_ids, since, until)
            for acc, n in results.items():
                print(f"Meta act_{acc}: {n} righe dal {since} al {until}")
            return 0
    return 1
