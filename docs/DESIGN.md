---
doc_id: design
doc_version: 1.1.51
schema_version: unknown
runtime_min_version: unknown
last_verified_at: 2026-12-16
source_repo: django_render
---

# Django Dashboard — Design Notes

## Design Principle

The dashboard is an operator console, not a trading engine.

It should make the system observable, understandable, and auditable without hiding uncertainty or mutating accounting state directly.

The system should favor observability, schema transparency, reproducible
diagnostics, and explicit version visibility over implicit operator knowledge.

Operators and AI tooling should be able to determine runtime version, schema
version, documentation freshness, contract freshness, and projection freshness
without manually inspecting repository history.

The deployed app version is the root `VERSION` SemVer. `1.0.0` is the initial
baseline. The current file is `3.3.0`. `doc_version` in these files is not that version. The shared footer
and `GET /version/` show the app version and the short commit. The Buenos
Aires time is the explicit `DEPLOYED_AT` or `stamp_build` instant, or
`unknown` when neither was recorded. Schema version, strategy version, and
log `app_version` are still `unknown` until a later task wires them.

---

## UX Goals

- Show the current bot status quickly.
- [Manual BUY](PWA_BUY.md) restores the last published operation across sessions, requires confirmation and distinguishes publication, uncertainty, failure and execution.
- Show pause and resume as a requested `core_botcontrol` state for a staff or superuser session. Ask for confirmation before recording any pause request, allow an optional reason, and do not present the row as proof that the bot stopped or resumed. If the browser cannot tell whether the request landed, say "Resultado incierto", show the saved row, and let the operator retry explicitly.
- Surface operational risks before financial KPIs.
- Make dust/drift signals understandable to a human operator.
- Prevent accidental direct DB corrections.
- Guide users toward the manual correction workflow.
- Keep all correction requests explicit and auditable.
- Follow the operating-system color scheme, with dark as the default, and give each surface an explicit text color.

---

## Dashboard Sections

Dashboard operator pages are implemented in the `dashboard` Django app.

### Main dashboard

Home dashboard responsibility: concise operator console for health, urgent action, reconciliation, performance, and latest activity.

- Compact Bot Health card with normalized health badge, status, heartbeat age, read-only state, and latest message
- Compact Disk Usage card for bot VPS disk usage from latest `bot.bot_healthcheck.details.disk_usage`, showing source, filesystem, used percent, free GB, and status when available
- Compact Inventory Integrity card with material positions, portfolio-vs-lots drift, reconciliation status, and muted tolerance/missing-price details
- Compact Analytics card that links to deferred KPI detail instead of computing full-history metrics on the homepage
- Detailed PnL-by-symbol and PnL-by-day history is intentionally deferred to Analytics rather than built for the homepage
- Compact latest operations table, capped at four rows
- Compact Active Operational Issues dust summary with at most five unresolved critical/warning signals
- Informational Residuals summary with count, approximate exposure, and latest detection timestamp; info-only residuals are not promoted to active issues
- Lightweight open FIFO lot exit-status section that links to the full Exit Status page without loading SELL diagnostics by default. Stablecoin cash balances and pure SPOT/projection balances without open lots are explicitly outside this SELL-candidate view.
- Compact BUY / Cooldown card from latest healthcheck details and compact churn summary counts from read-only recent operation history
- Link to the full Dust / Residuals dashboard
- Link to Analytics

### Analytics dashboard

Analytics dashboard responsibility: Performance analysis: KPIs, fees, PnL breakdowns, historical tables.
Analytics read-model output may be cached briefly because the page is read-only and historical aggregates are intentionally deferred away from the homepage. The cache key is `dashboard:analytics_context:v2`. It stores a pickle-safe snapshot rather than live unmanaged model instances. The page consumes dict and scalar KPI, fee, and table fields from that snapshot. A cache read or write that fails at the cache boundary rebuilds or still renders the fresh page. A failure while building the read model is not hidden as a cache miss.

- Performance KPI cards:
  - net realized PnL
  - total fees USDT
  - win rate
  - average win and average loss
  - profit factor
  - gross deployed capital
  - manual/accounting adjustment PnL
- Fees USDT summary
- Fees by asset
- PnL by symbol
- PnL by day

### Operational Trading KPIs v2

- `/dashboard/operational-kpis/` is a compact read-only analysis page for strategy-version summaries, hold-time analytics, same-symbol SELL→BUY churn, and fee efficiency.
- Filters: date range, strategy version, symbol, and churn threshold minutes.
- Historical rows without `strategy_version` are shown as `unversioned`.
- Manual/accounting-only corrections are excluded from trading-quality metrics when the operation payload identifies them.
- Strategy-level churn frequency uses same-symbol reentries divided by eligible FILLED SELLs, matching the churn table denominator; ratio values are labeled as percentages in the UI.

### Future Capital and Exit Observability

- Trapped-capital and capital-days concepts should help operators identify
  inventory that consumes opportunity or stays open longer than intended.
- Holding-efficiency views should stay operational and comparative, not audited
  accounting statements.
- Time-based exit dry-run visibility should show what the bot would have done
  under stable strategy rules without executing trades from Django.
- These views should consume bot-owned reports or shared-contract fields and
  avoid deriving new truth from portfolio projections alone.

### Exit Status and Churn / Cooldown

- `/dashboard/exit-status/` carries bounded recent SELL diagnostics for
  open-lot symbols while the homepage stays compact; missing diagnostics should
  degrade to `Review`, and a failed diagnostics read should render
  `Diagnostics unavailable`.
- `/dashboard/churn/` carries recent read-only SELL→BUY re-entry gaps, under
  15-minute counts, and linked preceding SELL realized PnL when available.
- Cooldown copy should name loss/stop-loss, take-profit, and recent-sell
  re-entry blocks in human language; absent optional detail keys must not hide
  the stable reason.
- BUY cooldown diagnostics should prefer bot-persisted healthcheck metadata
  over placeholders. When context exists, nullable SELL reasons render as
  `not provided`, missing context renders as `unknown`, negative realized PnL
  classifications explicitly say the cooldown was triggered from negative
  realized PnL, and legacy `sell` / `generic_sell` cooldown types stay
  readable. Django must not infer cooldown decisions independently.

### Planned Position Status / Sell Explainability

The planned PWA Position Status view extends Exit Status with a compact,
material-first explanation of each effective open position. It should show
human status, canonical reason, evidence age, and price/PnL freshness while
summarizing dust separately. Normal strategy holds must be visually healthy;
SELL pipeline blocks must be visibly distinct. The view consumes bot-owned
SELL evidence and shared projections, translates reasons for operators, and
does not reimplement SellService logic or add direct Binance calls.

### Public and auth pages

- Home page at `/`
- Login and logout pages
- Public demo dashboard at `/dashboard/demo/`
- Public app liveness endpoint at `/health/`
- Public deploy version endpoint at `/version/` and the shared footer label
- About-me page at `/me`
- Thanks page at `/thanks/`
- Optional credential settings at `/security/passkeys/` when `PASSKEYS_ENABLED`
  is enabled; existing accounts enroll without identity migration.
- Optional discoverable passkey sign-in on `/login/`; password form remains
  available for fallback and recovery.

Passkey enrollment/revocation require fresh password reauthentication and
CSRF-protected POSTs. Subsequent enrollment also requires a dedicated
user-bound WebAuthn assertion; proof grants are short-lived and atomically
one-use. The step-up flow does not invoke normal login or rotate/change the
authenticated identity.

The passkey settings page is mobile-first and Spanish-language. It presents
registered credentials with their name, creation date, last-use date, and a
deliberate password-authorized revocation disclosure. Enrollment guidance is
ordered as password confirmation, existing-passkey confirmation when needed,
credential naming, and device authentication. Browser guidance is presentation
only; the existing server-side proof, ownership, CSRF, and authorization checks
remain authoritative. The email address alone is not an account-recovery path.
If password reauthentication fails, the page clears its enrollment guidance
state and requires the user to repeat the required checks. Credential names are
trimmed in the field before registration; an empty name is rejected with a
localized message before a WebAuthn request begins. These client-side checks
improve guidance only; the server remains authoritative.

The Admin page continues to use Django's standard password form and enforces
the existing staff/superuser check after passkey login. Device recovery uses
another registered credential or established operator identity verification;
email-only recovery is not introduced. The public currency PWA scope stays
`/currencyconverter/`. Its service worker cache name is `calculadora-uva-v4`. The Valores usados rows are one line each, name on the left and quote on the right, with no quote date or provider name in that block.
The calculator results card uses the shared theme variables in dark and light.

Dashboard and Telegram `/health` Disk Usage are operator-console diagnostics,
not public liveness checks. They prefer latest
`bot.bot_healthcheck.details.disk_usage` and should label the source, such as
`Bot VPS`, whenever the payload provides it. If bot-persisted disk information
is missing or malformed, the output renders `Unavailable` and the rest of the
dashboard or Telegram health message should continue loading normally. Django
does not measure VPS disk directly and must not present Django/Render host disk
usage as VPS health.

### Dust / Residuals

Source: `bot.dust_detections`

Shows:

- grouped detections
- 25-row pagination
- symbol, severity, reason, event type, and review filters
- severity
- reason
- event type
- latest run id
- approximate exposure
- estimated delta
- suggested action
- review status
- operator guidance
- linked correction status

### Dust detail

Shows latest grouped signal details:

- spot quantity
- open lot quantity
- quantity delta
- price USDT
- estimated values
- payload
- run id
- manual review actions
- correction status for the latest detection and raw detections

### Manual corrections

Source: `bot.manual_corrections`

Shows:

- pending/applied/rejected/failed correction requests
- correction detail
- request metadata
- error message if failed
- payload

### Telegram mobile diagnostics

Source: shared bot tables only.

The existing Telegram webhook supports concise, allowlisted, read-only operator
commands:

- `/help`
- `/health`
- `/buy_status`
- `/portfolio_status`
- `/position SYMBOL`
- `/position_modes`
- `/position_mode SYMBOL`
- `/last_sell SYMBOL`
- `/why_not_sell SYMBOL`

`/position_modes` and `/position_mode` are read-only. They report the persisted
generation phase of material positions. Mode is `HOLD` when the only active
generation is `HOLD`, `TRADING` when the only active generation is `OPEN`,
`PARTIAL_PENDING`, `RUNNER`, or `FULL_EXIT_PENDING`, and `HOLD + TRADING` when
one of each is active. `CLOSED` generations are historical and do not set the
mode. No active generation, including a material symbol whose open lots all
have a null `generation_id`, is `UNKNOWN (no generation)`. More than one active
generation of the same kind, or a phase outside the known set, is
`INCONSISTENT`. The material list comes only from the latest healthcheck
classification. A missing classification is stated explicitly and is not
replaced with `bot.portfolio`. Stale healthchecks are still shown and labeled
stale. Null `generation_id` lots are labeled `generationless (unassigned)`;
that state is valid. One-time generation adoption ran only for BNBUSDT and
TRXUSDT, so other symbols may have generationless lots. When a material symbol
has positive open quantity with a null `generation_id`, a `CLOSED` generation,
or a `generation_id` that is not on that symbol's `position_generations` rows,
`/position_modes` keeps the phase mode and appends ` · unassigned qty` (for
example `HOLD · unassigned qty`). That qualifier does not assign a mode to the
unassigned quantity. Take-profit, stop-loss, and trailing percent are bot
environment settings. They are not in healthcheck details or generation rows,
so the symbol reply shows `N/A`. The only per-position stop fields the reply
can show are `peak_price_since_hold` and `hold_stop_price`.

`/position_mode` reports `Quantity comparison` as `MATCH` when open-lot
quantity equals portfolio quantity, `MISMATCH` with the open-lot minus
portfolio delta when they differ, and `UNKNOWN` when portfolio quantity is
missing. It also reports closed-generation open quantity and missing-generation
open quantity separately. `MATCH` does not mean every open lot belongs to an
active generation, and it does not prove accounting integrity or the Binance
balance. The reads stay separate and are not a reconciliation.

`/position_modes` does not drop material symbols to fit one Telegram message.
`diagnostic_response` may return a list of HTML strings. The webhook sends that
list in order. Every chunk is at most 4096 characters. Lines that are longer
than that are split outside HTML tags and entities, and an open `<b>` or
`<code>` is closed at the end of the chunk and reopened on the next one. If a
chunk send fails, the failure is logged and later chunks are not sent. There
is no automatic retry. Existing commands still return one string, or a
`{text, photo}` object for `/portfolio_status`.

Messages use Telegram HTML parse mode, escape dynamic values before rendering,
and should stay compact enough for mobile review. `/help` should act as a compact
operator guide. `/health` should keep bot heartbeat and position counts first,
then show `Disk Usage` with source, filesystem, used percent, free GB, and the
same bot-owned available/unavailable state as the dashboard. Skipped/rejected SELL
diagnostics should lead with a plain
language interpretation and suggested action before lower-level event fields.
Dust/drift alerts should use human labels, expose raw reason/event identifiers in
details, and explicitly call out tiny dust values below `0.01 USDT` without
making them look like large incidents. `/buy_status` is conservative
about exposure rather than pessimistic about missing optional fields: effective
positions are `material + unknown`, dust is explicitly non-blocking, missing free
USDT renders as `diagnostic unavailable`, and a missing latest BUY reason renders
as `unavailable` without blocking capacity. Its mobile summary separates
Capacity, Positions, Material exposure, Dust exposure, Latest BUY, and Status;
sorts material exposure by approximate USDT value; displays up to configured
`MAX_POSITIONS` capacity when Telegram's 4096-character limit permits, with an
omission count when rows do not fit;
shows approximate unrealized PnL for displayed material rows when
`bot.portfolio` provides usable quantity, entry price, and current price; lists
dust symbols only when there are five or fewer; and keeps missing or non-positive
projection prices visibly unavailable rather than silently turning them into
zero. Material/dust exposure rows must be defensively bucketed by
`quantity * current_price` at `DUST_MIN_NOTIONAL_USDT` even when healthcheck
symbol lists are incomplete or stale, so a below-threshold residual is never
promoted into Material Exposure. Missing, invalid, or non-positive entry prices
render PnL as unavailable.
Capacity and latest BUY blockers remain separate so “slots
available” can coexist with “insufficient free USDT.” It uses
`diagnostic_unavailable` only when required inputs such as position
classification or max-position config cannot be read. Inline keyboard buttons,
if added later, must be navigation or refresh controls only and must never
trigger trading.

`/buy_status` includes a compact PnL section that separates open-position PnL
from realized PnL for the current UTC calendar day. Open-position PnL sums all
material rows with the same `bot.portfolio` projection formula used by each
position row; the configured-capacity and Telegram-length bounds apply only to the visible
list and do not cap the summary. If any material row lacks usable valuation or
entry-price data, the summary renders `unavailable` rather than presenting a
partial value as complete.

The `Realized today (UTC)` value sums `bot.lot_closures.realized_pnl` for linked
operations whose `executed_at`, falling back to `created_at` only when
`executed_at` is null, is inside `[00:00 UTC, next 00:00 UTC)`. This matches
Analytics PnL-by-day grouping. It does not subtract normalized fees and is
neither Binance's proprietary "Today's PNL" calculation nor the Daily Audit
rolling previous-24h window.

`/portfolio_status` is a distinct performance view, not an extension of BUY
capacity. It aggregates positive open `position_lots` by symbol for quantity and
cost basis, joins `portfolio.current_price` only for current projection
valuation, and reads free USDT from latest healthcheck details. Current open
value and equity include every valued open-lot position, including dust.
Aggregate unrealized PnL and contributor ranking include material exposure at
or above `5 USDT`. A missing/non-positive price on any open-lot symbol makes
open value and equity unavailable because the position cannot be safely
valued or classified. On the live command path, a projection
timestamp missing or older than the configured healthcheck stale threshold is
also unavailable. Free USDT follows the same latest-healthcheck freshness rule.
Missing/non-positive lot entry data makes aggregate unrealized PnL and
contributors unavailable while current valuation may remain usable.

Best and worst contributors are ranked by unrealized USDT PnL among material
positions with complete quantity, cost-basis, and current-price data. Realized
today uses the same UTC operation-timestamp rule as `/buy_status` and Analytics.
After the unchanged `Total` block, `/portfolio_status` renders a compact
`Performance` section. `Portfolio equity` contains the snapshot-backed
24h/7d/30d equity changes. `24h equity drivers` is reserved for symbol-level
24h valuation attribution, but the current Django implementation renders it as
`unavailable` because no verified symbol-level attribution source is wired in
the dashboard snapshot read path. Django does not invent contributors, add
unverified snapshot-column dependencies, or infer SELL coverage. If a future
verified attribution payload is added, its compact total line should use
observational wording such as `Open-position contribution` rather than
`Explained`, because open-position valuation does not necessarily account for
SELLs, realized PnL, free-USDT changes, dust, or other portfolio movement.
`Today's trading (UTC)` contains `Realized PnL`, using the same current UTC
calendar-day closed-trade realization source. `Open positions` contains
`Unrealized now`, using the same current open-lot unrealized PnL value that
previously appeared as `Unrealized`. The former top contributor block is labeled
`Current unrealized contributors` so it is visibly separate from 24h equity
attribution. The labels intentionally avoid implying that current UTC realized
PnL or current unrealized PnL explains the snapshot-backed 24h equity move,
which can include free-USDT and open-value changes between snapshots. Missing
current valuation/cost-basis evidence still renders the current open-position
line as `unavailable`.
The 24h/7d/30d fields use persisted `bot.portfolio_snapshots` only when
`source = "bot_cycle"`, `notes.portfolio_equity_usdt` is a valid positive
decimal, and the latest usable snapshot is fresh enough for comparison.
`portfolio_equity_usdt` is the only canonical historical equity source;
`portfolio_sync_from_api`, `open_value_usdt`, and other snapshot fields are not
fallbacks. Historical comparison points must also be close to the requested
horizon: 24h accepts 18-30h old snapshots, 7d accepts 6-8d old snapshots, and
30d accepts 28-32d old snapshots. Each missing, incomplete, wrong-source, too
recent, or too old window remains `unavailable`; missing history is never
converted to zero, interpolated, or backfilled. A transport-agnostic chart
renderer generates the initial 7-day equity PNG on demand from in-memory
canonical bot-cycle snapshot points. The PNG path uses a display-only visual
series: 7-day chart points are bucketed to a bounded maximum, the last valid
point in each time bucket is retained, and points with an absolute jump above
25% from the previously accepted visual point are excluded from the chart only.
This visual filtering does not affect the textual 24h/7d/30d change
calculations. Telegram sends that PNG as a photo with the text summary as
caption when possible, falls back to text if image sending fails, and sends text
only with `Chart: unavailable, not enough history` when fewer than two usable
visual 7-day points remain.

When the latest bot healthcheck carries persisted reconciliation
`inventory_warnings`, `/buy_status` may add a compact operator-facing section
for `WARNING`/`CRITICAL` items only. The section should be capped for mobile
readability, humanize known reasons, and use the bot-provided notional or
valuation state rather than rebuilding diagnostics inside Django. The BUY /
Cooldown card may show only the compact warning count so the homepage remains
lightweight.

Inventory warning UX should distinguish accounting drift, stale projection,
dust-only residuals, and material inventory mismatches. When bot payloads expose
enough source metadata, Django and Telegram should show compact hints such as
lots/Spot reconciled, portfolio projection may be stale, or inventory warning
count, without turning those hints into dashboard-side correction logic.

### Daily Trading Audit

If Django later exposes Daily Trading Audit output, it should be designed as a
review page rather than a second accounting engine. The page should present the
bot-produced summary in operator terms such as actions, non-actions,
starting/ending USDT, realized PnL and fees, churn/re-entry candidates, and
inventory warnings.

---

## Operator Guidance

Guidance should favor safety:

- Never classify unknown signals as safe.
- Use “Unclassified signal / needs review” as fallback.
- Use approximate values only for prioritization.
- Display “Do not correct from DB directly. Use manual correction workflow.”
- For inventory mismatch work, direct operators to the bot-side analyzer,
  manual correction CLI, and portfolio sync script rather than adding Django
  mutation tools.

Recommended labels:

- Below min notional
- Lots > Binance
- Binance > Lots
- Possible incomplete sell
- Unclassified signal

Position exit status should map known persisted SELL reasons conservatively:

- `stop_loss_not_reached` / `take_profit_not_reached` -> `Holding`
- `rounded_quantity_zero` -> `Dust / Unsellable`
- `quantity_below_min_notional` -> `Dust / Below minNotional`
- `quantity_below_min_qty` -> `Dust / Below minQty`
- `insufficient_binance_balance` -> `Drift / Review needed`
- `no_open_lots` -> `No accounting inventory`
- `exchange_filter_missing` -> `Metadata issue`
- `read_only` -> `Read-only`
- positive-PnL `stop_loss_reached` -> `Anomaly`

Mapped reasons should show a human interpretation and suggested next step.
Unmapped non-empty reasons fall back to `Review`, never `Unknown`.

---

## Manual Correction Request Design

The dashboard form creates only a request.

It must show a safety confirmation:

- This does not execute Binance orders.
- This does not convert dust.
- This is an accounting correction request.
- Bot-owned service/CLI must apply it.

When a dust detection is linked to a `PENDING` or `APPLIED` correction through `source_detection_id`, the dashboard should disable the create action and show a clear message. This is only click-prevention UX; bot-side duplicate prevention remains the source of truth.

For `CLOSE_LOTS_EXTERNAL_SELL`, prefill quantity only when safe:

```text
quantity = open_lot_quantity - spot_quantity
only when open_lot_quantity > spot_quantity
```

Never prefill a negative quantity.

Validated operator case:

- For a reviewed external/manual balance loss where `spot_quantity = 0` and `open_lot_quantity > 0`, the expected request is usually `CLOSE_LOTS_EXTERNAL_SELL`.
- The request should keep `status = PENDING`, a positive quantity, reviewed price, reason, requester identity, `source_detection_id` when available, and dashboard provenance in payload.
- Labels should make Binance Small Amount Exchange / manual dust conversion understandable to operators when the raw detection reason is broader, such as `earn_or_external_transfer`.
- Historical detections should stay visible as audit history after correction, but current views should avoid making old rows look newly unresolved.
- Review/ignore/external-or-Earn state suppresses Telegram paging only; it does not delete persisted detections or mutate accounting state.

---

## Decimal and Formatting Rules

- Treat financial values as Decimal.
- Round only for display.
- Count and warn on missing prices instead of silently treating them as zero.
- Do not write rounded display values back to DB.
- Do not recalculate trading PnL in the dashboard unless the contract defines the source fields.
- Wave 8 Phase 1 performance KPIs use `lot_closures.realized_pnl` and `trade_operations.fee_amount_in_quote`.
- Operational Trading KPIs v2 use the same Decimal-safe fee source, ignore missing timestamps for hold/churn metrics, and only show fee ratios when the denominator is positive.
- PnL by day uses the linked trade operation `executed_at` timestamp, falling back to `created_at`; closures without a linked operation timestamp are excluded only from the day table.
- Show profit factor as N/A when gross loss is zero.
- Label gross deployed capital as approximate because it is based on FILLED BUY quote value, not audited capital efficiency.

---

## Notifications

Notifications should be produced by the bot directly. The dashboard should display alert state but should not be a required relay for critical events.

Preferred:

```text
Bot -> Telegram/Pushover
Dashboard -> review UI
```

## API / Admin Behavior

- Currency and exchange-rate resources expose read access to unauthenticated users and write access to authenticated users through DRF permissions.
- Profile API uses token authentication. Anonymous access is denied, creation is staff or superuser only, new passwords run `AUTH_PASSWORD_VALIDATORS` against the submitted email and name, a non-staff user can list and retrieve only their own profile, and an authenticated user can change only their own profile.
- Django admin is enabled at `/admin/` for registered models.
- API schema and Swagger UI are available through drf-spectacular.
