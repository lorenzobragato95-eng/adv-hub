-- Modello unificato: stesse colonne per tutte le piattaforme.
-- Per ora contiene solo Meta; Google, TikTok e Amazon si aggiungeranno con UNION ALL.
CREATE SCHEMA IF NOT EXISTS unified;

-- Valore EUR: se manca il cambio del giorno si usa l'ultimo disponibile; EUR vale 1.
CREATE OR REPLACE FUNCTION core.to_eur(amount numeric, cur text, d date)
RETURNS numeric LANGUAGE sql STABLE AS $$
    SELECT CASE
        WHEN amount IS NULL THEN NULL
        WHEN cur = 'EUR' THEN amount
        ELSE amount * (SELECT eur_rate FROM core.fx_rates
                       WHERE currency = cur AND date <= d
                       ORDER BY date DESC LIMIT 1)
    END
$$;

CREATE OR REPLACE VIEW unified.dim_account AS
SELECT
    'meta'::text                          AS platform,
    a.account_id                          AS account_id,
    a.payload->>'name'                    AS account_name,
    a.payload->>'currency'                AS currency,
    a.payload->>'timezone_name'           AS timezone
FROM raw.meta_accounts a;

CREATE OR REPLACE VIEW unified.dim_campaign AS
SELECT DISTINCT ON (i.payload->>'campaign_id')
    'meta'::text                          AS platform,
    i.account_id,
    i.payload->>'campaign_id'             AS campaign_id,
    i.payload->>'campaign_name'           AS campaign_name,
    i.payload->>'objective'               AS objective
FROM raw.meta_insights_daily i
ORDER BY i.payload->>'campaign_id', i.date DESC;

CREATE OR REPLACE VIEW unified.dim_group AS
SELECT DISTINCT ON (i.payload->>'adset_id')
    'meta'::text                          AS platform,
    i.account_id,
    i.payload->>'campaign_id'             AS campaign_id,
    i.payload->>'adset_id'                AS group_id,
    i.payload->>'adset_name'              AS group_name
FROM raw.meta_insights_daily i
ORDER BY i.payload->>'adset_id', i.date DESC;

CREATE OR REPLACE VIEW unified.dim_ad AS
SELECT DISTINCT ON (i.ad_id)
    'meta'::text                          AS platform,
    i.account_id,
    i.payload->>'campaign_id'             AS campaign_id,
    i.payload->>'adset_id'                AS group_id,
    i.ad_id,
    i.payload->>'ad_name'                 AS ad_name
FROM raw.meta_insights_daily i
ORDER BY i.ad_id, i.date DESC;

-- Tutte le conversioni per tipo, così come le riporta la piattaforma
CREATE OR REPLACE VIEW unified.fact_conversions AS
SELECT
    'meta'::text                          AS platform,
    i.date,
    i.account_id,
    i.payload->>'campaign_id'             AS campaign_id,
    i.payload->>'adset_id'                AS group_id,
    i.ad_id,
    act->>'action_type'                   AS conversion_type,
    'meta_default'::text                  AS attribution_window,
    (act->>'value')::numeric              AS conversions,
    (SELECT (v->>'value')::numeric
       FROM jsonb_array_elements(COALESCE(i.payload->'action_values', '[]'::jsonb)) v
      WHERE v->>'action_type' = act->>'action_type') AS conversion_value
FROM raw.meta_insights_daily i
CROSS JOIN LATERAL jsonb_array_elements(COALESCE(i.payload->'actions', '[]'::jsonb)) act;

-- Tabella dei fatti giornaliera: una riga per giorno, piattaforma e annuncio
CREATE OR REPLACE VIEW unified.fact_daily AS
WITH meta AS (
    SELECT
        i.date,
        i.account_id,
        i.payload->>'campaign_id'                         AS campaign_id,
        i.payload->>'adset_id'                            AS group_id,
        i.ad_id,
        COALESCE((i.payload->>'spend')::numeric, 0)       AS spend,
        COALESCE((i.payload->>'impressions')::bigint, 0)  AS impressions,
        COALESCE((i.payload->>'clicks')::bigint, 0)       AS clicks,
        COALESCE((i.payload->>'inline_link_clicks')::bigint, 0) AS link_clicks,
        p.action_type                                     AS purchase_type,
        i.payload
    FROM raw.meta_insights_daily i
    LEFT JOIN LATERAL (
        SELECT t.action_type
          FROM core.meta_purchase_action_types t
          JOIN jsonb_array_elements(COALESCE(i.payload->'actions', '[]'::jsonb)) a
            ON a->>'action_type' = t.action_type
         ORDER BY t.priority
         LIMIT 1
    ) p ON true
)
SELECT
    'meta'::text AS platform,
    m.date,
    m.account_id,
    m.campaign_id,
    m.group_id,
    m.ad_id,
    acc.currency,
    m.spend,
    m.impressions,
    m.clicks,
    m.link_clicks,
    COALESCE((SELECT (a->>'value')::numeric
                FROM jsonb_array_elements(COALESCE(m.payload->'actions', '[]'::jsonb)) a
               WHERE a->>'action_type' = m.purchase_type), 0) AS conversions,
    COALESCE((SELECT (v->>'value')::numeric
                FROM jsonb_array_elements(COALESCE(m.payload->'action_values', '[]'::jsonb)) v
               WHERE v->>'action_type' = m.purchase_type), 0) AS conversion_value,
    core.to_eur(m.spend, acc.currency, m.date) AS spend_eur,
    core.to_eur(COALESCE((SELECT (v->>'value')::numeric
                FROM jsonb_array_elements(COALESCE(m.payload->'action_values', '[]'::jsonb)) v
               WHERE v->>'action_type' = m.purchase_type), 0), acc.currency, m.date) AS conversion_value_eur
FROM meta m
LEFT JOIN unified.dim_account acc
       ON acc.platform = 'meta' AND acc.account_id = m.account_id;
