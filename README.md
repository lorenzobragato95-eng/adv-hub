# ADV Hub

Piattaforma su misura che riunisce in un unico database i dati di Meta Ads, Google Ads, TikTok Ads e Amazon Ads, per confrontare le campagne con le stesse metriche.

**Stato attuale:** database e connettore Meta Ads. Google, TikTok e Amazon arriveranno quando gli accessi API saranno approvati.

## Come funziona

1. I **connettori** scaricano i dati giornalieri a livello di annuncio dalle API.
2. Le **tabelle grezze** (`raw.*`) conservano il JSON così come arriva, una tabella per piattaforma.
3. Il **modello unificato** (`unified.*`) traduce tutto nelle stesse colonne:
   - `unified.fact_daily`: una riga per giorno, piattaforma e annuncio con spesa, impression, clic, conversioni, valore e importi in EUR
   - `unified.fact_conversions`: tutte le conversioni per tipo
   - `unified.dim_account`, `dim_campaign`, `dim_group`, `dim_ad`: anagrafiche
4. `raw.sync_runs` registra ogni caricamento, con esito ed eventuale errore.

Le metriche derivate (CTR, CPC, CPA, ROAS) si calcolano dalle metriche base, ad esempio `sum(conversion_value_eur) / nullif(sum(spend_eur), 0)` per il ROAS.

## Avvio in locale

Servono Python 3.11+ e Docker (o un PostgreSQL già disponibile, ad esempio su Supabase o Neon).

```bash
docker compose up -d                 # avvia PostgreSQL
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env                 # poi compila i valori
adv-hub migrate                      # crea le tabelle
adv-hub sync meta                    # ultimi 3 giorni
adv-hub sync meta --since 2025-01-01 --until 2026-12-11   # storico
```

## Configurare Meta Ads

1. In Meta Business Suite verifica che l'account pubblicitario sia nel tuo Business Manager.
2. Su [developers.facebook.com](https://developers.facebook.com) crea un'app di tipo **Business** e aggiungi il prodotto **Marketing API**.
3. In Impostazioni business > Utenti > **Utenti di sistema** crea un utente di sistema (ruolo amministratore), assegnagli l'app e l'account pubblicitario.
4. Genera un token per l'utente di sistema con il permesso `ads_read`.
5. Inserisci il token in `META_ACCESS_TOKEN` e gli id degli account (es. `act_1234567890`) in `META_AD_ACCOUNT_IDS`.

### Quali conversioni contano come acquisto

`core.meta_purchase_action_types` elenca i tipi di azione considerati acquisto, in ordine di priorità. Per ogni riga si usa solo il primo presente, così lo stesso acquisto non viene contato due volte (`omni_purchase` include già `purchase`). Per contare un altro tipo (ad esempio lead) basta modificare questa tabella.

### Valute

Gli importi restano nella valuta dell'account. Le colonne `*_eur` usano `core.fx_rates` (1 unità di valuta = `eur_rate` EUR, ultimo cambio disponibile alla data). Per account in EUR non serve nulla.

## Aggiornamento automatico

Programma due esecuzioni (cron, GitHub Actions o Cloud Run Jobs):

- ogni 4 ore: `adv-hub sync meta --days 3` (Meta corregge le conversioni dei giorni precedenti)
- ogni notte: `adv-hub sync meta --days 28`

## Test

```bash
pytest                                                    # test del connettore
TEST_DATABASE_URL=postgresql://... pytest                 # anche i test sul database (lo svuota!)
```
