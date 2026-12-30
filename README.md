---
doc_id: readme
doc_version: 1.1.63
schema_version: unknown
runtime_min_version: unknown
last_verified_at: 2026-12-30
source_repo: django_render
---

# Binance Bot Django Dashboard

Django dashboard for observing and operating the Binance Python Bot through a shared database contract.

The dashboard is a **consumer/operator UI**. It must not execute trading logic, call Binance for trading decisions, or mutate bot-owned accounting tables directly.

---

## Current Scope

- Authenticated dashboard overview
- [V2 portfolio and mobile trading](docs/V2_TRADER_PORTFOLIO.md) for staff and superusers, with confirmed manual BUY and discretionary TRADING SELL. External Traders can read the bound portfolio through their existing Bearer credential.
- [Django read models](docs/DASHBOARD_READ_MODELS.md) for dashboard-specific evidence and legacy Telegram diagnostics.
- [V2 Trader HTTP API](docs/AGENT_TRADING_API.md) for credential-scoped BUY and discretionary TRADING SELL requests, durable retries, and journal evidence.
- Pause and resume requests from the dashboard. They record only the desired `core_botcontrol` state, require confirmation on every pause request, and keep an HTML browser on the dashboard. A failed browser request is not sent again automatically. They do not confirm that the bot applied the request.
- Compact operator console homepage with Bot Health, Disk Usage, Inventory Integrity, and Performance Snapshot cards
- Valuation consistency between `bot.portfolio` projection value and open `bot.position_lots` accounting value
- Recent operations/latest trade, capped to the latest four operations on the homepage
- Fees by asset
- Wave 8 Phase 1 read-only performance KPI dashboard:
  - net realized PnL after normalized USDT fees
  - total fees USDT
  - win rate, average win/loss, and profit factor
  - gross deployed capital approximation
  - PnL by symbol and day
- Read-only Operational Trading KPIs v2 page:
  - strategy-version summary, including historical `unversioned` rows
  - hold-time analytics and buckets
  - same-symbol SELL→BUY churn metrics with configurable threshold
  - fee-efficiency metrics using normalized quote fees only
- Drift alerts between `bot.portfolio` and `bot.position_lots`
- Compact homepage Active Operational Issues from unresolved critical/warning dust/drift signals only, plus informational residual counts
- Dust / residual dashboard from `bot.dust_detections`
- Read-only Telegram mobile diagnostics commands for command discovery, bot health, Disk Usage, BUY capacity status, portfolio performance, positions, position generation modes, latest SELL diagnostics, and why-not-sell explanations
- Read-only “Why positions are not selling” visibility through `/dashboard/exit-status/`; the homepage stays lightweight and links there instead of loading SELL diagnostics by default
- Read-only `/dashboard/churn/` page for recent SELL→BUY re-entry observability and homepage churn summary counts
- Dust signal detail page
- Dust detections show linked manual correction status by `source_detection_id`
- Manual review actions:
  - mark ignored
  - review later
- Manual correction request workflow through `bot.manual_corrections`
- Manual correction list/detail views
- Staff-only correction request creation
- Public app liveness endpoint at `/health/` for Render keepalive/cron pings
- Dashboard Disk Usage visibility from latest bot healthcheck VPS disk data
- Experimental authenticated, read-only bot diagnostics API for health and persisted ETHUSDT inventory evidence
- Public Galeno prescriptions hub at `/prescripciones-galeno/` with Terapias Ambulatorias (`/terapias-ambulatorias/`, prestación + frecuencia) and Escolaridad Especial (`/escolaridad-especial/`, prestación one line + jornada). Forms fill bundled PDFs with measured field boxes and reject overlong/malformed input (no bot DB use). PDF POSTs are limited to 20 per 10 minutes per client address and reject a DNI that is not 7 or 8 ASCII digits after dots are removed. The shared navbar exposes a single **Prescripciones Galeno** entry; form pages extend `base.html` and link back to the hub.

---

## Architecture Position

```text
Binance Bot project
  owns trading logic
  owns bot.* accounting tables
  writes health, trades, lots, dust detections, manual correction status

Django Dashboard project
  reads bot.* tables
  displays operational state
  creates PENDING manual correction requests
  publishes confirmed PENDING V2 BuyRequest revisions and reads outcomes
  never applies corrections directly
```

The dashboard and bot are separate projects and share only the database.

---

## Critical Rules

- Legacy inventory reads use `position_lots`. The V2 journal owns V2 accounting.
- `portfolio` is a projection/read layer.
- Performance KPIs are operational visibility, not audited accounting statements.
- Operational Trading KPIs v2 are operational analytics, not audited accounting statements; identifiable manual/accounting-only corrections are excluded from trading-quality metrics.
- Planned trapped-capital, holding-efficiency, and dry-run exit diagnostics should consume bot-produced or shared-contract analytics outputs instead of reconstructing accounting truth in Django.
- Normalized fee totals use `bot.trade_operations.fee_amount_in_quote` for FILLED USDT-quote operations; fees that cannot be normalized to USDT are excluded.
- PnL by day uses linked trade operation timestamps (`executed_at` then `created_at`), not a timestamp on `lot_closures`.
- SELL coverage must never be inferred from `portfolio`.
- Position exit status must be observational only: use `position_lots` for open inventory, `portfolio` only for display values, and persisted SELL diagnostics only for explanations.
- Position exit status distinguishes strategy holds, dust/min-filter blockers, drift, metadata issues, read-only mode, and anomalous diagnostics; known reasons must render an interpretation and suggested next step rather than “Unknown.”
- BUY cooldown visibility reads only latest `bot.bot_healthcheck.details`; supported cooldown reasons are `loss_reentry_cooldown_active`, `take_profit_reentry_cooldown_active`, and `sell_reentry_cooldown_active`.
- The dashboard must not directly update:
  - `bot.position_lots`
  - `bot.trade_operations`
  - `bot.trade_fills`
  - `bot.lot_closures`
  - `bot.portfolio`
- The dashboard may create `PENDING` rows in `bot.manual_corrections` only through the explicit review workflow.
- The bot-side CLI/service applies or rejects corrections.
- The dashboard may hide/disable obvious duplicate correction clicks for detections with linked `PENDING` or `APPLIED` corrections, but bot-side duplicate validation remains authoritative.

## Read-only Bot Diagnostics API (PoC)

The PoC exposes two fixed diagnostics resources to an authenticated operator
client. GET retrieves data; HEAD and OPTIONS are non-mutating; write methods
are rejected:

- `GET /api/bot/health`
- `GET /api/bot/inventory/ETHUSDT`

Configure a dedicated `BOT_DIAGNOSTICS_API_TOKEN` of at least 32 characters in
the deployment environment. It is independent of Django user tokens and is
accepted only by these diagnostics views. Leave it unset to keep the API
closed. Send it as `Authorization: Bearer <token>`; do not put it in source,
chat, shell history, or logs. Responses are `no-store` and expose an
allowlisted set of fields only.

The inventory endpoint reads one `bot.portfolio` row, aggregates positive
`bot.position_lots` rows for ETHUSDT, reads the latest healthcheck, and selects
the latest matching `bot.dust_detections` observation. It returns quantities
and valuations as decimal strings, source timestamps, observation recency,
persisted BUY classification/capacity evidence when present, and explicit
unavailable states. `latest_spot_observation.observed_spot_quantity` is the
quantity recorded by that historical event. `observation_recency: recent`
means only that the event timestamp is recent; `current_exchange_truth` remains
false. It is never a current Binance Spot balance. The bot does not persist a
complete per-asset Spot balance snapshot. Its read-only Binance comparison
script obtains a live balance response and compares it with local lots and
generations without persisting that exchange snapshot. Django never calls
Binance. `bot.portfolio` is a local projection, `bot.position_lots` is FIFO
accounting evidence, and neither is represented as current exchange truth. Lot
freshness stays `unknown` because the Django read model has no lot-update
timestamp. `PositionGeneration` is mapped for the read-only Telegram
`/position_modes` and `/position_mode` commands. This inventory response still
reports `active_generation` unavailable; that payload was not changed.

BUY capacity is bot-produced healthcheck evidence. Fresh values are labeled
`current_as_of_healthcheck`; stale values move under `historical_global` and
`global` becomes null. Partial fresh capacity fields are labeled
`partial_as_of_healthcheck`, with missing individual values left null. Django
does not recalculate capacity from portfolio rows or FIFO lots. A symbol's
`material` classification describes portfolio materiality; it does not prove
that a specific position generation consumes a BUY slot.

The inventory request issues separate bounded reads for healthcheck, Spot event,
portfolio, and FIFO lot aggregates. It is not an atomic cross-source snapshot.
`consistency.atomic` is false and portfolio-versus-lot differences are marked
`not_synchronized`; compare their source timestamps before drawing conclusions.

For local HTTP verification, set a disposable token in the local environment
and start Django:

```bash
export BOT_DIAGNOSTICS_API_TOKEN="$(openssl rand -hex 32)"
python manage.py runserver 127.0.0.1:8000
```

In another terminal, verify anonymous rejection and authenticated reachability:

```bash
curl -i http://127.0.0.1:8000/api/bot/health
curl -i -H "Authorization: Bearer $BOT_DIAGNOSTICS_API_TOKEN" \
  http://127.0.0.1:8000/api/bot/health
curl -i -H "Authorization: Bearer $BOT_DIAGNOSTICS_API_TOKEN" \
  http://127.0.0.1:8000/api/bot/inventory/ETHUSDT
```

Run the focused tests without any bot tables or credentials:

```bash
.venv/bin/pytest dashboard/test_bot_diagnostics_api.py -q
```

The local default SQLite database does not contain bot-owned tables, so an
authenticated request can correctly return `503 evidence_unavailable` there.
Use a disposable PostgreSQL fixture with the required bot tables to inspect a
successful response; do not point this procedure at production. Focused API
tests mock the bot read models and require no production database or Binance
credentials. The API uses four read queries for inventory and one for health;
the lot aggregate returns one row but its work scales with matching lot rows.

Example response fragments below use synthetic fixture data, not the reported
incident or a live exchange reading:

```json
{
  "healthcheck": {
    "source": "bot.bot_healthcheck",
    "status": "ok",
    "observed_at": "2026-10-17T12:00:00+00:00",
    "healthcheck_at": "2026-10-17T11:59:18+00:00",
    "age_seconds": 42,
    "freshness": "fresh"
  }
}
```

When capacity evidence is stale, the response keeps the values explicitly
historical and makes the current-capacity field unavailable:

```json
{
  "capacity_status": "historical",
  "freshness": "stale",
  "global": null,
  "historical_global": {
    "effective_positions_count": 15,
    "max_positions": 15,
    "remaining_buy_capacity": 0
  }
}
```

```json
{
  "symbol": "ETHUSDT",
  "observed_at": "2026-10-17T12:00:00+00:00",
  "portfolio": {
    "source": "bot.portfolio",
    "quantity": "0.25",
    "entry_price": "3000",
    "current_price": "3200",
    "estimated_value_usdt": "800.00",
    "valuation_status": "available",
    "updated_at": "2026-10-17T11:59:10+00:00",
    "freshness": "fresh"
  },
  "open_lots": {
    "source": "bot.position_lots",
    "quantity": "0.25",
    "count": 2,
    "first_opened_at": "2026-10-15T12:00:00+00:00",
    "last_opened_at": "2026-10-16T12:00:00+00:00",
    "freshness": "unknown",
    "freshness_reason": "Open lot rows have no update timestamp in the Django read model."
  },
  "latest_spot_observation": {
    "source": "bot.dust_detections",
    "observed_spot_quantity": "0.000093",
    "quantity_status": "available",
    "open_lot_quantity": "0.25",
    "price_usdt": "2370",
    "estimated_value_usdt": "0.22041",
    "event_type": "lot_balance_drift_detected",
    "reason": "balance differs from open FIFO lots",
    "source_label": "dust_detection_service",
    "detected_at": "2026-10-17T11:57:00+00:00",
    "observation_recency": "recent",
    "current_exchange_truth": false
  },
  "quantity_difference": {
    "portfolio_minus_open_lots": "0.00",
    "status": "available",
    "comparability": "not_synchronized"
  },
  "consistency": {
    "atomic": false,
    "mode": "separate_queries",
    "cross_source_comparisons": "not_synchronized"
  },
  "buy_capacity": {
    "source": "bot.bot_healthcheck.details",
    "freshness": "fresh",
    "capacity_status": "current_as_of_healthcheck",
    "global_status": "available",
    "symbol_classification": "material",
    "global": {
      "positions_count": 15,
      "material_positions_count": 15,
      "dust_positions_count": 0,
      "unknown_value_positions_count": 0,
      "effective_positions_count": 15,
      "max_positions": 15,
      "remaining_buy_capacity": 0
    }
  },
  "active_generation": {
    "available": false,
    "status": "unavailable",
    "reason": "No position generation read model is mapped in this Django application."
  },
  "exchange_spot": {
    "available": false,
    "status": "unavailable",
    "quantity": null,
    "estimated_value_usdt": null,
    "reason": "Django does not call Binance; persisted database evidence is not current exchange truth."
  }
}
```

An authenticated HTTP route alone does not connect ChatGPT Work Cloud to it.
The currently documented candidate is a **custom GPT Action**, which is a
separate ChatGPT surface and does not establish native ChatGPT Work
connectivity. A custom GPT Action needs an OpenAPI schema, API-key auth
configured as Bearer, a cloud-reachable HTTPS Render hostname, the dedicated
API token stored in the Action's secret configuration, and (for applicable
Enterprise/Edu workspaces) the Render domain allowed by workspace policy. Do
not put the token in a prompt. OpenAI's current guide says custom GPT Actions
for affected Enterprise workspaces are scheduled for retirement on
2026-12-11; the replacement path is not verified for this PoC. No Action,
secret delivery, workspace domain permission, or cloud request has been
configured or tested, so ChatGPT Work compatibility remains **UNVERIFIED**.
See [OpenAI's GPT Actions configuration guide](https://help.openai.com/en/articles/9442513-configuring-actions-in-gpts).

Proposed cloud check after an approved non-production endpoint is available:
create a custom GPT Action with the two fixed paths in an OpenAPI schema, use a
short-lived token for a synthetic-data environment, configure Bearer API-key
authentication in the Action secret field, allow the test Render hostname in
workspace policy, then call both operations from Action Preview. Confirm
anonymous/wrong-token calls fail and no credential appears in prompts or logs.
This tests the custom GPT Action path only; native ChatGPT Work connectivity
requires a supported Work integration and remains unverified here.

Production assumes Render's HTTPS termination and Django's production HTTPS
redirect/HSTS settings. Store the dedicated token only in the Render secret
environment and rotate it there. Render provides edge DDoS protection, but
this application has no per-route rate limiter; repeated authentication
failures do not query bot tables, though targeted application-level request
abuse is not ruled out. Before broad public enablement, use a trusted edge
allowlist/rate limit for these fixed paths where available, or add a small
application-level limit without introducing shared infrastructure.

The PoC deliberately excludes Binance API access, arbitrary symbol queries,
database/SQL access, logs, SSH/shell, trading, accounting changes, service
control, and any general-purpose agent or MCP service.

---

## Shared Contract

Read `docs/DATA_CONTRACT.md` before changing dashboard models or queries.

Dashboard models for bot-owned tables should use:

```python
class Meta:
    managed = False
```

No Django migrations should be generated for bot-owned tables unless the table is intentionally dashboard-owned.

---

## Manual Correction Workflow

1. Bot detects dust/drift and persists rows to `bot.dust_detections`.
2. Dashboard groups and classifies signals for operator review.
3. Staff user creates a `PENDING` manual correction request.
4. Bot operator applies it from the bot project CLI:

```bash
python src/scripts/manual_correction.py apply --id <id>
python src/scripts/manual_correction.py apply --id <id> --confirm
```

The dashboard does not execute Binance orders and does not apply accounting corrections.

### Inventory Mismatch Runbook

For inventory mismatches, use the bot project tooling before proposing new
dashboard behavior. Django remains a read/review/request UI and must not fix
inventory directly.

Bot-side investigation and remediation scripts:

```bash
python src/scripts/analyze_symbol_inventory_gap.py BTCUSDT
python src/scripts/manual_correction.py create ...
python src/scripts/manual_correction.py apply --id <ID>
python src/scripts/manual_correction.py apply --id <ID> --confirm
PYTHONPATH=src python src/scripts/sync_portfolio_from_api.py
```

Interpretation rules:

- `position_lots` is accounting truth.
- Binance Spot is live operational truth.
- `portfolio` is a projection/read model and may be stale or rebuilt from
  open lots/projection logic.
- If lots and Spot match but `portfolio` differs, treat it as projection/cache
  mismatch evidence, not permission for Django to mutate accounting tables.

### Validated Correction Path

The dashboard request path has been validated for `CLOSE_LOTS_EXTERNAL_SELL`,
including a 2026-05-08 ASIACOIN / `币安人生USDT` dust-closure case where Binance
Small Amount Exchange removed the remaining SPOT balance while a FIFO lot stayed
open. The dashboard created only the `PENDING` request; the bot CLI performed
dry-run review and explicit confirmed application; and the dashboard then read
the corrected state/history.

Confirmed boundary:

```text
Dashboard = read/review/request UI
Bot CLI/service = correction executor
Binance = not called by the correction
```

---

## Local Development

### Public Calculadora UVA PWA

The public currency-converter pages provide one installable PWA. The start
page is `/currencyconverter/calculadora_uva/`, and
`/currencyconverter/exchangerates/` shares its scope. The authenticated
`/dashboard/` route remains outside the PWA scope. Its service worker handles
public currency-converter GET requests only and does not cache dashboard data.
The calculator keeps the normal site navigation in regular browsers, while
standalone display mode hides that navigation and uses a single-column,
touch-sized layout with iOS safe-area padding. The shared version footer stays
visible in that standalone presentation.
The calculator shows one themed results card. Cuota mensual is the ARS installment, shown large. Deuda total lists USD oficial and USD blue at the same smaller size, and does not show the debt in ARS. Valores usados lists UVA, USD oficial, and USD blue. Each row is one line: the name on the left and the es-AR quote on the right. The quote uses `white-space: nowrap`, so the `$` stays with the number. That block does not show the quote date or the provider name. A missing row or a quote that is not greater than zero is `no disponible`: the page does not substitute 1, and it still returns HTTP 200. Amounts on this page use es-AR formatting (`$ 863.640,00`, `US$ 86.640,25`). Inputs stay plain numbers. The last amounts are stored in the browser and, when that store is empty, read once from the existing `_cuota__` and `_deuda__` cookies. Calculating still requests `GET ?cuota=&saldo=`. When the three rates are usable, the arithmetic is the same as before: installment times UVA, and debt times UVA divided by the official or blue quote. The service worker cache name is `calculadora-uva-v4`.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Development uses Django settings from `django_render/settings.py`. By default, the database falls back to local SQLite at `db.sqlite3`; production-style deployments can provide `DATABASE_URL`.
The project targets the Django 5.2 LTS dependency line, which requires Python
3.10 or newer. For Render native Python deployments, keep `.python-version`
committed at the repository root so Render installs a compatible Python runtime
before `pip install -r requirements.txt`. If the Render service has a
`PYTHON_VERSION` environment variable set, it takes precedence over
`.python-version`; remove or update old values such as Python 3.7/3.9 before
redeploying.

`requirements.txt` also declares security floors for Django, Django REST
Framework, and their runtime `sqlparse` and `urllib3` dependency paths. The
project intentionally has no lockfile, so deployments must install from the
tracked requirements file and should be audited after dependency resolution.

### Static files

Source assets live in `static/`: `core/`, `currencyconverter/`, `profile/`,
and `favicon.ico`. Django admin assets are not stored in that tree.
`collectstatic` copies them from the installed Django package. `staticfiles/`
is `STATIC_ROOT` and is gitignored.

With `CC_DEBUG=true`, `runserver` serves static files through Django's
finders, so a local collect is not required for development. With
`CC_DEBUG=false`, WhiteNoise serves `staticfiles/` using
`CompressedStaticFilesStorage`: original file names plus sibling `.gz` files,
and no hashed manifest. Django 5.2 reads that backend from
`STORAGES["staticfiles"]`.

The Render web service currently uses the following **Build Command**, configured
in the Render dashboard (owner confirmation on 2026-10-30):

```bash
pip install -r requirements.txt && python manage.py migrate && python manage.py collectstatic --no-input && python manage.py showmigrations && python manage.py stamp_build
```

The production **Start Command** confirmed by the owner is:

```bash
gunicorn django_render.wsgi
```

There is no `render.yaml`.
The build installs dependencies, applies Django migrations, generates static
assets, and displays migration status. Keep `collectstatic` in the Build Command:
production WhiteNoise serves the generated `staticfiles/` directory, which is
intentionally not committed to Git. Removing that step would leave production
without the required CSS, JavaScript, and admin static assets.

`stamp_build` is `RUNTIME_VERIFIED`; see the owner-reported evidence below.

Render command/boot readiness (including `collectstatic`) is
`RUNTIME_VERIFIED` from the owner-provided evidence recorded in
[PROJECT_STATE.md](docs/PROJECT_STATE.md#render-commandboot-readiness).
The recorded deploy evidence is for `b61f9fc`; it does not assert that the
current PR head has been deployed.
The Build Command is managed outside Git; confirm it before changing static
asset handling. Version and timestamp behavior is described below.


### stamp_build — RUNTIME_VERIFIED

- On 2026-10-30 the owner appended "&& python manage.py stamp_build" to the Render Build Command. Current production Build Command:
  pip install -r requirements.txt && python manage.py migrate && python manage.py collectstatic --no-input && python manage.py showmigrations && python manage.py stamp_build
- 2026-10-30 11:52 ART: GET https://www.cantero-solutions.com.ar/version/ returned {"version": "2.1.0", "commit": "b61f9fc", "deployed_at": "2026-10-30T01:47:56-03:00", "timestamp_source": "build_stamp", "display": "v2.1.0+b61f9fc · 30/10 01:47 ART"}. The PWA footer shows the same value.

Required environment variables:

- `CC_DEBUG`
- `SECRET_KEY`
- `TUTORIAL_BOT_TOKEN`
- `TELEGRAM_WEBHOOK_TOKEN`
- `DATABASE_URL` when `CC_DEBUG` is false

Optional Telegram diagnostics allowlist settings:

- `TELEGRAM_ALLOWED_CHAT_IDS`
- `TELEGRAM_ALLOWED_USER_IDS`

Optional diagnostics API setting:

- `BOT_DIAGNOSTICS_API_TOKEN` — dedicated bearer secret (minimum 32 characters); unset disables the API.
- `GALENO_CLIENT_IP_HEADER` — optional. Leave unset to key the public Galeno PDF limit on `REMOTE_ADDR`. The only accepted value is `CF-Connecting-IP`. Any other value is ignored. A missing or invalid header falls back to `REMOTE_ADDR`. `X-Forwarded-For` is never used. Whether the deployment proxy supplies that header for each client is NEEDS_RUNTIME_VERIFICATION.

The mobile diagnostics commands require the incoming Telegram chat ID or user ID
to match one of those allowlists. The commands use safe HTML formatting and only
read shared bot tables. Supported commands are `/help`, `/health`, `/buy_status`,
`/portfolio_status`, `/position SYMBOL`, `/last_sell SYMBOL`, `/last_operations [N]`, and
`/why_not_sell SYMBOL`. `/help`
returns a compact operator guide, `/health` includes the same bot-healthcheck
VPS Disk Usage status as the dashboard, and SELL rejection diagnostics present a
short human-readable interpretation and suggested action before lower-level event
details for easier mobile review. Dust/drift alert templates are also kept human
readable: tiny values are labeled as tiny dust, while raw event/reason/stage
fields remain available for debugging.

Webhook resilience and Render deployment:

- `/help` is a static, allowlisted response and remains available when
  diagnostic database reads or Telegram message-audit persistence are unavailable.
- The webhook safely ignores non-text updates and returns a controlled `400`
  for malformed JSON; it never logs secrets or full update payloads.
- Outbound Telegram calls use `TELEGRAM_DELIVERY_TIMEOUT_SECONDS` (default
  `10`) and log safe HTTP/API failure context instead of reporting an
  unconfirmed delivery as successful.
- `PORTFOLIO_STATUS_MAX_SNAPSHOTS` (default `512`) bounds snapshot rows
  materialized for `/portfolio_status` history.
- The tracked `Procfile` uses one Gunicorn worker, two threads, and a
  30-second timeout. Confirm Render uses it before increasing workers on the
  512 MB instance.

`/portfolio_status` is separate from BUY capacity. It uses open
`bot.position_lots` for quantity and cost basis, `bot.portfolio.current_price`
for current projection valuation, latest healthcheck details for free USDT, and
the same UTC-calendar-day realized PnL rule as Analytics. Current open value
and equity include every valued open-lot position, while aggregate unrealized
PnL and best/worst contributors are material-only. Required values become
`unavailable` when required valuation or entry data is missing or older than
the configured healthcheck stale threshold. Historical 24h/7d/30d change uses
only `source = "bot_cycle"` rows with valid
`bot.portfolio_snapshots.notes.portfolio_equity_usdt` values and shows USDT
plus percentage deltas; each missing or incomplete window remains
`unavailable`. `portfolio_sync_from_api`, `open_value_usdt`, and current
`portfolio` projection data are not historical equity fallbacks. When at least
two usable 7-day canonical bot-cycle equity snapshots exist, Telegram receives
an on-demand PNG equity chart generated in memory. If history is not usable,
the command sends text only with a compact chart-unavailable note. No
historical equity is invented. The Telegram text groups those values under
`Performance`: `Portfolio equity` for 24h/7d/30d snapshot windows,
`Today's trading (UTC)` for current UTC closed-trade realization, and
`Open positions` for current unrealized open-lot PnL.

`/buy_status` labels accounting-realized PnL as `Realized today (UTC)`. It uses
the same UTC calendar-day operation-timestamp grouping as Analytics, not
Binance's proprietary "Today's PNL" and not the Daily Audit rolling previous-24h
window. Its open-position total covers all material rows even though the mobile
position list scales to the configured `MAX_POSITIONS` capacity when the
Telegram message limit allows; incomplete material valuation or entry price
data renders the total as `unavailable`.

Reviewing or ignoring a dust signal suppresses repeated paging only. It does not
delete `bot.dust_detections`, change FIFO accounting, or apply a correction.

Example operator-facing alert shapes:

```text
🤔 Why not sell — XRPUSDT
Status: Holding
Reason: stop_loss_not_reached
Interpretation: Stop loss has not been reached...
Suggested action: No action. Continue monitoring.
```

```text
⚠️ Dust / drift detected — XRPUSDT
Status: Warning
Reason: Manual / external operation
Interpretation: tiny dust value...
Suggested action: Review in dashboard...
```

### Troubleshooting `/buy_status`

`/buy_status` treats BUY capacity conservatively without letting optional
diagnostic gaps hide useful information:

- The Telegram message is grouped for mobile review into Capacity, Positions,
  Material exposure, Dust exposure, Latest BUY, and Status sections.
- `Effective positions` means `material + unknown`; unknown-value positions count
  against capacity until the bot can value them.
- Dust positions are shown explicitly as `non-blocking` and do not consume BUY
  capacity.
- Material and dust exposure are approximate display values enriched from
  read-only `bot.portfolio`; `bot.position_lots` remains the accounting source of
  truth.
- Material exposure is sorted by approximate USDT value and displays up to the
  configured `MAX_POSITIONS` capacity, subject to Telegram's 4096-character limit.
  If space runs short, the message preserves capacity, PnL, latest BUY, and status
  fields and reports how many material rows were omitted. Dust symbols have a
  separate compact policy; inventories above five show a count without listing
  every symbol. Unknown and unavailable valuation symbols use their own compact
  diagnostic limits.
- Missing/non-positive projection prices are not treated as zero: the command
  shows valuation as unavailable or partially unavailable instead.
- If persisted healthcheck details do not include `max_positions`, the dashboard
  falls back to runtime config/env aliases such as `MAX_POSITIONS`.
- If free USDT cannot be read, the command shows
  `Free USDT: diagnostic unavailable` while still reporting capacity.
- Position classification and BUY capacity come from the bot-persisted
  healthcheck details, which are the authoritative classification snapshot in
  `docs/DATA_CONTRACT.md`. `bot.portfolio` only enriches approximate exposure
  values for symbols in those persisted material/dust buckets; Django does not
  reclassify projection rows or infer capacity from them.
- Missing healthchecks or missing position-classification counts are displayed
  as unavailable. Stale healthcheck classifications and BUY diagnostics are
  labeled as last persisted/historical, and stale values do not produce a
  current BUY availability claim.
- If the latest BUY reason is absent, the command shows
  `Latest BUY reason: unavailable`; that alone does not block BUY status.
- Active re-entry cooldown reasons render as human-readable blocked states and,
  when present, include latest SELL/cooldown metadata from healthcheck details.
- Persisted reconciliation `inventory_warnings` from the latest healthcheck are
  shown only when they contain `WARNING`/`CRITICAL` diagnostics; `/buy_status`
  does not reconstruct those warnings from accounting tables.
- Long symbol lists are compacted. If the response exceeds Telegram's
  4096-character text limit, a compact fallback preserves capacity, position
  counts, PnL, latest BUY details, and status; secondary detail is omitted.
  Dynamic multiline text is escaped before rendering so HTML stays balanced.

These inventory warnings are intentionally read-only display diagnostics: the
dashboard and Telegram commands render bot-persisted reconciliation output,
avoid rebuilding accounting state, and never call Binance while formatting the
message.

### Daily Trading Audit

Daily Trading Audit is currently a bot-owned reporting surface. Django should
consume or display it only after the bot-side output is stable and documented in
the shared data contract; the dashboard should not become the owner of audit
computation.

Future trapped-capital, holding-efficiency, and time-based exit dry-run modules
belong in the same read-only reporting pattern: Django may display stable
bot-owned or contract-defined outputs, but should not infer new accounting truth
from portfolio projections or ad hoc historical reconstruction.

Run tests:

```bash
python manage.py test core
pytest
```

`pytest` and `pytest-django` are declared in `requirements.txt` for local validation.

Local dashboard profiling is opt-in only:

```bash
DASHBOARD_PROFILE=true python manage.py runserver
DASHBOARD_PROFILE=true DASHBOARD_PROFILE_SQL=true DASHBOARD_SLOW_QUERY_MS=100 python manage.py runserver
```

This logs per-section dashboard timings locally; slow SQL logging is disabled unless explicitly enabled.
The profiler writes directly to the local runserver console when enabled.

The test settings provide safe defaults for required secrets and use SQLite at `/tmp/django_render_test.sqlite3`.

Keepalive endpoint:

```bash
curl https://<your-render-host>/health/
```

The endpoint returns `{"status":"ok"}` when the Django web process is reachable. It does not check bot health or database state.

### Deployed application version

The running app version is separate from the `doc_version` headers in this
repository. The root `VERSION` file defines the app version using the
SemVer core format `MAJOR.MINOR.PATCH`. The initial value is `1.0.0`:
there was no canonical app version or git tag before that file, the app is
already in production, and the per-document `doc_version` numbers are not an
app release sequence.

`1.0.0` is the initial baseline. The MAJOR, MINOR, and PATCH rules below apply
to behavior changes after that baseline. Introducing `VERSION`, and correcting
the timestamp so it is only an explicit value, stay on `1.0.0`. `1.1.0` added the dashboard pause/resume request flow. `2.0.0` is a MAJOR bump because every pause POST now requires confirmation, including JSON clients that `1.0.0` and `1.1.0` accepted without it. The success JSON object is unchanged. `2.1.0` adds read-only Telegram `/position_modes` and `/position_mode`. `3.0.0` requires a staff or superuser session for `/bot/stop/`, `/bot/resume/`, and `/bot/status/`. Anonymous clients of those routes still redirect to login. A signed-in user who is neither staff nor superuser receives HTTP 403 and no control row is written. The same release closes anonymous access to `/api/profiles/`. `3.1.0` follows the operating-system color scheme, with dark as the default, and keeps the public calculator PWA manifest on those dark colors. `3.2.0` clarifies the public UVA calculator: one results card, es-AR amounts, the blue quote with date and source, and no invented figure when a rate is missing or not positive. `3.2.1` keeps each Valores usados row on one line, with the name on the left and the quote on the right, and removes the quote date and provider name from that block.

Render sets `RENDER_GIT_COMMIT` at build and runtime
([default environment variables](https://render.com/docs/environment-variables)).
The footer and `/version/` use the first 7 hex characters as SemVer build
metadata, for example `v2.1.0+a1b2c3d`. With no commit available, the label
uses `dev` (`v2.1.0+dev`). That short commit is what shows whether a new
commit was deployed. Render does not provide a deploy timestamp, and this app
does not treat a file modification time or the process start time as one.

A clock time is shown only when a controlled step recorded a UTC instant:

1. `DEPLOYED_AT`, if it is valid ISO-8601. This overrides the build stamp. A value left unchanged in the dashboard does not move on later deploys, so prefer the build stamp unless you need an override.
2. Otherwise `build_info.json`, written by `python manage.py stamp_build`. The file stores `{"deployed_at":"<UTC>"}` and is gitignored.

The production Build Command now runs `python manage.py stamp_build` after
`showmigrations`; it writes `build_info.json` with the build UTC instant.

According to `django_render/version.py`, the version and short commit remain
visible without `stamp_build`. A valid `DEPLOYED_AT` still takes precedence;
otherwise the code reads an existing `build_info.json`. A restart does not
write a stamp. With no valid `DEPLOYED_AT` and no valid stamp
file, the time is `unknown` and `/version/` returns `deployed_at: null` with
`timestamp_source: "unknown"`. Shown times use `America/Buenos_Aires` and an
`ART` label. `timestamp_source` is `explicit` or `build_stamp` when a time is
present.

The shared base template renders a small footer on the regular site and on
the public calculator, including standalone mode where the navigation is
hidden. A page may also refresh the label from `/version/` so a cached HTML
shell does not keep an old deploy. The public JSON is only:

```bash
curl https://<your-render-host>/version/
```

```json
{"version":"2.1.0","commit":"a1b2c3d","deployed_at":"2026-10-25T14:30:00-03:00","timestamp_source":"build_stamp","display":"v2.1.0+a1b2c3d · 25/10 14:30 ART"}
```

`/health/` is unchanged. The version payload does not include service IDs,
branches, hostnames, or secrets. No Render dashboard change is required for
the commit label. The configured build step records the build timestamp.

Bump `VERSION` in the same PR that changes deployed behavior after `1.0.0`:

- MAJOR: incompatible public contract (remove or rename `/version/` fields, change the `/health/` JSON shape, remove a public URL, or break existing login or session clients).
- MINOR: backward-compatible operator-visible feature (new page, endpoint, Telegram command, or additive `/version/` field).
- PATCH: bugfix or operator-visible correction that does not add a feature or break a contract.
- Do not bump for documentation-only, test-only, or workflow-only changes. The short commit still changes on every deploy.

Dashboard Disk Usage is separate from the public liveness endpoint. It is
read from the latest `bot.bot_healthcheck.details.disk_usage` payload, shows the
payload source, filesystem, used percent, free GB, and status, and degrades to
`Unavailable` when the bot-persisted payload is missing or malformed. Django
does not measure VPS disk directly, does not run shell commands, does not call
the VPS over SSH, and must not show Django/Render host filesystem usage as VPS
health. The bot healthcheck is expected to produce the VPS disk payload.
Telegram `/health` reuses the same bot-owned disk status for mobile operator
review.

## Detected Stack

- Django 5.2 LTS dependency line
- Python runtime pinned for Render through `.python-version`
- Dedicated `dashboard` app for dashboard routes, read models, forms, and templates
- Django REST Framework with token auth
- drf-spectacular OpenAPI schema/docs
- pytest-django and Django `TestCase`/`TransactionTestCase`
- SQLite by default through `dj-database-url`
- PostgreSQL supported through `DATABASE_URL`; Docker Compose defines a PostgreSQL service
- WhiteNoise for production static files, using `STORAGES["staticfiles"]` when `CC_DEBUG` is false
- Bootstrap 3 package
- No Celery or Redis integration detected
- No Django management commands detected

## Codex Workflow

All Codex tasks must follow `AGENTS.md`: planner, implementer, tester, documentator. Missing steps are hard failures.

The workflow assets below are versioned intentionally and are part of the
development quality system:

```text
AGENTS.md
.codex/skills/
```

`.codex/legacy/subagents/` is archived reference only. It is not required reading and it is not an active workflow asset.

## Documentation Governance

Major documentation files should expose lightweight version metadata:

- `doc_version`
- `schema_version`
- `last_verified_at`

Operational/runtime logs should expose version context when changed:

- `app_version`
- `schema_version`
- `strategy_version`

Future operational tooling should generate DER diagrams, schema snapshots,
schema diffs, and column/type exports to reduce ambiguity between runtime DB
state and markdown contracts.

---

## Security Requirements

- Dashboard must require login.
- Manual correction request creation is staff/superuser-only.
- State-changing actions must be POST-only and CSRF-protected.
- Pause and resume stay POST-only and CSRF-protected, and status stays GET. All three require a staff or superuser session. Anonymous requests redirect to login. A signed-in user who is neither receives HTTP 403 and no control row is written. Both PAUSE and RUN POSTs require confirmation. Forms send `confirm=yes`. JSON accepts `{"confirm":"yes"}` or `{"confirm":true}`. Missing or invalid confirmation preserves the requested state. HTML redirects with an error, and JSON returns HTTP 400 with `error: confirmation_required`. An HTML post (`Accept` includes `text/html` ahead of `application/json`) redirects to a safe same-origin `next` or `Referer`, or `/dashboard/#control-seguro`, and shows "Pausa solicitada" or "Reanudación solicitada". `Accept: application/json`, `*/*`, or a missing Accept still returns the same JSON object (`is_paused`, `status`, `updated_at`, `updated_by`, `reason`) after a confirmed PAUSE or RUN. No Telegram handler, script, or other module in this repository called `/bot/stop/`, `/bot/resume/`, or `/bot/status/`, so there is no compatibility exception. The row is the desired state only. With JavaScript, a failed or aborted response is not submitted again: the card shows "Resultado incierto", re-reads `GET /bot/status/`, and posts again only if the operator uses "Reintentar el pedido". Without JavaScript, the form posts once and the browser follows the redirect.
- `/api/profiles/` denies anonymous list, retrieve, create, update, and delete. Creating a profile is staff or superuser only and runs `AUTH_PASSWORD_VALIDATORS`. A non-staff user can list and retrieve only their own profile; another profile returns HTTP 404. Staff and superuser can list every profile. An authenticated user can change only their own profile.
- Public Galeno form pages stay public. Each PDF POST is counted by the existing database rate-limit table with scope `galeno_pdf`: 20 posts per 10 minutes. The default identity is `REMOTE_ADDR`. Set `GALENO_CLIENT_IP_HEADER` to `CF-Connecting-IP` to use that header when it is a valid IP address; a missing or invalid header, or any other configured name, falls back to `REMOTE_ADDR`. A missing `REMOTE_ADDR` returns HTTP 429 and no PDF. Over the limit also returns HTTP 429 and no PDF. DNI values must be 7 or 8 ASCII digits after dots are removed. Diagnóstico and prestación accept at most 500 characters. Invalid input returns HTTP 400. The download name uses the normalized digits and Django's content-disposition helper. Submitted form values are not logged. Whether the configured header distinguishes clients behind the deployment proxy is NEEDS_RUNTIME_VERIFICATION.
- Public/demo views must never expose sensitive data.
- Database grants should be reviewed so public roles cannot mutate bot-owned accounting tables.
- The 2026-10-31 Render/Django security audit is recorded in [`docs/security/AUDIT_2026-11.md`](docs/security/AUDIT_2026-11.md). It does not change application behavior. [`scripts/security/check_exposure.py`](scripts/security/check_exposure.py) is a read-only status-and-size probe.

### Optional Passkeys

Passkeys are an opt-in addition to existing email/password accounts. Set
`PASSKEYS_ENABLED=true`, `PASSKEY_RP_ID` to the relying-party hostname, and
`PASSKEY_ALLOWED_ORIGINS` to comma-separated exact HTTPS origins before
enabling in production. Run the Django migrations during a normal deploy;
they add Django-owned rate-limit, one-use enrollment-proof, and WebAuthn
challenge tables without rewriting users or bot tables.

An existing signed-in user manages credentials at `/security/passkeys/`.
Adding or revoking requires the current password; adding a later credential
also requires a dedicated, five-minute WebAuthn step-up against a key owned by
the same user. Password and passkey proofs are consumed atomically for one
registration. Device loss requires
another registered passkey or the operator's established identity-verification
and account recovery process. Email possession alone is not recovery.

`/admin/` retains Django Admin's normal password login and staff/superuser
authorization. Its login page links to passkey login, which creates a normal
Django session before Admin applies its normal staff gate. Password login is
the recovery path. Before relying on `SECURE_PROXY_SSL_HEADER`, verify that the
deployment proxy overwrites `X-Forwarded-Proto` and the app server is not
directly reachable.

For rollback, set `PASSKEYS_ENABLED=false` and redeploy; retain migrations and
credential rows. Existing accounts, sessions, passwords, permissions, and API
tokens remain in place. Verify Safari/iOS and desktop authenticator
interoperability after deployment.

For loopback-only PostgreSQL validation, run the disposable harness from an
authorized Docker account:

```bash
./scripts/run_passkey_postgres_disposable_test.sh
```

For prerequisites, result interpretation, Work Cloud limitations, and the
complete safety runbook, see
[`docs/testing/DISPOSABLE_POSTGRESQL_TESTING.md`](docs/testing/DISPOSABLE_POSTGRESQL_TESTING.md).

The harness uses `.venv/bin/python` by default. To validate a separately
audited environment, supply its absolute interpreter path through `PYTHON_BIN`;
relative paths are rejected:

```bash
PYTHON_BIN=/absolute/path/to/python \
  ./scripts/run_passkey_postgres_disposable_test.sh
```

It creates uniquely named PostgreSQL 16 Docker resources, uses an isolated
loopback-only test database, runs the PostgreSQL row-lock regression tests and
full Django suite, then removes only the resources it created. Its deployment
system check uses a long synthetic key and production-like settings with
`DEBUG` disabled, so security warnings fail validation rather than being
confused with development-mode test behavior. The test suites run with
`DEBUG=True`, matching their normal request expectations. Django clones its
explicitly named test database from an ordinary,
run-owned PostgreSQL template database that already contains the `django`
schema; no globally reusable PostgreSQL template is created. It refuses
inherited database URLs and does not load `.env`. See `IMPLEMENTATION_WORK.md`
for the remaining HTTPS Safari/iPhone smoke-test procedure.

After successful disposable database initialization and fresh migrations, the
harness reports migration consistency, deployment security checks, each
PostgreSQL concurrency case individually, the combined and repeated
concurrency runs, the full Django suite, and Django test-database cleanup as
independent `PASS`, `FAIL`, or `NOT_RUN` stages. Migration drift is still a
required failure: a known `core` drift is labeled as pre-existing
`origin/main` drift while remaining checks continue. The final result is
nonzero if any required stage fails.

The run-owned test template contains both `django` and `bot` schemas, while
the PostgreSQL search path remains `django,public`; bot tables are always
schema-qualified. Django clones that template for each test database, and a
PostgreSQL-only session fixture fails before tests if either expected schema is
absent. Its historical `django.dust_signal_reviews` table and disposable
`bot.dust_signal_reviews` fixture table are explicitly included in Django's
PostgreSQL flush set so their foreign keys to the Django-owned user table are
truncated in the same statement;
the Django-managed tables are explicitly qualified with the `django` schema to
avoid relying on connection search-path resolution. The cleanup path does not
use `CASCADE` or alter bot-table ownership. The `bot` schema and any test
tables in it are disposable only; the harness never connects to or changes an
external bot database. PostgreSQL runtime confirmation of this isolation path
remains required from an authorized Docker-capable operator.

---

## Notifications

Push notifications should be emitted by the bot directly through a notifier such as Telegram/Pushover, not routed through the dashboard.

Preferred flow:

```text
Bot detects event -> writes DB -> sends alert
Dashboard observes/reviews state
```

Do not introduce an API between bot and dashboard only for iPhone notifications.

## Development Workflow

This repository uses a mandatory Codex governance workflow.

Read:
- AGENTS.md
- .codex/skills/

`.codex/legacy/subagents/` is archived reference only. It is not part of this required reading list.
