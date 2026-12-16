---
doc_id: pwa-buy
doc_version: 1.0.0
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
journal reachability nor writer permissions.

Verify existing access first. If unavailable, stop for operator review. The
minimum SQL privileges for this path are CONNECT on the target database, USAGE
on schema `v2`, and the following column rights.

| Table | Rights | Purpose |
| --- | --- | --- |
| streams | SELECT (stream_id, account_ref, next_seq, accounting_rules_version), UPDATE (next_seq) | Verify target and accounting pin, lock and advance the sequence atomically |
| messages | SELECT (stream_id, account_ref, message_id, type, operation_id, revision, trader_id, submission_key, client_order_id, payload, parent_message_id, split_index) | Economic watermark, deduplication, readback and settlement children |
| messages | INSERT (stream_id, account_ref, message_id, seq, type, contract_version, accounting_rules_version, recorded_at, operation_id, revision, payload, body_hash, trader_id, submission_key, client_order_id) | Append the complete revision-one BUY |

These column grants alone cannot restrict a compromised database writer to
BUY or to a single operator. This is a trusted producer boundary. Do not
enable it if that trust is unacceptable. No DDL, projection access, message
UPDATE/DELETE or Worker role membership is required. No grants are applied.

## Publication and recovery

The [ordinary producer contract](https://github.com/ccantero/binancebot/blob/0c8b59f159c695fae442d809c99943724a702ab7/docs/v2/DATA_CONTRACT.md#ordinary-producers)
uses `MessageStore.enqueue`. Django uses psycopg2. The release's store uses
psycopg 3 and imports the bot source tree. `core/trader.py` implements only the
initial BUY portion of that PostgreSQL transaction. It uses wire 0.0.1,
stream rules 0.0.1 or 0.0.2, a sorted UTF-8 SHA-256 body hash and a V2
Base32 client ID. The Worker owns PAUSE enforcement, funds, capacity, cooldown,
market data, admission, execution, recovery and accounting.

- GET `/bot/buy/` assigns a session UUID for this target. This request ID is
  the operation ID. POST `/api/traders/submit/` takes form fields `request_id`,
  `symbol`, `quote_budget` (positive decimal string) and `confirm=yes`.
  Browsers redirect to the page. JSON clients receive `published`, identities
  and the latest Worker state (202 for PENDING). GET
  `/api/traders/requests/<operation-uuid>/` returns the same evidence.
- Trader `pwa-test-trader` version 1 uses `<user-pk>:<operation-uuid>` as
  submission key. A retry checks for an existing request before and after
  locking the stream. Same intent returns the saved revision. A changed
  symbol or budget conflicts (409). Only a terminal request allows preparing
  another ID in this session. Different IDs or sessions are separate intents.
- As in the [ordinary order test](https://github.com/ccantero/binancebot/blob/0c8b59f159c695fae442d809c99943724a702ab7/tests/integration/v2/test_ordinary_orders.py#L42-L54),
  no market observations or findings enter the manual decision. PostgreSQL
  supplies the decision clock and the count of successful requests plus
  CORRECTION groups before the counter lock. The expiry and observation
  bound are 60 seconds. Zero economic lag allows the Worker to reject a
  stale decision. Retries never renew a published request.
- After a timeout or 503, reopen the same page and check the saved operation.
  Never infer zero execution from a missing response. If the session changed,
  use the saved status URL. Do not start a replacement while uncertain.

## Mobile acceptance after deployment

1. Require current authorized read-only evidence of the approved SHA, one healthy
   live Worker completing cycles, verified inventory and no blocking incident.
   **Stop if evidence is missing.** The Django health endpoint proves only web
   availability. Existing bot diagnostics read legacy `bot.*` tables. They do
   not independently establish V2 health, capacity or portfolio freshness.
2. With owner authorization use **Control seguro → Solicitar reanudación** only
   if needed. Confirm RUN and timestamp at `/bot/status/`. This enables other
   eligible BUYs too. Record current V2 free USDT, available slot, eligible
   symbol, position and cash before submission. Check exclusions, cooldown
   and venue minimums. Stop if eligibility or funds cannot be verified.
3. Open **Compra manual V2**, save the operation UUID, enter the eligible
   USDT pair, check 10 USDT and explicitly confirm the real purchase.
   Tap **Enviar solicitud BUY** once. Save **Ver evidencia JSON**.
4. Use **Actualizar estado**. PENDING can wait. SUBMITTING and UNKNOWN may
   already involve exchange activity. Do not resubmit. FAIL ends the attempt
   with a reason. Check the applied control version, revisions, client ID
   and Binance order ID for the same operation.
5. Require SUCCESS and positive execution. Compare symbol, IDs, time, full
   or partial quantities and fees against authorized Binance order/fill
   evidence. The Worker outcome records venue evidence. The PWA has no
   independent live Binance query.
6. Match the terminal message to its movement count, BUY_RECEIPT lot ID
   (operation UUID), base received less base fees, CASH debit including
   quote fees and any other fee-asset movements. Check net asset deltas
   against the accounting summary. Refresh the PWA portfolio and compare
   position and cash changes at the same cut, allowing for intervening trades.

**Acceptance remains blocked** if mobile diagnostics lack current V2 evidence,
independent venue confirmation or a V2-backed portfolio. The request detail
shows settlement for one operation. It cannot certify the aggregate portfolio.
No SSH, manual journal edits, automatic resume or substitute trade is part of
this procedure.
