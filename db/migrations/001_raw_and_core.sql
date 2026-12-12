-- Tabelle grezze: una per piattaforma, con il JSON così come arriva dalle API.
-- Si possono sempre ricaricare; il modello unificato si ricalcola da qui.
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS core;

CREATE TABLE IF NOT EXISTS raw.sync_runs (
    id            bigserial PRIMARY KEY,
    platform      text        NOT NULL,
    account_id    text        NOT NULL,
    date_from     date        NOT NULL,
    date_to       date        NOT NULL,
    started_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz,
    status        text        NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'ok', 'error')),
    rows_loaded   integer     NOT NULL DEFAULT 0,
    error         text
);

-- Meta Ads: anagrafica dell'account (nome, valuta, fuso orario)
CREATE TABLE IF NOT EXISTS raw.meta_accounts (
    account_id  text        PRIMARY KEY,          -- senza prefisso act_
    payload     jsonb       NOT NULL,
    fetched_at  timestamptz NOT NULL DEFAULT now()
);

-- Meta Ads: insights giornalieri a livello di annuncio
CREATE TABLE IF NOT EXISTS raw.meta_insights_daily (
    account_id  text        NOT NULL,
    date        date        NOT NULL,
    ad_id       text        NOT NULL,
    payload     jsonb       NOT NULL,
    fetched_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (account_id, date, ad_id)
);
CREATE INDEX IF NOT EXISTS meta_insights_daily_date_idx ON raw.meta_insights_daily (date);

-- Cambi giornalieri: 1 unità di "currency" = eur_rate EUR
CREATE TABLE IF NOT EXISTS core.fx_rates (
    date      date    NOT NULL,
    currency  text    NOT NULL,
    eur_rate  numeric NOT NULL,
    PRIMARY KEY (date, currency)
);

-- Quali azioni Meta contano come "acquisto": si usa la prima presente in ordine di priorità,
-- per non contare due volte lo stesso acquisto (omni_purchase include già purchase).
CREATE TABLE IF NOT EXISTS core.meta_purchase_action_types (
    action_type text    PRIMARY KEY,
    priority    integer NOT NULL
);
INSERT INTO core.meta_purchase_action_types (action_type, priority) VALUES
    ('omni_purchase', 1),
    ('purchase', 2),
    ('offsite_conversion.fb_pixel_purchase', 3)
ON CONFLICT (action_type) DO NOTHING;
