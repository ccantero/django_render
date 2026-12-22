---
doc_id: project-plan
doc_version: 1.1.43
schema_version: unknown
runtime_min_version: unknown
last_verified_at: 2026-12-22
source_repo: django_render
---

# Project Plan

## Current Goal

Maintain a Django dashboard that observes and operates around Binance bot database state while preserving the hard boundary that trading logic and bot-owned accounting mutations remain outside this project.

Current governance goal: enforce the non-optional Codex workflow of planner, implementer, tester, and documentator for all future tasks.

Current documentation goal: keep the inventory mismatch runbook visible from
the Django docs while preserving the bot-owned remediation boundary and keeping
the Django data contract synchronized with the bot project copy.

## Priority Model

- P0: safety, correctness, and production access controls.
- P1: operator workflows and dashboard visibility needed for day-to-day use.
- P2: maintainability, scale, and architecture cleanup.
- P3: UX polish and convenience improvements.

## Roadmap Reconciliation — 2026-09-27

This roadmap is Django-only. It does not plan bot trading, accounting,
reconciliation decisions, Binance calls, or changes to the shared contract.

### Current priority ordering

#### P0 — Restore and verify broken operator surfaces

`RUNTIME_VERIFIED` on 2026-10-29 in production. Owner Kurisufuano reported
that `/portfolio_status` and `/last_operations` both responded with data at
2026-10-29 15:36 ART (UTC-3). This record is that owner-reported observation.
`/portfolio_status` showed equity 306.66 USDT and a 24h change of +0.36 USDT
/ +0.12%. `/last_operations` listed the last 10 SELL operations. Equity 7d,
equity 30d, and 24h equity drivers came back as `unavailable`. Those fields
remain tracked in
https://github.com/ccantero/django_render/issues/12.

The commands are implemented Django Telegram diagnostics. Their dispatch,
bounded/read-only query paths, formatting, and focused tests exist in this
repository. Do not re-plan either command as implementation work without
repository evidence of a missing path.

#### P1 — Position Status / Sell Explainability

`PARTIALLY_IMPLEMENTED`. Extend the existing Exit Status and `/why_not_sell`
surfaces into a material-first, per-position read-only presentation with
explicit freshness, price/PnL provenance, dust summarization, and distinct
HOLD, SELL-blocked, dust/unsellable, reconciliation, and stale/unknown states.
Use persisted bot evidence and existing projections; record
`BOT_CONTRACT_DEPENDENCY` when authoritative evidence is absent. Django must
not reproduce SellService logic or make trading decisions.

#### P2 — Authentication security / Passkeys (`IMPLEMENTED; DEPLOYMENT VERIFICATION REQUIRED`)

The repository has a custom email user model, password-backed sessions, DRF
token authentication, admin, and permissions. Optional WebAuthn enrollment,
login, revocation, recovery guidance, bounded abuse controls, explicit
HTTPS/RP ID/origin configuration, and focused tests are implemented using
`django-otp-webauthn`. Verify proxy header trust and real Safari/iOS and desktop
authenticator behavior during deployment. Subsequent enrollment requires a
separate user/session-bound step-up challenge and an atomically consumed
passkey proof in addition to recent password proof. Keep password and token
authentication available.

#### P3 — Authenticated Dashboard PWA

The authenticated dashboard already exists and is not currently an
installable PWA. Evaluate a narrowly scoped PWA layer: manifest,
service-worker scope, installability, mobile layout, update/version behavior,
and safe authenticated caching. Default to no offline caching of sensitive or
bot-owned trading data until an explicit threat-model and stale-data policy
approve it. The existing public currency-converter PWA remains separate.

### `/buy_status` observation follow-ups

- **P2 — Snapshot consistency:** Investigate the temporary classification
  mismatch observed after a WALUSDT stop-loss and WLDUSDT BUY. WLDUSDT briefly
  appeared as dust (approximately 25.35 USDT) before becoming material. Compare
  BUY fill, portfolio update, and healthcheck timestamps to determine whether
  the mismatch is display-only or could affect BUY capacity. Do not treat the
  observation as a confirmed race condition without supporting evidence.
- **P3 — Telegram formatting:** Round cooldown elapsed and remaining minutes to
  one or two decimal places, and avoid negative-zero output such as `-0 USDT`
  or `-0.00%`.
- **P3 — Status clarity:** Clearly distinguish the latest historical BUY
  rejection from the current capacity status.

These items are planned investigation and improvement work; they are not
completed fixes.

### Existing item classification

- `COMPLETED`: dashboard, analytics, Operational Trading KPIs, Exit Status
  baseline, Telegram command registration/formatting/read paths, public
  currency-converter PWA, and current dust/manual-correction presentation
  listed in Completed Work.
- `PARTIALLY_IMPLEMENTED`: Position Status / Sell Explainability; current
  Exit Status and `/why_not_sell` are useful inputs but not a complete
  freshness/provenance read model.
- `NEEDS_RUNTIME_VERIFICATION`: production DB grants.
- `RECORDED`: Render/Django read-only security audit measured on 2026-10-31 and written to [`docs/security/AUDIT_2026-11.md`](docs/security/AUDIT_2026-11.md). Fixes, rotation, and the VPS section are follow-up work. Production DB grants stay a separate item.
- `RUNTIME_VERIFIED`: Render command/boot readiness (incluido collectstatic),
  from owner-provided production evidence recorded on 2026-10-30 below.
- `RUNTIME_VERIFIED`: deployed `/portfolio_status` and deployed
  `/last_operations`, owner-reported by Kurisufuano in production on
  2026-10-29 at 15:36 ART (UTC-3). Both commands responded with data.
  `/portfolio_status` showed equity 306.66 USDT and 24h +0.36 USDT / +0.12%.
  `/last_operations` listed the last 10 SELL operations. Equity 7d, equity
  30d, and 24h equity drivers were `unavailable` and remain tracked in
  https://github.com/ccantero/django_render/issues/12.
- `BOT_CONTRACT_DEPENDENCY`: authoritative evidence timestamps, price
  provenance, complete per-position lifecycle status, stable BUY decision
  surfaces, trapped-capital/holding-efficiency inputs, and future Daily
  Trading Audit inputs.
- `ACTIVE`: P0 production access/grants review, P1 read-only explainability
  completion, P2 authentication security/Passkey design, and P3 authenticated
  PWA evaluation.
- `SUPERSEDED` / `DUPLICATE`: any proposal to “build the dashboard,” recreate
  bot BUY/SELL/HOLD or reconciliation logic in Django, or treat the two
  existing Telegram commands as missing implementation.
- `STALE`: historical implementation wording that leaves completed dashboard
  features in an active roadmap bucket; preserve such facts only in
  Completed Work or changelog history.

#### Render command/boot readiness — production evidence

- Configuración real de Render, compartida por el owner el 30/10/2026:
  - Build Command: pip install -r requirements.txt && python manage.py migrate && python manage.py collectstatic --no-input && python manage.py showmigrations
  - Start Command: gunicorn django_render.wsgi
- Log del deploy del commit b61f9fc (27/10/2026 20:06 UTC = 17:06 ART): "171 static files copied to '/opt/render/project/src/staticfiles', 159 post-processed.", "No migrations to apply", "Build successful", gunicorn arrancó, "Your service is live", el primer GET / devolvió 200.
- 30/10/2026 01:36 ART: HEAD https://www.cantero-solutions.com.ar/static/admin/css/base.css devolvió HTTP/2 200, text/css.

The deploy evidence is scoped to `b61f9fc`; the PR head is not claimed as deployed.
See [Render command/boot readiness](docs/PROJECT_STATE.md#render-commandboot-readiness).

#### stamp_build — RUNTIME_VERIFIED

- On 2026-10-30 the owner appended "&& python manage.py stamp_build" to the Render Build Command. Current production Build Command:
  pip install -r requirements.txt && python manage.py migrate && python manage.py collectstatic --no-input && python manage.py showmigrations && python manage.py stamp_build
- 2026-10-30 11:52 ART: GET https://www.cantero-solutions.com.ar/version/ returned {"version": "2.1.0", "commit": "b61f9fc", "deployed_at": "2026-10-30T01:47:56-03:00", "timestamp_source": "build_stamp", "display": "v2.1.0+b61f9fc · 30/10 01:47 ART"}. The PWA footer shows the same value.

The Build Command above supersedes the historical command for subsequent builds.
The collectstatic deployment evidence remains unchanged.

Forgotten but retained work includes DB grant/least-privilege verification,
dashboard performance and bounded-query monitoring, Telegram command health,
mobile/operator UX, freshness/provenance, reconciliation presentation, shared
contract synchronization when upstream changes, and deployment verification.

## Governance / Documentation Wave

Priority: P1 maintainability and operability.

Planned goals:

1. Add documentation versioning across major markdown contracts.
2. Add standardized runtime/version logging when logging surfaces change.
3. Add automated schema/DER snapshot generation.
4. Add stale documentation detection tooling.
5. Add operational changelog governance.
6. Add database schema evolution visibility.

Planned generated visibility artifacts:

```text
docs/db/DER.md
docs/db/schema_snapshot.sql
docs/db/schema_columns.csv
docs/db/schema_diff_<YYYYMMDD>.md
```

Planned freshness tooling should detect runtime newer than docs, schema changes
without contract updates, stale generated DER files, and unsynchronized
dashboard/bot data contracts.

Additional pending visibility work:

- Improve portfolio projection drift and stale projection transparency.
- Request bot-side source/projection metadata where needed.
- Consider bot-owned Binance Spot export tooling for operator debugging and
  reconciliation analysis.
- Continue future analytics planning for strategy-version KPIs, churn quality,
  trapped capital, capital-days / holding-efficiency metrics, exposure
  efficiency, capital deployment, stop-loss/take-profit effectiveness, re-entry
  quality, and realized PnL by holding time.
- Plan time-based exit dry-run observability only as a read-only diagnostic
  surface backed by bot-owned or shared-contract outputs.

## Completed Work

- [Agent Trading API](docs/AGENT_TRADING.md) for ordinary V2 journal requests and scoped status. Owner deployment and live acceptance remain separate.

- Django project configured with `core`, `dashboard`, `currencyconverter`, `profile`, and `prescriptions` apps.
- Public Galeno prescriptions hub at `/prescripciones-galeno/` with Terapias and Escolaridad Especial forms (ported with `galeno-cud-generator`; measured field overlay and capacity validation; no bot DB use).
- Authenticated dashboard, dust/residual review, and manual correction request pages exist in `dashboard`.
- Home/auth-adjacent pages, Telegram webhook listener, bot-control endpoints, and bot-owned table mappings remain in `core`.
- Dashboard pause/resume keeps the operator in the HTML UI. The request records desired `core_botcontrol` state only, requires confirmation on every pause POST (HTML and JSON), and does not claim the bot has applied it. A failed browser response is not replayed. Stop, resume, and status require staff or superuser.
- Profile API creation is staff or superuser only, anonymous profile access is denied, and new passwords run the configured password validators.
- Public Galeno PDF posts are limited to 20 per 10 minutes. The default identity is `REMOTE_ADDR`. `GALENO_CLIENT_IP_HEADER=CF-Connecting-IP` uses that header when it is a valid IP address and otherwise falls back to `REMOTE_ADDR`. DNI input must be 7 or 8 ASCII digits after dots are removed. Profile creation checks password similarity against the submitted email and name. A non-staff user can list and retrieve only their own profile.
- DRF endpoints exist for user profiles and currency/exchange-rate resources.
- drf-spectacular schema and Swagger views are wired at `/api/schema` and `/api/docs`.
- Test configuration exists for Django test runner and pytest-django.
- Project documentation exists for architecture, design, project state, and the shared bot data contract.
- Strict Codex workflow files were added under `AGENTS.md` and `.codex/skills/`. `.codex/legacy/subagents/` is archived reference only.
- Dashboard requires login for operational views.
- Dust / residual dashboard reads `bot.dust_detections`.
- Telegram mobile diagnostics commands read shared bot state through the existing webhook:
  `/help`, `/health`, `/buy_status`, `/portfolio_status`,
  `/position SYMBOL`, `/position_modes`, `/position_mode SYMBOL`,
  `/last_sell SYMBOL`, and `/why_not_sell SYMBOL`.
  `/position_modes` and `/position_mode` report persisted HOLD/TRADING generation
  mode only. They do not place orders or change generations.
- Telegram `/health` includes bot-healthcheck VPS Disk Usage using the same
  payload as the authenticated dashboard.
- Telegram diagnostics expose a compact `/help` guide and present skipped/rejected
  SELL explanations with a mobile-first summary before raw event details.
- Telegram mobile diagnostics now also support `/buy_status` for conservative
  BUY capacity visibility from healthcheck position classification data.
- Telegram diagnostics use compact Decimal-safe display formatting for prices,
  quantities, percentages, USDT values, and drift values.
- `/portfolio_status` reads canonical `source = "bot_cycle"`
  `bot.portfolio_snapshots.notes.portfolio_equity_usdt` values for 24h/7d/30d
  change values and sends an in-memory 7-day PNG equity chart through Telegram
  when enough canonical bot-cycle history exists.
- Manual correction request creation is staff/superuser-only.
- Manual correction request form is POST and CSRF protected.
- Dashboard does not apply manual corrections or mutate bot accounting tables directly.
- `ManualCorrection` is aligned to bot-owned `bot.manual_corrections`.
- Manual correction requests validate positive quantity and never prefill a negative correction quantity.
- Dust / drift workflow supports grouped detections, latest run metadata, detail payloads, operator guidance, ignored/review-later actions, linked correction status, and manual correction request links.
- Main dashboard dust UX now shows compact Active Operational Issues from unresolved critical/warning signals only, with info-only residuals summarized as counts/exposure while the dedicated Dust / Residuals page carries the full grouped table with filters and 25-row pagination.
- Dust correction request links are disabled in the UI when the latest detection already has a linked `PENDING` or `APPLIED` correction; bot-side duplicate validation remains authoritative.
- Main dashboard is now a concise operator console with normalized Bot Health status badges, Inventory Integrity, Performance Snapshot, latest four operations, active dust/drift issues, and informational residual counts.
- Main dashboard now includes Disk Usage visibility from latest
  `bot.bot_healthcheck.details.disk_usage` so operators can see bot VPS used
  percentage, free GB, and status when the bot persists that payload.
- Telegram `/health` now also exposes that Disk Usage visibility for mobile
  operator review without Django persistence, shell probes, background jobs, or
  new endpoints.
- Main dashboard includes a read-only “Why positions are not selling” table that separates dust/minNotional blockers, strategy holds, and review-needed drift from latest persisted SELL diagnostics.
- Main dashboard keeps exit-status diagnostics disabled by default for latency and links to `/dashboard/exit-status/`, which uses a bounded recent diagnostics read.
- Read-only churn observability exists at `/dashboard/churn/`, with homepage summary counts for recent SELL→BUY re-entry under 15 minutes.
- `/buy_status` and dashboard BUY/cooldown cards render the three stable anti-churn re-entry cooldown reasons from latest healthcheck details.
- `/buy_status` and the dashboard BUY/cooldown card surface persisted
  reconciliation inventory warning diagnostics from latest healthcheck details
  without rebuilding accounting state in Django.
- Position exit status now maps known SELL reasons to operator-facing labels, interpretations, and suggested actions, including anomaly handling for invalid positive-PnL stop-loss diagnostics.
- Telegram SELL diagnostics and dust/drift alert templates now favor compact human-readable interpretation plus next-step guidance while preserving raw diagnostic fields.
- Analytics dashboard exists at `/dashboard/analytics/` for read-only KPI detail, fees, PnL by symbol, and PnL by day sourced from `bot.lot_closures` and `bot.trade_operations`.
- Operational Trading KPIs v2 exists at `/dashboard/operational-kpis/` for filtered read-only strategy-version, hold-time, churn, and fee-efficiency analysis.
- Monitoring cards exist for bot status, portfolio summary, valuation consistency, latest operation/recent trade, and drift alerts.
- Tests cover dashboard access, manual correction permissions, form validation, model contract alignment, drift prefill behavior, and environment validation.
- Public `/health/` liveness endpoint exists for Render keepalive/cron pings.
- Public deploy identity is the root `VERSION` SemVer (`1.0.0` baseline) plus short `RENDER_GIT_COMMIT` build metadata, shown in the shared footer and at `/version/`. `3.1.0` follows the operating-system color scheme and defaults to dark. `3.2.0` separates the public UVA calculator into Cuota mensual (ARS) and Deuda total (USD oficial and USD blue), formats those amounts es-AR, and shows each usable quote with its Buenos Aires date and source. `3.2.1` keeps each Valores usados row on one line and drops the quote date and provider name from that block. A Buenos Aires time is shown only from `DEPLOYED_AT` or `stamp_build`. `/health/` stays liveness-only. `2.0.0` requires confirmation on every pause POST. `2.1.0` adds read-only Telegram position generation modes.
- The dashboard-created `CLOSE_LOTS_EXTERNAL_SELL` request flow was validated on 2026-05-08 with an ASIACOIN / `币安人生USDT` dust-closure case: dashboard request creation, bot CLI dry-run/confirmed apply, and post-apply dashboard state review all preserved the dashboard/bot boundary.

## P0 Safety / Correctness

1. Review production DB grants for `anon` and `authenticated` roles.
2. Ensure the dashboard DB user cannot write bot accounting tables.
3. Run and keep the full test suite green before application behavior changes.
4. Continue updating `docs/DATA_CONTRACT.md` whenever bot-owned table interpretation changes.

## P1 Operator Workflow

1. Add manual corrections pending count to the main dashboard.
2. Add detailed lots summary from `position_lots`.
3. Show linked source dust detection detail from correction detail.
4. Add filter for operator guidance category.
5. Add better pagination for large detection history.
6. Continue enriching SELL diagnostics only through persisted bot-owned `sell_decision_events`; dashboard display is read-only.
7. Extend Telegram diagnostics only with additional read-only DB-backed views when the shared contract exposes them.
8. Persist a stable latest BUY decision surface from the bot so `/buy_status`
   can distinguish `no_candidate` and `execution_error` without relying on
   best-effort healthcheck detail fields.
9. Add explicit confirmation checkbox in the correction form if extra operator friction is desired.
10. Add clearer labels for Binance Small Amount Exchange / manual dust conversion cases currently represented by broader reasons such as `earn_or_external_transfer`.
11. Add dashboard action to mark a request as rejected only if the shared contract allows dashboard-side rejection.
12. Consider paginating or date-filtering performance KPI history if `bot.lot_closures` grows large.
13. Consider a dedicated drilldown for persisted reconciliation inventory warnings.
14. Evaluate whether inventory warnings should link directly to drift detail pages.
15. Add a future Daily Trading Audit dashboard view only after the bot-side report format stabilizes.
16. Add dashboard hints or links for the inventory mismatch runbook without
    giving Django mutation authority.
17. Request bot-side source/projection metadata in healthcheck or `/buy_status`
    payloads when needed so Django can explain stale projection vs accounting
    drift more clearly.
18. Add trapped-capital and holding-efficiency widgets after their source data
    and labels are stabilized in the shared contract or bot-produced reports.
19. Add time-based exit dry-run visibility only after the bot owns the dry-run
    decision output and Django can render it without executing exits.
20. Verify the paired bot repository documents `source = "bot_cycle"` plus
    `bot.portfolio_snapshots.notes.portfolio_equity_usdt` as the canonical
    dashboard equity-history source and keep the dashboard copy synchronized.

## P1 Future Initiative: Secure Operator Dashboard / PWA

The long-term operator experience should separate asynchronous alerting from
interactive inspection:

```text
Telegram = pager / asynchronous alert channel
PWA      = authenticated operator cockpit / inspection UI
```

This is a future planning item only. V1 must be read-only and must consume
the Binance Bot's established accounting, reconciliation, position,
BUY-status, and diagnostic semantics. Django remains a consumer/read-model
surface, never a second source of trading or accounting truth.

### Architecture and shared operator read model

Preserve this dependency direction conceptually:

```text
Binance / bot runtime
          ↓
canonical accounting + reconciliation
          ↓
shared operator read model
          ↓
Django read-only API or equivalent reviewed read boundary
          ↓
authenticated responsive PWA
```

Candidate read-only surfaces are Overview, Portfolio, Positions and position
detail, Trade History, Realized/Open PnL, BUY Status, Reconciliation Health,
Accounting/Runtime Health, and Diagnostics drill-down. No frontend framework
is selected by this plan, and the PWA should consume structured operator state
rather than reproduce Telegram messages in HTML.

The shared read model may expose upstream-defined capital/equity, free USDT,
material and dust exposure, `MAX_POSITIONS`, occupied and remaining capacity,
positions and age, performance windows, current BUY state, reconciliation, and
runtime/accounting health. This plan does not define accounting formulas.
Django must not independently reinterpret material position, dust, slot,
entry price, PnL, BUY blocker, cooldown, reconciliation, or accounting-health
semantics. Existing Django projections/read models should be reused only where
their semantics match the upstream contract.

### Position Status / Sell Explainability

The PWA roadmap includes a compact, material-first Position Status view so an
operator can see what is happening with each effective position and why it
remains open. This extends the existing dashboard Exit Status surface and
future Positions/position-detail views; it is not a new trading strategy or a
second SellService.

The primary view should prioritize material positions that consume effective
BUY capacity, summarize dust separately, and keep forensic evidence in a row
expansion or detail view. A row may eventually show symbol, estimated USDT
value, unrealized PnL percentage, authoritative lot age, operator-facing
status class and label, canonical machine reason, validation/decision stage,
evidence timestamp and age, valuation price and price freshness,
material/dust classification, and reconciliation warning.

Status classes are presentation only and must be derived from bot evidence:
`NORMAL / WAITING`, `ACTION IN PROGRESS`, `WARNING / SAFETY BLOCK`, and
`ERROR / SELL BLOCKED`. Normal holds such as `take_profit_not_reached` and
`stop_loss_not_reached` must look healthy. A strategy-approved SELL blocked in
lifecycle, execution, accounting, or reconciliation must remain distinct from
a strategy HOLD. Unknown or new reasons fail safely to `Unknown / needs
review`, never silently to a normal hold.

The authoritative boundary is persisted bot evidence and the shared contract,
especially `bot.sell_decision_events`, `bot.event_log`, existing
position/accounting projections, reconciliation/health evidence, and the
semantics used by `/why_not_sell`. Django may translate canonical reasons into
operator labels, but must not reproduce SellService thresholds, stop-loss /
take-profit logic, partial-TP or generation lifecycle rules, balance
validation, or reconciliation decisions. Overlapping Telegram and PWA reasons
must retain consistent semantics.

#### Freshness and valuation contract

The future status projection must carry evidence timestamp and freshness, and
must expose `STALE` or `UNKNOWN` when evidence exceeds an agreed threshold or
its provenance is unavailable. Displayed price and PnL must include source and
update age (for example, `Price: 2585.74 · Updated: 42s ago`); a persisted
projection price must never be presented as current without a valid freshness
signal. The implementation must first establish whether the bot already
persists a suitable price/evidence source. Django must not add arbitrary
Binance calls to conceal a missing contract.

#### Data availability and future acceptance criteria

`DATA_AVAILABLE_NOW = PARTIAL`. Available now: open inventory from
`bot.position_lots`, display projections from `bot.portfolio`, material/dust
classification and capacity context where persisted healthcheck/read-model
data provides it, bounded persisted SELL diagnostics, reconciliation/drift
signals, and overlapping Telegram reason semantics. Missing or not yet unified:
an authoritative per-position status projection for every effective position,
stable evidence timestamps/freshness and price provenance, complete
validation/decision-stage coverage, authoritative lot-age semantics for every
row, and a canonical severity mapping for all lifecycle/execution/accounting
reasons. Resolve these in the bot/shared operator read model, not by duplicating
Django schema or strategy logic.

Future implementation is accepted only when every material position has a
status or explicit `UNKNOWN`/`STALE` state; normal TP/SL waits are healthy;
SELL blocks differ from HOLDs; material drift differs from harmless dust; dust
does not dominate the default view; evidence and price/PnL freshness are
visible; Django remains read-only; overlapping Telegram/PWA reasons agree;
unknown reasons require review; and mapping/projection tests run without
Binance network access.

No new schema is assumed. A small explicit read model may be considered only
after contract review proves existing evidence cannot compose the projection;
that would be separately planned implementation work.

### BUY status and reconciliation

The future dashboard must consume the structured state underlying the
redesigned `/buy_status`, never parse human-readable Telegram output. The
read model must preserve the distinction between the current global BUY
blocker and the latest candidate rejection reason. For example,
`MAX_POSITIONS = 15` with 15 occupied slots may mean global `CAPACITY_FULL`
while the latest candidate separately records
`loss_reentry_cooldown_active`.

Reconciliation is first-class UI state, not an inference from local capacity.
The UI should show upstream-produced Binance material count, open-lot
material count, occupied slots, and `CONSISTENT`/`MISMATCH` status. Django must
display the authoritative reconciliation result and must not invent a local
truth when sources disagree.

### Read-only V1 and security boundary

V1 must expose no BUY, SELL, manual order, arbitrary Binance API, accounting
repair, lot modification, reconciliation mutation, strategy or
`MAX_POSITIONS` change, bot lifecycle control, VPS administration, Binance
credential management, arbitrary SQL, generic ORM exposure, or generic
internal-service invocation. No placeholder mutation endpoints should be
added; any later mutation capability requires a separate architecture and
security review.

Passkeys/WebAuthn are the preferred authentication direction. Authentication
answers who the operator is; authorization answers what that identity may
access or do; application capability defines what Django can technically do.
Passkeys do not replace authorization or least privilege. The surface remains
sensitive because it may reveal account value, holdings, position sizes, PnL,
symbols, timing, BUY eligibility, cooldowns, bot health, and reconciliation
diagnostics.

The future design must require HTTPS, secure session handling, Secure and
HttpOnly cookies where appropriate, an explicit SameSite policy, CSRF where
applicable, abuse/rate limiting controls, security-event logging, and
authorization independent from authentication. Browser code must never
receive Binance API secrets; preferably Django has no Binance trading
credentials. Django Admin exposure must be separately reviewed.

### Data boundary, Telegram relationship, and delivery phases

Implementation must review whether operator state comes from existing Django
projections, explicit read-only database access, or an upstream API/read-model
boundary. This plan intentionally selects none. The chosen mechanism must
preserve least privilege, deterministic upstream contracts, no accidental
mutation, no credential propagation, and clear ownership of truth.

Telegram is not removed: it remains the asynchronous alert/pager channel for
events such as executed trades, material drift, unresolved recovery, unhealthy
bot state, and critical infrastructure issues. The PWA is the interactive
inspection cockpit. Primary views should emphasize capital, exposure,
positions, capacity, PnL, current blockers, reconciliation, and runtime
health; raw provenance and verbose reason chains belong in drill-downs.

Future delivery sequence:

1. Contract alignment: confirm the shared operator read model, `/buy_status`,
   reconciliation semantics, and reusable Django projections.
2. Security design: threat-model the surface; define authentication and
   authorization; evaluate Passkeys/WebAuthn; confirm no trading credentials;
   review sessions, abuse controls, least privilege, and Django Admin.
3. Read-only API/boundary: expose only explicit operator read models with
   authorization and no mutation endpoints.
4. PWA/operator UI: deliver responsive authenticated views and diagnostics.
5. Operational review: assess interactive inspection while retaining Telegram
   alerts.

This initiative depends on bot accounting/reconciliation correctness, then the
shared operator read model, Django security boundary, and read-only API. It
must follow active bot work on post-repair runtime/accounting health or
`/buy_status` reconciliation rather than duplicate it. It does not authorize
implementation, trading/accounting or strategy changes, Telegram removal,
browser-side Binance access, repair or lifecycle controls, deployment/schema
changes, or authentication-library selection without review.

## P2 Architecture / Tech Debt

1. Verify Docker files before relying on them for local development or deployment.
2. Continue the app split by moving bot-owned table mappings from `core` into a dedicated `bot_shared` app when that migration risk is explicitly planned.
3. Consider the remaining target app structure: `bot_shared`, `bot_control`, and `core`.
4. Keep dashboard read-model code in dashboard-specific modules.
5. Keep all bot-owned models `managed = False`.
6. Avoid migrations for bot-owned tables unless ownership intentionally changes.
7. Review N+1 query patterns.
8. Add pagination for manual correction lists.
9. Standardize template partials/components.
10. Add integration test coverage against a PostgreSQL-like schema if practical.
11. Add focused tests for manual correction list/detail pages.
12. Add or keep tests for operator guidance fallback as `Unclassified signal`.

## P2 Alerts / Notifications

1. Keep dashboard out of the critical alert relay path.
2. Implement alerting in the bot project first.
3. Display alert history in the dashboard only if the bot persists alert events.
4. Consider Telegram/Pushover alert state cards after bot-side implementation.

## P3 UX Improvements

1. Add clearer empty states.
2. Add stronger visual distinction between approximate exposure and audited financials.
3. Add inline help text for each dust reason.
4. Add an action checklist in the dust detail page.
5. Add breadcrumbs across dashboard and manual correction pages.
6. Improve mobile layout for operator usage.
7. Add export/download for reviewed dust signals if useful.

## Open Issues

- Existing Docker files appear older than the current project layout and may need validation before use.
- No Celery or Redis integration is currently present.
- No Django management commands are currently present.
- The dashboard relies on external bot-owned tables for production data.
- Some bot-owned models use `managed = False`; migrations must not be generated for those tables unless ownership intentionally changes.
- Performance KPIs are operational metrics only; fee normalization excludes non-USDT/unavailable conversions, PnL by day depends on linked trade operation timestamps, and manual corrections are split only when identifiable from operation metadata.
- Operational Trading KPIs v2 exclude identifiable manual/accounting-only corrections from trading-quality metrics, group missing strategy metadata as `unversioned`, and ignore missing timestamps for hold-time/churn calculations.
- The dashboard is ready as a safe operator UI for controlled production usage only if the bot-side backend/CLI and `bot.manual_corrections` table are deployed.
- Historical `dust_detections` rows remain visible after correction, so operator views should continue distinguishing active/latest signals from audit history.
- Dust review/ignore state suppresses paging only; detections remain persisted as audit history and do not mutate accounting state.
- Keep Django `docs/DATA_CONTRACT.md` synchronized from the bot project’s canonical contract rather than evolving it independently.
- Existing bot-side inventory tools to reference, not duplicate in Django:
  `src/scripts/analyze_symbol_inventory_gap.py`,
  `src/scripts/manual_correction.py`, and
  `src/scripts/sync_portfolio_from_api.py`.

Portfolio Status - Performance Label Cleanup

Status:
Completed in the Django Telegram formatter. `/portfolio_status` now separates
snapshot-backed 24h/7d/30d equity movement, current UTC realized closed trades,
and current open-position unrealized PnL into explicit `Performance`
subsections. The KPI registry now uses labels aligned to the current operator
surface instead of the previous context naming.

Potential future UX improvement:
- Add real historical per-symbol attribution for the snapshot-backed 24h
  equity delta only after the required bot-owned evidence is available.
