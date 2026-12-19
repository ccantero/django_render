# Observability and Documentation Governance Skill

## When To Use

Use this skill when a task touches logs, CLI output, Telegram messages, alerts, healthcheck payloads, operator reports, KPIs, analytics or dashboard read models, documentation versioning, changelog entries, shared data contracts, or database schema and DER artifacts.

Read AGENTS.md first.

## Pointers

- Logging context and secret rules: AGENTS.md, Logging Governance
- KPI Registry update rule: AGENTS.md, Global Rules
- Contract, schema, and documentation impact: AGENTS.md, Documentation Governance, Versioning Policy, Changelog Policy, and DER and Schema Snapshot Policy
- When this skill is required: AGENTS.md, Skill Routing

## Required runtime-event context

Runtime events must record:

- app version
- schema version
- data-contract version
- docs version
- strategy version, for trading work
- run ID

## Rules Kept Only Here

These rules are not stated in AGENTS.md.

### KPI Registry review checklist

When reviewing `docs/KPI_REGISTRY.md`:

- review canonical name
- review category: KPI, Diagnostic, Helper, Alias, Deprecated, or Planned
- review status: implemented, partial, planned, alias, deprecated, or experimental
- review formula
- review source of truth
- review current producer
- review current consumers
- review units
- review null/unavailable behavior
- review do-not-confuse-with guidance
- do not create KPI or diagnostic output ad-hoc without registry review
- if a metric resembles another metric, document the alias/canonical relationship or justify the semantic difference

### KPI Registry synchronization

- verify the paired dashboard registry copy identified by `DASHBOARD_KPI_REGISTRY` when available and when KPI semantics changed
- record an explicit follow-up when the dashboard copy is not available
- do not move KPI definitions into a database table unless runtime rendering/configuration, editable UI, feature flags, or dynamic definition audit requirements exist
