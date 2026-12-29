---
doc_id: control-tower
doc_version: 1.1.3
schema_version: unknown
runtime_min_version: 4.2.1
last_verified_at: 2026-12-29
source_repo: django_render
---

# Control Tower V1

Open **Control Tower** from **Portafolio y operaciones V2** or the site menu
while signed in as staff or superuser. Use **Trading** to return to the
portfolio and operations page. The read-only page at `/bot/control-tower/`
refreshes the evidence in place every 30 seconds and follows the system
color scheme. Expanded rows stay open while their evidence updates. If a
refresh is delayed, the last evidence remains visible while the page retries.

The compact list has one row for each of the 12 capabilities. **Enabled**
reports configuration or policy where applicable. **Working** reports current
operational evidence. Each light has a text label. Green means a check passed,
red means a check confirmed a failure, yellow means evidence is missing,
stale, or incomplete, and grey means intentionally disabled. Tap a row to see
its evidence, including the last successful execution when available.
Timestamps are UTC. The collapsed layout adapts to short mobile viewports.
Expanded diagnostics and larger text can extend the page and scroll normally.

| Capability | Evidence and interpretation |
| --- | --- |
| Binance Bot V2 runtime | Matching Worker and strategy producer observations for the same invocation. Fresh completed progress from both is green. A recorded stop/failure or a fresh peer confirming that a lane stopped progressing is red. Missing evidence or two stale lanes are yellow. |
| Django application | The authenticated status view and its read path execute and render. If Django cannot serve the page, the page is unreachable. |
| PostgreSQL connectivity | One read of the Django control settings and a separate connection probe against the existing V2 journal alias. A failed read is red. Missing PostgreSQL configuration or a busy monitoring slot is yellow. |
| Binance API connectivity | A signed Spot account read verifies venue identity and Spot capability. The producer can refresh aging evidence during idle trading using spare venue credit. A fresh attempted read that fails or active persisted/transport backoff is red. Budget-deferred, missing and stale observations are yellow. |
| Inventory reconciliation | The existing startup comparison or a complete signed Spot balance sample bracketed by the same settled journal watermark. A fresh quantity match is green. A current mismatch is red. The live sample can detect a subsequent match in the same runtime. Age, settlement/ambiguity in progress, and newer journal movements can make the comparison yellow. This checks inventory quantities. Fill, commission, funding provenance and complete external reconciliation are covered by the V2 accounting tools. |
| Global BUY control | The persisted RUN/PAUSE state drives Enabled. A current Worker observation must verify the exact saved state and version. A verified PAUSE has grey Enabled and green Working. A transition awaiting acknowledgement is yellow. |
| Internal BUY | The producer observes the exact internal ON/OFF generation. Global PAUSE also disables BUY. An acknowledged disable produces grey Working once there are no unresolved executions. After both gates enable BUY, the evaluation must be at or after the latest of the two enabling generations. A fresh completed cycle can be green with full slots, insufficient funds, no candidates, no actionable proposal, a published request or a verified execution for that cycle. A missing expected cycle, an unresolved/technical execution failure, or a current venue failure is red. Incomplete observations and transitions are yellow. |
| Internal SELL | The existing producer exit turn is evaluated independently of BUY. A completed turn can publish an exit, verify that there is no exit trigger, or confirm a venue constraint. A missing expected cycle or technical/venue failure is red. Incomplete price or tradeability evidence is yellow, including a mark older than the applicable exit reference or latest BUY. |
| External BUY and SELL | Valid, bound Trader credentials enable the bearer API. The status checks the approved stream, PostgreSQL column grants and Worker progress with read-only queries. BUY also follows the global gate. An idle ready path is green regardless of when it last received a request. A known publication failure, overdue request, unresolved execution or current venue failure is red. Missing Worker evidence is yellow. This readiness check cannot prove a future order will be accepted or settled. |
| Trader Portfolio API | Uses the existing restricted canonical portfolio reader and the same credential configuration as the HTTP API. An available response is green and its reason distinguishes partial valuation, unavailable valuation, and other degraded portfolio evidence. Missing or stale accounting evidence and a busy reader are yellow. A known configuration, database read or publication verification failure is red. The intentionally disabled reader or credentials are grey. |
| TRADING strategy | Uses TRADING SELL and includes Internal BUY unless its saved setting is OFF or global BUY is PAUSED. When BUY is enabled, current acknowledgement and a current cycle are required. Missing active-side evidence is yellow. An active-side failure or confirmed shared runtime or Binance failure is red. The reason identifies the limiting active side or shared dependency. |

Operational observations are sampled at most every 30 seconds per lane during
normal operation. Each heartbeat is current for 120 seconds. A running producer
must complete each side within its configured side cadence plus 120 seconds
for venue work and publication. The signed Spot and inventory age limit comes
from V2's configured observation age (60–300 seconds). A journal UNKNOWN outcome or a submission overdue by more than a heartbeat
is red as **Unresolved Execution**, including when admission has been
disabled by an OFF setting, PAUSE, or disabled credentials. The affected
row remains grey for Enabled. An ordinary pending request has its own
expiry and a heartbeat window before it can be called overdue. Normal
expiry and business rejections can occur on a healthy path.

Cycle numbers are actual producer counts for that side within the current
invocation. Last BUY and Last SELL are successful journal execution times
found during ordinary replay. They are informational and have no inactivity
deadline. Execution timestamps are used because a historic fill does not carry
the current producer's cycle number. A missing value is shown as Unavailable.

## Connection and rollout

Use the existing V2 journal connection and stream/account pins. After the
bot's approved deployment applies `0006_operational_status.sql`, the approved
journal login needs only `SELECT` on `v2.operational_status` for these two
rows. The guarded bot deployment applies the migration. Its existing pins
cover the runtime login and migration owner. The approved database owner
can grant the existing Django journal role that table-level SELECT as part of
the same rollout. Keep the existing Trader publication grants and the
separate portfolio reader role. An earlier bot schema or a
missing monitoring grant leaves runtime observations unavailable.

The page issues no Binance requests or trade submissions. During idle periods
the Worker deployment must support the producer's signed evidence refresh.
An unreachable dashboard or a runtime with neither lane reporting has no
independent observer in this release. A copied or wrong PostgreSQL database can
share stream pins. Use the existing private connection to the approved target.

[Trader publication permissions](PWA_BUY.md#connection-and-authorization) ·
[Portfolio reader](V2_TRADER_PORTFOLIO.md) ·
[V2 operational evidence contract](https://github.com/ccantero/binancebot/blob/main/docs/v2/DATA_CONTRACT.md#control-tower-operational-evidence-v1)
