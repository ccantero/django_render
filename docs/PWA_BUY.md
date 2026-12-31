---
doc_id: pwa-buy
doc_version: 1.3.1
schema_version: unknown
runtime_min_version: 4.0.0
last_verified_at: 2026-12-31
source_repo: django_render
---

# Manual V2 trading from the PWA

Open **Portafolio V2** from the staff navigation. The page shows
the compact V2 portfolio, existing global and internal BUY controls, and
manual BUY and discretionary TRADING SELL. Portfolio configuration, freshness,
and owner acceptance are covered in the [V2 portfolio runbook](V2_TRADER_PORTFOLIO.md).

The trading menu offers **Portafolio V2**, **Control Tower** and **Salir**.
Use **Controles BUY → Ver evidencia** in the portfolio to open the internal
BUY page. Use **Portafolio V2** to return to the portfolio. See the
[Control Tower operator guide](CONTROL_TOWER.md) for the status labels.

## Connection and authorization

Use the same Django staff or superuser session as PAUSE/RESUME. Review who
holds those roles before enabling purchases. POST requires CSRF. The bearer
diagnostics credential grants no access. Only the originating operator can
read a request, including after signing back in with the saved operation URL.

Set Django's `V2_STREAM_ID` and `V2_ACCOUNT_REF` to the approved Worker
timeline and account. Missing pins disable publication. A separate journal connection uses
the default PostgreSQL settings unless explicitly overridden. If the V2 journal is isolated,
point `V2_JOURNAL_DATABASE_URL` at **that existing PostgreSQL database** using
an approved producer login. Never use Worker or migration credentials. An
explicit journal target has no fallback. Keep secrets out of evidence.
Do not point Django migrations or the default Django connection at a dedicated
Worker database.

PAUSE/RESUME only save the desired `django.core_botcontrol` row. The Worker
can read that row through `V2_BUY_CONTROL_DATABASE_URL` independently of its
journal. See the pinned [runtime](https://github.com/ccantero/binancebot/blob/0c8b59f159c695fae442d809c99943724a702ab7/src/v2/runtime.py#L855-L864)
and [bootstrap guard](https://github.com/ccantero/binancebot/blob/0c8b59f159c695fae442d809c99943724a702ab7/src/v2/bootstrap/privileges.py#L16-L20)
against a legacy `bot` schema. Working controls alone establish neither
journal reachability nor writer permissions. The
[production inventory](https://github.com/ccantero/binancebot/blob/0c8b59f159c695fae442d809c99943724a702ab7/docs/v2/RUNTIME.md#L1338-L1340)
records PostgreSQL on VPS loopback port 54329. Render loopback cannot reach
it. No deployment configuration in this repository establishes a private
route or an approved producer role. Verify both against the actual live
target before enablement. Stream and account pins alone can match a copy.

The singleton has no order payload, durable submission key or response path.
The released Worker consumes ordinary BUYs from its journal. Direct access
to that existing store is the smallest compatible path. If missing, the
minimum external prerequisite is approved private reachability and a
restricted login. Stop for architectural approval if this cannot be provided.
Keep PostgreSQL private. No relay or control-row encoding is supported.

Verify existing access first. If unavailable, stop for operator review. The
minimum SQL privileges for this path are CONNECT on the target database, USAGE
on schema `v2`, and the following column rights.

| Table | Rights | Purpose |
| --- | --- | --- |
| streams | SELECT (stream_id, account_ref, next_seq, accounting_rules_version), UPDATE (next_seq) | Verify target and accounting pin, lock and advance the sequence atomically |
| messages | SELECT (stream_id, account_ref, seq, message_id, type, operation_id, revision, trader_id, submission_key, client_order_id, payload, parent_message_id, split_index) | Latest intent by sequence, economic watermark, deduplication, readback and settlement children |
| messages | INSERT (stream_id, account_ref, message_id, seq, type, contract_version, accounting_rules_version, recorded_at, operation_id, revision, payload, body_hash, trader_id, submission_key, client_order_id) | Append the complete revision-one BUY |

Runtime observation also requires SELECT of `messages.recorded_at`.
The portfolio consumer uses its separate restricted function-only role.
The staff publication and runtime receipt paths need no projection state
permission. Treat the producer login as a trusted journal writer. The
Worker owns admission, execution and settlement.

## Publication and recovery

The [ordinary producer contract](https://github.com/ccantero/binancebot/blob/0c8b59f159c695fae442d809c99943724a702ab7/docs/v2/DATA_CONTRACT.md#ordinary-producers)
uses `MessageStore.enqueue`. Django publishes the initial BUY or SELL revision
through the existing journal alias. The optional portfolio verifier uses the
pinned bot source and psycopg 3. It uses wire 0.0.1,
stream rules 0.0.1 or 0.0.2, a sorted UTF-8 SHA-256 body hash and a V2
Base32 client ID. The Worker owns PAUSE enforcement, funds, capacity,
market data, admission, execution, recovery and accounting.

- GET `/bot/buy/` restores the operator's latest published request for this
  stream and account, even after logout and even if terminal. The request
  UUID is the operation ID. POST `/api/traders/submit/` takes form fields `request_id`,
  `symbol`, `quote_budget` (positive decimal string) and `confirm=yes`.
  A SELL sends `operation=SELL`, `base_quantity` and the same confirmation.
  Its scope and intent are always TRADING and DISCRETIONARY. The page offers
  an action on current marked material TRADING inventory. The Worker checks
  the actual order against committed inventory and filters. New PWA SELL
  publication requires a usable portfolio response (`AVAILABLE` or
  `DEGRADED`). When the reader is unavailable, a new SELL returns 503 with
  `error: portfolio_unavailable`. An accepted operation replays and remains
  readable through the journal even during reader rollback.
  Browsers redirect to the page. JSON clients receive `published`, identities
  and the latest Worker state (202 for PENDING). GET
  `/api/traders/requests/<operation-uuid>/` returns the same evidence.
- Trader `pwa-test-trader` version 1 uses `<user-pk>:<operation-uuid>` as
  submission key. A retry checks for an existing request before and after
  locking the stream. Same intent returns the saved revision. A changed
  side, symbol or amount conflicts (409). Independent sessions derive the same
  UUIDv5 from the stream, account, Trader, operator and prior operation.
  Under the stream lock, publication rechecks the only valid successor.
  **Preparar otra solicitud** requires the latest SUCCESS or FAIL and
  unlocks the next form in that session. Confirming the trade is a
  separate POST. Another login restores the prior result until publication.
- As in the [ordinary order test](https://github.com/ccantero/binancebot/blob/0c8b59f159c695fae442d809c99943724a702ab7/tests/integration/v2/test_ordinary_orders.py#L42-L54),
  no market observations or findings enter the manual decision. PostgreSQL
  supplies the decision clock and the count of successful requests plus
  CORRECTION groups before the counter lock. The expiry and observation
  bound are 60 seconds. Zero economic lag allows the Worker to reject a
  stale decision. Retries never renew a published request.
- After a timeout or 503, reopen the same page and check the saved operation.
  Never infer zero execution from a missing response. Sign in again as the
  same operator. Older UUIDs remain readable through the saved status URL.
  Do not start a replacement while uncertain.

## Journal availability

The v2 alias sets 4 s connect, 5 s statement, 2 s lock and 8 s TCP user
timeouts plus keepalives. PostgreSQL 16 limits active statements and
terminates a transaction idle for 4 s even if a client never receives the
lock reply. Idle sessions expire after 15 s. Each journal call has a 12 s
caller deadline, including DNS and silent peers. The caller shuts down the
operation's socket on expiry so the driver can unwind. PostgreSQL 16 has
no native transaction_timeout. Publication uses a finite sequence of
bounded queries, deadline checks and socket interruption. PostgreSQL 17+
also applies a 10 s transaction_timeout for publication. The portfolio uses a separate reader slot.
At most two calls per web process run concurrently. Stalled calls occupy
their slots until the driver returns. Further calls fail closed without a
queue. Login, dashboards and PAUSE retain their own connection. A deadline
does not prove rollback. Recover the original UUID after ambiguous commit.

## What the phone can establish

Control seguro links to the staff-only, CSRF-protected /bot/internal-buy/.
Solicitar ON/OFF persists a request. ON requires explicit confirmation
for the displayed generation and canonical stream. On 409 reload and
verify the latest intent before deciding whether to authorize ON again.
Pedir evidencia nueva rotates its UUID
while retaining the locked mode and selecting an optional pair. Consultar
reads without writing. Applied requires a matching new-runtime receipt
at the current tip within 60 seconds, including Worker completion. New
journal events invalidate the cut on recheck. Refresh before acting.
A slow turn may still publish before acknowledgement. The producer
serializes acknowledgement after the turn and a further Worker cycle.
The Worker samples the global row on the dispatch thread after earlier
attempts finish. Only a current version 2 receipt matching the requested
PAUSE version shows **PAUSE efectiva**. A prior RUN attempt can finish
before that point. A version 1 receipt cannot prove effective PAUSE.
Already admitted orders still execute or recover. GET never creates a
missing control. A missing row gives status 503. Initialize it through
an authorized confirmed PAUSE. The ORM default is paused. Request RUN with
a staff session, valid CSRF and explicit confirmation.

The displayed capacity is a lower bound, reserving unpriced holdings and unresolved BUY assets.
Optional signed Spot free USDT has a separate timestamp and disappears
on stale data, changed economic cut or unresolved execution. Check Binance
Spot directly. A completed cycle is point-in-time evidence. It does not
guarantee a fill. Legacy diagnostics and /health/ cannot prove V2 readiness.

The compact portfolio shows journal quantities, costs, valuation and capacity
at their respective cuts. Position cost and value can be available
independently. An expired or missing publication leaves the existing request
receipt and recovery available. Use recorded execution and movements to
inspect a particular order. The later portfolio snapshot describes the
account cut.


## Release and mobile acceptance

Use the [coordinated owner rollout and read-only acceptance](V2_TRADER_PORTFOLIO.md#owner-rollout-and-read-only-acceptance).
For existing runtime controls, a new applied receipt must match the approved
SHA, stream, control version and requested internal mode. A prior production
release may not support this evidence.

If the owner independently authorizes a real trade, retain the operation UUID
and use **Actualizar estado** to follow the same request. Check the actual
quantity, order/client IDs, fees, terminal revision and complete settlement
group. Compare those with the next verified portfolio and Binance's existing
order history as needed for reconciliation. Global PAUSE cannot undo an
admitted order. The deployment acceptance procedure uses read-only checks.
