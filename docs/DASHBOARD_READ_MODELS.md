---
doc_id: dashboard-read-models
doc_version: 1.0.0
schema_version: unknown
runtime_min_version: unknown
last_verified_at: 2026-12-30
source_repo: django_render
---

# Django read models

The shared [data contract](DATA_CONTRACT.md) and [KPI registry](KPI_REGISTRY.md)
come from the pinned BinanceBot reader. This page records complementary Django
read models and legacy Telegram diagnostics. See the [Trader Portfolio
guide](V2_TRADER_PORTFOLIO.md) for remote V2 snapshots and the
[Control Tower guide](CONTROL_TOWER.md) for current staff diagnostics.

## Legacy position generation reads

`PositionGeneration` is unmanaged and read-only. The column map was checked
against `ccantero/binancebot` `src/sql` at `5c1ac64e63d761a26f794892e9c3ec13dbc2a334`
(`103`, `104`, `105`, `106`, and `108`, plus the earlier files that create
`bot.portfolio`, `bot.position_lots`, and `bot.bot_healthcheck`). Django reads
`generation_id` UUID primary key, `symbol` `VARCHAR(32)` NOT NULL, `phase`
`VARCHAR(32)` NOT NULL, `opening_provenance` `VARCHAR(32)` NOT NULL,
`created_at` and `updated_at` `TIMESTAMPTZ` NOT NULL, nullable
`hold_admitted_at`, `hold_admission_reason` `VARCHAR(128)`,
`peak_price_since_hold` `NUMERIC(38,18)`, `hold_stop_price` `NUMERIC(38,18)`,
`hold_stop_updated_at`, `hold_stop_reason` `VARCHAR(128)`, and
`hold_strategy_version` `VARCHAR(64)`. The bot check constraint allows phase
`OPEN`, `PARTIAL_PENDING`, `RUNNER`, `FULL_EXIT_PENDING`, `HOLD`, and
`CLOSED`. Opening provenance allows `BOT_BUY`, `ADMITTED_OPEN`,
`MANUAL_IMPORT`, and `EXTERNAL`. `104` does not change this table. `106`
allows one active TRADING generation and one active `HOLD` generation per
symbol. `108` creates `bot.bot_control_ack` and does not change these columns.
`position_lots.generation_id` is UUID NULL. The bot foreign key
`fk_position_lots_generation` references `position_generations`; the Django
field stays a nullable UUID with no relation, so Django does not create or
enforce that key. Bot SQL `012` stores `position_lots` quantity and price
columns, and `portfolio` quantity and price columns, as `NUMERIC(38,18)`.
The existing Django fields for those columns remain `max_digits=36`. The
scratch fixture values fit in both and were read; that pre-existing width was
not changed. Telegram mode uses bot phase semantics exactly: `OPEN`,
`PARTIAL_PENDING`, `RUNNER`, and `FULL_EXIT_PENDING` are TRADING; `HOLD` is
HOLD; those five are active. `CLOSED` is historical and is not an active mode.
One active HOLD and no active TRADING generation is `HOLD`. One active TRADING
generation and no active HOLD is `TRADING`. One of each is `HOLD + TRADING`.
More than one active generation of the same kind, or a phase outside this set,
is `INCONSISTENT`. No active generation is `UNKNOWN (no generation)`. Mode is
not inferred from PnL, SELL events, or the SELL reason label "Holding".

A null `position_lots.generation_id` is a valid documented state, not an error.
One-time generation adoption ran only for BNBUSDT and TRXUSDT, so other symbols
may still have generationless open lots. `/position_mode` labels that open
quantity `generationless (unassigned)`. A material symbol whose open lots are
all generationless stays `UNKNOWN (no generation)`. `/position_modes` keeps
that phase mode and appends ` · unassigned qty` when positive open quantity has
a null `generation_id`, is linked to a `CLOSED` generation, or names a
`generation_id` that is not on a `position_generations` row for that symbol.

`/position_modes` reads material symbols only from the latest
`bot.bot_healthcheck.details`, using `position_classification.material_symbols`
when that object is present and otherwise `material_symbols`. It does not fall
back to `bot.portfolio`. The same healthcheck staleness threshold as
`/buy_status` (`HEALTHCHECK_STALE_MINUTES`, default 15) marks the list stale.
The symbol command shows each active generation separately. Estimated value is
that generation's positive `quantity_open` sum times `portfolio.current_price`,
or `N/A` when the projection price is missing. Take-profit, stop-loss, and
trailing percent are bot environment settings. They are not in healthcheck
details and are not generation columns, so the reply shows `N/A`. The only
per-position stop values available to Django are `hold_stop_price` and
`peak_price_since_hold`.

Inventory lines report active-generation quantity, generationless quantity,
closed-generation open quantity, missing-generation open quantity, open-lot
quantity, and portfolio quantity from separate reads. They are not
synchronized, are not live Binance Spot truth, and are not a reconciliation.
`Quantity comparison` is `MATCH` when open-lot quantity equals portfolio
quantity, `MISMATCH` with the open-lot minus portfolio delta when they differ,
and `UNKNOWN` when portfolio quantity is unavailable. `MATCH` only compares
those aggregates. Closed-generation and missing-generation quantities are
reported on their own lines, so a match does not prove that every open lot
belongs to an active generation, that accounting is intact, or that the
Binance balance agrees.

### Historical verification

The same SQL set was applied to a disposable local PostgreSQL 16 database
named `position_mode_scratch`. Django then read that database through
`format_position_modes` and `format_position_mode`. Those reads completed, and
the rendered modes matched the seeded HOLD, TRADING, mixed, generationless,
and CLOSED-linked rows. A lot whose `generation_id` is not in
`position_generations` is rejected by `fk_position_lots_generation`. Null
`generation_id` is accepted. The dashboard role's production `SELECT` grant
on `bot.position_generations` is still not established by a migration in this
repository. Production grants remain a deployment blocker until an operator
runs, as the dashboard role:

```sql
SELECT has_table_privilege(current_user,'bot.position_generations','SELECT'), has_column_privilege(current_user,'bot.position_lots','generation_id','SELECT');
```

Both values must be true before deploy. Tracking issue:
https://github.com/ccantero/binancebot/issues/10. Permission denied and any
other `DatabaseError` on these commands return `Generation data unavailable
(read error)` with no SQL or secrets. No Django migration is created for these
unmanaged mappings, and this change does not grant privileges.

## Position generation metrics

Source family: read-only Django Telegram diagnostics over
`bot.position_generations`, `bot.position_lots`, `bot.portfolio`, and the
latest healthcheck material-symbol list. These rows describe operator
diagnostics. They are not trading decisions, reconciliation results, or
Binance Spot balances.

| Canonical name | Category | Purpose | Formula | Source of truth | Current producer | Current consumers | Units | Null/unavailable behavior | Do not confuse with | Notes / caveats |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `position_generation_mode` | Diagnostic | Show whether a material symbol's active generations are HOLD, TRADING, both, unknown, or inconsistent. | One active `HOLD` and no active TRADING phase is `HOLD`. One active TRADING phase (`OPEN`, `PARTIAL_PENDING`, `RUNNER`, `FULL_EXIT_PENDING`) and no active `HOLD` is `TRADING`. One of each is `HOLD + TRADING`. No active generation is `UNKNOWN (no generation)`. More than one active generation of the same kind, or a phase outside that set, is `INCONSISTENT`. `CLOSED` is excluded. `/position_modes` appends ` · unassigned qty` when positive open quantity has a null `generation_id`, a `CLOSED` generation, or a `generation_id` that is not on a `position_generations` row for that symbol. The phase word does not change. | `bot.position_generations.phase` for the symbol; unassigned qualifier from `bot.position_lots.quantity_open` and `generation_id`; material universe from latest `bot.bot_healthcheck.details` `position_classification.material_symbols` or `material_symbols` | Django `/position_modes` and `/position_mode` | Telegram operators | enum | Missing healthcheck classification is explicit and is not filled from portfolio. Stale classification is labeled stale and still shown. Database read errors, including permission denied, render a fixed unavailable reply. | SELL reason label "Holding"; PnL sign; portfolio quantity; diagnostics API `active_generation`; a mode for an unassigned lot | Status: `implemented` in Telegram only. The diagnostics API still reports active generation unavailable. Mode is not inferred from PnL, SELL events, or unassigned lots. The summary qualifier does not assign HOLD or TRADING to that quantity. Take-profit, stop-loss, and trailing percent are bot environment settings and render `N/A`. |
| `position_generation_open_qty` | Diagnostic | Positive open FIFO quantity attributed to one generation. | Sum of `position_lots.quantity_open` where `quantity_open > 0` and `generation_id` matches the generation | `bot.position_lots.quantity_open` and `generation_id` | Django `/position_mode` | Telegram operators | base quantity | Zero when the generation has no positive open lots. Lots with null `generation_id` are excluded here. | portfolio quantity; Binance Spot balance | Status: `implemented`. Null `generation_id` is valid and is reported separately as generationless (unassigned), not as this metric. |
| `position_generationless_open_qty` | Diagnostic | Positive open FIFO quantity with no generation assignment. | Sum of `position_lots.quantity_open` where `quantity_open > 0` and `generation_id` is null | `bot.position_lots` | Django `/position_mode` | Telegram operators | base quantity | Zero when every positive open lot has a generation id. | active generation quantity; an error or drift by itself | Status: `implemented`. Generationless lots are a documented state. One-time adoption covered only BNBUSDT and TRXUSDT. A symbol whose open lots are all generationless stays `UNKNOWN (no generation)`. |
| `position_generation_closed_open_qty` | Diagnostic | Positive open FIFO quantity linked to a `CLOSED` generation for the symbol. | Sum of `position_lots.quantity_open` where `quantity_open > 0` and `generation_id` matches a `CLOSED` `position_generations` row for that symbol | `bot.position_lots` and `bot.position_generations.phase` | Django `/position_mode`; `/position_modes` uses the same association only as the ` · unassigned qty` flag | Telegram operators | base quantity | Zero when no positive open lot points at a closed generation. | active generation quantity; generationless quantity; an accounting repair | Status: `implemented`. Reported on its own line. It does not change the phase mode. |
| `position_generation_missing_open_qty` | Diagnostic | Positive open FIFO quantity whose `generation_id` is not on a `position_generations` row for the symbol. | Sum of `position_lots.quantity_open` where `quantity_open > 0`, `generation_id` is not null, and that id is absent from the symbol's `position_generations` rows | `bot.position_lots.generation_id` compared with `bot.position_generations.generation_id` for the same symbol | Django `/position_mode`; `/position_modes` uses the same association only as the ` · unassigned qty` flag | Telegram operators | base quantity | Zero when every non-null open-lot generation id exists on that symbol. Null `generation_id` is generationless, not missing. | generationless quantity; a generation that exists for another symbol but is still absent here | Status: `implemented`. Reported on its own line. It does not change the phase mode. |
| `position_generation_inventory_consistency` | Diagnostic | Compare open-lot quantity with portfolio quantity for one symbol. | `MATCH` when open-lot quantity equals portfolio quantity. `MISMATCH` also shows open-lot quantity minus portfolio quantity. `UNKNOWN` when portfolio quantity cannot be read. Closed-generation, missing-generation, and generationless quantities are separate lines and do not flip `MATCH` by themselves. | Separate reads of `position_lots.quantity_open` and `portfolio.quantity` | Django `/position_mode` | Telegram operators | enum | `UNKNOWN` when the portfolio row or quantity is missing. Read errors replace the whole reply with the fixed unavailable message. | bot reconciliation; Binance Spot balance; `quantity_drift_count`; proof that every open lot belongs to an active generation | Status: `implemented`. The reply says the comparison only uses these aggregate quantities from separate reads and does not prove accounting integrity or the Binance balance. Estimated value uses `portfolio.current_price` only as a display product. |

## Operational Health Diagnostics

Source family: latest `bot_healthcheck.details`, dashboard health cards, and
Telegram `/health` consumers.

| Canonical name | Category | Purpose | Formula | Source of truth | Current producer | Current consumers | Units | Null/unavailable behavior | Do not confuse with | Notes / caveats |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `disk_usage` | Diagnostic | Show VPS disk pressure for bot-owned operational storage. | Bot-produced payload with filesystem, total/used/free bytes, used percent, status, thresholds, and source. | `bot_healthcheck.details.disk_usage` | Bot healthcheck | Django dashboard, Telegram `/health` | bytes, percent, enum | Missing or malformed payload renders unavailable. | Django/Render host disk usage | Django must not measure VPS disk directly, call SSH, or label Django host disk as VPS health. |

## Portfolio Status

Source family: Django `/portfolio_status` over open `position_lots`,
`portfolio.current_price`, latest healthcheck details, and UTC-day linked lot
closures. These are read-only dashboard metrics and do not change accounting or
trading behavior.

| Canonical name | Category | Purpose | Formula | Source of truth | Current producer | Current consumers | Units | Null/unavailable behavior | Do not confuse with | Notes / caveats |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `portfolio_status_24h_equity_drivers` | Diagnostic | Reserved compact section for symbol-level valuation attribution for the 24h portfolio equity movement. | Currently unavailable in Django; future verified attribution would compare current per-symbol open-lot valuation with a verified persisted prior symbol valuation source and display `Open-position contribution` rather than `Explained`. | No verified Django read path for symbol-level 24h attribution is wired in the current implementation | Django `/portfolio_status` | Telegram operators | unavailable; future symbol, USDT, percent, contribution USDT | Current section renders `unavailable`. Missing evidence is not backfilled or inferred. | current unrealized contributors; realized PnL; SELL coverage; Binance account statement | Valuation attribution only. It does not infer SELL coverage, does not call Binance, does not mutate bot-owned tables, and may not explain free-USDT changes. |

## V2 mobile evidence

The on-demand `V2_RUNTIME` version 2 reconciliation reports a completed Worker cycle
(process-local count, UTC time), pending BUYs, unresolved BUYs and all-side
SUBMITTING and UNKNOWN counts, outstanding BUY commitments and journal cash
(decimal USDT), conservative free slots with unpriced holdings and unresolved BUY assets reserved,
positive holdings and active lot counts at the economic anchor. Optional
Spot free USDT is a separate signed observation with its own time. Missing
evidence is unknown. The current-tip receipt expires within 60 seconds.
Compare fresh cycles under the same approved release to check progress.
These observations are neither an admission forecast nor a continuous
availability metric.
