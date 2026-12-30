---
doc_id: data-contract
doc_version: 1.0.110
schema_version: unknown
runtime_min_version: unknown
last_verified_at: 2026-12-30
source_repo: binanceBot
---

> **Legacy V1 reference.** The current V2 [persisted data contract](v2/DATA_CONTRACT.md) has
> authority for V2. The retained material below documents V1 or earlier
> compatibility work. V1 is permanently retired. The V2 [remote portfolio
> publication contract](v2/DATA_CONTRACT.md#remote-portfolio-publication-v1)
> defines the compact read-only PostgreSQL integration for Django.

### V2 BUY acceptance target

The [versioned V2 BUY target](v2/DATA_CONTRACT.md#buy-admission-target-and-historical-compatibility)
defines scoped asset capacity, terminal versus wait results and compatibility
with historical admissions. The [companion portfolio and Trader contract](v2/DATA_CONTRACT.md#companion-portfolio-and-trader-acceptance)
documents the Django acceptance work for portfolio, request status and
Control Tower. The [versioned Worker rule](v2/DATA_CONTRACT.md#versioned-worker-trading-capacity)
adds terminal CAPACITY_FULL and TRADING-only slot usage. The
[acquisition scope contract](v2/DATA_CONTRACT.md#versioned-buy-acquisition-scope)
defines direct HOLD receipts and the immutable admission plan used for
recovery and replay. The [portfolio fields](v2/DATA_CONTRACT.md#portfolio-snapshot-json-130)
report TRADING-only capacity and distinguish its uncertainty from the whole-asset
valuation. Coordinate the pin of the dependent portfolio reader with rollout. The
[venue admission contract](v2/DATA_CONTRACT.md#versioned-buy-venue-admission)
defines the terminal market and filter codes and the temporary venue
evidence wait. The [journal cash contract](v2/DATA_CONTRACT.md#versioned-buy-journal-cash-wait)
defines INSUFFICIENT_FUNDS as a wait reason when outstanding reservations
leave too little journal cash. Request status consumers use the stored
status, terminal code and wait reason.

### V2 reviewed external credits

The [V2 journal contract](v2/DATA_CONTRACT.md#reviewed-external-credits)
defines reviewed dividends, airdrops, rewards and other external inventory
credits, including signed references and reader compatibility for active
and fenced stopped runtimes. It specifies the immutable journal anchor and
canonical projection checks used before an atomic correction.

### Control Tower

Control Tower evidence uses the dedicated
[V2 operational contract](v2/DATA_CONTRACT.md#control-tower-operational-evidence-v1).

### Independent V2 T0 compatibility extension

The bounded Binance-first collector now preserves GET-only account/order/fill
evidence with explicit history gaps, reviewed retained basis and idempotent
initialization through the existing V2 journal. See the
[T0 runbook](v2/T0_MIGRATION_RUNBOOK.md#collected-binance-first-t0-development-api).
No V1 or dashboard contract, migration or accounting formula changes. Real
account access and operational activation still require separate authorization.

V2's existing InitialState supports opt-in accounting rules 0.0.2
for partial opening basis, ordered historical components and typed T0 evidence.
The authoritative definitions are in [docs/v2/DATA_CONTRACT.md](v2/DATA_CONTRACT.md).
V1 inventory, accounting, database and dashboard read-model semantics below are
unchanged. Dedicated V2 migrations now persist rules 0.0.1 and 0.0.2. A stream
is pinned by InitialState; envelope/payload disagreement and mixed rules fail
closed. Canonical JSONB preserves component allocations, unknown costs and
immutable correction provenance. Restricted-role restart/replay is tested only
with synthetic inputs. No operational T0, consumer access or activation is
authorized. A paired dashboard contract is unavailable in this checkout; its
review remains a blocker before any V2 dashboard consumption.

### Binance versus bot inventory comparison

`src/scripts/compare_binance_bot_inventory.py` is a read-only diagnostic that
composes three logical datasets. `BINANCE` groups non-zero Spot balances by
normalized asset symbol and exposes free, locked, total, and estimated USDT
value. `BOT` groups positive `position_lots.quantity_open` by symbol and
generation, adds every active generation even when it owns zero open lots,
and reports normalized lifecycle phase, estimated value, materiality, and
capacity-relevant lifecycle evidence without assigning a slot to the row.
Generationless positive lots remain explicit. The lot and active-generation
queries execute in one PostgreSQL `REPEATABLE READ READ ONLY` transaction whose
read-only and isolation settings are verified before either inventory query.
Decimal database quantities are retained without the repository's legacy float
presentation conversion.

`COMPARISON` is the symbol-level full outer union of those datasets. Its
quantity classification is one of `BINANCE_ONLY`, `BOT_ONLY`,
`QUANTITY_MISMATCH`, `MATCH`, or `UNKNOWN`, using `DRIFT_QTY_TOLERANCE`
(default `0.00000001`). This global epsilon is the existing reconciliation
contract; Binance `LOT_SIZE.stepSize` is an order-normalization/sellability
constraint, not an accounting equality tolerance. No authoritative
asset-specific accounting precision exists, so metadata and each comparison
row expose `GLOBAL_DRIFT_QTY_TOLERANCE_NO_ASSET_PRECISION`. A non-zero delta
inside the epsilon is upgraded to `QUANTITY_MISMATCH` when its known value is
at least `DUST_MIN_NOTIONAL_USDT`; if that delta cannot be valued, its quantity
classification is `UNKNOWN` rather than an asserted match. Lifecycle anomalies
are independent values:
`ACTIVE_TRADING_WITH_ZERO_INVENTORY` and
`ACTIVE_TRADING_WITH_DUST_INVENTORY`. Therefore an aggregate quantity match
does not prove generation ownership, and an anomaly does not by itself prove
exchange/local quantity drift.

USDT values use Binance GET-only prices when available. Missing valuation is
preserved as unavailable and current BUY classification remains conservative.
Slot occupancy delegates to `PositionClassificationService` with active
generation facts and exists only on the symbol-level COMPARISON row. BOT rows
expose `capacity_lifecycle_evidence` (`ACTIVE_TRADING`, `ACTIVE_HOLD`,
`GENERATIONLESS`, or `INACTIVE_OR_MISSING`) and must not be summed as slots.
This report does not define or alter capacity policy. The
Binance and local observation timestamps, skew, quantity tolerance, and dust
threshold are included in metadata. When either timestamp is unavailable or
the skew exceeds the configured bound, `discrepancy_classification` is
`UNKNOWN` and `raw_quantity_classification` preserves the arithmetic result
for inspection. The report is evidence, not an accounting repair or proof of
execution attribution.

The reused Binance portfolio collector marks the quantity snapshot `COMPLETE`
only when the account response contains a valid balance list and every balance
row is structurally valid. For a complete snapshot, comparison evidence
distinguishes `REPORTED_NONZERO`, `EXPLICIT_ZERO`, and
`ABSENT_FROM_COMPLETE_SNAPSHOT`; local positive inventory with either of the
latter two states is `BOT_ONLY`. For an incomplete snapshot, absent symbols are
`UNKNOWN_INCOMPLETE_SNAPSHOT` and cannot establish zero Binance inventory or a
`BOT_ONLY` finding. Binance API failure remains a failed command, not an empty
snapshot.

### Global SELL inventory eligibility diagnostic

`src/scripts/diagnose_sell_inventory.py` is the single production diagnostic
entry point for cross-asset SELL-inventory eligibility. It composes, without
mutating, the live Binance account snapshot, all-symbol prices and exchange
filters, positive `portfolio` projection rows, positive open
`position_lots`, active `position_generations`, and bounded recent per-symbol
SELL decisions, trade operations, and execution intents. PostgreSQL rows share
one verified `REPEATABLE READ READ ONLY` snapshot. Binance uses an exact
GET-only transport allowlist and three normal requests; no order, cancel,
transfer, or service-control endpoint exists in the command.

Each asset preserves separate quantities for Binance total/free/locked,
portfolio projection, total open lots, projected generation-scoped SELL
eligibility, and persisted quantity actually selected by SELL. Generation rows
remain distinct. `position_lots` stays accounting truth; portfolio entry/current
prices are valuation and runtime-strategy evidence only. Slot occupancy reuses
`PositionClassificationService`. BNB retains accounting/mismatch output but is
`NOT_APPLICABLE` for normal trading eligibility.

Inventory status is `MATCH`, `MISMATCH`, or `UNKNOWN`. Exit eligibility is
`MATCH`, `BLOCKED`, `UNKNOWN`, or `NOT_APPLICABLE`. A report-level result uses
`UNKNOWN` for incomplete/non-comparable collection, then `BLOCKED`,
`MISMATCH`, or `MATCH` by finding severity. Exit code zero means collection
completed; it is not a healthy-inventory assertion. Missing rows, source
failure, row/symbol caps, unvalued inventory, snapshot skew, retained-history
gaps, or stale pre-position events never become success.

`HOLD_GENERATION_DUST_SHADOWS_TRADING_GENERATION` requires all of the following:
current material symbol inventory; distinct current HOLD and TRADING ownership;
a HOLD stop currently selecting a dust-sized HOLD generation; a persisted SELL
quantity matching that generation; same-run `sell_signal_detected` and terminal
filter rejection; and positive unselected TRADING quantity. The diagnostic
does not infer this root cause from aggregate quantity alone. Events preceding
the oldest currently open lot are excluded. Bounded events can prove a
threshold crossing while the bot operated, but absence of such an event remains
unknown rather than proving no crossing.

One exclusively created private directory contains `report.json`, `SUMMARY.md`,
`raw.json`, and `SHA256SUMS`; files are mode 0600 and the directory is 0700.
The SHA-256 manifest provides integrity, not authenticity. Output is bot-local
operator evidence, not a dashboard/shared database contract, repair plan, or
monitoring subsystem.

`raw.json` remains capped at 8 MiB. When its ordinary serialization would
exceed that bound, the writer replaces only persisted SELL-event `payload`
objects with deterministic sanitized-payload SHA-256 and byte-count records,
adds `bundle_compaction` metadata, and uses compact JSON. The report's selected
SELL evidence fields remain intact. If the bounded projection still exceeds
the limit, the command fails closed with `RAW_EVIDENCE_LIMIT_EXCEEDED` and safe
actual/limit byte counts. Output collisions, permissions, filesystem failures,
and serialization failures have distinct sanitized error codes; partial output
is never described as a complete bundle.

### Bounded legacy SELL admission

`LegacySellAdmissionRepairService` is an exceptional accounting-only path for
two disjoint, exact three-intent batches: the completed October 2 batch
(`1628`, `1639`, `1647`) and the October 7 HOLD-stop batch (`1736`, `1753`,
`1754`). Each batch binds its approved Binance orders, fills, TRADING
generations, lots, and quantities. Mixed, partial, combined, or unknown target
sets fail closed. It requires a
database-bound, SHA-256-bound manifest plus freshly matching read-only Binance
order/fill evidence. It never infers ownership, rewrites the original HOLD
intent generation or raw evidence, or changes ordinary recovery's fail-closed
rule.

The separately bounded `ethusdt-intent-1917` target has PostgreSQL integration
coverage using explicitly synthetic data only. It is not a captured manifest,
an approved production batch, or evidence of the real intent's current
prestate. Before it can be captured against any real database, the existing
read-only capture and evidence gates still require the exact current intent,
pending execution, generations, admitted lots, decision, canonical-accounting
absence, portfolio prestate, database identity, and independently reviewed
Binance GET-only evidence.

The root `./repair` command is the operator composition boundary for only this
target. Preparation requires the normal database and Binance read credentials
plus an independently reviewed `REPAIR_EXPECTED_DATABASE_IDENTITY`; it proves
the service stopped, captures through the GET-only facade and a PostgreSQL
read-only transaction, repeats the read-only preflight, and writes canonical
`output.json` only after every gate passes. The plan binds intent `1917`,
pending execution `11`, order `50426491930`, generations, lots, fills, fees,
portfolio prestate, database identity, stopped proof, evidence hashes, and its
own SHA-256. A synthetic example is explicitly marked non-applicable.

`./repair --apply --approvedFor output.json` is explicit approval of that exact
plan. It does not weaken the existing authorization contract: plan, manifest,
and stopped-proof integrity are checked; stopped service and database identity
are freshly re-proven; Binance order/fill evidence is freshly fetched with GET
only; and `LegacySellAdmissionRepairService.apply()` owns the locked stale-state
checks, canonical accounting transaction, projection, and durable receipt.
The CLI then performs a read-only exact durable-receipt/poststate inspection
and writes a separate SHA-bound result. Result creation uses atomic exclusive
publication, so concurrent processes cannot replace one another's receipts.
`commit_state` distinguishes `CONFIRMED_COMMIT`, `CONFIRMED_ROLLBACK`, and
`UNKNOWN`; `commit_occurred` remains true, false, or null accordingly. If
`apply()` raises, the CLI inspects once and never retries the mutation
automatically. Receipt absence confirms rollback only when the service also
proves that the exception preceded commit and its rollback completed; absence
alone remains `UNKNOWN`. Result errors and terminal errors redact configured
credentials and PostgreSQL URLs, while unexpected dependency text is replaced
by a generic failure classification. The CLI neither places nor cancels
Binance orders.

For this target, the portfolio prestate is bound in the manifest and checked
again before mutation. Only this exact target passes an explicit physical-fill
execution timestamp to the existing canonical accounting primitive; previously
approved legacy batches retain their existing timestamp behavior. The same
caller-owned transaction rebuilds the symbol projection with
`PortfolioRepository` from the surviving FIFO lots. Receipt replay verifies
that projection as well as the operation, fills, fees, closures, intent, and
pending execution. For this target it rejects altered operation timestamps,
fee quantities/timestamps and aggregate fee fields, and projection `cost_basis_status`; weighted
projection comparisons use the persisted `NUMERIC(38,18)` scale. Any
stale/partial/mismatched evidence or injected failure rolls the complete
transaction back.

Each admitted intent uses the caller-owned canonical accounting primitive in
one transaction for operation, physical fills, generation-filtered FIFO,
fees, pending/intent completion, and its `accounting_repair_runs` receipt.
Partial/foreign accounting fails closed; a matching receipt is a no-op only
after exact poststate verification. Historical operation `4577` is excluded.
No schema migration is introduced.

The manifest is generated only by the bounded operator `capture` mode while
PostgreSQL is transaction-level read-only and the service is proven stopped.
It binds the exact intent, pending execution, decision, admitted generation
and lot prestate, fresh Binance GET-only order/fills, balance composition, and
database identity. The separate `stopped-proof` artifact revalidates and binds
the exact manifest SHA, current database identity, stopped service identity,
and observation timestamp. Artifact generation performs no accounting writes
and grants no apply authorization.

The October 7 batch admits current OPEN-generation inventory because the
original intent-owned HOLD generations had already reached zero open FIFO
quantity before those Binance SELL executions, while each admitted lot opened
before its execution. This exception does not transfer lots, reopen HOLD
inventory, or change ordinary generation-scoped recovery. Legacy admission
preserves exact manifest lot snapshots and hashes. Its one
decision-to-lot provenance comparison uses the existing operational quantity
boundary: open-lot totals are exposed by `LotRepository` through `to_float()`
before `SellService` persists the decision with `Decimal(str(value))`.
Accordingly, only `sell_decision_events.open_lot_quantity` versus the admitted
lot total permits an absolute Decimal difference of at most one binary64 ULP
at the compared magnitude. This recognizes historical adjacent-float
`NUMERIC(38,18)` artifacts while rejecting differences beyond that precision
boundary; Binance `step_size` is not an equality tolerance.
Lot identity, generation, exact prestate/hash, normalized admitted quantity,
fresh Binance execution, and all accounting checks remain exact and unchanged.

### Position Status read model

`PositionStatusService` is the bot-owned read-only composition contract for
current open-position status. Its default universe is every open
`position_lots` row aggregated by symbol; materiality is a classification and
never an inclusion filter. Quantity and entry price come from open FIFO lots,
current price/value come from the existing `portfolio` projection when
available, lifecycle/HOLD fields come from active `position_generations`, and
trade status comes only from bounded, persisted `sell_decision_events`
evidence whose timestamp is not before the current position opening boundary.
Generation-backed rows use `position_generations.created_at`; generationless
rows use the oldest currently open FIFO lot timestamp. Missing or
pre-boundary values are rendered as unavailable/stale rather than current.
This contract
does not execute SELL/BUY, call Binance, mutate data, or define BUY capacity.
Future Django consumers must use this bot-owned boundary rather than recreate
SELL, HOLD, or accounting semantics.

BUY sizing evidence in existing `buy_plan` and sizing events identifies the
`remaining_slots` policy, current free USDT, effective positions,
`max_positions`, remaining slots, calculated target, final target, and the
candidate tier as scanner evidence only. Tier no longer determines monetary
BUY exposure. Targets below effective minNotional are skipped without a
full-balance fallback. This is an event-payload change only and requires no
database schema migration.

### Position generation lifecycle (Phase 1)

`bot.position_generations` stores durable UUID lifecycle identity. New
canonical bot BUY FIFO lots reference their owning generation through
`position_lots.generation_id`; FIFO remains inventory truth and portfolio
remains a projection. Phase 1 does not infer historical partial TP/RUNNER or
promote balance-only or ambiguous inventory. Closure requires depleted
associated FIFO quantity plus the explicit successful post-trade reconciliation
boundary. Because reconciliation is outside the canonical accounting
transaction, runtime closure is a second idempotent transaction after
reconciliation reports `ok`; a failed or missing result leaves the active
generation unchanged.

Generation isolation permits one active HOLD and one active TRADING generation
for the same symbol, but rejects a second active generation in either class.
The active TRADING class is `OPEN`, `PARTIAL_PENDING`, `RUNNER`, and
`FULL_EXIT_PENDING`; HOLD is its own exclusive class. Accounting can still
represent separate HOLD and TRADING generations, but normal BUY admission under
Policy B rejects material HOLD exposure before a new order is submitted.
SELL execution intents durably carry `generation_id`; canonical/fallback lot
accounting consumes FIFO lots only with that ID, and post-reconciliation
closure applies only to that generation. Generationless legacy inventory is
not backfilled or inferred, except for the explicitly approved one-time
baseline-normalization command `src/scripts/adopt_legacy_material_generations.py`.
For generation-scoped SELL recovery, the existing
`execution_intents.raw_order_evidence._bot_intent` envelope stores immutable
pre-submit `planned_lot_backed_quantity` (as a decimal string) and optional
`sell_reason`; it is preserved when raw Binance order evidence is attached.
Recovery without this allocation evidence fails closed rather than inferring
FIFO ownership from submitted quantity.
It accepts only a freshly verified, SHA-confirmed manifest for BNBUSDT lot
`12173505824` and TRXUSDT lot `3566631275`; it creates deterministic UUID
`OPEN` generations with `opening_provenance=ADMITTED_OPEN` and links only
those existing open FIFO lots in one transaction. `ADMITTED_OPEN` means this
exceptional lifecycle adoption of already-accounted inventory, never a new
BUY. The command has no startup/runtime caller, does not infer future missing
generations, and fails closed on a changed manifest, unexpected target lot,
active lifecycle, unresolved execution intent, portfolio mismatch, mixed
state, or material-universe mismatch. The material-universe proof requires a
portfolio projection with a strictly positive current price for every symbol
that has open inventory; a missing projection, NULL price, or non-positive
price fails closed rather than being excluded or inferred. Future unexplained material
generationless inventory remains a conservative blocker and fails closed.

`PositionClassificationService` is the derived BUY-capacity authority. It
receives aggregated portfolio positions plus read-only active lifecycle facts
by symbol from `PositionGenerationRepository` and publishes separate material,
capacity-occupying, and same-symbol-blocking sets. A material HOLD-only symbol
remains material and contributes to `material_open_value_usdt`. It is excluded
from normal TRADING capacity but included in the same-symbol-blocking set:
material HOLD exposure rejects another BUY with `already_in_portfolio`.
A material symbol with an active TRADING generation is in both sets;
HOLD plus TRADING therefore occupies one normal slot and blocks another BUY.
Unknown-value positions and generationless material positions remain
conservative blockers, and dust remains non-blocking. This state is derived;
it introduces no stored capacity field or schema change. `MAX_POSITIONS`
limits the capacity-occupying set rather than total material inventory; BUY
sizing and portfolio capital accounting still include material HOLD capital.
Policy B does not change generation ownership: existing HOLD/TRADING pairs
remain valid, and an admitted bot BUY still uses only a TRADING generation.
Dust-only inventory remains non-blocking; this permits existing dust re-entry
without reclassifying dust as material HOLD exposure.
`BotRunner` obtains its `bot_cycle_end` classification through the same
`BuyService` lifecycle-aware path as BUY admission and healthcheck details.
The event continues to describe the existing cycle-start portfolio snapshot;
it is not a post-BUY portfolio refresh contract.

Selected live BUYs are revalidated from a refreshed portfolio projection and
active lifecycle facts using the same classifier and PositionManager before
OrderService submission. A rejected final validation emits the existing
`ORDER_REJECTED` terminal status, existing rejection reason, and additive
`validation_stage=pre_execution`; the prior SELECTED attempt is planning
evidence, not an order. This is not an atomic inventory or exchange reservation.
Projection lag, writers after the final read, and direct low-level OrderService
callers remain outside that guarantee.

### Capacity aliases versus same-symbol blockers

`capacity_occupying_positions`, its count and symbols determine normal TRADING
slot occupancy. The historical `effective_buy_gating_positions`,
`effective_buy_gating_positions_count` and `effective_buy_gating_symbols` are
compatibility aliases of that capacity set, NOT all same-symbol BUY vetoes.
`same_symbol_blocking_positions`, its count and symbols determine whether the
candidate symbol is already held materially (or has unknown valuation).

A material HOLD-only symbol is therefore one same-symbol blocker and zero
capacity occupants: `already_in_portfolio` is correct even when the historical
effective count is zero and its symbol list is empty. With HOLD-only plus a
material mixed HOLD/TRADING symbol, blockers are two but capacity is one.
These counts intentionally differ; no field is renamed or redefined.

The healthcheck's `effective_positions_count` also means capacity occupancy;
`remaining_buy_capacity` is `max(0, max_positions - effective_positions_count)`.
Free slots do not establish that any particular symbol is BUY-eligible.
Bot cycle logs expose both counts, while BUY classification logs preserve the
historical capacity aliases. Telegram/Django capacity consumers must retain
this interpretation rather than treating free capacity as a symbol-level veto
decision. Django's older material-plus-unknown documentation needs a separate
follow-up to describe the existing HOLD capacity exception; no Django changes
are included here.

The Dynamic HOLD V1 foundation adds an explicit `HOLD` phase and nullable
generation-scoped admission, peak, stop, and strategy metadata. Phase 2-A
uses TBE only as a stale-review trigger and evaluates HOLD eligibility through
the independent strict normal/non-fallback `MarketScanner` strategic result.
Stale strategic review is independent of the legacy TBE symbol allowlist and
PnL window; those remain requirements for forced Time-Based Exit SELL after a
strategic FAIL. Strategic UNKNOWN remains TRADING and never falls through to
TBE SELL.
When strategic PASS reaches durable HOLD admission but no active TRADING
generation exists, SellService emits and persists
`event_name="hold_admission_blocked"`, `outcome="BLOCKED"`, and
`reason="no_active_trading_generation"`. The position remains generationless
and open; this diagnostic does not admit HOLD or fall through to TBE SELL.
Position Status projects this latest persisted reason as its recent trade
status without changing lifecycle or inventory classification.
Fallback-only qualification is FAIL; unavailable or untrustworthy strategic
evidence is UNKNOWN and remains TRADING. Phase 2-B evaluates active HOLD
protection from durable peak/stop fields, ratchets both upward only, and
triggers at current price less than or equal to the effective stop. The
HOLD-triggered SELL reuses the existing SellService/OrderService execution and
accounting path. Exchange-info `PRICE_FILTER`
`tickSize` is read from the existing cached Binance payload; protective SELL
stops are normalized downward to the Decimal tick grid.
The HOLD fields use NUMERIC price storage and do not alter lots, fills, trade
operations, FIFO, or cost basis.

For simultaneous active HOLD and TRADING generations, a reached HOLD stop owns
only the HOLD generation's open lots. If that scoped quantity is conclusively
zero or fails quantity rounding, `minQty`, or `minNotional`, SellService may
evaluate the ordinary tactical strategy for the active TRADING generation in
the same cycle. The strategy input is reconstructed from that generation's
open lots: quantity is their open sum and entry price is their weighted cost.
The same generation owns minimum-hold and TBE age evidence. Missing,
cross-generation, or internally inconsistent valuation/age evidence fails
closed. Partial-TP reservation addresses the selected generation ID and only
an OPEN target may enter `PARTIAL_PENDING`; successful accounting and
reconciliation retain the existing `RUNNER` transition contract. This is not
permission to sell HOLD lots under a TRADING signal: order metadata, final lot
admission, canonical fill allocation, and FIFO closure remain scoped to the
selected generation. Exchange-admissible HOLD inventory retains HOLD-stop
priority, and a tactical hold does not become a SELL merely because HOLD dust
exists.

### BUY decision lifecycle retention

The bounded `retain_event_log.py` CLI conservatively defers all BUY lifecycle
rows. The 30-day policy below remains the minimum eligibility horizon, not
permission to split a group. No bounded group-completeness proof is available
from the existing integer primary key, and this task introduces no new index.
This operational deferral changes no event payload or dashboard contract.

The future `buy_decision_started`, `buy_decision_attempt`, and
`buy_decision_terminal` event types use the explicit `buy_decision` retention
classification with a 30-day online horizon. Retention selection reads the
durable `buy_decision_id` from the event payload and selects or archives the
complete identified lifecycle group only when every existing member is past
the cutoff. Lifecycle events without a valid decision ID are retained
conservatively. An identified incomplete group may expire after all existing
members pass 30 days, but retention never treats that expiry as a COMPLETE or
NO_BUY decision. This is preparatory retention infrastructure; it does not
emit BUY decision events or backfill historical data.

Normal BUY decision execution now emits prospective `buy_decision_started`,
`buy_decision_attempt`, and `buy_decision_terminal` events through the existing
`bot.event_log` path. Every event carries contract version, `buy_decision_id`,
and `run_id`; order and trade references are included only when already
available. Missing lifecycle members are evidence degradation, not NO_BUY.
Pre-contract historical cycles remain `PRE_CONTRACT`; scanner-feature
completeness and historical alternative-BUY counterfactuals remain separate
gaps.

### Historical accounting repair contract

The approved 2026-09-05 manifest covers BMTUSDT, XRPUSDT, ETHUSDT, KITEUSDT,
MMTUSDT, BANKUSDT, WLDUSDT, and SOLUSDT. Binance evidence is authoritative for
the 424 physical fills and their fees; existing canonical operations, intents,
trades, order decisions, and manual corrections are preserved. The repair
reconstructs derived FIFO lots, closures, fee consumptions, and portfolio
projections transactionally. SOL is an explicitly authorized derived control;
ALLOUSDT and unrelated symbols are preserved. The repair is recorded by
`accounting_repair_runs` from migration 102 and is idempotent by `run_id` and
manifest evidence hash.

### Durable execution recovery contract

FILLED recovery requires matching terminal Binance order evidence and canonical
physical `myTrades`; response quantities or prices alone are insufficient.
Canonical order/client/trade identities are retained, and retries reuse the
existing transaction and durable identities. Unavailable or contradictory
evidence remains unresolved and never invents inventory or FIFO mutations.
Terminal non-FILLED orders are not resolved from status or order summaries;
deterministic zero-fill and partial-fill recovery remain outside this bounded
contract.

## Independent internal BUY and point-in-time evidence

Django owns the existing `app_settings` row in the PAUSE source schema.
Key `v2.internal_buy.<canonical-stream-uuid>` holds
`ON:<uuid>:<optional-USDT-symbol>` or `OFF:<uuid>:<optional-USDT-symbol>`.
Staff POST replaces the UUID even on a refresh, preserving the locked mode
on refresh. Both ends canonicalize the UUID. ON requires confirmation
bound to the operator, stream and displayed generation (including initial
absence). A stale or replayed form returns 409. The pair selects evidence only. Missing, invalid or
unreadable intent suppresses internal BUY generation. The mode persists
until replaced. Global PAUSE still applies to every BUY admission.

Only the single strategy producer acknowledges between turns after observing
a later completed Worker cycle. It verifies the request again and appends
one ordinary `Reconciliation` with `kind=V2_RUNTIME`, `version=2` per observed
generation per process under the unchanged stream tip. No order, projection
write, schema change or economic watermark increment is implied. An OFF
receipt fences prior turns. It cannot revoke an already published request.

Use the exact request, stream, account and current tip only. Require clean
startup release SHA, positive Worker cycle and completion time, bounded
queue and portfolio fields, and observation and completion within 60 seconds
of journal time. Any newer event requires new evidence. Match global state
and update version separately. The Worker reads global control for this
challenge on the dispatch thread after older attempts finish. A matching
PAUSE at this boundary establishes effective PAUSE while its version
remains current. A saved PAUSE, an admission log or a version 1 receipt
cannot establish that boundary. Previously admitted orders still recover.
Unresolved BUY base assets join occupied and blocking sets before reporting
free slots and selected exposure. Unusable observations withhold evidence. A stored request, an
old receipt or an unavailable observation never proves current isolation.

## Read-only accounting-repair evidence export

`src/scripts/export_accounting_repair_evidence.py` is a production-read-only
preparation tool. It requires `DATABASE_URL` only from its caller environment,
begins and verifies a PostgreSQL `READ ONLY` transaction, verifies the exact
repository-supported columns, and emits a new local directory containing
normalized `evidence.json`, `evidence.sha256`, and `summary.txt`. Its scope is
the seven repair symbols BMTUSDT, XRPUSDT, ETHUSDT, KITEUSDT, MMTUSDT,
BANKUSDT, and WLDUSDT, with SOLUSDT and ALLOUSDT as controls. It reads no
Binance API and contains no migration, apply, or production mutation path.

The export records closure-backed and symbol/order-backed SELL-operation
candidates per physical SELL as `EXACTLY_ONE`, `ZERO`, `MULTIPLE`, or
`CONFLICT`; it does not assign an operation ID. It records an unbounded query
provenance and retained row identities, but always sets BUY-retention
completeness to unproven. A later human review must supply independent
retention evidence before setting canonical BUY coverage complete.

## Read-only Binance BUY-provenance recovery

`src/scripts/recover_accounting_repair_binance_evidence.py` is a separate
operator-only recovery-evidence collector. It accepts an immutable local
accounting-evidence artifact and its normalized source SHA-256, derives only
the listed unmatched BOT BUY order identities in the approved seven-symbol
scope, and calls the existing signed `BinanceRESTClient.get_order_trades()`
path once per `(symbol, order_id)`. It does not open a database connection,
call Binance order/account/balance endpoints, submit or cancel orders, or
modify repair/apply state.

The resulting new local artifact retains every requested identity, normalized
physical Binance trade row, reconciliation outcome, source evidence SHA, a
non-secret credential-public-identifier fingerprint, and its own normalized
SHA-256. A row is canonicalized only when `myTrades` proves BUY semantics,
identity, positive quantity/price, non-negative commission, timestamp, and
unique trade identity, and when the complete returned set exactly reconciles
to the corresponding local aggregate BUY operation and raw fill breakdown.
Zero, incomplete, duplicate, or contradictory results remain `UNRESOLVED`.
Aggregate-local evidence is never promoted merely because an API response is
present; only a complete exact reconciliation can establish canonical fills.
`KITEUSDT`, `MMTUSDT`, `BANKUSDT`, and `WLDUSDT` have separate Class B
commission assertions bound to their proven historical order IDs. Those
post-recovery checks inspect only the target canonicalized order; another
order's matching commission can never satisfy them. A signed-access rejection
with Binance `-2014`, `-2015`, or `-1022` stops the collector immediately
rather than fanning out equivalent requests. Timestamp `-1021` and rate-limit
`-1003` remain client-retried/per-request conditions, not global-stop signals.

Runtime recovery invokes this same FILLED contract once per synchronous bot
cycle. The recovery-only accounting coordinator may be available even when
`RUNTIME_FEE_ACCOUNTING_ENABLED=false`; that flag continues to control normal
runtime fee accounting. Recovery preserves canonical Binance trade identity
when passing a single canonical physical fill through FIFO persistence and
keeps unresolved or contradictory evidence unresolved.
For multi-fill recovery, the aggregate order operation is distinct from the
physical-fill FIFO records: each canonical trade ID owns its physical fill and
its corresponding FIFO closure processing.
The operator-validated disposable PostgreSQL integration tests confirm the
rollback and forced-replay behavior for this bounded recovery contract.

## Runtime fee-accounting contract

Future Binance fee identity is `BINANCE|order_id|trade_id|commission_asset`;
missing `tradeId` is unresolved and never replaced with a fill-array index.
Migration `100_runtime_fee_accounting.sql` is additive and performs no
historical population. Runtime allocation is active only when
`RUNTIME_FEE_ACCOUNTING_ENABLED=true`; it is disabled by default. The runtime
path uses one caller-owned transaction across operation, aggregate lot
accounting, physical fill provenance, and fee inventory mutation. Production
activation remains disabled pending required PostgreSQL validation.

## Non-production accounting-repair apply contract

Migration `102_accounting_repair_runs.sql` adds a durable repair-run record
keyed by `run_id` and immutable `evidence_hash`. The transactional repair path
may update only derived `position_lots`, `lot_closures`, and local `portfolio`
projection from a validated dry-run manifest. It re-reads manifest baselines
and canonical physical-fill/operation snapshots before mutation; stale
evidence rolls back the complete run. Canonical `trade_operations`, physical
`trade_fills`, execution identity/evidence, and fee-consumption rows remain
immutable. An identical successfully recorded run is a no-op. This contract is
validated only against a local disposable PostgreSQL target and authorizes no
production database access or mutation.

`SUPERSEDE` removes only a stale derived `lot_closures` projection or an
unreferenced stale `position_lots` projection; it never removes canonical
operation, fill, or fee evidence. Fee allocations and residual closures block
lot deletion. The applier requires exact canonical fee-set equality per fill,
and derives a fully closed lot's `closed_at` from its latest canonical closure,
never wall-clock apply time. Its local portfolio projection delegates to the
same lot-row calculation used by `PortfolioRepository`.

An unmatched `position_lots` row may be superseded only when its source is
`BOT` and its symbol payload carries `canonical_buy_coverage` with
`complete: true`, `history_boundary: UNBOUNDED`, and non-empty provenance. A
future read-only extractor for BMTUSDT, XRPUSDT, ETHUSDT, KITEUSDT, MMTUSDT,
BANKUSDT, and WLDUSDT must select the complete `bot.trade_fills` history for
each symbol with no time cutoff or pagination truncation, retain only
`record_role=PHYSICAL` evidence, and record the query/provenance and complete
row identity set in the manifest. Before declaring this proof, the operator
must establish that table retention reaches the earliest BOT BUY for the
symbol; an unbounded query alone cannot prove unretained history. Sources
`MANUAL_IMPORT`, `MANUAL_CORRECTION`, `AUTO_BOOTSTRAP`, and unknown sources are
non-physical/legacy inventory: an absent physical BUY fails closed and does
not authorize deletion.

`AccountingRepairApplier` also requires an explicit `DISPOSABLE` mutation
authorization and permits only a local PostgreSQL target named
`accounting_repair_test`. There is no production authorization mode in this
contract.

## Capital release attribution

`CapitalReleaseAttribution` is an additive version `1.0` immutable JSON evidence
contract emitted through `bot.event_log`. Same-cycle BUY boundaries may be
linked exactly by the canonical release attribution ID. The current runtime
records pre-SELL free USDT when an existing balance read is available; it does
not add a Binance call solely for attribution, so post-SELL balance and balance
delta remain unavailable unless an existing runtime read supplies them.
Missing or malformed attribution is fail-open and never changes order execution
or accounting. USDT remains fungible: selected or filled BUY evidence is not
causal proof that a specific SELL funded it. Incomplete legacy payloads preserve
`release_at = null`; deserialization never invents wall-clock timestamps.
The offline redeployment analyzer resolves persisted release attribution before
scanner fallback. It uses candidate operation/run identity when available; when
those fields are absent, it permits only a unique same-symbol attribution whose
release timestamp is strictly after the candidate boundary and no more than five
minutes later. Multiple eligible attributions remain unavailable rather than
being guessed. Exact filled BUY evidence takes precedence over exact selected
BUY evidence, which takes precedence over scanner opportunity evidence. An
observed release is not redeployment evidence; selected or filled BUY evidence
remains separately evaluated and does not establish causal funding.
`position_lots` and FIFO closures remain accounting truth. Production evidence
validates reconstruction of an exact persisted release-to-filled-BUY chain,
but USDT remains fungible and this does not establish causal funding or
strategy outcomes. This remains a read-only diagnostic and does not change
live BUY/SELL behavior.

## Offline Recommendation Learning Report

`RecommendationLearningAnalyzer` consumes canonical validated
`RecommendationCoverageReport` and `RecommendationOutcomeEvaluationReport`
contracts (serialized inputs are reconstructed through `from_dict()`). Its frozen
`RecommendationLearningReport` deterministically describes reason-code
frequencies, outcome distributions by reason code, evidence sufficiency,
abstention causes, reason-code combinations, combinations ending in
unavailable outcomes or matched executed BUY observations, and unsupported
comparison patterns. Coverage and outcome replay metadata must agree on any
shared replay identifier, schema, advisor, policy, and recommendation-count
fields. These are descriptive observations only: the contract
contains no causal inference, strategy recommendation, score, rank,
profitability prediction, or advisor-input field. It is read-only and is not a
database or dashboard contract. Replay metadata is reconciled strictly: both
reports must contain matching `replay_id`, schema, advisor, policy, and
recommendation-count fields when those fields are part of the canonical
contract; merged metadata preserves fields from both reports.

Serialized learning reports must be reconstructed through
`RecommendationLearningReport.from_dict()`, which requires the complete
canonical field set and applies the same validation as direct construction.
Coverage/outcome report contracts own shared input validation; the learning
analyzer owns only replay reconciliation and learning-specific aggregation.

`RecommendationOutcomeEvaluationReport` owns comparison, evaluator metadata,
replay metadata, timestamp, warning, category, and nested immutability
validation. `RecommendationOutcomeEvaluator` returns this contract directly.
Its `RecommendationOutcomeEvaluationSummary` owns category counts, comparison
totals, unmatched counts, and derived unavailable/unsupported/inconsistent/
ambiguous counts; malformed summaries are rejected before learning analysis.
The outcome report additionally recalculates all derived summary counts from
its canonical stored comparisons. `unmatched_recommendation_count` is the
number of comparisons whose `historical_outcome` is `None`, matching evaluator
semantics; mismatches are hard contract errors.
`recommendation_counts` uses the canonical BUY/SKIP/INSUFFICIENT_EVIDENCE
vocabulary, and `abstention_rate` is the evaluator's four-decimal rounded
INSUFFICIENT_EVIDENCE count divided by `recommendation_count`. The summary's
`ambiguous_match_count` counts ambiguous comparison records, not ambiguous
outcome identifiers.

# DATA_CONTRACT.md — Binance Bot Shared Database Contract (v2)

## Offline Recommendation Coverage Report

`RecommendationCoverageAnalyzer` consumes completed replay recommendations and
metadata only. Its immutable `RecommendationCoverageReport` contains replay
metadata, coverage summary, recommendation statistics, reason-code statistics,
bounded deterministic validation warnings, and observational `generated_at`.
Every input is validated against the canonical recommendation contract before
duplicate detection. All records for an ambiguous recommendation ID are
excluded; `ambiguous_recommendation_id_count` counts IDs while
`excluded_ambiguous_recommendation_count` counts excluded records. Upstream
replay metadata remains separate from analyzer metadata. Warnings are the only
bounded output; validated distributions retain all symbols and reason-code
values without silent truncation.
Malformed recommendations are reported independently and never participate in
duplicate detection, so a valid record is not made ambiguous by an invalid
record sharing its ID. The report contract is self-validating: analyzer
metadata fields, timezone-aware `generated_at`, mapping key types, warning
sequence/type/order/uniqueness/bound, canonical category counts, and matching
percentages are rejected when invalid rather than normalized.
Reason-code frequencies, co-occurrences, combinations, missing-code, and
multiple-code counts are descriptive only; no causality, score, rank,
profitability, or strategy quality is inferred. It cannot influence runtime
BUY/SELL decisions and is not a database contract.

Outcome evaluator hardening: `available` historical outcome labels must carry
string `executed_side` (`BUY` or `SELL`) and string `executed_status`
(`FILLED`, `CANCELED`, or `REJECTED`). Every outcome is validated before
duplicate detection. Recommendation enum values reuse the canonical
`DecisionRecommendation` set.

Evaluator contract note: replay outcome labels require `decision_id` and
`status` (`available`, `censored`, or `unavailable`). Optional metadata is
validated; legacy `executed_buy` is rejected. Ambiguous duplicate matches
retain no historical outcome. `generated_at` is observational time and fixed
values are required for reproducible serialization.

Offline recommendation outcome evaluation is a separate immutable contract:
`RecommendationOutcomeEvaluator` emits descriptive comparison categories and
counts only. It does not infer profitability or feed outcomes to the advisor.
The canonical input is the replay `outcome_label` mapping. `decision_id` is the
primary key; optional metadata must agree when present. Duplicate IDs are
ambiguous. Warnings are sorted, deduplicated, and bounded.

# BUY decision attribution extension

## Attribution coverage audit

`attribution_coverage.json` and `.txt` are canonical, read-only Daily Audit
artifacts. They classify each eligible FILLED BUY into exactly one coverage
category using existing `trade_operations` and `event_log` evidence. The JSON
contains `total_eligible_buys`, `category_counts`, `category_percentages`,
`unknown_count`, explanations, and row-level category evidence. The report
does not add tables, write database state, call Binance, or alter BUY/SELL
behavior.

`missing_attribution_payload` means only that the persisted context lacks a
usable payload; it does not claim that the builder failed or identify a root
cause.

The experiment-neutral `buy_decision_attribution` contract is version `1.1`.
It adds an optional `selection_counterfactual` object with `AVAILABLE` or
`UNAVAILABLE` status, baseline/experiment selected-candidate metadata, and a
compact selection classification. It is observational only and never changes
BUY selection, sizing, execution, or accounting; it does not measure
profitability or alternate order fills.

When `status` is `AVAILABLE`, normalized fields include baseline and experiment
selected symbols, original/final ranks, rejection counts before selection,
`selection_changed`, and a stable classification. Supported classifications
are `SAME_SELECTED_CANDIDATE` and `SELECTED_CANDIDATE_CHANGED`. The shared
candidate set and snapshot make one-selected/one-none and neither-selected
outcomes unreachable for persisted planned BUYs in this milestone. An
unavailable record has `status: UNAVAILABLE` and a bounded machine-readable
`reason`.

This document defines the shared database contract between the **Binance Python Bot** and external consumers such as a **Django Dashboard**.

## Supplemental accounting-repair control baseline

The approved repair manifest's `UNRELATED_SYMBOLS: UNCHANGED` value is a
declarative invariant only; it is not a historical selector or captured
baseline. A separately approved supplemental artifact is required before any
future production preflight. Its bounded mutable surface is
`position_lots`, `lot_closures`, `portfolio`, and `accounting_repair_runs`,
plus only exact manifest-authorized recovered CREATE identities in
`trade_fills` and `fee_consumptions`. Existing canonical rows in those tables
remain immutable; `trade_operations` and `fee_allocations` are fully immutable or
read-only evidence for this purpose. The artifact is bound to the run, manifest hash, independent
PostgreSQL identity, capture timestamp, selector version, counts, hashes, and
checksum; capture cannot self-approve the same artifact.

This file is the canonical contract for the bot/dashboard boundary. If a
dashboard repository keeps a local copy for implementation convenience, that
copy should be synchronized from this contract rather than evolving
independently; dashboard-only implementation notes may be additive, but they
must not redefine bot-owned table semantics here.

## Offline Decision Recommendation Contract

`DecisionRecommendation` is a bot-local, immutable, canonical JSON contract
for offline recommendation output; it is not a database table or dashboard
read model. Recommendations are limited to `BUY`, `SKIP`, and
`INSUFFICIENT_EVIDENCE`. The current `DecisionContext` exposes no canonical
positive BUY signal, so the deterministic advisor returns
`INSUFFICIENT_EVIDENCE` unless a future reviewed context contract adds such
evidence. Confidence is bounded from 0 to 1 and describes evidence sufficiency,
not profitability. Reason codes are enumerable and recommendation evidence
collections are bounded. Replay output is read-only, excludes outcomes during
generation, and reports execution status plus bounded recommendation data.

## Daily Audit Bundle Contract

`src/scripts/audit_artifact_validation.py` owns the versioned Daily Audit
artifact registry and final `manifest.json`. The manifest records report/file
requiredness, format, status, size, digest, and sanitized validation reasons.
Schema version `2` is an integer. It also preserves creation/start/completion
timestamps, duration, relative and absolute run paths, and optional git commit
metadata. The registry contains 22 logical reports and 42 expected files;
optional reports are explicitly marked and do not make a bundle fatal.
`ready`, `ready_with_warnings`, and `failed` respectively mean all artifacts
valid, only optional/unexpected problems, or at least one required problem.
Telegram renders this manifest and must not infer success from directory
existence, file count, or process exit code alone.
Each report also carries structured execution evidence (`invoked`, `exit_code`,
`timed_out`, and `signal`). Missing evidence is invalid; required execution
failure makes the bundle `failed`, while optional execution failure produces a
warning. The validator recomputes aggregate counts and status from entries.

Current operational policy: if a paired dashboard repository keeps its own
copy of this contract, set `DASHBOARD_DATA_CONTRACT` to that file path during
workflow validation. The dashboard copy must stay synchronized with this bot
contract whenever semantics change. If one copy changes, verify the other in
the same task or record a blocking follow-up when the paired repository is not
available.

The bot and dashboard are separate projects. They do not share application code. They only share the database.

The dashboard must treat this document as the source of truth for interpreting bot-owned data.

---

## Contract Governance

This contract must expose lightweight version metadata:

- `doc_version`
- `schema_version`
- `runtime_min_version`
- `last_verified_at`

When database schema or contract semantics change:

1. Update this `docs/DATA_CONTRACT.md`.
2. Verify and synchronize the dashboard contract copy identified by
   `DASHBOARD_DATA_CONTRACT`, when a paired copy is available.
3. Regenerate schema/DER artifacts when database access or migrations make that
   possible.
4. Update `docs/CHANGELOG.md` with the verified contract/schema change.
5. Verify runtime/docs/schema version alignment or record a blocking follow-up.

Planned generated visibility artifacts:

```text
docs/db/DER.md
docs/db/schema_snapshot.sql
docs/db/schema_columns.csv
docs/db/schema_indexes.csv
docs/db/schema_constraints.csv
docs/db/schema_diff_<YYYYMMDD>.md
```

These artifacts are generated observational outputs. They do not replace this
shared contract and must not be hand-written as generated facts.

---

## 1. System Boundary

### Trading Bot

Responsible for:

- Binance API interaction
- BUY / SELL execution
- FIFO accounting
- Portfolio projection updates
- Trade reconciliation
- Healthcheck / snapshots
- Writing trading-owned database tables

### Dashboard

Responsible for:

- Reading bot state
- Showing operational and financial status
- Displaying positions, lots, trades, healthchecks and alerts
- Sending only explicit control commands if a safe control table exists

The dashboard must not execute trading logic.

### Current Django model mappings

Dashboard routes, read models, forms, and templates live in the `dashboard` Django app. Database table mappings remain in the apps below.

The dashboard currently maps bot-owned tables in `core.trading_models` with `managed = False` and read-only save/delete guards:

- `bot.bot_healthcheck`
- `bot.portfolio`
- `bot.position_lots`
- `bot.trade_operations`
- `bot.trade_fills`
- `bot.lot_closures`
- `bot.portfolio_snapshots`
- `bot.dust_detections`
- `bot.sell_decision_events`

The dashboard also maps workflow tables in `core.models`:

- `bot.dust_signal_reviews`
- `bot.manual_corrections`

When the configured database engine is SQLite, `bot_table_name()` maps selected workflow tables to plain table names for local/test compatibility. PostgreSQL deployments use the `bot` schema table names.

### Current API serializers

DRF serializers currently exist for:

- `profile.UserProfile` through `ProfileSerializer`
- `currencyconverter.Currency` through `CurrencySerializer` and `CurrencyDetailSerializer`
- `currencyconverter.ExchangeRate` through `ExchangeRateSerializer`

No DRF serializer currently wraps bot-owned trading tables.

### Current API routes

- `/api/login/` returns an auth token through DRF `ObtainAuthToken`.
- `/api/profiles/` exposes the profile viewset.
- `/currencyconverter/json/currencies/` exposes currency list/detail endpoints.
- `/currencyconverter/json/exchangerates/` exposes exchange-rate list/detail endpoints.
- `/api/schema` exposes the OpenAPI schema.
- `/api/docs` exposes Swagger UI.
- `/health/` exposes a public Django app liveness response for keepalive checks. It does not read or interpret bot-owned healthcheck data.

Compatibility note: bot-owned table schemas are external contracts. Dashboard model field changes must be reviewed against the bot schema before release.

---

## 2. Core Principle

### Accounting Source of Truth

`position_lots` is the accounting source of truth.

`portfolio` is a projection / read layer.

Binance Spot is live operational truth for current exchange balances. The
dashboard may read bot-persisted SPOT evidence when the contract exposes it, but
it must not call Binance or treat `portfolio` as pure Binance Spot truth.

This distinction is critical.

A row in `portfolio` may look like the current position, but the authoritative tradable inventory is in `position_lots`.
The portfolio row may be stale or rebuilt from Spot, open lots, or fallback
projection logic depending on the bot-side refresh path.

### Critical Rule

SELL coverage must always be calculated from open lots in `position_lots`, never from `portfolio`.

### Projection Drift

Small differences between `portfolio` and `position_lots` may exist because of:

- Binance dust
- manual external operations
- rounding
- incomplete historical data
- projection lag
- fees charged in base asset

The dashboard should surface drift as an alert, not silently hide it.

`EXCLUDED_SYMBOLS` and `EXCLUDED_BASE_ASSETS` are BUY-selection policy only.
They must not hide existing open lots from portfolio projection,
reconciliation, SELL coverage, or diagnostics. A historic open `USDCUSDT` lot
remains part of accounting even if future BUYs for `USDCUSDT` are blocked.

Current physical schema names used by bot and dashboard diagnostics:

- use `trade_operations.executed_base_qty`
- use `lot_closures.trade_operation_id`
- use `lot_closures.quantity_closed`
- use `lot_closures.closed_at`

Legacy or incorrect names must not be used for current shared queries:

- do not use `executed_qty` as a `trade_operations` column
- do not use `sell_operation_id`
- do not use `closed_quantity` as a physical `lot_closures` column
- do not use `lot_closures.timestamp`

### Healthcheck inventory reconciliation details

`bot.bot_healthcheck.details.reconciliation` may include additive inventory
integrity fields such as:

- `missing_portfolio_rows_count`
- `material_missing_portfolio_rows_count`
- `unknown_valuation_missing_portfolio_rows_count`
- `portfolio_rows_without_open_lots_count`
- `quantity_drift_count`
- `inventory_warnings[]`

Each `inventory_warnings[]` item identifies `symbol`, `reason`, `severity`,
`lot_qty`, `portfolio_qty`, `estimated_notional_usdt`, and
`valuation_status`. Material open lots without a portfolio row must not be
reported as healthy reconciliation. If valuation is unavailable, the warning
still reports the missing projection with `valuation_status = "unknown"` and
increments `unknown_valuation_missing_portfolio_rows_count` rather than
pretending the notional is known. Open lots must remain visible even when
exchange metadata is missing. A safe fallback `current_price = 1.0` is valid
only for the explicit cash-like USDT-pair set:
`USDCUSDT`, `FDUSDUSDT`, `TUSDUSDT`, `BUSDUSDT`, `DAIUSDT`, `USDPUSDT`.
Dashboard/mobile `/buy_status` consumers may render these warnings directly
instead of issuing duplicate accounting queries.

---

## 3. Core Tables and Semantics

## 3.1 `trade_fills`

Raw execution data from Binance.

Represents the lowest-level fill information returned by Binance after an order execution.

Typical usage:

- Audit trail
- Fee tracking
- Execution price reconstruction
- Debugging Binance-level behavior

Dashboard usage:

- Optional detailed view
- Do not use directly for high-level PnL unless aggregation rules are clear

Conceptual fields:

- order id
- symbol
- side
- executed quantity
- executed price
- quote quantity
- commission / fee
- commission asset
- timestamp

---

## 3.2 `trade_operations`

Economic operation layer.

Represents aggregated BUY / SELL operations derived from one or more Binance fills.

Typical usage:

- Recent trades table
- Realized PnL summary when available
- Fee summary when available
- Operation status and rejection diagnostics

Dashboard usage:

- Show last BUY / SELL operations
- Show side, symbol, status, quantities, prices, fees, realized PnL if present
- Prefer this table over raw fills for user-facing trade history

Current diagnostic metadata:

- Filled stop-loss SELL operations may include
  `raw_payload.sell_reason = "stop_loss_reached"`.
- This metadata is operational context used by the bot for optional
  symbol-specific re-entry cooldown checks; it does not change economic or FIFO
  accounting semantics.
- Operator tooling may read `trade_operations` together with
  `lot_closures`, `sell_decision_events`, and optional latest
  `bot_healthcheck.details` BUY context to explain SELL → re-BUY behavior.
  That is a read-only diagnostic use case; it does not promote
  `trade_operations` or `portfolio` into FIFO accounting truth.
- Daily operator audit tooling may also combine those same read models to
  summarize executed operations, SELL diagnostics, churn candidates, latest BUY
  state, normalized fees, realized FIFO PnL, and manual/accounting corrections
  for a UTC window. This remains read-only diagnostic usage only.
- Nearby `sell_decision_events` lookup is currently a best-effort diagnostic
  fallback using a `+/- 5 minute` window around the SELL timestamp. Future
  versions should prefer direct operation/run_id linkage if available; no
  schema change is part of the current contract.
- Future bot-generated FILLED operations may also include additive strategy
  metadata in `raw_payload`: `strategy_version`, `sell_strategy`,
  `partial_take_profit_enabled`, `min_hold_enabled`,
  `stop_loss_cooldown_enabled`, and `dust_cleanup_enabled`.
- When `SELL_INCLUDE_SPOT_DUST=true`, bot-generated FILLED SELL operations
  include additive dust-cleanup diagnostics in `raw_payload` even when no
  residual quantity was appended. These fields are observability-only and do
  not change economic quantity, FIFO closures, or lot accounting semantics.
- Live time-based exit SELL operations may include
  `raw_payload.sell_reason = "time_based_exit_triggered"` and
  `raw_payload.previous_time_based_exit_reason = "time_based_exit_candidate"`.
  Current live payloads also carry explicit audit aliases:
  `raw_payload.reason = "time_based_exit_triggered"`,
  `raw_payload.time_based_exit = true`, `raw_payload.age_hours`,
  `raw_payload.pnl_pct`, `raw_payload.min_hours`,
  `raw_payload.min_pnl_pct`, `raw_payload.max_pnl_pct`,
  `raw_payload.allowlist_match`, and `raw_payload.dry_run = false`.
  This is runtime policy metadata only; the economic SELL and FIFO closures
  still use the normal full-exit path and `position_lots` remains accounting
  truth.
- Historical rows without `strategy_version` remain valid and must be grouped
  as `unversioned` for era comparison rather than rewritten.
- Explicit manual/accounting rows marked by
  `raw_payload.source = "MANUAL_CORRECTION"` or `raw_payload.accounting_only`
  are not bot-strategy trades and should be excluded from trading-quality KPI
  views.

Conceptual fields:

- operation id
- order id
- symbol
- side: BUY / SELL
- status
- executed base quantity
- executed quote quantity
- average price
- fees
- realized PnL for SELL if available
- created / executed timestamp

Important desired constraints:

- `UNIQUE(order_id)` to avoid duplicate operation records
- critical quantities and operation identifiers should be NOT NULL where possible

---

## 3.3 `position_lots`

FIFO inventory source of truth.

Each BUY creates or increases open lots.
Each SELL closes lots using FIFO logic.

This is the authoritative table for real tradable inventory.

Dashboard usage:

- Calculate open lot quantity by asset / symbol
- Detect dust / small residual inventory
- Validate portfolio projection consistency
- Show detailed lot-level inventory if needed

Conceptual fields:

- lot id
- symbol
- asset
- original quantity
- remaining/open quantity
- entry price
- status: open / closed / partial
- opened by trade operation
- opened timestamp
- updated timestamp

Open inventory logic:

```sql
-- Conceptual only. Adjust column names to actual schema.
select
    symbol,
    sum(remaining_quantity) as open_quantity
from bot.position_lots
where remaining_quantity > 0
group by symbol;
```

Important:

- Do not calculate SELL coverage from `portfolio`.
- Use only open lots / positive remaining quantity.

---

## 3.4 `lot_closures`

FIFO closure records.

Represents how SELL operations close previously opened lots.

Typical usage:

- Realized PnL calculation
- FIFO audit trail
- Validation of SELL correctness

Dashboard usage:

- Show realized PnL details
- Validate that SELL executed quantity equals closed lot quantity
- Detect incomplete closures

Current physical schema note from the shared audit: the persisted closure time
column is `closed_at`; `timestamp` is not present. Dashboard daily KPI grouping
must continue to use linked `trade_operations.executed_at`, falling back to
`trade_operations.created_at`, rather than relying on a closure timestamp.
The physical closure quantity column is `quantity_closed`, and the physical
operation link is `trade_operation_id`.

Conceptual fields:

- closure id
- sell trade operation id
- closed lot id
- closed quantity
- entry price
- exit price
- realized PnL
- timestamp

Important desired constraints:

- `trade_operation_id` should be NOT NULL
- closures must reconcile with SELL operations

---

## 3.5 `portfolio`

Materialized portfolio projection.

A read-optimized snapshot of current positions.

Dashboard usage:

- Main positions table
- Approximate current value
- Unrealized PnL if entry/current prices are available

Important:

- `portfolio` is not the accounting source of truth.
- It may drift from `position_lots`.
- Always cross-check with `position_lots` for consistency alerts.

Conceptual fields:

- symbol
- asset
- quantity
- entry price
- current price
- updated timestamp

Suggested dashboard calculations:

```text
position_value = quantity * current_price
unrealized_pnl = (current_price - entry_price) * quantity
```

Only calculate if all required values exist.

---

## 3.6 `bot.bot_healthcheck`

Operational health status written by the bot.

Dashboard usage:

- Last bot heartbeat
- Last cycle status
- Error status if available
- Running / stale / unknown indicators

Conceptual fields:

- status
- heartbeat timestamp, currently `created_at`
- details payload, which may include error context
- run id if available

Current bot healthcheck details include additive material-position
classification and BUY diagnostic fields:

- `positions_count`: raw positive-quantity portfolio rows
- `material_positions_count`: rows with estimated value greater than or equal
  to `DUST_MIN_NOTIONAL_USDT`
- `dust_positions_count`: rows with estimated value greater than zero and below
  `DUST_MIN_NOTIONAL_USDT`
- `unknown_value_positions_count`: positive-quantity rows with missing, null,
  or non-positive current price
- `material_symbols`
- `dust_symbols`
- `unknown_value_symbols`
- `effective_positions_count`: capacity-occupying positions used for BUY
  capacity gating; material HOLD-only inventory is excluded while unknown-value
  and generationless material inventory remain conservative
- `max_positions`
- `remaining_buy_capacity`
- `free_usdt`
- `read_only`
- `latest_buy_state`
- `latest_buy_reason`
- `latest_buy_symbol`
- `latest_buy_error_class`
- `latest_buy_error_code`
- `scanner_candidates_available`: scanner candidate count visible to the BUY
  cycle, preferring scanner diagnostics when present and otherwise using the
  candidate list length
- `buy_candidates_limit`: configured candidate limit used by
  `OpportunityService`
- `buy_candidates_seen`: number of candidates handed to BUY validation in the
  current cycle
- `candidate_selected_rank`: one-based scanner rank of the selected BUY
  candidate, or null when no candidate was selected
- `candidate_rejection_count_before_selected`: count of higher-ranked
  candidates rejected before the selected candidate, or null when no candidate
  was selected
- cooldown diagnostics when `latest_buy_reason` is
  `loss_reentry_cooldown_active`, `take_profit_reentry_cooldown_active`, or
  `sell_reentry_cooldown_active`:
  - `latest_sell_operation_id`
  - `latest_sell_symbol`
  - `latest_sell_executed_at`
  - `latest_sell_reason`
  - `latest_sell_reason_source`
  - `latest_sell_realized_pnl`
  - `cooldown_type`
  - `cooldown_minutes`
  - `cooldown_elapsed_minutes`
  - `cooldown_remaining_minutes`
  - `cooldown_classification_source`
- `reconciliation`, which may include additive persisted inventory diagnostics:
  - `missing_portfolio_rows_count`
  - `material_missing_portfolio_rows_count`
  - `unknown_valuation_missing_portfolio_rows_count`
  - `portfolio_rows_without_open_lots_count`
  - `quantity_drift_count`
  - `inventory_warnings[]`
- `disk_usage`, which is bot-produced VPS operational health data:
  - `filesystem`: measured filesystem path, default `/`
  - `total_bytes`
  - `used_bytes`
  - `free_bytes`
  - `used_pct`
  - `status`: `ok`, `warning`, `critical`, or `unavailable`
  - `warning_threshold_pct`, default `70`
  - `critical_threshold_pct`, default `85`
  - `source`: `bot_vps` for bot-cycle collection, or `bot_watchdog` when the
    external watchdog measures directly because the latest healthcheck lacks
    disk data

These fields are healthcheck JSON details only. They do not add or modify
database columns, and they do not change the accounting source-of-truth model.
BUY exposure gating uses material positions plus unknown-value positions,
conservatively treating unknown-value rows as exposure until price is known.
Dust positions remain excluded from BUY gating because they are non-material
exposure, even though they may remain latent inventory and possible future
reusable liquidity. `portfolio` remains a projection and `position_lots`
remains the FIFO accounting truth.

Dashboard and Telegram consumers must treat `details.disk_usage` as the VPS
disk-health source when present. Django must not call `shutil.disk_usage("/")`
or otherwise present its own host filesystem as VPS disk health. Missing or
`unavailable` disk data means disk health is unknown, not healthy. Disk usage
health is operational observability only and must not affect trading decisions,
BUY/SELL behavior, Binance calls, accounting, or schema.

Potential future exposure-oriented metrics such as deployed-capital percentage,
cash-reserve percentage, or material exposure in USDT are roadmap ideas only;
they are not part of the current healthcheck contract.

`latest_buy_state` is one of:

```text
available
scanning
no_candidate
blocked_by_positions
blocked_by_usdt
blocked_by_read_only
planned
submitted
filled
execution_error
skipped
```

Stable `latest_buy_reason` values currently written by the bot include:

```text
capacity_available
scanner_running
scanner_no_candidate
effective_positions_at_max_capacity
free_usdt_below_buy_amount
read_only
buy_order_planned
buy_order_submitted
buy_order_filled
binance_api_error
execution_error
validation_rejected
loss_reentry_cooldown_active
take_profit_reentry_cooldown_active
sell_reentry_cooldown_active
```

Consumer note: `effective_positions_at_max_capacity` is the explicit persisted
capacity reason for `blocked_by_positions`. The generic `validation_rejected`
reason still exists for other validation failures and should not be interpreted
as a synonym for max-position capacity exhaustion.

The three `*_reentry_cooldown_active` reasons are additive BUY diagnostic
states. They indicate that the bot rejected a BUY candidate before Binance
submission because the latest filled SELL for the symbol is still inside the
configured symbol-level cooldown. They are observability semantics only and do
not change the accounting source-of-truth model.

When one of those cooldown reasons is written, the bot should also persist the
SELL context used for the decision in the same healthcheck `details` payload
when that context exists. `latest_sell_reason` is nullable. Its source is
reported through `latest_sell_reason_source`, currently one of `raw_payload`,
`nearby_sell_decision_event`, `realized_pnl_fallback`, or `unavailable`.
`cooldown_type` is one of `loss`, `take_profit`, or `generic_sell`.
`cooldown_classification_source` is one of `explicit_sell_reason`,
`realized_pnl`, or `generic_sell`. These fields are additive diagnostics only:
consumers should render null values as unavailable context instead of inventing
a reason, and the bot must not block on cooldown when no valid latest filled
SELL timestamp exists.

Dashboard Telegram diagnostics may expose `/buy_status` from these persisted
healthcheck details. The diagnostic is read-only; consumers should use these
bot-owned fields instead of inferring BUY state from missing guessed values.
Consumers may enrich display-only exposure labels by reading `bot.portfolio`
as a projection, but that enrichment must remain approximate, must not replace
`position_lots` as accounting truth, and must not treat missing/null/non-positive
projection prices as zero.
`src/scripts/analyze_cooldown_outcomes.py` is a bot-local read-only
counterfactual report over existing cooldown diagnostics and historical
snapshot projection prices. It should prefer contract-visible `bot.snapshots`
when usable and may fall back to bot-local `bot.portfolio_snapshots` when that
table exists in the bot repository runtime schema. It may report horizon
returns, incomplete windows, saved-loss vs blocked-gain percentages,
primary-horizon net effect, and per-symbol impact, but those outputs are not
execution records, order simulations, dashboard/shared contracts, or proof
that a blocked BUY would have filled. Missing snapshot evidence must remain
unavailable rather than treated as zero return.

`reconciliation.inventory_warnings[]` is also bot-owned persisted diagnostic
state. Warning items may include `symbol`, `reason`, `severity`, `lot_qty`,
`portfolio_qty`, `estimated_notional_usdt`, and `valuation_status`. Consumers
may surface these persisted warnings, but must not query `bot.position_lots` or
`bot.portfolio` to reconstruct them, call Binance to refill them, or mutate
bot-owned tables while rendering them.

Suggested dashboard status logic:

```text
Healthy: recent healthcheck, using `created_at` as the current heartbeat timestamp
Stale: latest healthcheck heartbeat older than threshold
Unknown: no healthcheck available
Error: latest status indicates failure
```

Threshold should be configurable. Start with 5–15 minutes depending on bot interval.

---

## 3.7 `portfolio_snapshots`

Periodic bot portfolio snapshots. The physical table is
`bot.portfolio_snapshots`; production deployments should not require
`bot.snapshots` for Portfolio Status history.

Current physical columns:

- `id`
- `run_id`
- `source`
- `positions_count`
- `total_quantity`
- `portfolio`
- `notes`
- `created_at`

`portfolio` remains a per-symbol map. Each symbol row may include `symbol`,
`asset`, `quantity`, `entry_price`, and `current_price`. Consumers must not
derive account equity from this map because it only represents open-position
valuation and does not include free USDT.

For canonical Portfolio Status history rows, the bot writes portfolio-level
equity metadata in `notes` from `source = "bot_cycle"` snapshots:

- `notes.portfolio_equity_usdt`: canonical account equity value for Portfolio
  Status history, calculated by the bot at snapshot time.
- `notes.free_usdt`: free USDT observed by the bot at snapshot time.
- `notes.open_value_usdt`: sum of open-position value from known positive
  `quantity * current_price` rows at snapshot time.
- `notes.symbols`: optional compact per-symbol valuation read model for
  historical equity attribution. Each entry is keyed by symbol and includes
  `quantity`, `current_price`, and `value_usdt` from the bot-cycle portfolio
  projection at snapshot time.

`portfolio_equity_usdt` must equal `free_usdt + open_value_usdt`. If
`portfolio_equity_usdt` is absent, non-numeric, non-positive, or invalid, the
row is unavailable for Portfolio Status equity history. Historical
per-symbol-only rows remain valid snapshots but unavailable for equity history.
Consumers must not backfill, invent, or substitute `open_value_usdt` or
`sum(quantity * current_price)` as account equity.

`notes.symbols` is observational valuation evidence only. It is intended for
future dashboard readers to compare two canonical bot-cycle snapshots and
attribute historical equity movement by symbol when both snapshots expose the
symbol payload. It is not accounting truth, does not replace
`position_lots`, must not be used for SELL coverage, must not be interpreted as
realized PnL, and must not be fabricated for historical rows where it is
missing. Symbols with missing, null, non-positive price, or non-positive value
remain unavailable for symbol attribution rather than being forced to zero.

`source = "portfolio_sync_from_api"` rows are operational sync/diff snapshots.
They may use a different price freshness path from the final bot-cycle
snapshot, so they are not canonical Portfolio Status equity-history rows and
must not be consumed through `notes.portfolio_equity_usdt` or
`notes.symbols`.

Dashboard usage:

- Historical portfolio equity
- Last known portfolio snapshot
- `/portfolio_status` change and chart history

Do not depend on this table for critical accounting unless its schema and
semantics are verified.

Current dashboard `/portfolio_status` V2 usage is read-only and conservative:
it may compute historical portfolio changes and a 7-day chart only from
`bot.portfolio_snapshots` rows where `source = "bot_cycle"` and
`notes.portfolio_equity_usdt` is valid. This field on bot-cycle rows is the only
canonical historical equity source for dashboard history. Consumers must treat
missing, invalid, non-positive, stale, ambiguous, non-`bot_cycle`, or
`open_value_usdt`-only payloads as unavailable.
`source = "portfolio_sync_from_api"` is not valid for dashboard 24h/7d/30d
history or the chart, even when it contains `notes.portfolio_equity_usdt`.
Consumers must not reconstruct historical equity from current `portfolio`,
infer it from open lots, call Binance, mutate rows, or treat missing snapshots
as zero.
For current dashboard horizon changes, the historical snapshot must also be
close to the requested age: 18-30h for 24h, 6-8d for 7d, and 28-32d for 30d.
Older or too-recent evidence remains unavailable and must not be interpolated,
estimated, or backfilled.

Smallest recommended bot-side producer: persist periodic
`bot.portfolio_snapshots` rows with `source = "bot_cycle"`, `created_at`,
canonical `notes.portfolio_equity_usdt`, `notes.free_usdt`, and
`notes.open_value_usdt` decimal strings, optional `notes.symbols` valuation
entries, plus enough freshness/version metadata to let consumers detect stale
history.

---

## 3.8 `sell_decision_events`

Read-only SELL diagnostics emitted by the bot.

Dashboard usage:

- Show the latest SELL diagnostic for a symbol.
- Explain the latest rejected or skipped SELL event to mobile operators.
- Inspect validation details without executing trades or mutating accounting.
- Treat this as recent diagnostic visibility only; older rows may be archived
  or compacted by bot-owned retention.

Retention contract:

- The bot owns retention for this table.
- Default hot retention window is currently 7 days.
- Old rows may move to `bot.sell_decision_events_archive` when available.
- Consumers must not treat the hot table as indefinite diagnostic history.
- Retention never changes accounting truth tables.

Current Telegram diagnostics read these conceptual fields when available:

- symbol
- event_name
- reason
- validation_stage
- estimated_pnl_percent
- entry_price
- current_price
- configured_stop_loss
- normalized_stop_loss_threshold
- stop_loss_threshold
- take_profit_threshold
- sell_decision_reason
- profit_guard_bypassed
- created_at
- payload

Dashboard position exit status may also read additive payload fields when the
bot emits them:

- `run_id`
- `asset`
- `open_lot_quantity`
- `portfolio_quantity`
- `estimated_value_usdt`
- `reason`
- `reasons`
- `strategy_name`
- `quantity_fraction`
- `sell_decision_metadata`
- `partial_remainder_protection`
- `partial_remainder_protection_reason`
- `requested_sell_quantity`
- `projected_remaining_quantity`
- `projected_remaining_quantity_rounded`
- `projected_remaining_notional`
- `promoted_quantity_fraction`
- `time_based_exit_enabled`
- `time_based_exit_dry_run`
- `time_based_exit_min_hours`
- `time_based_exit_min_pnl_pct`
- `time_based_exit_max_pnl_pct`
- `time_based_exit_global_max_pnl_pct`
- `time_based_exit_effective_max_pnl_pct`
- `time_based_exit_max_pnl_override_applied`
- `time_based_exit_material_only`
- `time_based_exit_live_mode`
- `time_based_exit_symbol_allowlist`
- `time_based_exit_allowlist_matched`
- `time_based_exit_max_sells_per_cycle`
- `time_based_exit_sell_intent`
- `time_based_exit_age_hours`
- `time_based_exit_open_lot_quantity`
- `time_based_exit_estimated_value_usdt`
- `time_based_exit_unrealized_pnl_pct`
- `time_based_exit_dust_min_notional_usdt`
- `time_based_exit_candidate`
- `time_based_exit_rejection_reason`
- `previous_time_based_exit_reason`
- `time_based_partial_exit_candidate`
- `time_based_partial_exit_rejection_reason`
- `time_based_partial_exit_fraction`
- `time_based_partial_exit_would_sell_quantity`
- `time_based_partial_exit_would_sell_notional_usdt`
- `time_based_partial_exit_projected_remaining_quantity`
- `time_based_partial_exit_projected_remaining_quantity_rounded`
- `time_based_partial_exit_projected_remaining_notional_usdt`
- `time_based_partial_exit_would_create_dust`
- `time_based_partial_exit_capital_released_usdt`
- `evaluated_at`

`sell_decision_metadata` is additive observability data. Current strategy
metadata may include `original_open_lot_quantity`, `requested_fraction`,
`requested_quantity`, `strategy_name`, `reason`, `estimated_pnl_percent`,
`current_price`, and `entry_price`. Consumers must treat it as explanation
metadata only, not as SELL coverage truth.

When a partial take-profit exit is promoted to avoid an unsellable projected
remainder, payload metadata includes
`partial_remainder_protection=true`,
`partial_remainder_protection_reason="partial_exit_promoted_to_full_exit"`,
the projected remainder quantity/notional values, and
`promoted_quantity_fraction=1.0`. These keys explain the final SELL decision;
they do not change FIFO truth, and consumers must still derive open inventory
from `position_lots`.

When the runtime time-based exit policy observes a matching position,
`sell_decision_events.reason` is `time_based_exit_candidate`. With
`time_based_exit_dry_run=true`, this is diagnostics only and no SELL should be
inferred. Multiple matching candidates can be recorded during one dry-run SELL
evaluation cycle. If dry-run is disabled and the policy is enabled, a matching
candidate can proceed as a normal full-exit SELL only when the live symbol
allowlist is non-empty and matches the symbol. Live diagnostic approval and
operation metadata use `time_based_exit_triggered` as the execution reason and
retain `previous_time_based_exit_reason=time_based_exit_candidate`. Empty live
allowlists reject all live time-based exits rather than enabling a global
scope. The live path remains at most one actual SELL per cycle. Consumers must
still treat `position_lots` and `lot_closures` as the accounting record.
For operator audit, `trade_operations.raw_payload` preserves both the existing
prefixed policy fields and short aliases: `reason`, `time_based_exit`,
`age_hours`, `pnl_pct`, `min_hours`, `min_pnl_pct`, `max_pnl_pct`,
`allowlist_match`, and `dry_run`.
`time_based_exit_max_sells_per_cycle` is currently a policy guardrail with the
only supported value `1`; values above `1` are rejected by runtime validation
until multi-SELL cycles are explicitly implemented.

Matching time-based exit candidates may also emit
`sell_decision_events.reason = "time_based_partial_exit_candidate"` as
dry-run-only calibration evidence. This row estimates what a configured
partial time-based exit would have done, including the would-sell quantity and
notional, projected remaining quantity and notional, whether the remainder
would create dust, capital released, and a rejection reason when the projected
remainder would be below minQty, below minNotional, or round to zero. The
diagnostic also rejects non-partial fractions with
`partial_fraction_not_positive` for fractions `<= 0` and
`partial_fraction_not_partial` for fractions `>= 1`. It is not an execution
signal and must not be interpreted as a submitted or filled SELL. The current
live time-based exit path remains full-exit only.

The dashboard treats these fields as explanation metadata only. Open inventory
still comes from `bot.position_lots`; `portfolio` remains display/projection
only.

Stop-loss contract:

- `STOP_LOSS_PCT` is an operator-facing loss percentage input.
- Supported forms `3`, `0.03`, `-3`, and `-0.03` normalize to the same internal
  threshold: `-3%`.
- Internal comparison uses negative-loss semantics.
- `stop_loss_reached` with `estimated_pnl_percent > 0` is invalid diagnostic
  data and should be treated as an operational anomaly.
- `profit_guard_bypassed=true` is valid only for real-loss stop-loss exits.
- Positive historical stop-loss thresholds such as `3.0` are invalid diagnostic
  state; consumers should prefer `normalized_stop_loss_threshold` when
  interpreting current semantics.

Normalized SELL evaluation reason values:

- `take_profit_not_reached`
- `stop_loss_not_reached`
- `take_profit_reached`
- `stop_loss_reached`
- `time_based_exit_candidate`
- `time_based_partial_exit_candidate`
- `time_based_exit_triggered`
- `time_based_exit_dry_run`
- `no_open_lots`
- `insufficient_binance_balance`
- `quantity_below_step_size`
- `quantity_below_min_qty`
- `quantity_below_min_notional`
- `rounded_quantity_zero`
- `realized_profit_below_threshold`
- `dust_residual_protection`
- `strategy_hold`
- `exchange_filter_missing`
- `read_only`
- `unknown`

Important:

- This table is diagnostics/audit data only.
- Dashboard consumers must not derive SELL coverage from this table.
- Dashboard consumers must not update or delete rows in this table.
- Telegram/mobile responses must escape dynamic values before HTML rendering.
- Dashboard consumers may use latest rows to explain why an open-lot symbol is
  currently not selling, but must not treat those rows as accounting state.

---

## 3.9 Operator pause control

Django owns the desired pause flag. The bot does not create or migrate that
table. Django writes one row, `id = 1`, in `django.core_botcontrol` (schema
`django`, because the Django connection uses `search_path=django,public`).

Source columns the bot reads:

- `is_paused` boolean. Stop sets true. Resume sets false.
- `updated_at` timestamptz. Stored on the acknowledgement as `source_updated_at`.
- `reason` text. Stored as `source_reason`.

The bot does not read `updated_by_id`. The qualified name is configurable with
`BOT_PAUSE_SOURCE_TABLE` and defaults to `django.core_botcontrol`. The bot
session does not set `search_path`; the read is one fully qualified
`SELECT ... WHERE id = 1`.

`BOT_PAUSE_CONTROL_ENABLED` defaults to false in code and in
`.env.example.prod`. When it is false the bot does not read the source and
does not write an acknowledgement, and BUY keeps the previous path. Enable it
only after the rollout in `docs/PAUSE_CONTROL_RUNBOOK.md`.

Fail-safe while the flag is true:

- Missing row: Django has not written Stop/Resume. Treat as not paused.
  Buys stay allowed. `read_ok=true`, `effective_paused=false`.
- Read error, permission denial, invalid identifier, or a non-boolean
  `is_paused`: block buys. `read_ok=false`, `effective_paused=true`.
- Enabled control with no observation, or an observation that is not a
  `PauseObservation`: block buys. `buy.reason=pause_observation_missing`.
  This includes a missing stored observation. An exception from `observe()`
  is recorded as `pause_read_failed`.
- Acknowledgement write failure does not change the buy decision.
- Flag intentionally false, including `pause_control is None`: do not block
  BUY because of pause, even if a stale observation object is still present.

When the flag is enabled and the process is not `READ_ONLY`, a paused,
missing, or unreadable observation skips only the BUY phase:

- paused source: `buy.status=SKIPPED`, `buy.reason=paused`
- unreadable source: `buy.status=SKIPPED`, `buy.reason=pause_read_failed`
- enabled control without a `PauseObservation`: `buy.status=SKIPPED`,
  `buy.reason=pause_observation_missing`

If post-sell reconciliation severity is `CRITICAL`, that existing skip wins
and the buy reason stays `reconciliation_critical_mismatch`. Sells, execution
recovery, reconciliation, snapshots, dust, and `READ_ONLY` order behavior are
unchanged. Pause never blocks a protective sell.

Bot-owned acknowledgement, created by manual migration
`src/sql/108_bot_control_ack.sql`:

`bot.bot_control_ack` is one row, `id=1`.

- `effective_paused` boolean. True when buys are blocked by pause or by a
  failed read.
- `source_updated_at` timestamptz null. Django `updated_at` when the read
  succeeded and the column was a timestamp.
- `source_reason` text null.
- `read_ok` boolean.
- `last_error` text null.
- `observed_at` timestamptz. Updated on every upsert, including heartbeats.
- `changed_at` timestamptz. Updated only when the effective pause, source
  timestamp, source reason, read flag, or last error changes.

The bot upserts this row after each read. Django may later read it to compare
desired `is_paused` with effective state. Grants are comments in the migration
and are applied manually: `USAGE` on schema `django` and `SELECT` on
`django.core_botcontrol` for the bot role; `SELECT`, `INSERT`, and `UPDATE`
on `bot.bot_control_ack` for the bot role when that role does not own the
table; `SELECT` on `bot.bot_control_ack` for the Django role. Exact commands
are in `docs/PAUSE_CONTROL_RUNBOOK.md`.

### Requested state versus bot-observed state

Django UI integration is out of scope for this repository. It is a
prerequisite before any screen shows a confirmed Stop or Resume. Until that
comparison exists, Django must not present the bot as confirmed paused or
confirmed running.

Django already knows the requested state from its own row: `is_paused` and
`updated_at` on `django.core_botcontrol` id 1. No row means the requested
state is not paused. The bot-observed state is the single
`bot.bot_control_ack` row.

Show **confirmed** only when every condition below holds:

- `read_ok` is true.
- `effective_paused` equals the requested `is_paused`. With no Django row,
  that requested value is false, `effective_paused` is false, and
  `source_updated_at` is null.
- When the Django row exists, `source_updated_at` is greater than or equal
  to that row's `updated_at`.
- `observed_at` is timezone-aware, not in the future, and its age is at most
  three times `LOOP_INTERVAL_SECONDS` (180 seconds when the loop interval is
  60 seconds).

Otherwise:

- Show **stale** when `read_ok` is true but `observed_at` is missing, in the
  future, or older than that window.
- Show **pending/unconfirmed** for every other mismatch, including
  `read_ok=false`, `effective_paused` disagreeing with `is_paused`, or
  `source_updated_at` older than Django `updated_at`.
- Surface `last_error` whenever it is non-null, including beside a confirmed,
  pending/unconfirmed, or stale label.

State transitions `running -> paused`, `paused -> running`, and entry into a
read failure emit one bot log and one `NotificationService` alert until the
state changes. The gate is process-local. A restart can alert once again.
`ALERTS_ENABLED` and `ALERTS_MIN_SEVERITY` still apply. Pause and resume use
severity `warning`. Read failure uses severity `critical`.

`READ_ONLY=true` still observes and acknowledges the flag, and can alert, but
the BUY result remains the existing read-only evaluation. This control does
not stop the process and does not add an execution or accounting state.

---

## 4. Data Flows

## BUY Flow

```text
Binance order/fills
→ trade_fills
→ trade_operations
→ position_lots
→ portfolio
```

Meaning:

- Binance returns one or more fills.
- The bot persists raw fills.
- The bot creates an economic BUY operation.
- The BUY opens one or more lots.
- Portfolio is refreshed as a projection.

## SELL Flow

```text
Binance order/fills
→ trade_fills
→ trade_operations
→ lot_closures
→ position_lots
→ portfolio
```

Meaning:

- Binance returns one or more fills.
- The bot persists raw fills.
- The bot creates an economic SELL operation.
- The SELL closes existing lots using FIFO.
- Lot remaining quantities are updated.
- Portfolio is refreshed as a projection.

Optional opt-in SELL-side SPOT dust cleanup can make the Binance SELL execution
quantity larger than the FIFO closure quantity. When the feature is enabled,
the bot persists dust-cleanup diagnostics even if the final Binance SELL
quantity remains the original lot-backed quantity. In every case:

- a normal lot-backed SELL signal must already exist
- only same-asset SPOT-free residual quantity may be appended
- `trade_operations.executed_base_qty` remains the full Binance execution
  quantity
- SELL fill metadata `executed_qty` remains the full Binance execution quantity
- canonical Binance fills are execution truth; FIFO closes only their actual
  quantity allocated to the normalized planned bot-backed leg
- the extra residual is described in JSON payload metadata, not represented as
  a lot closure

The planned bot-backed leg is an upper bound, not a substitute for actual
execution. A Binance normalization or partial-fill remainder stays open in its
original lot and generation. Dust append is allowed only after free balance is
compared with all safely attributable same-symbol bot inventory; generationless,
unavailable, or unresolved in-flight SELL ownership evidence fails closed.

Current metadata keys:

- `spot_dust_included`
- `lot_backed_quantity`
- `dust_cleanup_enabled`
- `dust_cleanup_attempted`
- `dust_cleanup_applied`
- `dust_cleanup_reason`
- `binance_free_quantity`
- `residual_candidate_quantity`
- `residual_candidate_value_usdt`
- `normalized_sell_quantity`
- `projected_remaining_quantity`
- `step_size`
- `min_qty`
- `min_notional`
- `extra_spot_dust_quantity`
- `extra_spot_dust_estimated_value_usdt`
- `dust_cleanup_policy = "append_same_asset_spot_dust_to_normal_sell"`

Future SELL payloads may include additive `residual_provenance` evidence with
SELL identity, pre/post lot/portfolio/Spot quantities, quantity path, exchange
filters, Spot excess, and `residual_classification`. Classification is one of
`NO_RESIDUAL`, `BOT_OWNED_RESIDUAL`, `SPOT_ONLY_RESIDUAL`,
`BOT_AND_SPOT_RESIDUAL`, or `UNKNOWN_BOUNDARY`. A Spot quantity equal to or
within canonical tolerance of bot-owned lots is one `BOT_OWNED_RESIDUAL`, not
independent Spot inventory. `BOT_AND_SPOT_RESIDUAL` requires positive Spot
excess beyond tolerance; materially lower Spot quantity and missing Spot
evidence produce `UNKNOWN_BOUNDARY`. The existing post-trade refresh is reused,
but the Spot boundary is marked partial-freshness evidence because a cached
balance fallback remains possible. Spot excess never creates a synthetic FIFO
lot. Historical payloads without this object remain valid and unavailable for
this analysis.

Within `quantity_path`, `intended_quantity` and
`quantity_before_normalization` represent the pre-normalization SELL intent;
`origQty` is not used for that meaning because Binance normally reports it as
the submitted normalized order quantity. `normalized_submitted_quantity` and
`executed_quantity` retain their distinct submitted and executed semantics.

Stable `dust_cleanup_reason` values may include:

- `spot_dust_appended`
- `residual_below_step_size`
- `residual_below_min_qty`
- `residual_below_min_notional`
- `normalized_quantity_unchanged`
- `no_extra_spot_residual`
- `binance_balance_unavailable`
- `exchange_filter_missing`
- `spot_dust_above_max_usdt`

Concrete example:

```text
executed_base_qty = 0.00038435
lot_backed_quantity = 0.00037000
extra_spot_dust_quantity = 0.00001435
```

---

## 5. Invariants

These invariants define what a healthy database should approximately satisfy.

### 5.1 Lots vs Portfolio Quantity

For every symbol with open lots:

```text
SUM(position_lots.remaining_quantity) ≈ portfolio.quantity
```

This should allow a small tolerance for dust and rounding.

### 5.2 No SELL Without Lot Closures

Every filled SELL operation should have matching `lot_closures` rows for the
lot-backed accounting quantity.

```text
normal SELL:
SELL executed quantity ≈ SUM(lot_closures.closed_quantity)

SELL with spot_dust_included=true:
lot_backed_quantity ≈ SUM(lot_closures.closed_quantity)
```

### 5.3 No Negative Open Quantity

Open lot remaining quantity should never be negative.

### 5.4 Closed Lots Should Not Have Remaining Quantity

A fully closed lot should have zero remaining quantity.

### 5.5 Open Lots Should Have Positive Remaining Quantity

An open or partial lot should have positive remaining quantity.

### 5.6 BUY Operations Should Open Lots

Every filled BUY operation should create at least one corresponding lot, unless it is explicitly recorded as skipped/rejected/failed.

### 5.7 Fees Should Be Accounted For

Fees should be visible either in `trade_fills`, `trade_operations`, or both.

### 5.8 Order Idempotency

A Binance `order_id` should not create duplicate economic operations.

Desired constraint:

```text
UNIQUE(order_id)
```

---

## 6. Reference SQL Checks

These queries are intentionally written as templates. Adjust schema and column names to the actual database.

### 6.1 Inspect Tables

```sql
select table_schema, table_name
from information_schema.tables
where table_schema not in ('pg_catalog', 'information_schema')
order by table_schema, table_name;
```

### 6.2 Inspect Columns

```sql
select
    table_schema,
    table_name,
    column_name,
    data_type,
    is_nullable
from information_schema.columns
where table_schema not in ('pg_catalog', 'information_schema')
order by table_schema, table_name, ordinal_position;
```

### 6.3 Inspect Constraints

```sql
select
    tc.table_schema,
    tc.table_name,
    tc.constraint_name,
    tc.constraint_type,
    kcu.column_name
from information_schema.table_constraints tc
left join information_schema.key_column_usage kcu
    on tc.constraint_name = kcu.constraint_name
   and tc.table_schema = kcu.table_schema
where tc.table_schema not in ('pg_catalog', 'information_schema')
order by tc.table_schema, tc.table_name, tc.constraint_type;
```

### 6.4 Open Lots by Symbol

```sql
-- Adjust remaining_quantity/status names if needed.
select
    symbol,
    sum(remaining_quantity) as open_lot_quantity,
    count(*) as open_lot_count
from bot.position_lots
where remaining_quantity > 0
group by symbol
order by symbol;
```

### 6.5 Portfolio vs Lots Drift

```sql
-- Adjust column names and schema names if needed.
with lots as (
    select
        symbol,
        sum(remaining_quantity) as lot_quantity
    from bot.position_lots
    where remaining_quantity > 0
    group by symbol
), portfolio_positions as (
    select
        symbol,
        quantity as portfolio_quantity
    from bot.portfolio
)
select
    coalesce(p.symbol, l.symbol) as symbol,
    coalesce(p.portfolio_quantity, 0) as portfolio_quantity,
    coalesce(l.lot_quantity, 0) as lot_quantity,
    coalesce(p.portfolio_quantity, 0) - coalesce(l.lot_quantity, 0) as quantity_diff
from portfolio_positions p
full outer join lots l on l.symbol = p.symbol
where abs(coalesce(p.portfolio_quantity, 0) - coalesce(l.lot_quantity, 0)) > 0.00000001
order by symbol;
```

### 6.6 SELL Operations Without Closures

```sql
-- Adjust executed_base_qty / closed_quantity names if needed.
select
    op.id,
    op.order_id,
    op.symbol,
    op.executed_base_qty,
    coalesce(sum(lc.closed_quantity), 0) as closed_quantity,
    op.executed_base_qty - coalesce(sum(lc.closed_quantity), 0) as diff
from bot.trade_operations op
left join bot.lot_closures lc
    on lc.trade_operation_id = op.id
where op.side = 'SELL'
  and op.status = 'FILLED'
group by op.id, op.order_id, op.symbol, op.executed_base_qty
having abs(op.executed_base_qty - coalesce(sum(lc.closed_quantity), 0)) > 0.00000001
order by op.id desc;
```

### 6.7 BUY Operations Without Lots

```sql
-- Adjust opened_by_trade_operation_id if actual FK name differs.
select
    op.id,
    op.order_id,
    op.symbol,
    op.executed_base_qty,
    count(pl.id) as opened_lots
from bot.trade_operations op
left join bot.position_lots pl
    on pl.opened_by_trade_operation_id = op.id
where op.side = 'BUY'
  and op.status = 'FILLED'
group by op.id, op.order_id, op.symbol, op.executed_base_qty
having count(pl.id) = 0
order by op.id desc;
```

### 6.8 Negative Remaining Lots

```sql
select *
from bot.position_lots
where remaining_quantity < 0
order by updated_at desc;
```

### 6.9 Dust Candidates

```sql
-- If current price is available in portfolio.
-- Adjust threshold. Example: 5 USDT.
with open_lots as (
    select
        symbol,
        sum(remaining_quantity) as open_quantity
    from bot.position_lots
    where remaining_quantity > 0
    group by symbol
)
select
    l.symbol,
    l.open_quantity,
    p.current_price,
    l.open_quantity * p.current_price as estimated_value
from open_lots l
left join bot.portfolio p on p.symbol = l.symbol
where p.current_price is not null
  and l.open_quantity * p.current_price > 0
  and l.open_quantity * p.current_price < 5
order by estimated_value asc;
```

### 6.10 Recent Rejections / Skips

```sql
-- Adjust status/rejection_reason names if needed.
select *
from bot.trade_operations
where status not in ('FILLED', 'SUCCESS')
order by created_at desc
limit 50;
```

### 6.11 Latest Healthcheck

```sql
select *
from bot.bot_healthcheck
order by created_at desc, id desc
limit 1;
```

---

## 7. Dashboard Read Model Guidelines

## 7.1 Bot Status Card

Use `healthcheck` if available.

Show:

- Current status
- Last heartbeat / last cycle
- Last error if present
- Age of last update

Status interpretation should be defensive:

- No row = Unknown
- Old row = Stale
- Error status = Error
- Recent OK = Healthy

Homepage badge normalization treats `OK`, `ok`, `healthy`, and `success` as
healthy; stale heartbeats override the status label; `error`, `failed`, and
`critical` are displayed as errors; missing rows are unknown; and other statuses
are warnings.

## 7.2 Financial Summary

Use `portfolio` for display values.
Use `position_lots` for validation.
Use `trade_operations` / `lot_closures` for realized PnL if available.

Suggested cards:

- Open positions count
- Approximate portfolio value
- Realized PnL
- Total fees
- Drift warnings count
- Dust positions count

Homepage active dust/drift issue summaries should be read-model filters over
existing grouped `bot.dust_detections` data. They should show unresolved
critical/warning signals only, exclude handled review/correction states when
those dashboard workflow tables are available, and keep info-only residuals as
a compact count/exposure summary rather than a homepage active-issue row.

## 7.3 Open Positions

Primary display source: `portfolio`.
Validation source: `position_lots`.

For each symbol/asset:

- Display portfolio quantity
- Display lot open quantity
- Show drift if difference exceeds tolerance
- Display entry price and current price when available
- Display unrealized PnL when calculable

## 7.4 Recent Operations

Primary source: `trade_operations`.

Show latest operations ordered by timestamp descending.

Columns:

- timestamp
- symbol
- side
- status
- executed base quantity
- executed quote quantity
- average price
- fees
- realized PnL when available

## 7.4.1 Fees (USDT) Card

For normalized fee display on USDT pairs, prefer `bot.trade_operations.fee_amount_in_quote` over raw `trade_fills.commission` because it already stores the fee converted to the quote asset.

Recommended query:

```sql
select
    side,
    sum(fee_amount_in_quote) as total_fee_usdt,
    count(*) as operations_count
from bot.trade_operations
where status = 'FILLED'
  and quote_asset = 'USDT'
group by side
order by side;
```

Dashboard display:

- Total fees in USDT = sum of all returned `total_fee_usdt` values
- BUY fees = BUY row
- SELL fees = SELL row
- Operations = sum of `operations_count`

Important:

- This is operational fee reporting, not full audited PnL.
- Do not call Binance from the dashboard to recalculate these values.
- Keep calculations Decimal-safe and round only for display.

## 7.4.2 Performance KPIs (Wave 8 Phase 1)

Dashboard usage:

- Read-only operational visibility only.
- Use `bot.lot_closures.realized_pnl` where available for realized PnL.
- Use `bot.trade_operations.fee_amount_in_quote` for normalized USDT fees on `status = 'FILLED'` and `quote_asset = 'USDT'` operations.
- Do not invent fee conversions for fees that cannot be normalized to USDT.
- Exclude unnormalized fees from normalized USDT fee totals and display that limitation.
- Group realized PnL by symbol through linked `trade_operations` when available.
- Group realized PnL by linked `trade_operations.executed_at` date when available, falling back to linked `trade_operations.created_at`.
- If no linked operation timestamp exists, include the closure in realized PnL totals and symbol grouping but skip it from PnL by day.
- Use FILLED BUY quote value as an initial gross deployed capital approximation and label it as approximate/gross deployed capital.
- Do not reference `lot_closures.timestamp`; that column does not exist in the shared schema.

Current metric semantics:

- Net realized PnL = realized PnL from closures minus normalized USDT fees.
- Win rate ignores zero-PnL closures and reports breakeven separately.
- Average loss is displayed as signed realized PnL.
- Profit factor is `gross_profit / abs(gross_loss)`.
- If gross loss is zero, profit factor should display N/A rather than infinity.

Manual correction handling:

- Manual/accounting correction operations may appear in `trade_operations` and linked `lot_closures`.
- Dashboards may split manual/accounting adjustment PnL only when operation metadata clearly identifies the operation as a manual correction.
- If metadata is unavailable or ambiguous, dashboards should include those rows in realized PnL totals and display the limitation.

Important:

- These KPIs are operational metrics, not audited accounting statements.
- The dashboard must not call Binance or execute trading logic to fill missing data.

## 7.5 BUY Diagnostics Contract

The bot persists the stable BUY diagnostic surface in
`bot.bot_healthcheck.details`. It is the contract consumers should use for
`/buy_status`; no Django or Telegram handler should call Binance to reconstruct
BUY state.

Consumer rules:

- Dashboard/Telegram must not infer that BUY is blocked solely because
  diagnostic fields are missing.
- `no_candidate` means capacity may be available, but the scanner selected no
  candidate to buy. It is not the same as `blocked_by_positions`,
  `blocked_by_usdt`, or `blocked_by_read_only`.
- Dust-only inventory should be shown as non-blocking for `max_positions` when
  material-position classification says `material=0` and `unknown=0`.
- A dashboard may show approximate material/dust USDT exposure from
  `bot.portfolio` for operator readability, but incomplete projection pricing
  should render as unavailable/partially unavailable rather than changing BUY
  capacity interpretation.
- Binance execution errors must be shown separately from capacity gating.
- Diagnostics are read-only and must not execute trades, call Binance, or
  mutate accounting state.
- Inventory warnings exposed in `/buy_status` must come from the latest
  persisted `details.reconciliation.inventory_warnings` payload; Django should
  not rebuild reconciliation from accounting queries inside the command path.
- Healthcheck persistence is best-effort. Failure to write diagnostics must
  not block trading, and consumers must tolerate the latest row being older
  than the latest attempted cycle if persistence fails.
- A richer dedicated BUY decision table is optional future work only if this
  healthcheck surface later proves insufficient.

---

## 7.5.1 Operator Inventory Analyzer Contract

`src/scripts/analyze_symbol_inventory_gap.py SYMBOL` is a read-only operator
diagnostic surface. It distinguishes lot-vs-SPOT drift, stale portfolio
projection, SELL closure mismatch, and dust-only drift from existing persisted
evidence.

The analyzer reads:

- `bot.position_lots`
- `bot.portfolio`
- `bot.trade_operations`
- `bot.lot_closures`
- `bot.dust_detections`

It must not call Binance, execute orders, use Django, create manual
corrections, mutate database rows, or treat `portfolio` as accounting truth.
When `Open lot qty == Latest spot qty`, current persisted SPOT evidence matches
FIFO lots. When `Portfolio qty != Open lot qty`, consumers should treat that as
projection mismatch evidence rather than automatic permission to mutate lots.
When the report says no SELL closure gaps were found, FIFO closure quantity
matches SELL execution quantity for the analyzer's checked SELL rows.

Related bot-side operator scripts:

- `src/scripts/manual_correction.py` is the audited accounting correction
  workflow. It creates reviewed pending corrections, previews apply behavior,
  and persists only when run with `--confirm`.
- `src/scripts/sync_portfolio_from_api.py` refreshes or rebuilds
  `bot.portfolio` projection data. It does not fix `position_lots`, and logs
  such as `portfolio_symbol_projected_from_lots` or
  `portfolio_quantity_rebuilt_from_lots` should be interpreted as projection
  refresh behavior, not proof that `portfolio` is pure Binance Spot truth.
- Django may document and link to these scripts for operators, but must not run
  them, replace them, or mutate bot-owned accounting tables directly.

---

## 7.6 Runtime Operational Events Contract - Future

Future operational hardening should add a bot-owned event table for important
runtime exceptions and degraded states.

Candidate table:

```text
bot.runtime_events
```

Candidate fields:

- `id BIGSERIAL PRIMARY KEY`
- `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- `run_id TEXT NULL`
- `severity TEXT NOT NULL`
- `event_type TEXT NOT NULL`
- `component TEXT NULL`
- `exception_class TEXT NULL`
- `message TEXT NULL`
- `symbol TEXT NULL`
- `traceback_hash TEXT NULL`
- `payload JSONB NOT NULL DEFAULT '{}'::jsonb`

Rules:

- This table is operational observability only.
- It is not accounting truth and not trading state.
- Persisted runtime exceptions may degrade healthcheck status to
  warning/error/critical.
- Dashboard may read and display these events.
- Telegram may alert on warning/error/critical events with dedupe/rate
  limiting.
- Payloads must be sanitized and must not include secrets, raw environment
  values, API keys, DB URLs, or Telegram tokens.
- Persistence failure must not crash the bot or mutate accounting tables.

---

## 7.7 Operational Alerts

Start with simple DB-derived alerts:

- Healthcheck is stale
- Latest healthcheck has error status
- Portfolio quantity differs from open lots quantity
- Open lot exists without portfolio row
- Portfolio row exists without matching open lots
- Dust / small residual open lots
- Recent rejected operations
- SELL operation without matching lot closures
- BUY operation without matching opened lots
- Negative remaining lot quantity

Alerts should be informational unless the condition is clearly critical.

## 7.8 Position Exit Status

The main dashboard may show a read-only “Why positions are not selling” view.
The dashboard may also expose a dedicated Exit Status page when the homepage
intentionally skips SELL diagnostics for latency. That page may use a bounded
recent diagnostics read rather than an unbounded historical scan, and should
state diagnostic unavailability honestly when no recent diagnostic is loaded.

Primary inventory source: `bot.position_lots`.

Display/projection source: `bot.portfolio`.

Explanation source: latest persisted `bot.sell_decision_events` row per symbol.
The view is intentionally recent-state oriented; archived/compacted historical
diagnostics are outside the hot exit-status read path.

This view is scoped to bot-managed open FIFO lots only. Cash-like balances such
as stablecoins and pure SPOT/projection balances without open lots should not be
presented as SELL candidates merely because they exist outside the lot inventory
view.

SELL diagnostics are optional explanation metadata for this view. Consumers
should continue rendering open inventory from `bot.position_lots` when
`sell_decision_events` cannot be read, rather than hiding or failing the whole
dashboard.

Latest BUY anti-churn cooldown explanations may be read from
`bot.bot_healthcheck.details` using stable reasons
`loss_reentry_cooldown_active`,
`take_profit_reentry_cooldown_active`, and
`sell_reentry_cooldown_active`. Optional detail keys such as
`latest_sell_operation_id`, `latest_sell_symbol`,
`latest_sell_executed_at`, `latest_sell_timestamp`, `latest_sell_reason`,
`latest_sell_reason_source`, `latest_sell_realized_pnl`, `cooldown_type`,
`cooldown_minutes`, `cooldown_elapsed_minutes`,
`cooldown_remaining_minutes`, and `cooldown_classification_source` are
diagnostics only.

Bot-local operator tooling may also read bounded `bot.event_log`
`buy_candidate_rejected` / `buy_decision_skipped` diagnostics with those same
cooldown reason and remaining-minute fields to analyze raw vs logical BUY
cooldown blockers. Those diagnostics may be legacy per-candidate rows or
compact summary rows with `reasons` and bounded `examples`. When compact
summary rows omit symbol detail, bot-local tooling must preserve that
uncertainty as `unknown_symbol` rather than assigning a guessed symbol.
`src/scripts/analyze_buy_cooldowns.py` groups repeated observations by
`(symbol, cooldown_reason, cooldown_window)` so repeated scanner/BUY attempts
during one inferred cooldown are not treated as independent executed
opportunities. This is a read-only diagnostic interpretation of existing
fields; it does not add columns, mutate rows, change cooldown behavior, or
promote the analyzer JSON output to a dashboard shared contract.

`src/scripts/analyze_buy_blockers.py` is also bot-local read-only tooling over
existing `bot.event_log` BUY/scanner diagnostics, latest
`bot.bot_healthcheck.details`, and recent FILLED BUY `trade_operations`
context. It may expose stable bot-local fields such as `summary`,
`blockers`, `funnel`, `capital_idle_attribution`, `buy_acceptance_rate`,
`buy_funnel_conversion_rate`, `top_buy_blocker`,
`capital_idle_attribution_pct`, `buy_blocker_concentration`, and
`blocker_entropy`. These fields are explanatory operator output only, not
dashboard/shared database contract fields. The analyzer must preserve
uncertainty from compact summary rows and aggregate scanner diagnostics, must
not invent exact USDT attribution when per-candidate notional is missing, and
must not call Binance, execute orders, mutate rows, change BUY strategy, or
alter schema.

Latest BUY traversal context may be read from `bot.bot_healthcheck.details`
using `scanner_candidates_available`, `buy_candidates_limit`,
`buy_candidates_seen`, `candidate_selected_rank`, and
`candidate_rejection_count_before_selected`. These fields are additive
diagnostics for explaining whether BUY looked beyond the first few scanner
ranks. They do not change table columns, scanner ranking, filters, cooldowns,
capacity rules, sizing, order execution, or dashboard write responsibilities.

Required dashboard columns:

- Symbol
- Status label
- Main reason
- PnL %
- Estimated value USDT
- Open lot qty
- Current price
- Last diagnostic timestamp
- Suggested action

Reason interpretation mapping:

- `stop_loss_not_reached`: `Holding`; stop loss has not been reached yet.
- `take_profit_not_reached`: `Holding`; take profit has not been reached yet.
- `rounded_quantity_zero`: `Dust / Unsellable`; quantity rounds to zero after exchange step-size rules.
- `quantity_below_min_notional`: `Dust / Below minNotional`; value is below Binance minimum notional.
- `quantity_below_min_qty`: `Dust / Below minQty`; quantity is below Binance minimum quantity.
- `insufficient_binance_balance`: `Drift / Review needed`; Binance SPOT balance is lower than open lots.
- `no_open_lots`: `No accounting inventory`; no sell is possible from FIFO accounting.
- `exchange_filter_missing`: `Metadata issue`; exchange filter metadata is unavailable.
- `read_only`: `Read-only`; no live orders will be submitted.
- `strategy_hold`: `Holding`; strategy decided to hold.
- `stop_loss_reached` with positive `estimated_pnl_percent`: `Anomaly`; invalid diagnostic state requiring review.

If a persisted reason exists but is not mapped yet, consumers should show
`Review` plus a human prompt to inspect the latest `sell_decision_events`
payload. They should not show `Unknown` merely because the reason is new.

For presentation only, consumers may visually de-escalate non-critical
estimated values below `0.01 USDT` as tiny dust so immaterial residuals do not
look operationally catastrophic.

Constraints:

- Do not execute trades.
- Do not call Binance from Django.
- Do not mutate `position_lots`, `portfolio`, `trade_operations`,
  `trade_fills`, or `lot_closures`.
- Do not count dust/minNotional rows as material exposure in this view.

---

## 8. Dust / Small Residual Handling

Dust means small residual quantities or values that may be below Binance minimum notional / lot-size requirements.

Dashboard should detect and show dust candidates.

Assets intentionally moved to Earn or held as long-term accumulation inventory should not be silently interpreted as trading drift.

Until explicit Earn/location/accounting semantics exist, these movements should be treated as reviewed external operations.

Do not auto-convert, auto-sell, or move to Earn from the dashboard unless a separate explicit and audited workflow is implemented.

Repeated operational detections may generate multiple `bot.dust_detections`
rows even when Telegram notifications are suppressed. Dashboard consumers must
not assume one Telegram alert per row, one unresolved issue per row, or one
operational incident per row. Repeated rows may represent historical observation
continuity, heartbeat visibility, or unchanged suppressed signals.

Ignored, reviewed, or suppressed rows in `bot.dust_signal_reviews` suppress
matching Telegram paging only. Matching uses the stable available review
signature: `event_type`, `symbol`, `asset`, `reason`, and `severity`.
`bot.dust_signal_reviews` currently has no quantity field, so
`quantity_delta` is not part of the persisted review signature yet. Matching
detections continue to be inserted into `bot.dust_detections` and remain visible
in dashboard history.

Telegram cooldown/rate-limit suppression is runtime-only behavior. Cooldown
state is in-memory, is not persisted, is not part of the shared DB contract,
does not mutate accounting state, and does not imply review completion.

Current DB accounting semantics are based on Binance SPOT visibility. Future
visibility-only integrations may expose Earn, Flexible Earn, Locked Earn, or
Staking balances without changing FIFO accounting ownership, lot closure
semantics, or portfolio source-of-truth semantics.

Suggested first version:

```text
Dust candidate = open lot quantity/value is positive but below configured min notional threshold
```

If exchange filters are not available in the dashboard DB, use a configurable threshold and label it approximate.

Recommended settings:

```text
DUST_MIN_NOTIONAL_USDT = 5
DRIFT_QTY_TOLERANCE = 0.00000001
HEALTHCHECK_STALE_MINUTES = 15
```

---

## 9. Precision Rules

Financial data should be treated as Decimal, not float.

Dashboard display should:

- Use Decimal-safe calculations
- Avoid binary float arithmetic
- Round only for display
- Never write rounded values back to trading tables

Bot-side desired hardening:

- migrate critical financial columns to DB `NUMERIC`
- use Python `Decimal`
- avoid float conversions in repositories and services

---

## 10. Security Rules

- Dashboard must require authentication.
- Dashboard must not expose control actions publicly.
- Any Stop / Resume action must be POST-only and CSRF-protected.
- Do not expose API keys, secrets or raw environment variables.
- Do not display sensitive Binance credentials.
- Dashboard database user should preferably be read-only, except for an explicit control-plane table.
- Telegram diagnostics must restrict access to configured chat/user allowlists.
- Telegram diagnostics must use safe HTML escaping and must not include raw exceptions, DB URLs, tokens, or environment values.

---

## 11. Django Integration Guidelines

Because the dashboard project is separate from the bot project:

- Prefer Django models with `managed = False` for existing bot tables.
- Do not create migrations for existing bot-owned tables unless intentionally extending the shared contract.
- Keep dashboard queries read-only except for explicit control-plane tables.
- Use aggregation queries to avoid N+1 problems.
- Keep all financial calculations defensive around NULL values.
- Use Decimal-safe calculations.

Example model Meta pattern:

```python
class PositionLot(models.Model):
    ...

    class Meta:
        managed = False
        db_table = "bot.position_lots"  # adjust to actual schema/table name
```

Use the actual schema/table names from the database.

---

## 12. Implementation Rule For Codex / Agents

Before changing code:

1. Inspect the existing Django project structure.
2. Inspect actual DB schema or provided schema dump.
3. Map each dashboard metric to a specific table and column.
4. State assumptions explicitly.
5. Keep changes small and reviewable.
6. Do not invent trading semantics from column names alone.
7. Prefer read-only dashboard models for bot-owned tables.
8. Only add migrations for dashboard-owned or intentionally shared control-plane tables.

---

## 13. First Dashboard Version Scope

Recommended first version:

1. Bot status card from `healthcheck`
2. Portfolio summary from `portfolio`
3. Open-lots summary from `position_lots`
4. Drift alerts between portfolio and lots
5. Recent operations from `trade_operations`
6. Basic dust candidates
7. Fees by asset and normalized Fees (USDT) card
8. Existing Stop / Resume UI wired only if a safe backend exists

Avoid in first version:

- Complex charts
- Full PnL attribution if fields are unclear
- Automatic correction workflows
- Trading actions
- Binance API calls from dashboard

---

## 14. Bot Project Responsibilities When Schema Changes

When the bot changes any shared table, update this contract.

Examples that require contract updates:

- new table
- renamed column
- changed status values
- changed quantity semantics
- changed PnL calculation
- changed dust policy
- changed healthcheck format
- changed control-plane behavior

Rule:

```text
If dashboard interpretation could change, DATA_CONTRACT.md must change in the same PR/commit.
```

---

## 15. Known Edge Cases

- Dust can remain after sells because Binance filters prevent selling very small quantities.
- Manual Binance app operations can create drift from bot accounting.
- Fees charged in base asset can reduce balances and create small mismatches.
- Reconciliation may detect external lots or historical incompleteness.
- Portfolio may be temporarily stale during cycle execution.
- Dashboard should display uncertainty rather than force false precision.
- Normalized fee cards should use `trade_operations.fee_amount_in_quote` when available instead of attempting external price conversion.
- Long-term accumulation assets mixed with trading inventory may distort trading metrics and exposure calculations if not explicitly modeled.
- Hold-time KPIs require the lot open timestamp to be joined from the lot side;
  `lot_closures` alone does not carry a full strategy-era label for old rows.

### Operational Trading KPIs v2 semantics

These metrics are read-only operational analytics, not audited accounting:

- average/median hold duration use linked SELL closures and lot open timestamps
- hold-duration buckets are `<15m`, `15m-1h`, `1h-4h`, `4h-24h`, and `>24h`
- churn candidate means a filled SELL followed by the next same-symbol filled
  BUY within a configured threshold such as 30m, 60m, or 4h
- churn frequency is `same_symbol_reentry_count / eligible_sell_count`, where
  eligible sells are FILLED non-manual SELL operations with valid
  `executed_at`
- operations missing timestamps are ignored for churn and hold-time analytics
- stop-loss re-entry churn uses SELL metadata where
  `sell_reason = "stop_loss_reached"`
- fee efficiency uses only normalized `fee_amount_in_quote`; unknown/non-normalized
  fees remain a limitation rather than being converted
- operator-facing fee-efficiency ratios use gross profit or absolute net PnL,
  avoiding negative ratios when net realized PnL is below zero
- strategy-era segmentation currently means `strategy_version` only; deployment
  periods and manual era labels are future additions

---

## 16. Minimal Codex Prompt For Dashboard Work

Use this when asking Codex to work on the dashboard:

```text
Read DATA_CONTRACT.md first.
The dashboard and bot are separate projects and only share the database.
Do not infer trading semantics from column names alone.
Use position_lots as accounting source of truth.
Use portfolio only as projection/read layer.
Do not implement trading logic in the dashboard.
Prefer managed=False Django models for existing bot tables.
Before coding, inspect current project structure and actual DB schema.
Keep changes small, safe and reviewable.
```

---

## 17. Preflight Safety Contract

The bot performs preflight checks before building or running trading services.

Checks:

- Required ENV variables:
  - `DATABASE_URL`
  - `BINANCE_API_KEY`
  - `BINANCE_API_SECRET`
- Database connectivity through a lightweight query
- Binance account access with configured API credentials

Expected behavior:

- On success, log `preflight_ok`.
- On failure, fail fast with non-zero process exit.
- Trading runner must not be built when preflight fails.
- Secrets must never be logged.

---

## 18. DustDetectionService Contract

`DustDetectionService` emits structured logs and, when `DATABASE_URL` is configured, writes observations to `bot.dust_detections`.

Persistence is observational only. It must never sell, convert dust, move assets to Earn, mutate lots, mutate portfolio, or participate in trading transactions. Insert failures are logged as `dust_detection_persistence_failed` and must not crash an otherwise healthy bot cycle.

Events may include:

- `dust_detection_started`
- `dust_candidate_detected`
- `lot_below_min_notional_detected`
- `balance_without_lot_coverage_detected`
- `lot_balance_drift_detected`
- `sell_residual_detected` (persisted event type for recent SELL residual observations)
- `dust_detection_completed`
- `dust_detection_failed`

Expected event fields when available:

- `run_id`
- `asset`
- `symbol`
- `quantity`
- `spot_quantity`
- `open_lot_quantity`
- `quantity_delta`
- `price_usdt`
- `estimated_value_usdt`
- `estimated_delta_value_usdt`
- `reason`
- `severity`
- optional latest SELL diagnostic context for drift classification, such as
  `sell_operation_id`, `sell_fee_asset`, `sell_executed_base_qty`,
  `sell_closed_quantity`, `sell_closure_gap_quantity`,
  `has_sell_closure_gap`, `dust_cleanup_attempted`,
  `dust_cleanup_applied`, `dust_cleanup_reason`,
  `residual_candidate_quantity`, `step_size`, and
  `projected_remaining_quantity`

Price / valuation rules:

- Use `portfolio.current_price` as the preferred source for `price_usdt`.
- Use `price_usdt = 1` for USDT.
- Do not call Binance for prices from dust detection.
- Missing prices are allowed.
- If price is missing, `estimated_value_usdt` should be `null` / `None`.
- Valuation is approximate and intended for prioritization, not final accounting.

Classification rules:

- `lot_below_min_notional_detected` remains the event type for small open lots
  below the configured or exchange minNotional threshold.
- A reconciled small open lot is an `info` `below_min_notional` observation
  when Binance SPOT balance and open lots match within tolerance.
- `possible_incomplete_sell` requires stronger evidence, such as a recent SELL
  residual signal or an actual SPOT-vs-lot quantity mismatch. Dashboards should
  not treat every partial open lot below minNotional as an incomplete SELL.
- `base_asset_fee_below_step_size` is an `info` lot-balance drift
  classification for explicit base-asset-fee residual evidence. It requires a
  latest FILLED SELL for the symbol from the last seven days with no SELL
  closure gap, `fee_asset` matching the base asset,
  `dust_cleanup_attempted=true`,
  `dust_cleanup_applied=false`,
  `dust_cleanup_reason=residual_below_step_size`, and
  `residual_candidate_quantity < step_size`.
- `trade_operations.raw_payload` remains diagnostic evidence only. SELL
  coverage and FIFO closure correctness still come from `position_lots` and
  linked `lot_closures`, not from `portfolio`.

Constraints:

- No automatic selling.
- No automatic Binance dust conversion.
- No automatic Earn movement.
- No mutation of `trade_operations`, `position_lots`, `lot_closures`, or `portfolio`.
- Ignored/reviewed dashboard state may suppress Telegram paging only; it must
  not suppress persistence or mutate accounting state.
- Dust detection failure should be logged but should not crash a healthy trading cycle.

---

## 19. `dust_detections` Table Contract (Wave 2)

Table owned by the bot:

```text
bot.dust_detections
```

Retention invariant: a `dust_detections` row referenced by
`manual_corrections.source_detection_id` is durable historical evidence and is
excluded from diagnostic retention candidates before archive materialization,
spool creation, or deletion. The foreign key and the manual-correction row
remain unchanged.

Fields:

- `id` primary key
- `run_id` nullable cycle id
- `detected_at` timestamp used by dashboard ordering
- `event_type` required detection path:
  - `dust_candidate_detected`
  - `lot_below_min_notional_detected`
  - `balance_without_lot_coverage_detected`
  - `lot_balance_drift_detected`
  - `sell_residual_detected`
- `severity`
- `asset`
- `symbol`
- `spot_quantity NUMERIC(38, 18)`
- `open_lot_quantity NUMERIC(38, 18)`
- `quantity_delta NUMERIC(38, 18)`
- `price_usdt NUMERIC(38, 18)`
- `estimated_value_usdt NUMERIC(38, 18)`
- `estimated_delta_value_usdt NUMERIC(38, 18)`
- `reason`
- `suggested_action`
- `source`
- `payload JSONB`
- `created_at`

Indexes:

- `detected_at`
- `asset`
- `symbol`
- `severity`
- `reason`
- `run_id`
- `event_type`

Important:

- Numeric fields are Decimal-safe `NUMERIC`, not floats.
- Same asset/symbol may legitimately produce multiple rows in one run only when `event_type` distinguishes the detection path.
- `payload` is detail/context for dashboards and manual review. It is not an instruction to correct accounting state.

## 19.1 `dust_signal_reviews` Table Contract

Table shared with the dashboard:

```text
bot.dust_signal_reviews
```

Purpose:

- Store operator review state for grouped dust/drift signals.
- Let the bot skip Telegram paging for signals already marked ignored,
  reviewed, or suppressed.
- Preserve `bot.dust_detections` as the complete observation/history table.

Current matching signature:

- `event_type`
- `symbol`
- `asset`
- `reason`
- `severity`

Important:

- Review state is alert-only operational state.
- Review state is not an accounting correction.
- Review state does not mutate `bot.position_lots`, `bot.portfolio`,
  `bot.trade_operations`, `bot.trade_fills`, `bot.lot_closures`, Binance
  balances, or `bot.manual_corrections`.
- Matching detections must continue to be inserted into `bot.dust_detections`
  every cycle.
- The current table has no quantity signature field. Future quantity-aware
  review matching would require an explicit schema/contract update.

Dashboard usage after Wave 2:

- Show latest dust detections.
- Group by symbol/asset.
- Surface warning/critical detections first.
- Do not treat summed dust values as audited financial PnL.
- Use `bot.dust_signal_reviews` only for operator review and alert
  suppression state; do not treat it as detection history or accounting state.

Validation SQL:

```sql
-- Latest dust detections
select
    detected_at,
    run_id,
    event_type,
    severity,
    symbol,
    asset,
    reason,
    spot_quantity,
    open_lot_quantity,
    quantity_delta,
    estimated_value_usdt,
    estimated_delta_value_usdt,
    suggested_action
from bot.dust_detections
order by detected_at desc, id desc
limit 50;

-- Grouped detections by symbol/reason
select
    symbol,
    reason,
    event_type,
    severity,
    count(*) as detections,
    max(detected_at) as latest_detected_at
from bot.dust_detections
group by symbol, reason, event_type, severity
order by latest_detected_at desc;

-- High severity / operationally important detections
select *
from bot.dust_detections
where severity in ('warning', 'critical')
order by detected_at desc, id desc
limit 100;

-- Latest run_id detections
with latest_run as (
    select run_id
    from bot.dust_detections
    where run_id is not null
    order by detected_at desc, id desc
    limit 1
)
select d.*
from bot.dust_detections d
join latest_run r on r.run_id = d.run_id
order by d.detected_at desc, d.id desc;
```

---

## 20. `manual_corrections` Table Contract (Wave 4)

Table owned by the bot:

```text
bot.manual_corrections
```

Purpose:

- Explicit, reviewed correction requests for dust/drift/external operations.
- Audit state for manual backend correction application.
- Safe dashboard-to-bot workflow without direct dashboard writes to accounting tables.

Allowed statuses:

- `PENDING`
- `APPLIED`
- `REJECTED`
- `FAILED`

Bot service-level apply handling is idempotent for already `APPLIED`
corrections: it returns the stored correction without creating new accounting
records. CLI apply still operates on `PENDING` corrections and requires
explicit confirmation for persistence.

Allowed correction types:

- `RECOVER_BOT_FILLED_SELL`
- `CLOSE_LOTS_EXTERNAL_SELL`
- `REDUCE_LOTS_EXTERNAL_MOVEMENT`
- `CREATE_EXTERNAL_LOT`
- `MARK_DUST_IGNORED`

Implemented applied types:

- `RECOVER_BOT_FILLED_SELL`
- `CLOSE_LOTS_EXTERNAL_SELL`
- `CREATE_EXTERNAL_LOT`

Semantics for `RECOVER_BOT_FILLED_SELL`:

- Used only for a bot-owned Binance SELL already confirmed `FILLED`.
- The request payload must contain the canonical order (`orderId`,
  `clientOrderId`, `status`) and canonical `myTrades` rows with non-null
  `tradeId`; missing identities are rejected.
- The executed base and quote quantities are derived from canonical fills.
- Physical Binance fills, commission evidence, one linked FILLED SELL
  operation, and FIFO lot closures are persisted by the bot service.
- Only the executed quantity is closed; residual open-lot quantity remains.
- Existing operation or fill identity for the Binance order rejects the apply.
- This is accounting recovery only: no Binance order is submitted.

Semantics for `CLOSE_LOTS_EXTERNAL_SELL`:

- Used when `bot.position_lots.quantity_open` is greater than actual Binance SPOT balance because of a manual sell, convert, or external action.
- Requires positive Decimal `quantity`.
- Requires positive Decimal `price_usdt`; the backend does not fetch a price.
- Creation is rejected by the bot-owned correction workflow when an equivalent
  `PENDING` or `APPLIED` correction already exists.
- Closes open lots FIFO by `opened_at`, then `lot_id`.
- Writes `bot.lot_closures.quantity_closed`, `entry_price`, `exit_price`, `realized_pnl`, and `trade_operation_id`.
- Creates a clearly marked `bot.trade_operations` row with `side = 'SELL'`, `status = 'FILLED'`, `order_id = null`, and manual correction metadata in `client_order_id`, `run_id`, and `raw_payload`.
- Creates a synthetic `bot.trade_fills` row with `source = 'MANUAL_CORRECTION'` so existing `lot_closures.sell_fill_id` constraints are satisfied.
- Because there is no Binance order, `trade_fills.order_id` is `null`; the manual audit token is stored in fill metadata.
- Does not call Binance and does not execute a market order.
- Does not run during normal bot cycles.

Partial residual semantics:

- The requested `quantity` may be smaller than the oldest open lot quantity.
- The bot closes only the confirmed reviewed delta.
- This is valid for fee-induced residual drift, such as fees paid in the base
  asset that make Binance SPOT slightly smaller than FIFO inventory.
- For accounting-only residual reconciliation, `price_usdt` may intentionally
  be chosen so the correction does not invent trading PnL. Dashboards should
  display these rows as manual accounting corrections, not Binance-executed
  market sells.

Semantics for `CREATE_EXTERNAL_LOT`:

- Used when Binance SPOT balance is greater than open bot lots and the
  operator confirms the external/manual/Earn-return balance should become
  bot-managed tradable inventory.
- Requires positive Decimal `quantity`.
- Requires positive Decimal `price_usdt`; the backend does not fetch a price.
- Creation is rejected by the bot-owned correction workflow when an equivalent
  `PENDING` or `APPLIED` correction already exists.
- Creates a clearly marked `bot.trade_operations` row with `side = 'BUY'`,
  `status = 'FILLED'`, `order_id = null`, and manual correction metadata in
  `client_order_id`, `run_id`, and `raw_payload`.
- Creates a synthetic `bot.trade_fills` row with
  `source = 'MANUAL_CORRECTION'` and `event_type = 'BUY_FILL'`.
- Creates one `bot.position_lots` row with `status = 'OPEN'`,
  `quantity_original = quantity`, `quantity_open = quantity`, and
  `source = 'MANUAL_CORRECTION'`.
- Refreshes `bot.portfolio` as a projection from open lots.
- Does not create `bot.lot_closures` because the correction increases manual
  inventory instead of closing a sell.
- Does not call Binance and does not execute a market order.
- Does not run during normal bot cycles.

Operational drift directions:

- Binance SPOT greater than open lots is reconciled through reviewed
  `CREATE_EXTERNAL_LOT`.
- Open lots greater than Binance SPOT is reconciled through reviewed
  `CLOSE_LOTS_EXTERNAL_SELL`.
- Detection, review, request creation, dry-run preview, and confirmed apply
  remain separate steps. The dashboard may surface and request; the bot applies
  and owns all accounting mutations.

Duplicate prevention contract:

- Matching is owned by the bot code, not by dashboard logic.
- Blocking statuses are `PENDING` and `APPLIED`.
- `REJECTED` rows do not block creation because they represent an explicit
  operator decision not to proceed.
- `FAILED` rows do not block creation so an operator can review the failure and
  create a new explicit request.
- Matching compares `correction_type`, `symbol`, quantity with Decimal-safe
  tolerance, and `source_detection_id` when both compared rows have a non-null
  value.
- The current schema does not add a partial unique index for this rule because
  tolerance-based quantity matching and optional source detection semantics are
  application-level checks; a DB constraint could block legitimate future
  corrections accidentally.

Fields:

- `id BIGSERIAL PRIMARY KEY`
- `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- `applied_at TIMESTAMPTZ NULL`
- `status TEXT NOT NULL`
- `correction_type TEXT NOT NULL`
- `symbol TEXT NOT NULL`
- `asset TEXT NOT NULL`
- `quantity NUMERIC(38, 18) NULL`
- `price_usdt NUMERIC(38, 18) NULL`
- `estimated_value_usdt NUMERIC(38, 18) NULL`
- `reason TEXT NOT NULL`
- `requested_by TEXT NULL`
- `reviewed_by TEXT NULL`
- `review_note TEXT NULL`
- `source_detection_id BIGINT NULL REFERENCES bot.dust_detections(id)`
- `payload JSONB NOT NULL DEFAULT '{}'::jsonb`
- `error_message TEXT NULL`

Dashboard-created request payloads should preserve provenance where available:

- `payload.source = django_dashboard`
- source querystring/context from the reviewed detection page
- `source_detection_id` when the request was created from `bot.dust_detections`
- operator-entered review note or reason text

Indexes:

- `status`
- `correction_type`
- `symbol`
- `asset`
- `created_at DESC`
- `source_detection_id`

Important dashboard rule:

The dashboard may insert/request or review rows through this workflow only. It must not directly mutate:

- `bot.position_lots`
- `bot.trade_operations`
- `bot.trade_fills`
- `bot.lot_closures`
- `bot.portfolio`

Dashboard may request/create `PENDING` `CREATE_EXTERNAL_LOT` corrections after
operator review, but it must not apply them or directly mutate accounting
tables. Apply remains bot-owned through the manual correction service/CLI.

Actual schema constraints confirmed for Phase 1:

- `bot.position_lots.status`: `OPEN`, `CLOSED`
- `bot.trade_operations.side`: `BUY`, `SELL`
- `bot.trade_operations.status`: no current DB enum/check; the manual correction backend uses `FILLED`

Validation SQL:

```sql
-- Pending corrections for review/application
select *
from bot.manual_corrections
where status = 'PENDING'
order by created_at asc, id asc;

-- Recently applied corrections with linked operation metadata
select
    mc.id as correction_id,
    mc.applied_at,
    mc.correction_type,
    mc.symbol,
    mc.asset,
    mc.quantity,
    mc.price_usdt,
    op.id as trade_operation_id,
    op.side,
    op.status,
    op.client_order_id,
    op.raw_payload
from bot.manual_corrections mc
left join bot.trade_operations op
    on op.raw_payload->>'correction_id' = mc.id::text
where mc.status = 'APPLIED'
order by mc.applied_at desc, mc.id desc
limit 50;
```

---

## 21. Dashboard Integration Contract

The Django dashboard and bot are separate projects. They only share the database.

Recommended dashboard model policy:

- Use `managed = False` for bot-owned tables.
- Do not create dashboard migrations for bot-owned tables.
- Treat `portfolio` as projection only.
- Treat `position_lots` as accounting truth.
- Never calculate SELL coverage from `portfolio`.

Dashboard may read bot-owned tables and may create `PENDING` manual correction requests in `bot.manual_corrections` only if the operator is authorized.

Dashboard must not:

- call Binance
- execute trading logic
- apply manual corrections
- mutate accounting tables directly
- treat dust sums as audited PnL

Dashboard operator guidance should classify signals conservatively. Unknown/unclassified signals should require review rather than defaulting to low priority.

---

## 22. Notification / API Contract

No bot-to-dashboard API is required for current alerting needs.

Current alerting flow:

```text
Bot detects event
→ Bot writes DB
→ Bot sends Telegram alert directly when ALERTS_ENABLED=true
→ Dashboard remains read/review UI
```

The bot should own critical notifications because it is the component detecting live trading/accounting events.

Wave 5 phase 1 data contract impact:

- No new database tables were added.
- No existing table columns, status values, quantity semantics, or dashboard write permissions changed.
- `bot.dust_detections` and `bot.manual_corrections` remain the dashboard-facing review/history surfaces.
- Telegram alert dispatch is runtime behavior only and is not a shared database contract.
- Dashboard interpretation is unchanged; dashboards should continue to read DB state and must not proxy bot notifications.
- Dust/drift Telegram alert suppression does not hide, delete, collapse, or mark
  `bot.dust_detections` rows. Repeated detections remain visible to database
  consumers.
- Suppression is not an accounting correction. It does not mutate lots,
  portfolio, Binance balances, manual correction state, or dashboard review
  state.

Current bot-owned alert events:

- manual correction created/applied/failed
- `possible_incomplete_sell`
- lot balance drift warning/critical
- dust detection events with critical severity
- safe bot-cycle unhandled failure catch points
- external bot watchdog stale/unknown alerts, based on the latest
  `bot.bot_healthcheck` heartbeat

Current runtime alert config:

- `ALERTS_ENABLED=false`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `ALERTS_MIN_SEVERITY=warning`
- `ALERTS_RATE_LIMIT_SECONDS=300`
- `BOT_STALE_THRESHOLD_MINUTES=15`
- `BOT_WATCHDOG_ALERT_COOLDOWN_MINUTES=60`

Dust/drift runtime dedupe behavior:

- Repeated known dust/drift alerts are suppressed inside
  `ALERTS_RATE_LIMIT_SECONDS` when event type, symbol, asset, reason, severity,
  and normalized material quantity/value are unchanged.
- Material changes can alert again, including severity increases, reason
  changes, event type changes, symbol/asset changes, quantity delta changes, or
  estimated USDT value changes.
- The cooldown is in memory and follows `NotificationService` runtime lifetime;
  it is not persisted in the shared database.

Dashboard review suppression behavior:

- The bot reads `bot.dust_signal_reviews` before sending eligible dust/drift
  Telegram alerts.
- Statuses `ignored`, `reviewed`, and `suppressed` suppress matching Telegram
  paging.
- The lookup is read-only and alert-only. It does not suppress
  `bot.dust_detections` inserts, dashboard history, manual corrections, or any
  accounting table.
- Severity is part of the current match, so a warning-level review does not
  automatically suppress a critical signal unless a matching critical review
  row exists.

A new API should be considered only if there is a real product requirement such as:

- multiple external consumers
- mobile app with richer UX
- stronger service boundary requirements
- need to hide database access from all consumers
- multi-user SaaS behavior

For personal iPhone push, Telegram alerts from the bot are simpler and safer than introducing a dashboard API. Pushover remains a future optional target and is not part of the current shared DB contract.

---

## 23. Operational Validation Notes

An AVNTUSDT residual/drift case validated the current shared workflow without
requiring schema changes:

- `bot.dust_detections` remains the detection/history surface.
- `bot.manual_corrections` remains the explicit request/outcome surface.
- `CLOSE_LOTS_EXTERNAL_SELL` remains the only implemented apply path.
- Telegram alerting is runtime behavior and does not change dashboard table
  interpretation.
- Manual corrections remain accounting-only and must not be treated as Binance
  orders.
- `CREATE_EXTERNAL_LOT` is now an implemented accounting-only apply path for
  confirmed external inventory increases. It creates manual BUY/FILLED audit
  records and an OPEN lot, with no Binance order and no lot closures.

An ASIACOIN / `币安人生USDT` dust-closure case on 2026-05-08 validated the same
contract without schema changes. A Binance Small Amount Exchange removed the
remaining SPOT balance while one FIFO lot stayed open; the dashboard inserted a
`PENDING` manual correction request; the bot CLI applied
`CLOSE_LOTS_EXTERNAL_SELL`; and the resulting manual trade operation, synthetic
fill, lot closure, and corrected lot state remained in bot-owned audit tables.
The request preserved dashboard provenance, requester identity, symbol, asset,
quantity, price, reason, `source_detection_id`, and querystring context.

Future changes to duplicate-correction matching or pending-correction linking
may affect dashboard behavior. If implemented through new constraints, fields,
statuses, or query semantics, this contract must be updated in the same task.
