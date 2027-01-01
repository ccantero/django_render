---
doc_id: v2-trader-portfolio
doc_version: 1.1.3
schema_version: unknown
runtime_min_version: 4.0.0
last_verified_at: 2027-01-01
source_repo: django_render
---

# V2 Trader portfolio

Staff and superusers can open **Portafolio V2** from the shared header next to
**Control Tower**. The trading header provides both destinations and **Salir**.
On mobile, open the navigation menu to see those actions. From the portfolio,
use **Ver evidencia** in **Controles BUY** to open internal BUY evidence.

## Read the bound portfolio

Send the existing scoped Trader Bearer credential to
`GET /api/traders/portfolio/`. The credential configuration binds the
request to Django's configured `V2_STREAM_ID` and `V2_ACCOUNT_REF`. A
browser session is unnecessary. The server chooses the target. Credentials
for Django sessions, passkeys, or bot diagnostics do not authorize this route.
There is no second Trader secret. Responses are private and never cached.

```bash
printf 'Authorization: Bearer %s\n' "${TRADER_TOKEN}" |
  curl --silent --show-error --max-time 15 --header @- \
    "${DASHBOARD_ORIGIN}/api/traders/portfolio/"
```

Set `TRADER_TOKEN` through the client's secret mechanism. Follow the existing
[Trader API](AGENT_TRADING_API.md) to submit a confirmed intention with an
idempotency key and to read its own execution and settlement evidence.

| HTTP status | Body status | Meaning |
| --- | --- | --- |
| 200 | `AVAILABLE` | Accounting and requests are verified, publication and market observation are current, and capacity evidence is present |
| 200 | `DEGRADED` | Accounting is usable. Read the separate publication, market, request, and capacity fields before acting |
| 503 | `UNAVAILABLE` | Examples include `portfolio_disabled`, `portfolio_reader_unconfigured`, `portfolio_reader_unavailable`, `no_snapshot`, `publication_unverified`, `accounting_observation_expired`, and `portfolio_database_unavailable`. The last includes connection limits and a busy reader |
| 401 | `error: unauthorized` | Missing or invalid credential, or a credential configuration that does not match the server's pins |
| 405 | | Authenticated HTTP method other than GET |

An abbreviated response from a synthetic portfolio where a non-economic
journal append advanced the request cut:

```json
{
  "schema_version": "2.2.0",
  "status": "DEGRADED",
  "reason": "partial_or_stale_evidence",
  "stream_id": "9e4a2d24-db28-4a8a-a364-25f0175fb11c",
  "account_ref": "binance:spot:1000",
  "journal_tip": 82,
  "projection_cursor": 81,
  "projection_economic_seq": 79,
  "publication": {
    "version": 1,
    "published_at": "2026-12-24T12:00:00Z",
    "freshness": "FRESH",
    "max_age_seconds": 120
  },
  "accounting": {
    "status": "VERIFIED",
    "observed_at": "2026-12-24T12:00:00Z",
    "journal_tip": 81,
    "economic_watermark": 5,
    "request_metadata": "STALE"
  },
  "operational": {"status": "PARTIAL", "reason": null,
                  "sell_evidence": {"status": "UNAVAILABLE", "reason": "no_sell_evaluation"}},
  "balances": {"USDT": "120.00", "ETH": "0.125"},
  "capital": {
    "journal_usdt": "120.00",
    "unresolved_usdt_commitments": null,
    "journal_usdt_net_commitments": null,
    "exchange_free_usdt": null
  },
  "requests": null,
  "financials": {
    "total_equity_usdt": null,
    "realized_pnl_usdt": null,
    "unrealized_pnl_usdt": null,
    "reason": "not_in_compact_evidence"
  },
  "buy_candidate_evidence": {
    "status": "UNAVAILABLE",
    "reason": "candidate_symbols_not_in_compact_evidence",
    "admission_authority": "worker"
  }
}
```

For a disabled reader the response includes
`{"status":"UNAVAILABLE","reason":"portfolio_disabled","publication":null}`
along with the bound identity and explicit unavailable accounting, valuation,
financial and candidate evidence. An absent or invalid publication withholds
verified holdings and balances entirely.

### Evidence interpretation

- `projection_economic_seq` identifies the latest immutable accounting anchor,
  and `accounting.economic_watermark` is the Worker decision count. Use
  `accounting.request_metadata` and `requests` to judge queue and commitment
  freshness independently. Request detail exposes type, status and symbol.
  The originating Trader still uses its own status endpoint for identities
  and settlement. Portfolio amounts are exact decimal strings. JSON null
  means unavailable. A string such as `"0"` records a known zero. The PWA
  uses Argentine Spanish display formatting. A monetary value of
  `"200.000"` reads `200,00 USDT`, and `"12345.875"` reads `12.345,875 USDT`.
  Asset quantities keep their significant precision. API strings and form
  limits keep a decimal point and their original precision.
- `holdings.detail` reports net journal quantities and TRADING/HOLD scopes,
  with remaining quantity, cost and market value where present. Lot detail
  includes the known cost subtotal even when the total basis is unknown.
  `market_value_minus_cost_usdt` is a position-level display difference
  available only with a value and complete remaining cost for the same scope.
  It uses the canonical reader's two inputs and excludes fees not represented
  in that cost. Omission counts describe details withheld by publication
  and display bounds. See `operational.status` before using any marks in
  `operational.snapshot`. A stale snapshot can retain historical evidence
  and amounts for current holdings depend on a current mark.
- `buy_eligibility` carries the canonical TRADING capacity bounds. Material
  TRADING inventory occupies one slot per asset. HOLD, confirmed TRADING dust,
  and the BNB commission reserve occupy zero slots. When TRADING materiality
  is uncertain, `effective_occupied_positions.lower` counts confirmed slots
  and the upper bound includes the uncertain assets. The PWA displays
  `free_position_slots.exact` if present, including zero, and `lower–upper`
  otherwise. The lower bound is conservative. If Django has no usable
  capacity evidence, it displays `Sin datos`. The uncertain assets are counted
  separately in `unknown_valuation_capacity_count` and listed as
  `unknown_valuation_capacity_symbols` in the API. A current valuation for the
  whole asset can coexist with an uncertain TRADING slot. [Snapshot contract][snapshot]
- The compatibility fields `same_asset_blocking_*` describe exposure. An
  existing material TRADING position can accept another BUY without consuming
  a new slot. Acquisitions scoped to HOLD also use zero TRADING slots.
  Request-dependent `busy_buy_symbols` can be null even with verified exposure.
  A fresh rejection summary describes an evaluation at its own cut. The
  portfolio is advisory. The Worker revalidates current controls, capital,
  inventory, filters, market evidence and any in-flight reservations. Journal
  capital and its net commitments are separate from Binance free balance.
- Compact evidence v1 does not provide an eligible candidate list or aggregate
  equity or PnL. The smallest follow-up for candidate discovery is a bounded,
  versioned list of evaluated symbols with per-symbol eligibility or rejection,
  tied to the existing buy evaluation ID, deadlines and policy revision.
  For financials, publish precomputed equity with mark and coverage metadata,
  and canonical settlement realized PnL with its declared accounting window
  and basis/fee completeness. Publish aggregate unrealized PnL from that same
  marked accounting cut with cost coverage and explicit unknowns. Django
  should consume those fields without replaying the projection.

## Current positions and latest operations (Django 4.3.0)

**Posiciones actuales** lists the confirmed and uncertain capacity symbols
from the canonical reader, including symbols omitted from holding detail
with an explicitly unverified scope. Verified HOLD-only reservations from
legacy reports are excluded from this TRADING card; the original capacity
summary is not recalculated. If capacity is unavailable, the fallback lists
only visible verified TRADING holdings. Compare their count with
`holdings.trading_asset_count`: missing or unequal coverage is explicitly
incomplete, including when all TRADING detail was omitted. A verified zero
TRADING count is shown independently of the still-unverified slot count.
Only the verified `TRADING` scope contributes its same-scope `(value_usdt -
cost_basis_usdt) / cost_basis_usdt * 100` when the mark is usable and cost
is complete and positive. If capacity is unavailable, evidenced TRADING
quantities are shown as unverified capacity, not as confirmed slots. HOLD
and residual inventory remain in the existing detailed position section.

Raw publication v2 / live snapshot JSON 2.2.0 adds independent
`operational.sell_evidence`. The compatible reader accepts raw v1 as well;
missing, expired, invalid, omitted, or mismatched quantity evidence does
not become a waiting state. Django displays the bot's finalized SELL
decision, selected-trade decision only with independent freshness and
matching economic cut, final precheck/blocker (including full fallback
distinct from the original partial TP check), outcome and evaluation time. A journal advance labels the observation as the last
evaluation, not a current queue assertion. Published SELL is not a fill.
Django never calculates SL/TP from the displayed return. See
[SELL evidence contract][sell-evidence].

**Últimas operaciones** is a staff/superuser-only read of at most ten
terminal SUCCESS BUY/SELL revisions, descending journal sequence, on the
configured stream and account through the existing V2 journal connection
and timeout. A materialized backward-index tail scans at most 512 journal
rows; fewer than ten matches at the limit are labeled partial coverage,
including zero matches. It is a separate read cut, not atomic with the
portfolio.
BUY shows executed gross quote, recorded reason and originating trader ID
(internal and manual IDs have readable labels). Both show the recorded FULL
or PARTIAL execution kind, or unknown. SELL shows its persisted reason, FIFO
realized net PnL **as originally settled**, and percentage on allocated cost
only when both accounting cost statuses are KNOWN and the allocated cost is
positive. Subsequent corrections can change effective accounting and are not
replayed by this history. Missing basis
is explicit, not zero. Execution timestamps are Buenos Aires time.
PENDING, UNKNOWN, FAIL and publication alone are not successful settlements.
An unavailable history read does not invalidate the portfolio or manual
controls. Neither the history nor other Traders' identities are added to
the Bearer API.

## Owner rollout and read-only acceptance

When the remote portfolio function is already available, upgrade Django
**before** the producer starts publishing raw v2 SELL evidence. The pinned
reader accepts earlier raw v1 publications; the previous strict reader does
not accept raw v2. Do not roll back to a V1-only reader while V2 remains
published; first restore a verified V1 publication. No settings, grants or migrations are needed for this
upgrade. First review CI in both repositories, then verify the exact reader
pin against the accepted BinanceBot change and review the actual main SHAs
before separately authorizing the deployments. On a squash merge, preserve
the tested commit reachability or repin to the verified merged SHA before
Django rollout. The initial enablement procedure below covers installations
predating the remote portfolio function; it is not the upgrade procedure.

1. Approve the actual BinanceBot main SHA corresponding to reader pin
   `6b333e682417bea3100babf2c06dc810b2dd551a` (reviewed candidate, not deployment authorization) and the exact Django release
   commit that lands this PR on `main`. Use the PR's recorded head for review,
   then record and approve the actual merge or fast-forward SHA for Render.
   The guarded deployer requires the approved BinanceBot SHA to be the current
   tip of `main`; if it moved, get a new approval. Verify Render's connected
   GitHub account can read the private `ccantero/binancebot` submodule. Render
   initializes private submodules using its existing Git provider access.
   Confirm private reachability and TLS from Render to the existing journal
   database. See [Render submodules](https://render.com/docs/github#git-submodules).
2. Before enabling publication, use the bot's [PostgreSQL capacity
   checks][postgres] and [disk budget][budget]. Check the data, WAL and archive
   filesystems, autovacuum including TOAST, old transactions and replication
   horizons, WAL/slot and archive backlog and retention. Preserve the existing
   database budget and at least **2 GiB of additional reserve per publishing
   stream** when data and WAL share a filesystem, at the default 60-second
   loop and 24-hour retention envelope. For separate mounts reserve at least
   1 GiB on each data and WAL filesystem. Budget archives separately. Recalculate
   using the bot's runbook for longer retention or faster cadence. Guarded
   stopped accounting verification has its own projection memory and time
   requirements, and pending migration 0004 has its own rewrite/WAL budget.
3. For an upgrade from before PR #63, keep the existing authenticated BUY
   PAUSE effective throughout the authorized window. After the capacity gate
   passes, set `V2_REMOTE_PORTFOLIO_ENABLED=true` in the approved Worker
   EnvironmentFile and run the [guarded deployer][deploy] once. With approved
   inputs run `bash scripts/deploy.sh <approved-main-sha>`
   or use the trusted reviewed launcher path for an older checkout as described
   there. It applies pending V2 migrations, including `0005_portfolio_snapshot`,
   before starting the new Worker, checks inventory/readiness and confirms the
   exact SHA. If this
   SHA and migration are already live with publication disabled, use one
   controlled restart after the capacity gate and flag change. The Worker
   uses the existing application grants. A manually provisioned Worker requires
   SELECT, INSERT and UPDATE on `v2.portfolio_snapshots` only in addition to its
   existing grants. [Worker rollout and rollback][remote]
4. After migration, grant an independent PostgreSQL LOGIN used only by Django
   portfolio reads. Give it no Worker, Trader publisher, table-owner or
   migration memberships. Check inherited and PUBLIC privileges as well as
   explicit grants. The function permits reads for any matching published
   stream, so use the credential only in an approved server bound to the
   intended timeline. For the actual V2 database/reader names:

   ```sql
   GRANT CONNECT ON DATABASE v2_database TO portfolio_reader;
   GRANT USAGE ON SCHEMA v2 TO portfolio_reader;
   GRANT EXECUTE ON FUNCTION v2.read_portfolio_snapshot(uuid, text) TO portfolio_reader;
   ```

   With that login, verify the restricted function is executable for the
   approved target and access to `v2.projections.state`, journal payloads and
   snapshot table reads/writes is denied. Reuse the existing private path and
   keep the reader DSN in Render secrets. Enable TLS with verified identity
   where the transport terminates at PostgreSQL.
5. Deploy the approved Django SHA with the submodule present and a Render build
   that installs `requirements-portfolio.txt` along with `requirements.txt`
   before the existing migrate, collectstatic and stamp steps. Set only the
   following portfolio settings on Render. No new Django migration or venue
   request is needed. The existing submit/status journal DSN, auth bindings
   and default database are configured as before.

   | Setting | Value |
   | --- | --- |
   | `V2_PORTFOLIO_DATABASE_URL` | Existing V2 journal DB via the private, function-only reader login |
   | `V2_INITIAL_STATE_SHA256` | Reviewed opening pin from the Worker |
   | `V2_PORTFOLIO_MAX_POSITIONS` | Worker's reviewed `MAX_POSITIONS` |
   | `V2_PORTFOLIO_DUST_MIN_NOTIONAL_USDT` | Worker's reviewed `DUST_MIN_NOTIONAL_USDT` |
   | `V2_PORTFOLIO_MAX_AGE_SECONDS` | Worker's `V2_REQUEST_MAX_AGE_SECONDS` (120 by default) |

   The reader uses a separate PostgreSQL alias, read-only transactions and a
   single request slot per Django process. It closes the connection after the
   call. Limits are 3 seconds for opening a connection, 4 seconds per statement,
   1 second for locks and 8 seconds for the whole call, including silent
   peers. It selects one bounded function row and releases the transaction
   before decoding. A slot occupied by a stuck call causes immediate
   unavailability on that alias. The submit/status alias has its own slots.
6. After one normal producer turn, run the Bearer GET from an external client
   with no cookie. Check the approved identity, fresh publication, verified
   accounting and independently labeled valuation/request evidence. Compare
   the economic cut with the guarded local CLI if a discrepancy needs checking.
   On iPhone open **Portafolio y operaciones V2** from the existing PWA,
   verify journal capital, exact or ranged TRADING capacity, TRADING and HOLD
   labels, requested controls, and the original operation receipt when available. Inspect BUY
   and eligible SELL confirmation without submitting. Refresh once and check
   the publication progresses. Keep PAUSE until the owner separately authorizes
   a change and explicitly confirms RUN. This acceptance uses no test
   orders. New manual PWA SELLs become available once the configured reader
   returns `AVAILABLE` or `DEGRADED`. The Worker still checks each order.
   The independent Trader API retains its existing BUY and SELL access.
7. To roll back, clear the Render reader DSN and apply that configuration,
   or revoke function EXECUTE to block subsequent reads immediately. Either
   blocks new PWA SELL checks, including forms already open in the browser.
   A POST that passed its reader check before the cutoff may still publish.
   Keep original operation IDs and check their journal status. Previously
   accepted requests remain recoverable and can still execute. Disable the
   bot's remote flag with a controlled
   restart if publication itself needs rollback. Keep migration 0005 and all
   journal/accounting data in place. If code rollback is required, use the
   approved forward rollback release and current guarded launcher described
   in the runtime runbook. Removing the optional feature does not require
   restoring database history.

[postgres]: https://github.com/ccantero/binancebot/blob/6b333e682417bea3100babf2c06dc810b2dd551a/docs/v2/VPS_POSTGRES_RUNBOOK.md
[budget]: https://github.com/ccantero/binancebot/blob/6b333e682417bea3100babf2c06dc810b2dd551a/docs/v2/RUNTIME.md#portfolio-publication-disk-budget
[deploy]: https://github.com/ccantero/binancebot/blob/6b333e682417bea3100babf2c06dc810b2dd551a/docs/v2/RUNTIME.md#deploy-an-approved-release
[remote]: https://github.com/ccantero/binancebot/blob/6b333e682417bea3100babf2c06dc810b2dd551a/docs/v2/RUNTIME.md#remote-portfolio-deployment-and-rollback
[snapshot]: https://github.com/ccantero/binancebot/blob/6b333e682417bea3100babf2c06dc810b2dd551a/docs/v2/DATA_CONTRACT.md#portfolio-snapshot-json-130

[sell-evidence]: https://github.com/ccantero/binancebot/blob/6b333e682417bea3100babf2c06dc810b2dd551a/docs/v2/DATA_CONTRACT.md#live-portfolio-snapshot-json-220

## Validation

For local acceptance with private GitHub access and a disposable Docker host:

```bash
git submodule update --init vendor/binancebot
python -m pip install -r requirements-dev.txt -r requirements-portfolio.txt
DJANGO_SKIP_ENV_FILE=1 RUN_V2_PORTFOLIO_POSTGRES=1 \
  python -m pytest -q -s tests/test_v2_portfolio_postgres.py
```

The test provisions a fresh loopback-only container. It applies upstream
migrations, exercises the actual function and scoped Bearer API, checks
minimal grants, freshness and malformed evidence, and verifies independent
Trader publication, rate limits and manual recovery. The mixed ETH fixture
verifies the scoped capacity range through both the Bearer API and staff PWA
while whole-asset marks remain current. The standard suite checks exact zero
and unavailable capacity separately. Disabling the reader
after rendering a valid SELL form blocks publication. Disabling it after
acceptance preserves status and idempotent retry. The stock public CI
runs the standard suite without checking out the private module. Run the
disposable tests after updating the pinned source.

Work Cloud measurements use PostgreSQL 16 and synthetic data. The API sample
has TRADING and HOLD exposure, one unresolved request and an 8 MiB projection
column. Thirty sequential requests include new reader connections, Django
authentication, verification and serialization. The upstream stress test at
the pinned merge includes 150 assets, 90,149 open lots and a 92.25 MiB
serialized projection. Its latency excludes Django and reuses its connection.

| Path | Bytes | Median / p95 | Peak process RSS |
| --- | ---: | ---: | ---: |
| Django HTTP, representative portfolio | 5,201 | 14.76 / 22.22 ms | 108.09 MiB (pytest, Django and fixture process) |
| Canonical function read and formatter, 150 assets | 111,804 (SQL row) | 17.96 / 96.26 ms | 37.59 MiB (reader process) |

No exchange requests are issued by the portfolio read. Local loopback
measurements do not establish production network latency or Render RSS.

Chromium at the iPhone 13 viewport exercised overview and controls,
explicit confirmations, submitted and uncertain states, sign-in recovery,
settlement movements, and disabled portfolio behavior. The screenshots use
synthetic amounts. [Overview](screenshots/trader-portfolio-mobile.png) ·
[Execution details](screenshots/trader-execution-mobile.png).
