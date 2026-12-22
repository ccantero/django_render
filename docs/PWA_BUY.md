---
doc_id: pwa-buy
doc_version: 1.1.3
schema_version: unknown
runtime_min_version: 3.4.0
last_verified_at: 2026-12-22
source_repo: django_render
---

# Manual V2 BUY from the PWA

The owner reports an executed and accounted manual BUY. Each new BUY
can spend real funds and needs human confirmation. See the separate
[Agent Trading API](AGENT_TRADING.md) for Bearer requests and acceptance.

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
**Consultar saldo V2** additionally needs SELECT of
`messages.accounting_state_hash` and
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
ordinary request publication portion of that PostgreSQL transaction. It uses wire 0.0.1,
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

## Journal availability

The v2 alias sets 4 s connect, 5 s statement, 2 s lock and 8 s TCP user
timeouts plus keepalives. PostgreSQL 16 limits active statements and
terminates a transaction idle for 4 s even if a client never receives the
lock reply. Idle sessions expire after 15 s. Each journal call has a 12 s
caller deadline, including DNS and silent peers. The caller shuts down the
operation's socket on expiry so the driver can unwind. PostgreSQL 16 has
no native transaction_timeout. Publication uses a finite sequence of
bounded queries, deadline checks and socket interruption. PostgreSQL 17+
also applies a 10 s transaction_timeout for publication. A balance request may perform two calls.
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
an authorized confirmed PAUSE. The ORM default is paused. Only explicit
authenticated resume requests RUN.

The displayed capacity is a lower bound, reserving unpriced holdings and unresolved BUY assets.
Optional signed Spot free USDT has a separate timestamp and disappears
on stale data, changed economic cut or unresolved execution. Check Binance
Spot directly. A completed cycle is point-in-time evidence. It does not
guarantee a fill. Legacy diagnostics and /health/ cannot prove V2 readiness.

**Consultar saldo V2** reads one PostgreSQL snapshot on demand. It resolves
the USDT pair from the opening catalog and checks the stream tip, projection
cursor, economic watermark and immutable anchor against the SHA-256 of the
stored canonical JSON. PostgreSQL processes the full state for verification.
Only the selected values and cut metadata return to Django. Older noncanonical
encodings, a missing or mismatched anchor, insufficient access, or a query
timeout leave the balance unavailable. For SUCCESS the cut must cover the
terminal revision and all its children. Compare the journal USDT balance,
net asset quantity and remaining quantity of this purchase lot separately.

The page requires a Worker revision, dispatch/control record or runtime receipt in the last
256 sequences dated within 60 seconds by the database clock. This conservative
display rule can hide balances during idle periods. A new publication alone
cannot refresh them. A missing quantity is shown as unrecorded.

An ordinary manual BUY has no price observations. The
[local check](https://github.com/ccantero/binancebot/blob/0c8b59f159c695fae442d809c99943724a702ab7/src/v2/runtime.py#L229-L248)
precedes fresh venue quotes. Even a tiny unpriced holding can occupy a slot
and leave a BUY PENDING with CAPACITY_FULL through expiry. Django supplies
no invented quotes or admission rules. The pinned release establishes no
per-symbol re-entry cooldown for ordinary BUYs. Venue backoff is separate.

## Coordinated release and rollback

1. Obtain owner approval for both reviewed, merged main SHAs, the target
   account and a maintenance window. Check the global singleton throughout
   the transition. Older releases cannot attest effective PAUSE. Use the
   existing guarded maintenance procedure and reconcile earlier attempts.
   Record full SHAs, previous releases and
   rollback owners. Keep **Control seguro → PAUSE** in effect throughout.
   Verify the actual global row and operator access. Resolve any admitted
   orders through normal recovery. Exclude other operators, launchers and
   external publishers during acceptance. OFF only controls this bot.
2. Verify the existing paths separately. On the Django database confirm the
   existing AppSetting table, unique key, value, description and updated_at,
   normal Django read/write access and singleton global control. The bot
   uses its existing PAUSE session (V2_BUY_CONTROL_DATABASE_URL or its
   DATABASE_URL) and the schema in BOT_PAUSE_SOURCE_TABLE, normally
   django.core_botcontrol. Verify schema USAGE and SELECT(key,value) on
   django.app_settings for that reader in addition to PAUSE. No new migrations
   in either change. Stop if actual table or migration history differs.
3. For Django to journal, verify an existing approved private route from
   the web service, endpoint, TLS, authenticated producer role, database
   name and live cluster identity against the Worker deployment record.
   Compare stream, account, opening hash, accounting version and advancing
   tip. Verify the column rights above including recorded_at for receipts
   and projection access for acceptance. Use existing deployment checks and
   read-only identity/privilege checks. Do not test access by submitting a BUY.
   Stop if any prerequisite is missing. Control connectivity runs in the
   opposite direction. No public database, tunnel or credential reuse.
4. Deploy Django 3.4.0 first through the normal Render release process with
   approved pins and journal settings. Verify health, /version/ and the
   Render SHA. Check staff login, PAUSE and journal readback. While paused,
   explicitly provision **Solicitar ON** to preserve ordinary operation,
   or **Solicitar OFF** for isolation. Expect pending with the old runtime.
   Restrict access operationally to authorized staff. Configured pins and
   journal write access already allow manual publication during PAUSE.
5. Use one authorized VPS window and follow the complete
   [BinanceBot release procedure](https://github.com/ccantero/binancebot/blob/main/docs/v2/RUNTIME.md#deploy-an-approved-release).
   Require a current verified private backup with original snapshot time,
   source identity and digest or rehearsal evidence. Never bypass an age
   failure. Check migration history through 0004 and disk/WAL headroom.
   As cristhian in the clean /home/cristhian/git/binancebot main checkout
   use the reviewed launcher (trusted external copy for an older launcher)
   with `bash scripts/run_all_steps.sh APPROVED_SHA --dry-run`, then the same
   approved 40-character tip without --dry-run. Require successful guarded
   deployment, matching inventory, v2_runtime_started and
   v2_worker_cycle_completed for the same PID and invocation, no restart
   loop, and one execution owner. Stop on any discrepancy.
6. With PAUSE still requested, obtain a new mobile receipt after startup.
   Match the approved runtime SHA, stream, observed PAUSE and requested
   internal mode. Verify later progress and compare fresh journal and
   portfolio cuts before leaving the maintenance window. Do not resume.

| Django | BinanceBot | Safe interpretation |
| --- | --- | --- |
| Previous | Updated | Global control works. A provisioned mode persists. Absent or unreadable mode suppresses generation. Old UI cannot attest or change it. |
| Updated | Previous | Global control works. Old producer ignores OFF and cannot answer a new UUID. RUN can generate automatic BUYs. |
| Updated | Updated | Require current matching evidence. RUN + ON allows internal decisions. RUN + OFF allows normal external admission only. PAUSE rejects BUY admission with either mode. SELL and recovery continue. |

For either rollback, first restore and verify PAUSE, stop acceptance, retain
operation IDs and reconcile all unresolved activity. Use the previous
approved Render release or a reviewed forward revert through the guarded
bot procedure. Preserve both databases, controls and journal. Never reset
the journal or start a second owner. A bot rollback removes isolation. A
Django rollback removes its UI. Discard pre-transition receipts even if
young. After recovery reissue a fresh challenge and verify the full pair
before any new acceptance. Missing, stale or mismatched evidence blocks it.

## iPhone acceptance after deployment

1. Sign in as the authorized operator. In **Control seguro → Trader interno**
   use **Pedir evidencia nueva** and **Consultar**. Require the approved
   SHA, matching inventory, advancing completed Worker cycles on repeated
   fresh observations, no suspension and no unresolved incident.
2. Keep global BUY paused. Verify requested PAUSE and **PAUSE efectiva**. After any
   global change request new evidence. Never rely on elapsed time.
3. **Solicitar OFF**, then **Consultar** until **Aplicado · OFF** for this
   request. If evidence expires or the journal moves, request a fresh cut.
4. Keep PAUSE until zero pending BUYs, zero SUBMITTING and UNKNOWN and zero
   commitments. Resolve any existing manual UUID. PAUSE allows ordinary
   rejection or expiry of pending requests and recovery of admitted orders.
5. Request evidence for the intended USDT pair. Require membership in the
   reviewed universe, no blocking exposure, a free conservative slot,
   sufficient journal cash and independent Spot free funds. Check trading
   status, exclusions, minimums and rounding after fees for 10 USDT in
   Binance. Record **Consultar saldo V2** before the order. Stop on gaps.
6. Only with explicit authorization request global RUN. Challenge the same
   pair again. Require observed RUN, applied OFF, unchanged prerequisites
   and a clear queue. A snapshot reserves nothing.
7. In **Compra manual V2**, save the original operation UUID and status URL.
   Confirm the same pair and 10 USDT. Explicitly confirm the real purchase
   and tap **Enviar solicitud BUY** once.
8. Use **Actualizar estado** and **Ver evidencia JSON** for that UUID.
   Reconnect to the original after errors. PENDING, SUBMITTING, UNKNOWN or
   lost responses never authorize a replacement. FAIL ends the attempt.
   On doubt restore global PAUSE and continue recovery. PAUSE cannot undo
   an admitted order.
9. Require SUCCESS with positive execution. Independently match Binance
   Spot order and trade history, client/order and trade IDs where exposed,
   symbol, time, quantities, partial fills and commissions by asset.
10. Check applied control version, terminal revision and all children.
    Match BUY_RECEIPT lot to UUID, net base, CASH including quote fees,
    other fee movements and accounting deltas. Refresh runtime evidence
    and **Consultar saldo V2**. Reconcile remaining lot, position, active
    lots, journal cash and intervening movements against the pre-trade cut.
11. Restore global PAUSE and require **PAUSE efectiva** with new evidence.
12. While paused request ON and verify applied ON and observed PAUSE.
13. Resume automatic trading only with separate owner authorization.

If any check fails, keep PAUSE and escalate with the original evidence.
Only independent exchange, settlement and resulting portfolio agreement
completes acceptance. No production acceptance is claimed here.
