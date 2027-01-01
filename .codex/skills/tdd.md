# TDD Skill

## When To Use

Use this skill in the Implementer phase when application behavior, a public interface, settings, data handling, or operator output changes, and in the Tester phase when that behavior is validated.

Read AGENTS.md first.

## Pointers

- TDD order and the documentation-only exception: AGENTS.md, Implementer Enforcement
- Tester duties and failure conditions: AGENTS.md, Tester Enforcement
- Logging and operator-output checks: AGENTS.md, Logging Governance and Tester Enforcement

## Operator-output checkpoint

When operator-facing CLI or report output fields change, add a field-level test. If that test cannot be written, record an explicit justification.
