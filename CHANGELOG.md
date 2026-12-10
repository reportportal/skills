# Changelog

## Unreleased

### Added
- Plugin and marketplace manifests for Claude Code and Codex, both named `reportportal`.
- Reporter requirement catalog (`catalog/`, version 0.4.0): 75 requirements in 15 areas, with level, class, applicability, evidence and known divergences; rendered into the reporter skills by `scripts/render_catalog.py`.
- `rp-reporter-audit`: read-only conformance audit of an agent, client or CLI, with a report schema and a checker (`scripts/check_report.py`, tested in `tests/`).
- `rp-reporter-build` (draft): the catalog as the contract for new reporters.
- Apache-2.0 license, `AGENTS.md`, `CODEOWNERS`.

### Existing
- `rp-tms-test-case-authoring`, `rp-tms-test-planning`, `rp-tms-manual-execution`, `rp-tms-library-audit`.
