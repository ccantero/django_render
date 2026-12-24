---
doc_id: agent-trading-api
doc_version: 1.1.1
schema_version: unknown
runtime_min_version: unknown
last_verified_at: 2026-12-28
source_repo: django_render
---

# V2 Trader HTTP API

The same credential can read the bound [V2 portfolio](V2_TRADER_PORTFOLIO.md)
for accounting, exposure, capacity and request evidence.

Use HTTPS to publish an external BUY or discretionary SELL and read its
latest V2 journal revision. Django records the intention and serves its
evidence. The Worker owns admission, resource commitments, execution ordering,
Binance execution, and accounting.
The API shares the existing journal and supports one pinned account and
stream per deployment.

## Configure credentials

Keep `V2_STREAM_ID`, `V2_ACCOUNT_REF`, and the existing journal producer
connection verified against the intended Worker. The SQL permissions and
connection setup are documented in the [manual BUY runbook](PWA_BUY.md#connection-and-authorization).
The producer also needs `SELECT` on `v2.messages.recorded_at`, the existing
runtime-receipt permission, to measure the publication window. No database
migration is required.

In Render's environment settings, set `TRADER_API_TOKEN_DIGESTS` to a JSON
object with the same stream UUID and account reference as the deployment pins.
Map each Trader name to a nonempty list of lowercase SHA-256 token digests.
The following shows the shape of the setting.

```json
{
  "stream_id": "11111111-1111-4111-8111-111111111111",
  "account_ref": "approved-worker-account",
  "traders": {"inventory-agent": ["<64 lowercase hex characters>"]}
}
```

Generate a separate high-entropy secret for each client using
`"trader_v1_" + secrets.token_urlsafe(32)` in Python. Obtain the digest with
`hashlib.sha256(token.encode("ascii")).hexdigest()`. Store the raw token in
the client's secret store and provide only the digest to Render. Keep the
token out of source, shell history, request logs, and command traces. Keep
`TRADER_API_TOKEN_DIGESTS` empty to disable agent access. Invalid configuration,
duplicate digests, or a mismatch with the target pins disables access.

A name matching `[a-z0-9][a-z0-9_-]{0,63}` becomes `agent:<name>` in the
journal. It identifies the Trader across credential rotations. Add the new
digest under the same name to allow overlap. Once the client has switched,
remove the old digest and apply the environment update to all instances.
Remove the whole mapping entry to revoke a Trader. For a retargeted deployment,
issue fresh credentials and have clients reconcile outstanding requests on the
original timeline before submitting to the new one.

Each credential authorizes only submission and access to that Trader's
requests on the configured target. Use distinct secrets from read-only bot
diagnostics. Global and Internal BUY controls, corrections, and Django admin
require their existing operator authorization. Browser staff access continues
to use the session, CSRF, Passkeys where enabled, and explicit confirmation.

An explicit `Authorization` header on either Trader API route selects Bearer
authentication, even when a staff session cookie is present. An empty,
malformed, or invalid header returns `401` with `WWW-Authenticate: Bearer`
before method or payload validation. Send human form requests without that
header and include the CSRF token from the session flow.

## Submit an intention

Send `POST /api/traders/submit/` with `Authorization: Bearer $TRADER_TOKEN`,
`Content-Type: application/json`, and `Idempotency-Key`. Use a new random key
for each independently authorized intention. The key accepts 1–128 characters
from `[A-Za-z0-9._:-]`.

```json
{"operation":"BUY","symbol":"ETHUSDT","quote_budget":"10"}
```

```json
{"operation":"SELL","symbol":"ETHUSDT","base_quantity":"0.05"}
```

Amounts are positive plain decimal strings with at most 20 integer digits and
18 fractional digits. BUY budget is USDT and SELL quantity is in base units.
Django canonicalizes the symbol and amount. Every SELL goes to the journal as
`planned_to_sell`, `inventory_scope: "TRADING"`, and `intent: "DISCRETIONARY"`.
The endpoint rejects extra fields, including trader, account, inventory scope,
and protection claims. The Worker decides whether the market, filters, funds,
inventory, and current operating state permit execution.

An optional `reason` is a nonempty string up to 512 characters. An optional
`context` carries the decision evidence the client actually used. Send the
following fields only when the referenced evidence is available.

| Field | Value |
| --- | --- |
| `clock` | Trader decision time as RFC 3339 with a UTC offset |
| `economic_watermark` | Observed V2 economic watermark as a nonnegative integer |
| `versions` | Object with `config`, `model`, and `prompt`, each a string or `null` |
| `observations` | Array of objects with `observed_at` at or before `clock`. Optional `price` uses a nonnegative decimal string. |
| `finding_ids` | Array of UUID strings |
| `positions` | Array of position evidence objects |
| `missing_inputs` | Array of strings naming unavailable evidence |
| `policy_version` | Trader policy version string |

The entire UTF-8 JSON body is limited to 64 KiB and 12 levels of nesting.
Use decimal strings for measurement values. JSON floating-point numbers and
duplicate keys are rejected. Omit `context` when the Trader has no decision
evidence. The journal then records the database publication time and journal
watermark, marks the context `receipt_only`, and stores empty observation,
finding, and position arrays. Django never supplies market observations. The
Worker applies a 60-second expiry and evidence-age limit with zero allowed
economic lag to ordinary requests.

## Retry and read status

Persist the key and submitted body locally **before** sending the first POST.
After a timeout, connection loss, 5xx, or ambiguous response, retry the same
body with the same key on the same target. Concurrent copies of one intention
converge on one journal operation. A matching retry returns its latest
revision, retaining the original publication, timestamps, and context.
Reusing the key with a changed side, symbol, amount, reason, or evidence
returns `409 IDEMPOTENCY_CONFLICT`.

Use a distinct key for each new authorized intention. A Trader can publish
multiple intentions concurrently, including a SELL while a BUY is `PENDING`
or `UNKNOWN`. Each intention has its own operation ID and status. A `404`,
timeout, or `UNKNOWN` never establishes that an order did not execute. An expired
publication is still the same operation and must reach a Worker terminal
revision.

Poll `GET /api/traders/requests/<operation_id>/` using the Bearer credential.
The submit response supplies the status route in `Location`. Send
`Accept: application/json` on API reads, including authentication probes.

| HTTP | Meaning |
| --- | --- |
| `200` | Status read, or POST replay of a `SUCCESS` or `FAIL` operation |
| `202` | POST accepted or replayed with an unresolved journal status |
| `400` | `invalid_request` or `invalid_idempotency_key` |
| `401` | `unauthorized`, with `WWW-Authenticate: Bearer` |
| `404` | `not_found` for a valid operation UUID absent from the credential's scope |
| `405` | Method unsupported |
| `409` | `IDEMPOTENCY_CONFLICT` |
| `413` | `request_too_large` |
| `415` | `unsupported_media_type` |
| `429` | `publication_backpressure` with a `reason` and `Retry-After` in seconds |
| `503` | `journal_unavailable`. Publication may have committed. |

Both routes return the same operation representation. `operation_id` and
`request_id` identify the same UUID. `trader_id`, `trader_version`, `stream_id`,
`account_ref`, `type`, and `requested` identify the journal request. `requested`
includes the original size, canonical symbol, reason, timing, freshness
limits, and context. `published` reports a durable journal operation.
`publication` gives the original `message_id`, `seq`, and `recorded_at`.
Top-level `message_id`, `seq`, and `revision` identify the latest row.
`client_order_id` is the saved Binance client order identity and `order_id`
is the observed Binance order ID when available. `error_code`, `reason`,
`wait_reason`, and `applied_control_version` may be `null`.

| Journal status | Evidence and action |
| --- | --- |
| `PENDING` | Publication or a Worker wait. Continue polling. |
| `SUBMITTING` | The Worker recorded an executable intent. Continue polling. |
| `UNKNOWN` | Execution or accounting is unresolved. `observed_execution` can contain partial facts. Continue polling the same operation. |
| `SUCCESS` | The Worker accounted for proved execution. `outcome` can be partial or full. |
| `FAIL` | Definitive rejection or proved zero execution. Read `error_code`, `reason`, and the zero outcome. |

`outcome` and `observed_execution` expose available quantities, venue status,
timestamps, fill trade IDs, and fee totals and commissions. Some evidence can
be absent while a request is unresolved. `accounting_summary` on `SUCCESS`
includes signed `net_asset_deltas`, lot IDs, and available cost and fee
information. `movements` identifies the committed settlement children with
the child's message ID, sequence, split index, reason, asset, signed quantity
delta, lot ID, and cost fields. `movements` is empty before settlement and on
`FAIL`. Monetary quantities returned by the journal use decimal strings.

## Publication backpressure

All API Traders and Django processes share a budget per journal stream.
The stream accepts up to **8 new API publications in a rolling 60-second
window** and up to **16 outstanding API operations**. The rate averages
one new request every 7.5 seconds. The outstanding ceiling allows two full
publication windows of unresolved work if the VPS Worker stalls, while
leaving room for independent BUY and SELL intentions. These are infrastructure
limits on journal writes. The Worker evaluates and orders trade execution.

An outstanding operation occupies a slot until the Worker writes `SUCCESS`
or `FAIL`, including when its publication has expired. Publications still count
toward the rolling rate after settlement. Django reads the history before
locking the stream counter and checks the bounded range of new rows under the
lock before appending. If that range exceeds 256 rows, the API returns the
existing retryable `503` so the client can retry against a fresh snapshot.

An HTTP `429` consumes no journal sequence and writes no row. The JSON
`error` is `publication_backpressure`. The `reason` and `Retry-After` header
guide retries.

| `reason` | Retry guidance |
| --- | --- |
| `rate_limit` | `Retry-After` gives the rounded-up seconds until the current window can admit another publication. |
| `outstanding_limit` | Wait at least `Retry-After` seconds (15), then retry. A Worker terminal revision must release capacity. |

Retry the same body and key from the original request. Same-key replays and
status reads remain available under the existing connection safeguards. The
human PWA uses its existing publication flow and does not consume this budget.

## Minimal clients

Choose the intended symbol and amount and save `intent.json` before running
these examples. Set `TRADER_BASE_URL` to the approved HTTPS host, load
`TRADER_TOKEN` from the client secret store, and save a fresh `TRADER_KEY`
alongside the intention. These submit real requests on a live deployment.

```python
import json
import os
import urllib.request
from pathlib import Path

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

http = urllib.request.build_opener(NoRedirect)
base = os.environ["TRADER_BASE_URL"].rstrip("/")
headers = {"Authorization": "Bearer " + os.environ["TRADER_TOKEN"],
           "Accept": "application/json"}
request = urllib.request.Request(
    base + "/api/traders/submit/", data=Path("intent.json").read_bytes(),
    headers={**headers, "Content-Type": "application/json",
             "Idempotency-Key": os.environ["TRADER_KEY"]}, method="POST",
)
with http.open(request, timeout=20) as response:
    operation_id = json.load(response)["operation_id"]
status = urllib.request.Request(
    f"{base}/api/traders/requests/{operation_id}/", headers=headers,
)
with http.open(status, timeout=20) as response:
    print(json.load(response))
```

```bash
curl --silent --show-error --max-time 20 --config - \
  --header 'Content-Type: application/json' \
  --header "Idempotency-Key: ${TRADER_KEY}" --data-binary @intent.json \
  "${TRADER_BASE_URL%/}/api/traders/submit/" <<EOF
header = "Authorization: Bearer ${TRADER_TOKEN}"
header = "Accept: application/json"
EOF

curl --silent --show-error --max-time 20 --config - \
  "${TRADER_BASE_URL%/}/api/traders/requests/${OPERATION_ID}/" <<EOF
header = "Authorization: Bearer ${TRADER_TOKEN}"
header = "Accept: application/json"
EOF
```

Use the approved host directly and treat redirects as a configuration error.
Capture the operation ID and retain the submitted intention for recovery.

## Production validation without publication

1. After the owner deploys the reviewed revision, compare `/version/` with
   the deployed commit and verify the configured target and credential binding.
2. From Cloud, GET the status URL for a fresh, unused UUID with
   `Accept: application/json` and no credential. Expect `401`. Repeat with the
   diagnostics credential. Expect `401` again.
3. Repeat with the Trader credential and expect JSON `404 not_found`. If an
   existing operation for that Trader is available, confirm `200` and compare
   its identity and revision with the owner's existing read-only evidence.
   Use a second Trader credential to check that this ID returns `404`.
4. Record the deployed commit, HTTP results, and any allowed operation ID.
   Keep credentials out of the report. This procedure uses GET requests only.

## Separately authorized real-trade acceptance

1. Obtain explicit owner approval for the target, Trader, side, symbol, amount,
   and execution window. The owner confirms the Worker and the current controls
   through the existing operator workflow.
2. In Cloud, persist the approved body and one fresh key. Submit once over HTTPS.
   For a missing response, repeat with the saved body and key. Record the
   operation UUID and compare it on an identical retry.
3. Poll the status route for that UUID. Wait through `PENDING`, `SUBMITTING`, or
   `UNKNOWN`. If it remains unresolved, report the saved operation ID to the
   owner for Worker investigation.
4. On a terminal revision, capture the request and revision, Binance order and
   fill facts, fees, net asset deltas, and movement evidence. Compare the
   evidence with the approved Worker/accounting readback. For `FAIL`, capture
   the Worker reason and zero-execution outcome. Treat any subsequent trade as
   a separate authorization.
