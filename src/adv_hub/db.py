from __future__ import annotations

from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "db" / "migrations"


def connect(url: str) -> psycopg.Connection:
    return psycopg.connect(url)


def migrate(conn: psycopg.Connection, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Applica in ordine i file .sql non ancora eseguiti. Restituisce i nomi applicati."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS public.schema_migrations ("
        " name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    done = {r[0] for r in conn.execute("SELECT name FROM public.schema_migrations")}
    applied = []
    for path in sorted(migrations_dir.glob("*.sql")):
        if path.name in done:
            continue
        with conn.transaction():
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO public.schema_migrations (name) VALUES (%s)", (path.name,))
        applied.append(path.name)
    conn.commit()
    return applied


def start_run(conn, platform: str, account_id: str, date_from, date_to) -> int:
    row = conn.execute(
        "INSERT INTO raw.sync_runs (platform, account_id, date_from, date_to)"
        " VALUES (%s, %s, %s, %s) RETURNING id",
        (platform, account_id, date_from, date_to),
    ).fetchone()
    conn.commit()
    return row[0]


def finish_run(conn, run_id: int, rows: int, error: str | None = None) -> None:
    conn.execute(
        "UPDATE raw.sync_runs SET finished_at = now(), status = %s, rows_loaded = %s, error = %s"
        " WHERE id = %s",
        ("error" if error else "ok", rows, error, run_id),
    )
    conn.commit()


def upsert_meta_account(conn, account_id: str, payload: dict) -> None:
    conn.execute(
        "INSERT INTO raw.meta_accounts (account_id, payload, fetched_at) VALUES (%s, %s, now())"
        " ON CONFLICT (account_id) DO UPDATE SET payload = EXCLUDED.payload, fetched_at = now()",
        (account_id, Jsonb(payload)),
    )


def replace_meta_insights(conn, account_id: str, date_from, date_to, rows: list[dict]) -> int:
    """Sostituisce i dati del periodo: Meta può correggere i giorni passati,
    e un annuncio senza dati in un giorno non deve restare con valori vecchi."""
    with conn.transaction():
        conn.execute(
            "DELETE FROM raw.meta_insights_daily WHERE account_id = %s AND date BETWEEN %s AND %s",
            (account_id, date_from, date_to),
        )
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO raw.meta_insights_daily (account_id, date, ad_id, payload)"
                " VALUES (%s, %s, %s, %s)"
                " ON CONFLICT (account_id, date, ad_id) DO UPDATE"
                " SET payload = EXCLUDED.payload, fetched_at = now()",
                [(account_id, r["date_start"], r["ad_id"], Jsonb(r)) for r in rows],
            )
    return len(rows)
