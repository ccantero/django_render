---
doc_id: workflow-evidence
doc_version: 1.0.8
schema_version: unknown
runtime_min_version: unknown
last_verified_at: 2026-12-04
source_repo: django_render
---

# Workflow evidence — deduplicate agent docs (2026-12-04)

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: docs_only
planner: problem: agent docs repeat AGENTS.md and DATA_CONTRACT rules; scope: remove inactive legacy subagent prompts, shrink the four skills to pointers plus observability rules that exist only there, replace README Critical Rules and ARCHITECTURE Source of Truth Rules with DATA_CONTRACT pointers, replace DATA_CONTRACT section 16 with Follow AGENTS.md, bump touched doc_version and last_verified_at; out of scope: AGENTS.md, .codex/hooks, .codex/lib, .gitignore, CHANGELOG, PLAN history, IMPLEMENTATION_WORK, security audit, KPI rows, application code, binancebot, merge, deploy; components: README, ARCHITECTURE, DATA_CONTRACT section 16, four skills, legacy subagent README; contract impact: prompt text only, no bot-owned table semantics; logging impact: none; versioning: README 1.1.56, ARCHITECTURE 1.1.39, DATA_CONTRACT 1.0.66, evidence 1.0.8, last_verified_at 2026-12-04, VERSION stays 3.2.1; schema/DER: none; test strategy: full pytest because no behavior change and no new test; risks: a hook or AGENTS.md sentence still describes the removed archive and was left unchanged
implementation: application behavior did not change and no new behavior test was created; legacy prompt files removed and README says the archive was removed as inactive; skills point at AGENTS.md; observability_governance.md keeps the KPI review checklist and DASHBOARD_KPI_REGISTRY rules
tests_created: no new behavior test because application behavior did not change
failing_test_proof: application behavior did not change; no failing behavior test was created
tests_executed: DJANGO_SKIP_ENV_FILE=1 .venv/bin/pytest -q: 561 passed, 3 skipped, 0 failed, 61 subtests passed in 68.42s
pending_issues: paired ccantero/binancebot DATA_CONTRACT.md was not updated; AGENTS.md and .codex/hooks/README.md still describe the legacy archive and were not edited; live database was not used; disposable PostgreSQL harness was not run; CI not yet observed
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md, docs/db not applicable
docs_updated: README.md 1.1.56, docs/ARCHITECTURE.md 1.1.39, docs/DATA_CONTRACT.md 1.0.66, .codex/skills/planning.md, .codex/skills/tdd.md, .codex/skills/documentation.md, .codex/skills/observability_governance.md, .codex/legacy/subagents/README.md, .codex/workflow-evidence.md 1.0.8; last_verified_at 2026-12-04; PLAN, PROJECT_STATE, DESIGN, CHANGELOG, and KPI_REGISTRY reviewed, no update
changelog: not_applicable: task brief forbids rewriting docs/CHANGELOG.md; section 16 prompt replacement does not change bot-owned table semantics, operator behavior, or schema
schema_der: not_applicable: no schema, migration, or DER change
data_contract_sync: follow_up: paired ccantero/binancebot DATA_CONTRACT.md was not updated because this task must not touch that repository; only section 16 prompt text changed and bot-owned table semantics did not
logging_observability: reviewed, no runtime logging change
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
kpi_registry_notes: reviewed, no update needed; no KPI row, formula, source, status, or operator output changed
protected_infrastructure: no changes to AGENTS.md or .codex/hooks, .codex/lib, .codex/templates
governance_validation: bash .codex/hooks/docs-sync.sh staged passed with 1 warning that DASHBOARD_DATA_CONTRACT is not set; bash .codex/hooks/pre-commit.sh passed with 0 warnings; bash .codex/hooks/self-check.sh passed
final_report: planner recorded above; no behavior test; docs-only dedup; full suite 561 passed, 3 skipped, 0 failed, 61 subtests passed; CHANGELOG deferred by the task brief; logging unchanged; schema and DER unchanged; pending paired contract copy, untouched archive sentences, live database, disposable PostgreSQL, and CI

# Workflow evidence — Valores usados single line (2026-11-28)

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: behavior
planner: problem: Valores usados rows put the name, quote, date, and source in one flex row, so a narrow screen splits the quote from its dollar sign; owner decision is one line per rate, name left and value right, with no date and no provider name; scope: uvaform.html Valores usados markup, calculator.css, removal of those display fields from UVAFormView context, service worker cache calculadora-uva-v4, VERSION 3.2.1, matching tests and docs; out of scope: formulas, formatting helper output, fail-safe quote rules, rate updaters, models, migrations, dependencies, docs/DATA_CONTRACT.md, binancebot, merge and deploy; components: uvaform.html, calculator.css, currencyconverter/views.py context and cache string, currencyconverter/tests.py, tests/test_deploy_version.py, VERSION; contract impact: none; logging impact: none; versioning: VERSION 3.2.0 to 3.2.1, touched doc_version patches, last_verified_at 2026-11-28; schema/DER: none; test strategy: failing assertions for absent date and source, single-line nowrap value, cache v4, and VERSION 3.2.1, then the full suite; risks: a real iPhone at 320-430px was not opened here, and the cache rename drops the previous PWA cache on activate
implementation: each Valores usados row is a flex line matching Deuda total, with white-space nowrap and flex-shrink 0 on the value; the template renders uva_rate.value, official_rate.value, and blue_rate.value only; _rate_presentation no longer returns date or source; RATE_SOURCES and _buenos_aires_date are removed; usable quotes stay cuota times UVA and saldo times UVA divided by the quote; a missing or non-positive quote stays no disponible and HTTP 200; cache name is calculadora-uva-v4
tests_created: currencyconverter/tests.py asserts the Valores usados region has no Banco Ciudad, no dolarapi.com, and no DD/MM/YYYY, including missing and non-positive rates, and test_valores_usados_rows_are_single_line_with_nowrap_value asserts one name and one value per row plus white-space nowrap and the Deuda total flex properties; tests/test_deploy_version.py expects VERSION 3.2.1 and calculadora-uva-v4
failing_test_proof: DJANGO_SKIP_ENV_FILE=1 .venv/bin/pytest currencyconverter/tests.py::PublicTestViews tests/test_deploy_version.py::AppVersionSourceTests::test_version_file_is_core_semver tests/test_deploy_version.py::DeployVersionHttpTests::test_service_worker_refreshes_navigation_html_and_skips_version -q before the fix: 14 failed, 22 passed. Failures were Banco Ciudad, dolarapi.com, and dates still inside Valores usados, the missing nowrap rule, cache calculadora-uva-v3, and VERSION 3.2.0. After the fix the same command passed 30 tests and 6 subtests.
tests_executed: DJANGO_SKIP_ENV_FILE=1 .venv/bin/pytest -q: 561 passed, 3 skipped, 0 failed, 61 subtests passed in 68.68s
pending_issues: iPhone visual check at 320-430px in light mode, dark mode, and the installed calculator PWA is NEEDS_RUNTIME_VERIFICATION; CI and Codex review were not run; production quotes were not read; no migration
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md, docs/db not applicable
docs_updated: README.md 1.1.55, PLAN.md 1.1.38, docs/PROJECT_STATE.md 1.1.59, docs/ARCHITECTURE.md 1.1.38, docs/DESIGN.md 1.1.49, docs/CHANGELOG.md 1.1.73, .codex/workflow-evidence.md 1.0.7, VERSION 3.2.1; last_verified_at 2026-11-28; DATA_CONTRACT and KPI_REGISTRY reviewed, no update needed
changelog: updated
schema_der: not_applicable: no schema, migration, or DER change
data_contract_sync: not_applicable: docs/DATA_CONTRACT.md reviewed and bot-owned semantics were not changed
logging_observability: reviewed, no runtime logging change
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
kpi_registry_notes: reviewed, no update needed; no metric formula, source, status, or operator KPI output changed
protected_infrastructure: no changes to AGENTS.md or .codex/hooks, .codex/lib, .codex/templates
final_report: planner recorded above; failing proof 14 failed and 22 passed before the fix; code is the Valores usados markup, calculator.css, view-context date and source removal, cache v4, and VERSION 3.2.1; full suite 561 passed, 3 skipped, 0 failed, 61 subtests passed; docs and changelog updated; logging unchanged; schema and DER unchanged; pending iPhone, CI, and Codex review

# Workflow evidence — UVA calculator clarity and blue quote (2026-11-28)

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: behavior
planner: problem: the public UVA calculator mixes the installment and the debt, omits the blue quote date and source, formats amounts in en-US, and treats a missing rate as 1; scope: labels, one themed results card, es-AR display, Valores usados for UVA/oficial/blue, localStorage with cookie fallback, fail-safe for missing or non-positive quotes, scoped theme-color metas, service worker cache v3, VERSION 3.2.0; out of scope: formula changes when rates are usable, rate updaters, migrations, dependencies, global locale, debt in ARS, DATA_CONTRACT, binancebot, merge and deploy; components: UVA form, UVAFormView, uvaform.html, exchangerate_list.html theme-color, calculator.css, master.js, calculator tests, VERSION; contract impact: none; logging impact: none; versioning: VERSION 3.1.0 to 3.2.0, touched doc_version patches, last_verified_at 2026-11-28; schema/DER: none; test strategy: one failing test per listed case, then the full suite; risks: display rounding must follow the existing floatformat result, and a real-device light/dark/PWA check is not run here
implementation: usable quotes stay cuota*UVA and saldo*UVA/quote; a missing row or a quote that is not greater than zero renders no disponible and is not used as 1; one results card; es-AR $ and US$ display; Valores usados adds blue, Buenos Aires DD/MM/YYYY, and Banco Ciudad or dolarapi.com; localStorage key calculadora_uva_amounts with one cookie fallback; scoped theme-color metas; cache calculadora-uva-v3
tests_created: currencyconverter/tests.py covers formulas and es-AR HTML, blue/dates/sources, missing blue, blue quote 0 and negative, missing official, missing UVA, non-positive official and UVA, no invented date, no alert-success, inputmode, scoped theme-color, service worker v3, and localStorage plus cookie GET; tests/test_look_and_feel.py expects Monto cuota (UVA) and Monto deuda (UVA); tests/test_deploy_version.py expects VERSION 3.2.0 and calculadora-uva-v3
failing_test_proof: DJANGO_SKIP_ENV_FILE=1 .venv/bin/pytest currencyconverter/tests.py::PublicTestViews tests/test_look_and_feel.py::AboutAndCalculatorTests::test_calculator_form_shows_spanish_amount_labels tests/test_deploy_version.py::AppVersionSourceTests::test_version_file_is_core_semver tests/test_deploy_version.py::DeployVersionHttpTests::test_service_worker_refreshes_navigation_html_and_skips_version -q before the fix: 20 failed, 16 passed. Failures were the old labels, en-US amounts, alert-success, missing blue/date/source, unscoped theme-color, cache v2, VERSION 3.1.0, absent localStorage helpers, and ZeroDivisionError at currencyconverter/views.py for a zero official or blue quote.
tests_executed: DJANGO_SKIP_ENV_FILE=1 .venv/bin/pytest -q: 560 passed, 3 skipped, 0 failed, 61 subtests passed in 71.07s
pending_issues: iPhone visual check in light mode, dark mode, and the installed calculator PWA = NEEDS_RUNTIME_VERIFICATION; production rate values were not read; CI and Codex review were not run; no migration
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: README.md 1.1.54, PLAN.md 1.1.37, docs/PROJECT_STATE.md 1.1.58, docs/ARCHITECTURE.md 1.1.37, docs/DESIGN.md 1.1.48, docs/CHANGELOG.md 1.1.72, VERSION 3.2.0; last_verified_at 2026-11-28; DATA_CONTRACT and KPI_REGISTRY reviewed, no update needed
changelog: updated
schema_der: not_applicable: no schema, migration, or DER change
data_contract_sync: not_applicable: docs/DATA_CONTRACT.md reviewed and bot-owned semantics were not changed
logging_observability: reviewed, no runtime logging change
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
kpi_registry_notes: reviewed, no update needed; no metric formula, source, status, or operator KPI output changed
protected_infrastructure: no changes to AGENTS.md or .codex/hooks, .codex/lib, .codex/templates

# Workflow evidence — site and PWA look and feel (2026-11-28)

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: behavior
planner: problem: shared pages are hard to read because body text is white, several surfaces are fixed light or missing an explicit text color, the navbar cannot collapse, three dashboard pages miss the card rule, about me nests a second document, and the calculator manifest background is white; scope: theme variables with dark default and light override, base language/charset/color-scheme/theme-color and a vanilla navbar toggler, passkey and Galeno surfaces, dashboard card wrapper, about-me document, UVA label wording, manifest colors, VERSION 3.1.0; out of scope: Bootstrap upgrade, new CDN or libraries, migrations, login fields, CSRF, passkey data-*-url hooks, #control-seguro, data-bot-control-* attributes, bot_control.js, PDF output, calculator standalone navbar hiding, binancebot; components: master.css, navbar.js, base.html, passkeys.css, form.css, aboutme.html, UVA form, pwa_manifest, churn/exit-status/operational-kpis templates; contract impact: none; logging impact: none; versioning: VERSION 3.0.0 to 3.1.0, touched doc_version patches, last_verified_at 2026-11-28; schema/DER: none; test strategy: one failing test per new acceptance case, then the full suite; risks: contrast on pages that keep their own light card styles, and real-device light/dark/PWA appearance
implementation: CSS variables on :root with a prefers-color-scheme light override; base.html lang, charset, color-scheme, theme-color metas, navbar toggler, and navbar.js; no-js keeps the menu visible; passkey login card and settings page set color var(--text) on theme surfaces; Galeno form.css uses the theme variables; three dashboard templates add dashboard-page; about me drops the nested document, Bootstrap 4.0.0, and jQuery; UVA labels are Monto cuota and Monto deuda; manifest background_color #000000 and theme_color #343a40
tests_created: tests/test_look_and_feel.py covers base shell, master.css variables, passkey colors, Galeno variables, about me, calculator labels, manifest colors, and the three dashboard card pages; tests/test_deploy_version.py expects VERSION 3.1.0; tests/test_static_sources.py expects core/js/navbar.js
failing_test_proof: DJANGO_SKIP_ENV_FILE=1 .venv/bin/pytest tests/test_look_and_feel.py tests/test_deploy_version.py::AppVersionSourceTests::test_version_file_is_core_semver tests/test_static_sources.py::StaticSourceLayoutTests::test_project_source_assets_remain_discoverable -q before the fix: 10 failed. About me rendered two html documents, the calculator showed Amount cuota, master.css had no light-scheme variables, the passkey card had no var(--text) color, base.html had no lang=es, the manifest background was #ffffff, VERSION was 3.0.0, and navbar.js was missing. The dashboard card assertion failed because .dashboard-page .card still used #fff and #212529.
tests_executed: DJANGO_SKIP_ENV_FILE=1 .venv/bin/pytest -q: 548 passed, 3 skipped, 0 failed, 55 subtests passed in 66.70s
pending_issues: manual iPhone check in light mode, dark mode, and the installed calculator PWA = NEEDS_RUNTIME_VERIFICATION; operations console, analytics, and dust pages keep their existing inline light card colors; the calculator template still has its own unscoped theme-color meta; no migration
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: README.md 1.1.53, PLAN.md 1.1.36, docs/PROJECT_STATE.md 1.1.57, docs/ARCHITECTURE.md 1.1.36, docs/DESIGN.md 1.1.47, docs/CHANGELOG.md 1.1.71, VERSION 3.1.0; last_verified_at 2026-11-28; DATA_CONTRACT and KPI_REGISTRY reviewed, no update needed
changelog: updated
schema_der: not_applicable: no schema, migration, or DER change
data_contract_sync: not_applicable: docs/DATA_CONTRACT.md reviewed and bot-owned semantics were not changed
logging_observability: reviewed, no runtime logging change
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
kpi_registry_notes: reviewed, no update needed; no metric formula, source, status, or operator KPI output changed
protected_infrastructure: no changes to AGENTS.md or .codex/hooks, .codex/lib, .codex/templates

# Workflow evidence — ASCII DNI full match (2026-11-15)

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: behavior
planner: problem: DNI matching must use an ASCII full match and both forms must reject full-width and Arabic-Indic digits while keeping dotted ASCII values; password similarity already passes an unsaved user; scope: prescriptions form and tests; out of scope: VERSION, migrations, other findings; components: prescriptions/forms.py clean_dni; contract impact: none; logging impact: none; versioning: VERSION stays 3.0.0, changelog doc_version 1.1.69; schema/DER: none; test strategy: form tests for both Galeno forms plus the full suite; risks: rejecting only non-ASCII digits
implementation: clean_dni strips dots and requires re.fullmatch of ^[0-9]{7,8}$ with re.ASCII; no Unicode digit normalization
tests_created: GalenoDniCleanTests.test_both_forms_accept_ascii_dni_and_reject_unicode_digits; Arabic-Indic digits added to GalenoPublicGuardTests.test_bad_dni_values_return_400_and_no_pdf
failing_test_proof: the prior commit already rejected full-width digits with HTTP 200 before that fix; this commit locks the ASCII full match and adds the Arabic-Indic and both-form acceptance cases
tests_executed: DJANGO_SKIP_ENV_FILE=1 .venv/bin/pytest -q: 531 passed, 3 skipped, 0 failed, 55 subtests passed in 69.08s
pending_issues: effective rate-limit scope behind the proxy = NEEDS_RUNTIME_VERIFICATION; VERSION remains 3.0.0 pending the owner decision
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: docs/CHANGELOG.md 1.1.69; README, PLAN, PROJECT_STATE, ARCHITECTURE, and DESIGN already state the ASCII DNI rule; DATA_CONTRACT and KPI_REGISTRY reviewed, no update needed
changelog: updated
schema_der: not_applicable: no schema or migration change
data_contract_sync: not_applicable: docs/DATA_CONTRACT.md reviewed and bot-owned semantics were not changed
logging_observability: reviewed, no runtime logging change
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
protected_infrastructure: no changes to AGENTS.md or .codex/hooks, .codex/lib, .codex/templates

# Workflow evidence — password similarity and ASCII DNI (2026-11-15)

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: behavior
planner: problem: review found password similarity was skipped and DNI accepted non-ASCII digits; scope: pass an unsaved user into validate_password and require ASCII 7-8 digits after removing dots; out of scope: other findings, migrations, dependencies; components: profile serializer and prescriptions form; contract impact: none; logging impact: none; versioning: VERSION stays 3.0.0 because this completes the unreleased release, doc_version patches bumped; schema/DER: none; test strategy: failing tests then full pytest; risks: rejecting a previously accepted full-width DNI and a password that matches the submitted email
implementation: create validation builds an unsaved UserProfile from the submitted email and name; DNI uses an ASCII digit pattern
tests_created: ProfileApiPermissionTests.test_create_rejects_a_password_similar_to_the_submitted_email; GalenoPublicGuardTests.test_bad_dni_values_return_400_and_no_pdf now includes full-width digits
failing_test_proof: before the fix the similarity test returned HTTP 201 and the full-width DNI returned HTTP 200
tests_executed: DJANGO_SKIP_ENV_FILE=1 .venv/bin/pytest -q: 530 passed, 3 skipped, 0 failed, 55 subtests passed in 66.25s
pending_issues: effective rate-limit scope behind the proxy = NEEDS_RUNTIME_VERIFICATION
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: README.md 1.1.51, PLAN.md 1.1.34, docs/PROJECT_STATE.md 1.1.55, docs/ARCHITECTURE.md 1.1.34, docs/DESIGN.md 1.1.45, docs/CHANGELOG.md 1.1.68; VERSION remains 3.0.0; DATA_CONTRACT and KPI_REGISTRY reviewed, no update needed
changelog: updated
schema_der: not_applicable: no schema or migration change
data_contract_sync: not_applicable: docs/DATA_CONTRACT.md reviewed and bot-owned semantics were not changed
logging_observability: reviewed, no runtime logging change
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
protected_infrastructure: no changes to AGENTS.md or .codex/hooks, .codex/lib, .codex/templates

# Workflow evidence — tighten permissions on profile API and bot control (2026-11-15)

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: behavior
planner: problem: close anonymous profile API access, require staff or superuser for bot control and the named dust/correction actions, and protect public Galeno PDF posts; scope: W-01, W-02, W-03, R-01, W-06; out of scope: W-04, W-05, W-07 through W-10, R-02 through R-10, binancebot, new migrations, new dependencies; components: profile permissions and serializer, core bot control views, dashboard staff gate, prescriptions forms and views, passkey rate-limit window argument; contract impact: none for bot-owned tables; logging impact: no new logs and Galeno form values are not logged; versioning: VERSION 2.3.0 to 3.0.0, touched doc_version patches, last_verified_at 2026-11-15; schema/DER: none, PasskeyRateLimit reused; test strategy: failing acceptance tests first, then full pytest; risks: breaking non-staff bot-control clients, shared proxy address for the Galeno limit
implementation: deny anonymous profile access, staff-only create, password validators on create, own-profile writes, staff gate on bot stop/resume/status and dust POST and correction reads, Galeno 20 posts per 10 minutes on REMOTE_ADDR with scope galeno_pdf, DNI 7-8 digits after removing dots, max_length 500, content_disposition_header; optional window argument defaults to the existing 15-minute passkey window
tests_created: profile/tests.py ProfileApiPermissionTests; tests/test_operator_staff_access.py; tests/test_galeno_public_guards.py; existing bot-control and dust-review success tests updated for staff; Galeno POST view tests use the database
failing_test_proof: DJANGO_SKIP_ENV_FILE=1 .venv/bin/pytest profile/tests.py::ProfileApiPermissionTests tests/test_operator_staff_access.py tests/test_galeno_public_guards.py -q before the fix: 15 failed, 8 passed. Anonymous profile list returned 200, non-staff profile create returned 201, a common password returned 201, non-staff bot control returned 200, non-staff dust POST returned 302, a bad DNI returned 200, a dotted DNI stayed in the filename, the 21st Galeno POST returned 200, a missing REMOTE_ADDR returned 200, an oversized field used the layout error instead of the 500-character limit, and a non-staff correction read returned 200.
tests_executed: DJANGO_SKIP_ENV_FILE=1 .venv/bin/pytest -q: 529 passed, 3 skipped, 0 failed, 55 subtests passed in 64.90s
pending_issues: effective rate-limit scope behind the proxy = NEEDS_RUNTIME_VERIFICATION; passkey behavior unchanged because the new window argument defaults to 15 minutes and passkey call sites do not pass it; no migration; out-of-scope findings unchanged
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: README.md 1.1.50, PLAN.md 1.1.33, docs/PROJECT_STATE.md 1.1.54, docs/ARCHITECTURE.md 1.1.33, docs/DESIGN.md 1.1.44, docs/CHANGELOG.md 1.1.67, VERSION 3.0.0; last_verified_at 2026-11-15; DATA_CONTRACT and KPI_REGISTRY reviewed, no update needed
changelog: updated
schema_der: not_applicable: no schema, migration, or DER change; Galeno reuses PasskeyRateLimit
data_contract_sync: not_applicable: docs/DATA_CONTRACT.md reviewed and bot-owned semantics were not changed
logging_observability: reviewed, no runtime logging change; Galeno form values are not logged
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
protected_infrastructure: no changes to AGENTS.md or .codex/hooks, .codex/lib, .codex/templates

# Workflow evidence — Render/Django security audit (2026-10-31)

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: docs_only
planner: problem: record a sanitized read-only security audit of the Render/Django app and a status-and-size probe, with no fixes; scope: public-host GET/HEAD, full-history secret scanners, production-like check --deploy on local SQLite, pip-audit, audit report, read-only script and mocked tests; out of scope: fixes, rotation, binancebot, VPS content, DB grants document, GitHub issues, merge, deploy; components: docs/security/AUDIT_2026-11.md, scripts/security/check_exposure.py, tests/test_check_exposure.py, README, PLAN, PROJECT_STATE, CHANGELOG; contract impact: none; logging impact: no runtime log change, probe prints status and size only; versioning: patch touched core doc_version and last_verified_at 2026-10-31, audit doc 1.0.0, evidence 1.0.1, VERSION unchanged; schema/DER: none; test strategy: failing import test, then probe tests, then full pytest; risks: copying secrets into the report, guessing the platform hostname, loading a production database URL
implementation: application behavior did not change; added the read-only probe after tests failed on the missing file; no runtime dependency and no settings, view, model, or URL edit
tests_created: tests/test_check_exposure.py covers HTTP 200 as EXPOSURE, HTTP 404 as PASS, timeout and connection error as UNVERIFIED, HTTP 5xx as UNVERIFIED without a second attempt, response bodies never printed, and the redirect handler returning no follow-up request
failing_test_proof: DJANGO_SKIP_ENV_FILE=1 pytest tests/test_check_exposure.py before the script existed failed 6 tests with FileNotFoundError for scripts/security/check_exposure.py; after implementation the file passed
tests_executed: DJANGO_SKIP_ENV_FILE=1 /tmp/django-audit-venv/bin/pytest tests/test_check_exposure.py -q passed 6 before the redirect test was added and the full file is included in the suite; DJANGO_SKIP_ENV_FILE=1 /tmp/django-audit-venv/bin/pytest -q: 468 passed, 3 skipped, 207 warnings, 44 subtests passed in 55.53s; 206 warnings are the absent generated staticfiles directory and 1 is the existing DRF UnorderedObjectListWarning; 0 failed
pending_issues: no critical finding proven; high findings remain unfixed (public profile list, historical database URL); platform hostname, 2022 credential validity, production allowlist values, production diagnostics token configuration, production logs, and unauthenticated profile writes are NEEDS_RUNTIME_VERIFICATION; VPS section is empty; DB grants remain a separate review; unavailable equity fields remain in django_render issue 12
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md, docs/security/AUDIT_2026-11.md
docs_updated: README.md 1.1.43, PLAN.md 1.1.28, docs/PROJECT_STATE.md 1.1.46, docs/CHANGELOG.md 1.1.59, docs/security/AUDIT_2026-11.md 1.0.0, .codex/workflow-evidence.md 1.0.1; last_verified_at 2026-10-31; ARCHITECTURE, DESIGN, DATA_CONTRACT, and KPI_REGISTRY reviewed, no update needed
changelog: updated
schema_der: not_applicable: no schema or DER change
data_contract_sync: not_applicable: docs/DATA_CONTRACT.md reviewed, no semantic change
logging_observability: reviewed, no runtime logging change; the exposure script prints status and size only and does not print bodies or token values; production logs were not available
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
governance_validation: bash .codex/hooks/docs-sync.sh staged passed with 0 warnings; bash .codex/hooks/pre-commit.sh passed with 0 warnings
protected_infrastructure: no changes to AGENTS.md or .codex/hooks, .codex/lib, .codex/templates
production_actions: unauthenticated GET and HEAD only against the public hostname; no authenticated requests, no production database connection from Django, no rotation, no merge, no deploy

# Workflow evidence — Production stamp_build verification (2026-10-30)

task_mode: DOCUMENTATION
phases_completed: planner, implementer, tester, documentator
impact: docs_only
planner: problem: owner configured stamp_build and verified version/PWA output; scope: six documentation files only, preserve collectstatic and Telegram evidence and existing main requirements, remove out-of-scope additions from 9aff094/e327264; components: README, ARCHITECTURE, PLAN, PROJECT_STATE, CHANGELOG, workflow evidence; no code, tests, runtime configuration, VERSION, contract, logging, KPI, schema or DER impact; versioning: patch core doc_version and last_verified_at 2026-10-30, introduce previously absent evidence version header at 1.0.0, append corrective changelog entry; test strategy: verbatim evidence, historical evidence preservation, main comparison, diff checks, staged hooks, full pytest; steps: inspect docs and version code, update, validate, review, create one commit on existing branch; risk: treating historical build command as current or changing unrelated requirements
implementation: documentation only; application behavior did not change and no new behavior test was created; current command includes stamp_build, historical collectstatic evidence unchanged, historical pending stamp statements superseded by new changelog entry; no application or protected workflow edits
verification_source: owner-reported 2026-10-30 11:52 ART GET /version/ and matching PWA footer, recorded verbatim in all five core docs; no production request performed
checkout_provenance: e32726444d037b8b4e2d8c850e0378d918bcdef5 on cursor/verify-telegram-runtime-8955
pending_issues: unavailable equity fields remain tracked in django_render#12
tests_executed: DJANGO_SKIP_ENV_FILE=1 /tmp/django-docs-venv/bin/pytest -q: 461 passed, 3 PostgreSQL-only skipped, 207 warnings, 44 subtests passed in 41.40s; 206 warnings are absent generated staticfiles directory and one is existing DRF unordered pagination warning; verbatim new evidence and unchanged historical collectstatic evidence assertions passed; current pending-decision note absence verified; git diff --check passed
governance_validation: bash .codex/hooks/docs-sync.sh staged passed with 0 warnings; bash .codex/hooks/pre-commit.sh passed with 0 warnings
tests_created: no new behavior test because application behavior did not change
failing_test_proof: application behavior did not change; no failing behavior test was created
docs_reviewed: README.md, PLAN.md, docs/PROJECT_STATE.md, docs/ARCHITECTURE.md, docs/DATA_CONTRACT.md, docs/DESIGN.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: README.md 1.1.42, PLAN.md 1.1.27, docs/PROJECT_STATE.md 1.1.45, docs/ARCHITECTURE.md 1.1.26, docs/CHANGELOG.md 1.1.58; workflow evidence initial header 1.0.0; last_verified_at 2026-10-30; DESIGN, DATA_CONTRACT and KPI registry reviewed, no update needed
changelog: updated
schema_der: not_applicable: no schema or DER change
data_contract_sync: not_applicable: no contract change
logging_observability: reviewed, unchanged
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
production_actions: none; no merge, deploy or production modification

# Workflow evidence — Render readiness revalidation on current PR head (2026-10-30)

task_mode: DOCUMENTATION
impact: docs_only
planner: problem: requested base 395953a advanced to 9aff094, which already implements the requested readiness/command changes; scope: preserve existing docs and verbatim owner evidence, clarify deployment provenance, and add exactly one documentation-only commit to the existing branch; components: README, PLAN, PROJECT_STATE, CHANGELOG, workflow evidence; contract impact: none; logging/observability impact: none; versioning: increment touched doc_version patches, keep last_verified_at 2026-10-30, update changelog, leave VERSION unchanged; schema/DER impact: none; strategy: verify command/evidence text, timestamp code, diff, both staged hooks, full pytest; steps: inspect, clarify docs, validate, review docs, commit and publish with expected-head check; risks: confusing the b61f9fc deployment with the current PR head or successful boot with DB least privilege
implementation: documentation only; application behavior did not change and no new behavior test was created; preserved 9aff094 and all owner-provided evidence; no changes to tests, application code, configuration, VERSION, contracts, schema, hooks, or protected workflow infrastructure
checkout_provenance: cloned existing branch cursor/verify-telegram-runtime-8955 at 9aff094e5a073d24893e38d67f60150694adb0f6; its parent is requested base 395953af934ef327fb5e9a5c4216f540ab681a51
verification_source: owner-provided evidence already reproduced verbatim in PLAN.md, docs/PROJECT_STATE.md, and docs/CHANGELOG.md; no production request performed
pending_issues: unavailable equity fields tracked by django_render#12; stamp_build pending-decision wording below is historical and superseded by the latest entry
tests_created: no new behavior test because application behavior did not change
failing_test_proof: application behavior did not change; no failing behavior test was created
phases_completed: planner, implementer, tester, documentator
tests_executed: DJANGO_SKIP_ENV_FILE=1 /tmp/django-docs-venv/bin/pytest -q: 461 passed, 3 PostgreSQL-only skipped, 207 warnings, 44 subtests passed in 43.64s; 206 warnings report the absent generated staticfiles directory in this fresh checkout and one is the existing DRF UnorderedObjectListWarning; exact owner evidence/commands, stamp_build note, status separation, architecture/design alignment, and version-header assertions passed; git diff --check passed
governance_validation: bash .codex/hooks/docs-sync.sh staged passed with 0 warnings; bash .codex/hooks/pre-commit.sh passed with 0 warnings
docs_reviewed: README.md, PLAN.md, docs/PROJECT_STATE.md, docs/ARCHITECTURE.md, docs/DATA_CONTRACT.md, docs/DESIGN.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: README.md 1.1.40 to 1.1.41; PLAN.md 1.1.25 to 1.1.26; docs/PROJECT_STATE.md 1.1.43 to 1.1.44; docs/CHANGELOG.md 1.1.56 to 1.1.57; last_verified_at remains 2026-10-30; ARCHITECTURE.md already has exact production commands, DESIGN.md has no Build Command; DATA_CONTRACT.md and KPI_REGISTRY.md reviewed, no update needed; workflow evidence prepends this task and preserves history
changelog: updated
schema_der: not_applicable: no schema or DER change
data_contract_sync: not_applicable: no shared contract change
logging_observability: reviewed, unchanged; no runtime logging, diagnostics, or operator output changes
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
protected_infrastructure: no changes to AGENTS.md or .codex/hooks, .codex/lib, .codex/templates
production_actions: none; no production request, runtime configuration change, merge, or deploy

# Workflow evidence — Render command/boot readiness (2026-10-30)

task_mode: DOCUMENTATION
phases_completed: planner, implementer, tester, documentator
impact: docs_only
planner: reconcile documentation with owner-provided production commands, deploy log, and static HEAD evidence; scope limited to README, PLAN, PROJECT_STATE, ARCHITECTURE, CHANGELOG, and workflow evidence; no application, tests, runtime configuration, VERSION, contracts, logging, KPI, schema, DER, merge, or deploy change; bump doc_version patch and last_verified_at to 2026-10-30; validate exact evidence, command, links, headers, staged hooks, and full pytest; risk is confusing historical deployment evidence with current Render settings
implementation: documentation only; application behavior did not change and no new behavior test was created; removed proposed stamp_build command in favor of the owner's pending-decision note; inspected django_render/version.py, VERSION, and test settings before describing behavior
verification_source: owner-provided production evidence reproduced verbatim in PLAN.md, docs/PROJECT_STATE.md, and docs/CHANGELOG.md; no new production request was performed
checkout_provenance: local base b61f9fc5a468ee7433985edd9601bedd36248426; Git fetch failed because the configured proxy was unreachable; GitHub integration confirmed PR #13 head 395953af934ef327fb5e9a5c4216f540ab681a51 and its four documentation-only changed files, fetched at that exact SHA; reconstructed head tree dec66c60545fbcd89cd9fa5ad185d1ba3ec1b34a; validation uses that code plus the documentation edits; publication uses the exact remote head as the sole parent
tests_executed: .venv/bin/python -m pytest -q: 461 passed, 3 PostgreSQL-only skipped, 1 existing DRF UnorderedObjectListWarning, 44 subtests passed (39.27s); DJANGO_SKIP_ENV_FILE=1 .venv/bin/pytest -q also returned 461 passed, 3 skipped, 1 existing DRF warning, 44 subtests passed (39.43s); git diff --check passed; bash .codex/hooks/docs-sync.sh staged passed with 0 warnings; initial pre-commit found the new not_applicable failing_test_proof incompatible with historical behavior evidence in this cumulative file; the field now explicitly states no behavior change without that prefix, retaining all history; final bash .codex/hooks/docs-sync.sh staged and bash .codex/hooks/pre-commit.sh both passed with 0 warnings
pending_issues: unavailable equity fields remain tracked by ccantero/django_render#12; stamp_build pending-decision wording is historical and superseded by the latest entry
tests_created: no new behavior test was created because this is documentation only
failing_test_proof: application behavior did not change; no failing behavior test was created
docs_reviewed: README.md, PLAN.md, docs/PROJECT_STATE.md, docs/ARCHITECTURE.md, docs/DATA_CONTRACT.md, docs/DESIGN.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: README.md 1.1.39 to 1.1.40; PLAN.md 1.1.24 to 1.1.25; docs/PROJECT_STATE.md 1.1.42 to 1.1.43; docs/ARCHITECTURE.md 1.1.24 to 1.1.25; docs/CHANGELOG.md 1.1.55 to 1.1.56; all last_verified_at 2026-10-30; .codex/workflow-evidence.md updated; DESIGN.md has no Build Command and needs no update; DATA_CONTRACT.md and KPI_REGISTRY.md reviewed, no update needed
changelog: updated
schema_der: not_applicable: no schema or DER change
data_contract_sync: not_applicable: reviewed, no shared contract change
logging_observability: reviewed, no runtime logging, healthcheck payload, or operator output change
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
kpi_registry_notes: reviewed, no update needed; no metric formula, source, status, or output changed
protected_infrastructure: no changes to AGENTS.md or .codex/hooks, .codex/lib, .codex/templates
production_actions: none; no merge, deploy, or runtime configuration change

# Workflow evidence — Telegram portfolio command runtime verification (2026-10-29)

task_mode: DOCUMENTATION
phases_completed: planner, implementer, tester, documentator
impact: docs_only
tests_executed: /tmp/venv/bin/pytest -q returned 461 passed, 3 skipped, 44 subtests passed. No new behavior test was created. bash .codex/hooks/docs-sync.sh staged passed with 0 warnings. bash .codex/hooks/pre-commit.sh passed with 0 warnings.
pending_issues: https://github.com/ccantero/django_render/issues/12 stays open for unavailable equity 7d, equity 30d, and 24h equity drivers. Render command/boot readiness, including collectstatic, remained NEEDS_RUNTIME_VERIFICATION at that time.
tests_created: no new behavior test was created because this task only records an owner-reported documentation fact
failing_test_proof: application behavior did not change, so no failing behavior test was added; the existing suite passed after the documentation edit
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: PLAN.md 1.1.23 to 1.1.24, docs/PROJECT_STATE.md 1.1.41 to 1.1.42, docs/CHANGELOG.md 1.1.54 to 1.1.55. README.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/DATA_CONTRACT.md, and docs/KPI_REGISTRY.md were reviewed and left unchanged.
changelog: updated
schema_der: not_applicable: no schema or DER change
data_contract_sync: not_applicable: docs/DATA_CONTRACT.md was reviewed and not changed
logging_observability: no runtime logging, healthcheck payload, or operator command output changed
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
kpi_registry_notes: reviewed, no update needed; no metric formula, source, status, or operator output changed

# Workflow evidence — Position generation schema verification (2026-10-27)

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: contract
tests_executed: focused pytest core/test_telegram_position_modes.py 24 passed after test_mapping_is_unmanaged_read_only failed because symbol.null was true; full pytest 461 passed, 3 skipped, 44 subtests; manage.py check no issues; makemigrations --check --dry-run no changes; disposable PostgreSQL 16.15 database position_mode_scratch applied 17 bot SQL files with no failures and Django format_position_modes plus format_position_mode completed
pending_issues: production SELECT grant remains a deployment blocker. Operator must run SELECT has_table_privilege(current_user,'bot.position_generations','SELECT'), has_column_privilege(current_user,'bot.position_lots','generation_id','SELECT'); tracking issue https://github.com/ccantero/binancebot/issues/10. Existing position_lots and portfolio numeric fields stay max_digits 36 while bot SQL 012 uses NUMERIC(38,18). Diagnostics API active_generation payload left unavailable. Paired binancebot repository was not modified. No generated DER.
tests_created: extended test_mapping_is_unmanaged_read_only for phase and provenance choices, VARCHAR lengths, and NOT NULL columns from bot SQL 103 and 105
failing_test_proof: before the model edit, test_mapping_is_unmanaged_read_only failed with AssertionError True is not false on symbol.null
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: docs/DATA_CONTRACT.md 1.0.65, docs/PROJECT_STATE.md 1.1.41, docs/CHANGELOG.md 1.1.54. README.md, PLAN.md, DESIGN.md, ARCHITECTURE.md, and KPI_REGISTRY.md were reviewed and left unchanged because operator formulas and command wording did not change.
changelog: updated
schema_der: follow_up: unmanaged read-only mapping; scratch database was disposable and not a generated docs/db snapshot
data_contract_sync: follow_up: dashboard DATA_CONTRACT.md updated from the supplied SQL; ccantero/binancebot was not modified
logging_observability: unchanged. Generation read errors and failed chunk sends keep their existing fields.
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available

# Workflow evidence — Position mode review corrections (2026-10-27)

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: behavior, contract
tests_executed: focused pytest core/test_telegram_position_modes.py 24 passed after a red run (overlong line stayed one chunk, overlong /position_mode field was 4833 characters, /position_modes issued no lot query, detail still said Consistency); full pytest 461 passed, 3 skipped, 44 subtests; manage.py check no issues; makemigrations --check --dry-run no changes
pending_issues: DEPLOYMENT BLOCKER remains. ccantero/binancebot returned HTTP 404, so src/sql/103, 105, 106, and 108 were not read and were not applied to disposable Postgres. Docker is not installed. Production SELECT was not granted and was not queried. Operator must run SELECT has_table_privilege(current_user,'bot.position_generations','SELECT'), has_column_privilege(current_user,'bot.position_lots','generation_id','SELECT'); tracking issue https://github.com/ccantero/binancebot/issues/10. Diagnostics API active_generation payload left unavailable. Paired binancebot docs were not updated. No generated DER. AGENTS.md was not edited.
tests_created: core/test_telegram_position_modes.py adds overlong HTML line split, multi-chunk /position_mode with 40 CLOSED generations, mixed assigned and unassigned summary qualifier, and MATCH with closed or missing generation associations
failing_test_proof: before the fix, test_overlong_line_is_split_outside_entities_and_tags returned one chunk, test_position_mode_overlong_field_and_large_closed_history_is_split failed because a chunk was 4833 characters, test_summary_qualifies_mixed_assigned_and_unassigned_lots found 0 lot queries, and test_quantity_comparison_reports_bad_associations_when_totals_match still rendered Consistency MISMATCH
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: docs/DESIGN.md 1.1.36, docs/DATA_CONTRACT.md 1.0.64, docs/PROJECT_STATE.md 1.1.40, docs/ARCHITECTURE.md 1.1.24, docs/CHANGELOG.md 1.1.53, docs/KPI_REGISTRY.md 1.0.38. README.md and PLAN.md were reviewed and left unchanged because they do not describe chunk boundaries or the comparison label.
changelog: updated
schema_der: follow_up: no schema change and no bot SQL files were reachable, so docs/db snapshots were not generated
data_contract_sync: follow_up: dashboard DATA_CONTRACT.md updated; ccantero/binancebot was not readable and was not modified
logging_observability: no new log fields. Existing generation read errors and failed chunk sends keep stage, command, chat_id, and exception_class. Replies still omit SQL and secrets. app_version remains unknown on this path, matching other Telegram diagnostics.
kpi_registry_reviewed: yes
kpi_registry_updated: yes
kpi_registry_sync_checked: not-available

# Workflow evidence — Telegram position generation modes (2026-10-27)

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: behavior, contract, logging
tests_executed: focused pytest core/test_telegram_position_modes.py 20 passed after a red run (3 failed, 17 errors: PositionGeneration missing, commands unregistered, chunk send not logged); full pytest 457 passed, 3 skipped, 44 subtests; manage.py check no issues; makemigrations --check --dry-run no changes
pending_issues: SELECT grant on bot.position_generations is unverified and fails safe; diagnostics API active_generation payload left unavailable; paired binancebot DATA_CONTRACT and KPI registry were not updated because that repo is out of scope; no generated DER because no bot database was connected; AGENTS.md still says VERSION 2.0.0 and was not edited because it is protected workflow infrastructure
tests_created: core/test_telegram_position_modes.py covers HOLD, TRADING, mixed, inconsistent, unrecognized phase, CLOSED historical, unknown, generationless lots, quantity mismatch, invalid symbols, message split, DatabaseError, permission denied, authorization, stale and missing healthcheck, chunk send failure, and existing command regression
failing_test_proof: initial pytest of the new file failed before implementation with ImportError for PositionGeneration, AssertionError that /position_modes was not registered, unauthorized returning None, and no WARNING log for chunk delivery
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: README.md 1.1.39, PLAN.md 1.1.23, docs/PROJECT_STATE.md 1.1.39, docs/ARCHITECTURE.md 1.1.23, docs/DESIGN.md 1.1.35, docs/DATA_CONTRACT.md 1.0.63, docs/CHANGELOG.md 1.1.52, docs/KPI_REGISTRY.md 1.0.37
changelog: updated
schema_der: follow_up: unmanaged read-only mapping only; makemigrations --check clean; no live bot database, so docs/db snapshots were not generated
data_contract_sync: follow_up: dashboard DATA_CONTRACT.md documents the new read model; ccantero/binancebot was not modified
logging_observability: generation read failures log stage, command, chat_id, and exception_class via logger.exception; chunk delivery failure logs stage outbound_chunk, delivered false, and existing webhook context; replies omit SQL and secrets; app_version remains unknown on this path, matching other Telegram diagnostics
kpi_registry_reviewed: yes
kpi_registry_updated: yes
kpi_registry_sync_checked: not-available

# Follow-up merge resolution against 1b8b103 (2026-10-25)

phases_completed: planner, implementer, tester, documentator
impact: operations, docs_only
tests_executed: diagnostics 16 passed and 11 subtests; full suite 437 passed, 3 PostgreSQL-only skips and 44 subtests; Django check clean; Node 11 passed; conflict scan clean; original nine-file PR delta only
pending_issues: remote verification performed after publication and reported in PR description; no new behavioral regression
planner: merge latest remote main into existing branch; reconcile docs and keep API/main behavior; no schema, DER, contract, logging or KPI impact; existing suites protect preservation; risk is losing adjacent documentation changes
tests_created: existing suites retained, no new behavior introduced
failing_test_proof: not needed for merge-only preservation; initial merge reported four documentation conflicts
docs_reviewed: README.md, PLAN.md, docs/PROJECT_STATE.md, docs/ARCHITECTURE.md, docs/DATA_CONTRACT.md, docs/DESIGN.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: README.md 1.1.38, ARCHITECTURE.md 1.1.22, PROJECT_STATE.md 1.1.38, CHANGELOG.md 1.1.51
changelog: updated
schema_der: not_applicable: no new schema changes
data_contract_sync: not_applicable: no shared contract changes
logging_observability: unchanged
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available

---

# Workflow evidence — PR #3 merge-conflict resolution (2026-10-25)

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: operations, docs_only
tests_executed: API pytest 16 passed and 11 subtests; full pytest 392 passed, 3 existing PostgreSQL-only skips and 44 subtests; manage.py check clean with synthetic local settings; Node Passkey tests 3 passed; pip check clean; conflict-marker scan and exact file-preservation comparison passed
pending_issues: no merge-resolution regression; deployment and Work Cloud connectivity verification remain separate; PostgreSQL concurrency tests not exercised by SQLite
planner: reconcile existing PR head 5626e6f with main 60bdcc6, preserving both behaviors; scope limited to conflicts and verification; no new dependencies, auth mechanisms, bot mutations, schema, contract, logging, or DER changes; update conflicting docs metadata/changelog; validate API, full suite, checks, and main preservation; risk is lost documentation or authentication/static setup during merge
implementation: merged main into existing feature/bot-operational-diagnostics-api; resolved five documentation/evidence conflicts using both contents; runtime API and API tests unchanged; no new application behavior introduced by resolution
tests_created: existing API regression suite and main test suites retained byte-for-byte; no new tests needed for merge-only preservation
failing_test_proof: no new behavior change; not a TDD implementation; initial git merge reported five content conflicts, resolved and validated with existing behavioral tests
docs_reviewed: README.md, PLAN.md, docs/PROJECT_STATE.md, docs/ARCHITECTURE.md, docs/DATA_CONTRACT.md, docs/DESIGN.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: README.md 1.1.34, docs/ARCHITECTURE.md 1.1.16, docs/PROJECT_STATE.md 1.1.32, docs/CHANGELOG.md 1.1.46; verification date 2026-10-25
changelog: updated
data_contract_sync: not_applicable: no shared contract change; retained pre-existing paired-document follow-up in API changelog
logging_observability: unchanged; existing sources, freshness, no-store and Bearer semantics retained
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
kpi_registry_notes: reviewed, no update needed; no metric formula, source or meaning changed
schema_der: not_applicable: no new schema or migration change; main migrations retained unchanged
governance_validation: docs-sync against origin/main passed with zero warnings; pre-commit on detached main worktree with the exact nine-file PR delta passed with zero warnings (inherited main protected files excluded from task delta)
protected_infrastructure: no resolution edits; AGENTS.md and protected hook/lib/template files match main byte-for-byte
warnings: local untracked staticfiles directory absent; existing unordered UserProfile pagination warning
production_actions: none

---

# Historical workflow evidence — Diagnostics API PR #3

phases_completed: planner, implementer, tester, documentator
impact: behavior, contract, operations
tests_executed: .venv/bin/pytest dashboard/test_bot_diagnostics_api.py -q --disable-warnings (16 passed, 11 subtests); .venv/bin/pytest -q --disable-warnings --create-db (344 passed, 44 subtests); base 82e32fd same full-suite command (328 passed, 33 subtests); CC_DEBUG=True with disposable local settings .venv/bin/python manage.py check; git diff --check
pending_issues: PostgreSQL execution unavailable in runner; ChatGPT Work Cloud access unverified; no application-level rate limiter; paired bot DATA_CONTRACT and KPI_REGISTRY copies are behind current bot main and follow-up is recorded

tests_created: API regression cases cover recent/stale/missing/malformed Spot observations; fresh/stale/absent/partial capacity; unsynchronized sources; malformed/missing auth and no-query rejection; write methods
failing_test_proof: Initial focused run failed on the intended missing response fields (observed_spot_quantity, observation_recency, consistency); one new test fixture initially returned the expected 404 because it supplied no inventory evidence and was corrected before final test runs.
docs_reviewed: README.md, PLAN.md, docs/PROJECT_STATE.md, docs/ARCHITECTURE.md, docs/DATA_CONTRACT.md, docs/DESIGN.md, docs/CHANGELOG.md, docs/KPI_REGISTRY.md
docs_updated: README.md, docs/ARCHITECTURE.md, docs/PROJECT_STATE.md, docs/CHANGELOG.md
changelog: updated
data_contract_sync: not_applicable: no bot-owned table, column, or shared database contract changed; paired source copy lag recorded as a follow-up
logging_observability: reviewed; response semantics changed, no runtime logging or KPI formula changed
kpi_registry_reviewed: yes
kpi_registry_updated: not-needed
kpi_registry_sync_checked: no
kpi_registry_notes: No KPI definition or formula changed. Current bot main header 1.0.48 differs from dashboard copy 1.0.36; follow-up recorded in changelog.
schema_der: not_applicable: no schema change; disposable PostgreSQL execution was unavailable and no generated schema claim is made

---

# Workflow evidence — Secure Passkeys

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
planner_artifacts_read: AGENTS.md, README.md, PLAN.md, docs/ARCHITECTURE.md, docs/DESIGN.md, docs/PROJECT_STATE.md, docs/DATA_CONTRACT.md, docs/CHANGELOG.md, .codex/skills/planning.md, .codex/skills/tdd.md, .codex/skills/documentation.md
baseline: `.venv/bin/pytest -q` — 328 passed, 33 subtests.
tdd_red: Review-fix tests first failed because dedicated step-up URL names were missing (3 expected NoReverseMatch failures, 17 tests passed before maxfail); added coverage for existing-key proof, identity/session preservation, cross-user credentials, replay/expiry, first-key bootstrap, stale-session proof consumption, CSRF/authentication, and fail-closed rate limiting.
implementation: Added dedicated current-user WebAuthn enrollment step-up endpoints; no login()/OTP login call and no identity/session-key change. Proofs and step-up challenge state are persisted, HMAC-keyed/bound, expired, and atomically consumed under row locks. Added profile migrations 0004/0005. Rate limiter row updates use select_for_update in a transaction; expiry cleanup runs at most once per worker per five minutes.
tests_executed: `pytest tests/test_passkey_auth.py` — 38 passed, 1 warning; `.venv/bin/pytest -q` — 366 passed, 1 warning, 33 subtests passed in 64.60s; Django check — no issues; `makemigrations --check --dry-run` — no changes; Python compileall passed; JavaScript `node --check` passed; `git diff --check` passed; `pip check` reported no broken requirements.
warning: DRF pagination emits UnorderedObjectListWarning for an unordered UserProfile queryset in the token-auth regression test.
security_review: Feature disabled by default; production exact HTTPS origin/RP validation; user verification; dedicated step-up separate from login; current-user credential association; database-enforced one-use challenge/proof consumption; 5-minute TTL; password plus passkey proof for subsequent keys; CSRF; DB-backed transactional HMAC rate limits; fail-closed enforcement; throttled best-effort cleanup; scoped revoke; inactive-user gate; Admin keeps Django checks.
dependency_audit: `pip-audit` unavailable (`python -m pip_audit`: no module). `pip check` passes but does not audit vulnerabilities; full transitive dependency audit remains a rollout gate.
manual_checks: Real Safari/iOS, desktop, Windows Hello, and hardware key verification not available in Work Cloud. Reverse-proxy header overwrite/direct-reachability boundary requires deployment verification.
production_actions: none; no production migrations, credentials, deployment, or external state touched.

## Disposable PostgreSQL passkey harness

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: behavior,docs_only,logging,operations
tests_executed: bash -n scripts/run_passkey_postgres_disposable_test.sh; Python py_compile for guarded settings; synthetic guarded DEBUG=False settings import; in-memory JUnit testsuite/testsuites parser fixtures; git diff --check
tests_created: no new runtime test created: the operator explicitly restricted this task to static validation and prohibited database test execution
failing_test_proof: unavailable: implementation occurred under the operator's explicit static-only restriction, so no failing runtime test was run
pending_issues: authorized operator must execute the harness to obtain PostgreSQL migration, concurrency, full-suite, security-check, version, warning, and cleanup results; docs/CHANGELOG.md is binary data and was not modified
docs_reviewed: README.md, PLAN.md, docs/DATA_CONTRACT.md, docs/PROJECT_STATE.md, docs/DESIGN.md, docs/ARCHITECTURE.md, docs/CHANGELOG.md (binary data confirmed with file)
docs_updated: README.md, IMPLEMENTATION_CODEX.md
changelog: not_applicable: docs/CHANGELOG.md is binary data in the existing working tree; the report records this blocker without altering the file
logging_observability: no application logging or operator diagnostics changed; the disposable harness emits only non-secret lifecycle and verification status markers
kpi_registry_reviewed: not-needed
kpi_registry_updated: not-needed
kpi_registry_sync_checked: not-available
kpi_registry_rationale: dashboard/dust_read_model.py change only preserves PostgreSQL transaction usability after an already-handled bot read failure; it adds no KPI, metric, formula, source of truth, dashboard output, or operator diagnostic.

## Pre-merge isolated validation follow-up

task_mode: STANDARD
phases_completed: planner, implementer, tester, documentator
impact: docs_only plus PostgreSQL test coverage; no production application behavior changed
planner: reviewed README, PLAN, PROJECT_STATE, ARCHITECTURE, DATA_CONTRACT, CHANGELOG, AGENTS, and planning/TDD/documentation workflow; isolated DB and production state explicitly excluded
implementation: added guarded loopback-only `django_render.postgres_test_settings`, PostgreSQL-only threaded tests for proof/challenge/rate-limit concurrency, and a local Safari/iPhone HTTPS runbook
tester: `pip-audit -r requirements.txt --desc` — no known vulnerabilities; local environment audit clean after pip 25.0.1 → 26.2.1; `pytest -q` — 366 passed, 3 PostgreSQL-only skips, 1 existing DRF warning, 33 subtests; disposable SQLite migrations all applied; migration drift check clean; `check --deploy` clean on base and PR
postgresql_blocker: PostgreSQL 16 package service setup was blocked by unavailable setgroups/setuid; `runuser` failed and `initdb` refuses root. No remote DB used. PostgreSQL migration, full suite, and concurrency execution remain unverified.
documentation: README, CHANGELOG, and IMPLEMENTATION_WORK updated; architecture, design, plan, project state, and bot data contract unchanged because no runtime behavior/schema changed in this follow-up
production_actions: none
