---
name: rp-reporter-build
description: >-
  Draft. Provides the ReportPortal reporter requirement catalog (launch
  lifecycle, item tree, test identity, retries, logs and attachments, server
  limits, HTTP behaviour, shutdown, usage statistics) as the contract for
  writing a new ReportPortal agent, client library or CLI for a language or
  test framework. Use when the user starts a new ReportPortal reporter or
  ports one to another framework and wants to know which behaviour it must
  implement.
compatibility: >-
  Works on any language. Needs no ReportPortal server.
---

# Building a ReportPortal reporter

**Status: draft.** This skill currently provides the requirement catalog only;
the build workflow, recipes and showcase suite come next.

The contract is [references/requirements.md](references/requirements.md).
Implement every MUST that applies to the kind of reporter you are building
(`client`, `cli` or `agent`) and to the capabilities of the framework. Treat
`proposed` requirements as the intended convention and mention to the user
where you deviate. The server behaviour behind the requirements (limits,
error codes, what each version stores or drops) is in
[references/facts.md](references/facts.md).

Before finishing, audit the result with `rp-reporter-audit`.
