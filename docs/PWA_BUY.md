---
doc_id: pwa-buy
doc_version: 1.1.0
schema_version: unknown
runtime_min_version: 3.3.0
last_verified_at: 2026-12-16
source_repo: django_render
---

# Manual V2 BUY from the PWA

**Production acceptance is outstanding.** The BUY can spend real funds. Keep
publication disabled until the owner approves the target and access, and the
evidence below is available on mobile.

## Connection and authorization

Use the same Django staff or superuser session as PAUSE/RESUME. Review who
holds those roles before enabling purchases. POST requires CSRF. The bearer
diagnostics credential grants no access. Only the originating operator can
read a request, including after signing back in with the saved operation URL.

Set Django's `V2_STREAM_ID` and `V2_ACCOUNT_REF` to the approved Worker
timeline and account. Missing pins disable publication. The existing
`DATABASE_URL` connection is used by default. If the V2 journal is isolated,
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

Optional **Consultar saldo V2** additionally needs SELECT of
`messages.recorded_at`, `messages.accounting_state_hash` and
`projections(stream_id, cursor, state_hash, state)` to date the observation,
verify the latest accounting hash and read the selected quantities. The
state column contains full accounting history. Review that exposure and
database memory headroom before granting access. Missing read permission
leaves this check unavailable without changing publication or status.

These column grants alone cannot restrict a compromised database writer to
BUY or to a single operator. This is a trusted producer boundary. Do not
enable it if that trust is unacceptable. No DDL, projection writes, message
UPDATE/DELETE or Worker role membership is required. No grants are applied.

## Publication and recovery

The [ordinary producer contract](https://github.com/ccantero/binancebot/blob/0c8b59f159c695fae442d809c99943724a702ab7/docs/v2/DATA_CONTRACT.md#ordinary-producers)
uses `MessageStore.enqueue`. Django uses psycopg2. The release's store uses
psycopg 3 and imports the bot source tree. `core/trader.py` implements only the
initial BUY portion of that PostgreSQL transaction. It uses wire 0.0.1,
stream rules 0.0.1 or 0.0.2, a sorted UTF-8 SHA-256 body hash and a V2
Base32 client ID. The Worker owns PAUSE enforcement, funds, capacity,
market data, admission, execution, recovery and accounting.

- GET `/bot/buy/` restores the operator's latest published BUY for this
  stream and account, even after logout and even if terminal. The request
  UUID is the operation ID. POST `/api/traders/submit/` takes form fields `request_id`,
  `symbol`, `quote_budget` (positive decimal string) and `confirm=yes`.
  Browsers redirect to the page. JSON clients receive `published`, identities
  and the latest Worker state (202 for PENDING). GET
  `/api/traders/requests/<operation-uuid>/` returns the same evidence.
- Trader `pwa-test-trader` version 1 uses `<user-pk>:<operation-uuid>` as
  submission key. A retry checks for an existing request before and after
  locking the stream. Same intent returns the saved revision. A changed
  symbol or budget conflicts (409). Independent sessions derive the same
  UUIDv5 from the stream, account, Trader, operator and prior operation.
  Under the stream lock, publication rechecks the only valid successor.
  **Preparar otra solicitud** requires the latest SUCCESS or FAIL and
  unlocks the next form in that session. Confirming the purchase is a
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

## What the phone can establish

The manual page displays the configured stream and requested control state.
A recorded control version applies to that request only. The released
[health evidence](https://github.com/ccantero/binancebot/blob/0c8b59f159c695fae442d809c99943724a702ab7/docs/v2/RUNTIME.md#L117-L161)
comes from the live service and its logs. Current BUY capacity depends on a
[private producer snapshot](https://github.com/ccantero/binancebot/blob/0c8b59f159c695fae442d809c99943724a702ab7/docs/v2/RUNTIME.md#L301-L341).
Neither has an established mobile source here. A recent journal write
cannot certify an active Worker, free slots, BUY eligibility or venue funds.

**Consultar saldo V2** reads one PostgreSQL snapshot on demand. It resolves
the USDT pair from the opening catalog and checks the stream tip, projection
cursor, economic watermark and immutable anchor against the SHA-256 of the
stored canonical JSON. PostgreSQL processes the full state for verification.
Only the selected values and cut metadata return to Django. Older noncanonical
encodings, a missing or mismatched anchor, insufficient access, or a query
timeout leave the balance unavailable. For SUCCESS the cut must cover the
terminal revision and all its children. Compare the journal USDT balance,
net asset quantity and remaining quantity of this purchase lot separately.

The page requires a Worker revision or dispatch/control record in the last
256 sequences dated within 60 seconds by the database clock. This conservative
display rule can hide balances during idle periods. A new publication alone
cannot refresh them. A missing quantity is shown as unrecorded.

An ordinary manual BUY has no price observations. The
[local check](https://github.com/ccantero/binancebot/blob/0c8b59f159c695fae442d809c99943724a702ab7/src/v2/runtime.py#L229-L248)
precedes fresh venue quotes. Even a tiny unpriced holding can occupy a slot
and leave a BUY PENDING with CAPACITY_FULL through expiry. Django supplies
no invented quotes or admission rules. The pinned release establishes no
per-symbol re-entry cooldown for ordinary BUYs. Venue backoff is separate.

## Mobile acceptance after deployment

1. Require current authorized read-only evidence of the approved SHA, one healthy
   live Worker completing cycles, verified inventory and no blocking incident.
   **Stop if evidence is missing.** The Django health endpoint proves only web
   availability. Existing bot diagnostics read legacy `bot.*` tables. They do
   not independently establish V2 health, capacity or portfolio freshness.
2. With owner authorization use **Control seguro → Solicitar reanudación** only
   if needed. Confirm RUN and timestamp at `/bot/status/`. This enables other
   eligible BUYs too. Independently verify free USDT, capacity, exposure,
   exclusions and venue minimums. Fees and rounding may leave 10 USDT below
   the minimum. Stop if funds or eligibility cannot be established.
3. Open **Compra manual V2**. Resolve any previous request first. Record
   **Consultar saldo V2** for the eligible pair, with the stream and cut.
   Stop if unavailable. Save the operation UUID, enter that same pair in the
   purchase form, check 10 USDT and explicitly confirm the real purchase.
   Tap **Enviar solicitud BUY** once. Save **Ver evidencia JSON**.
4. Use **Actualizar estado**. PENDING can wait. SUBMITTING and UNKNOWN may
   already involve exchange activity. Do not resubmit. FAIL ends the attempt
   with a reason. Check the applied control version, revisions, client ID
   and Binance order ID for the same operation.
5. Require SUCCESS and positive execution. Compare symbol, IDs, time, full
   or partial quantities, trade IDs and commissions against independent
   Binance Spot order and trade history on the phone. The Worker outcome records venue evidence. The PWA has no
   independent live Binance query.
6. Match the terminal message to its movement count, BUY_RECEIPT lot ID
   (operation UUID), base received less base fees, CASH debit including
   quote fees and any other fee-asset movements. Check net asset deltas
   against the accounting summary. Repeat **Consultar saldo V2** on the
   result. Compare the lot, position and cash at the recorded sequence
   with the pre-trade cut. Resolve any intervening movements first.

**Acceptance remains blocked** if mobile diagnostics lack current V2 evidence,
independent venue confirmation or a V2-backed portfolio. The request detail
shows settlement for one operation. It cannot certify the aggregate portfolio.
No SSH, manual journal edits, automatic resume or substitute trade is part of
this procedure.
