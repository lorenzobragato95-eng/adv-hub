from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class MetaConfig:
    access_token: str
    ad_account_ids: list[str]
    api_version: str


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Variabile d'ambiente mancante: {name} (vedi .env.example)")
    return value


def normalize_account_id(raw: str) -> str:
    """Restituisce l'id numerico dell'account, senza prefisso act_."""
    raw = raw.strip()
    return raw[4:] if raw.startswith("act_") else raw


def database_url() -> str:
    load_dotenv()
    return _required("DATABASE_URL")


def meta_config() -> MetaConfig:
    load_dotenv()
    ids = [normalize_account_id(x) for x in _required("META_AD_ACCOUNT_IDS").split(",") if x.strip()]
    return MetaConfig(
        access_token=_required("META_ACCESS_TOKEN"),
        ad_account_ids=ids,
        api_version=os.environ.get("META_API_VERSION", "v25.0").strip() or "v25.0",
    )
