---
doc_id: agent-trading
doc_version: 1.0.0
schema_version: unknown
runtime_min_version: unknown
last_verified_at: 2026-12-22
source_repo: django_render
---

# External Trader HTTP API

**A valid POST can spend funds or sell inventory.** There is no preview flag.
The client needs only HTTPS and a dedicated credential. It never connects to
PostgreSQL or Binance. Use the [PWA procedure](PWA_BUY.md) for human BUYs.

## Owner configuration

Keep the approved `V2_STREAM_ID`, `V2_ACCOUNT_REF`, journal connection and
[producer grants](PWA_BUY.md#connection-and-authorization). Verify that the
role and any database policies allow ordinary SellRequest as well as BuyRequest.
No migration, projection access, new grants or control changes are performed.
Review the actual Worker release against the
[ordinary producer contract](https://github.com/ccantero/binancebot/blob/acdc7add40f3d1834910804eb8b5a56a0444bd36/docs/v2/DATA_CONTRACT.md#ordinary-producers).
Wire 0.0.1 supports the existing accounting pins 0.0.1 and 0.0.2.

1. Generate a separate random URL-safe token per agent in a secret manager
   (e.g. Python `secrets.token_urlsafe(32)`). Deliver it only to the intended
   client as `TRADER_TOKEN`. Accepted characters are letters and digits in
   ASCII, underscore and hyphen, length 32–128. Never reuse a diagnostics,
   staff or venue credential.
2. Compute the digest privately with
   `hashlib.sha256(token.encode("ascii")).hexdigest()`. Set Django's
   `V2_TRADER_TOKEN_HASHES` to JSON such as
   `{"research":"<64 lowercase hex characters>"}` using the real digest.
   Labels match `[a-z][a-z0-9-]{0,39}`. This label gives journal identity
   `agent-research`, Trader version 1. Reserve that namespace exclusively
   for this API. Each identity can submit both sides and read only its own
   requests on the configured target. It has no access to diagnostics, other
   Traders, portfolio, controls, corrections or Django login.
3. Apply configuration across all web instances. Unset or empty configuration
   disables agents. Invalid maps and duplicate labels or hashes fail closed.
   The diagnostics token is explicitly denied. Rotate by replacing the hash
   under the same label, revoke by removing it and verify the old token fails
   on all instances. Never reassign a label to another principal. Revocation
   cannot cancel committed or in-flight requests.
4. Require TLS, forward Authorization and Idempotency-Key unchanged, disable
   debug, redact headers and bodies from traces, and keep secrets out of
   URLs, shell history, command arguments and reports. Treat a leaked token
   as authority to trade both ways subject to Worker policy. PAUSE affects
   BUY admission only. Internal BUY OFF does not disable external orders.

## Requests and retries

Send `Authorization: Bearer <token>` on both routes. Use no cookies. An
invalid Authorization header never falls back to staff authentication.
Session forms retain CSRF and explicit confirmation. A GET without the
header follows browser login rules.

`POST /api/traders/submit/` requires `Content-Type: application/json`,
Content-Length up to 8192 bytes, UTF-8, and `Idempotency-Key` matching
`[A-Za-z0-9._:-]{1,128}`. Choose **one** body per decision.

```json
{"operation":"BUY","symbol":"ETHUSDT","quote_budget":"10"}
```

```json
{"operation":"SELL","symbol":"ETHUSDT","planned_to_sell":"0.002"}
```

Amounts are positive decimal strings with 1–20 integer digits and up to
18 fractional digits. BUY uses USDT and SELL uses base units. The symbol
has 1–36 uppercase ASCII alphanumeric characters followed by USDT. Django
fixes SELL to DISCRETIONARY and TRADING. Unknown or duplicate fields,
client identities, protective triggers, HOLD, overrides and mixed sizes
are invalid. The Worker owns catalog, controls, exclusions, exposure, funds,
lots, capacity, filters, expiry, execution and settlement.

Optional fields are `reason` (nonblank printable text up to 256 characters)
and `context` with exactly `clock` and `observations`. Supply only actual
decision evidence. The clock and each observation's `observed_at` are UTC
`YYYY-MM-DDTHH:MM:SS[.ffffff]Z` with 1–6 optional fractional digits.
Provide 0–16 observations for the requested symbol, each containing only
`observed_at` at or before the clock and `price` as a positive decimal string.
Omit context if unknown. Django marks the clock source, uses the PostgreSQL
publication snapshot clock by default, lists missing inputs and records no
synthetic prices or positions. The same snapshot supplies the economic
watermark and creation time. Expiry and maximum observation age are 60 seconds
and maximum economic lag is zero.

Persist a UUID key, exact JSON, identity and target together **before sending**.
Django derives the operation UUIDv5 from the stream namespace and canonical
JSON array of account, Trader ID and key. The journal submission key is
`agent:<operation-uuid>`. Lookup before and after the stream lock returns
the latest revision for an identical intention, including after rotation.
The original timestamps, expiry, observations and watermark stay fixed.
Changing decimal spelling, side, amount, symbol, context or effective reason
conflicts. Keep only one outstanding decision per Trader and target. A fresh
key is blocked until the previous operation is terminal.

If the response is lost before saving the UUID, retry **only the same POST**
with backoff and the original pins. If nothing committed, this may be the
first publication. Stop if the decision is no longer authorized or the target
changed. Once the UUID is known use `GET /api/traders/requests/<uuid>/`.
A timeout, 404, 503, expired clock or ambiguous order never authorizes a
replacement. Keep the original record and escalate unresolved cases to the owner.

## Response contract

POST returns 202 for PENDING and 200 for other saved states. GET returns
200 for any visible revision. Both return a JSON object with the same fields.

| Fields | Meaning |
| --- | --- |
| published, operation_id, request_id, trader_id | Journal publication, stable UUID and its alias, authenticated identity |
| operation, symbol, quote_budget, planned_to_sell, requested, expires_at | Original side, pair, amounts (unused one null), immutable wire request including context, and expiry |
| message_id, seq, revision, client_order_id | Latest request message, sequence, revision and stable V2 Binance client ID |
| status, wait_reason, error_code, reason, applied_control_version | Worker state and available admission or failure details. The Trader's reason is in requested.reason |
| order_id, observed_execution, outcome | Venue ID, provisional facts and final result. When available these include exchange_status, execution_kind, executed_base_quantity, executed_quote_quantity, fees by asset and fills with trade IDs and commissions |
| accounting_summary, movements | On SUCCESS check net_asset_deltas, child_totals, lot IDs, cost status and child_count against ordered movement message_id, seq, split_index, asset, delta, reason and lot_id |

Unavailable facts may be null or absent. Keep decimal strings exact.
PENDING is queued or waiting. SUBMITTING and UNKNOWN require Worker
recovery, even with partial observations. SUCCESS is settled FULL or
PARTIAL execution. A canceled remainder can accompany a positive fill.
FAIL is terminal zero execution. Verify evidence before any new decision.

Errors return `{"error":"..."}`. 400 invalid_request covers body or key,
401 unauthorized challenges with Bearer, 404 not_found hides foreign or
absent operations, 409 IDEMPOTENCY_CONFLICT rejects changed intent,
409 unresolved_request blocks a new key, 415 json_required rejects forms
with Bearer, and 503 journal_unavailable leaves publication uncertain.

## Clients

Use the exact approved HTTPS origin in `TRADER_URL` without a trailing slash.
Inject secrets privately and disable shell tracing. Save the approved JSON
in `intent.json` and its UUID in `intent.key` once. Never generate a new key
inside a retry loop. POST examples require separate trade authorization.

```bash
auth_header() { printf 'Authorization: Bearer %s\n' "$TRADER_TOKEN"; }
auth_header | curl -sS --max-time 20 -H @- -H 'Content-Type: application/json' \
  -H "Idempotency-Key: $(cat intent.key)" --data-binary @intent.json \
  "$TRADER_URL/api/traders/submit/"
# Save operation_id as OPERATION_ID, then poll
auth_header | curl -sS --max-time 20 -H @- \
  "$TRADER_URL/api/traders/requests/$OPERATION_ID/"
```

Python with requests, run the POST only for initial submission or recovery
without a known UUID. Set OPERATION_ID for read-only resumption. Use a
private working directory per decision and protect terminal.json as financial evidence.

```python
import json, os, time, uuid
from pathlib import Path
import requests

root = os.environ["TRADER_URL"] + "/api/traders/"
auth = {"Authorization": "Bearer " + os.environ["TRADER_TOKEN"]}

def checked(response):
    if response.status_code not in (200, 202):
        raise SystemExit(f"Stop and review HTTP {response.status_code}")
    return response.json()

op = os.getenv("OPERATION_ID")
if not op:
    receipt = checked(requests.post(root + "submit/", data=Path("intent.json").read_bytes(),
        headers={**auth, "Content-Type": "application/json",
                 "Idempotency-Key": Path("intent.key").read_text().strip()},
        timeout=20, allow_redirects=False))
    op = receipt["operation_id"]
    Path("operation.id").write_text(op)
for _ in range(30):
    result = checked(requests.get(root + f"requests/{uuid.UUID(op)}/",
                                 headers=auth, timeout=20, allow_redirects=False))
    print(op, result["revision"], result["status"])
    if result["status"] in ("SUCCESS", "FAIL"):
        Path("terminal.json").write_text(json.dumps(result))
        break
    time.sleep(5)
else:
    raise SystemExit("Unresolved. Retain UUID and resume GET only.")
```

## Cloud acceptance

**Read only after owner deployment.** Verify `GET /version/` against the
approved release and commit. Confirm the target and credential label with
the owner. Use only the curl GET above with a fresh random UUID. Expect
401 with an invalid token, then JSON 404 with the configured token.
A redirect suggests missing header forwarding. A 404 alone cannot verify
the target, writer grant or Worker. Where available, retrieve a known owned
receipt and verify that a different identity gets 404. Stop here by default.

**Separately authorized real trade.** Obtain explicit approval for one exact
side, pair, amount, account, stream, credential and time window. Have the
owner confirm Worker health, controls, inventory and absence of ambiguous
orders or competing publishers. Do not change controls during this test.
Persist the decision and key, submit once and save the receipt. Follow the
recovery rules above on uncertainty. Poll by UUID. Compare stable client
and Binance order IDs, fills, fees, net deltas and all movement children
with owner-verified execution and accounting. Record sanitized evidence.
Stop on rejection, uncertainty or mismatch. Never auto-sell a BUY or top up
a partial fill. A second trade requires new authorization.
