---
tags: [repository, testing]
---

# Contract conformance

How this repository's independent implementations of one protocol are held to it.

## Cross-language contract conformance

This repository's independent implementations of one protocol are held to
[`conformance-tests.md`](../engineering/conformance-tests.md).

**Current example:** the api family's bearer gate — the Python
`arkhai-api-gate` (reference implementation) and the API-credits
TypeScript and Rust middlewares — all replay
`domains/api/gate-ports/conformance/session.json` — one recorded
session of requests against the gate, with each step asserting the
allow/deny decision, the deny body's machine-readable error code,
whether a `purchase` pointer is present, the `balance` the body must
carry or that it must carry none (`expect.balance`), and call counts against the
stateful collaborators the step is meant to exercise (cache-hit
skipping, zero-calls-on-known-exhaustion). See
`domains/api/gate-ports/conformance/README.md` for what each step
field asserts, and the runners at
`domains/api/gate/tests/conformance_runner.py`,
`domains/api/gate-ports/typescript/test/conformanceRunner.ts`,
and `domains/api/gate-ports/rust/tests/conformance.rs`.

A second trace, `domains/api/gate-ports/conformance/metered.json`, pins the gate's
metered operations, reserve and settle: a bound held and settled for less, a bound
refused stating what is available, a lost or in-progress settle sent again under its
request identity, a settle with other usage refused, and a hold left to lapse. Only
the Python gate offers those operations, so only it replays the trace
(`run_metered_session` in the Python runner, driven by
`domains/api/gate/tests/test_metered_conformance.py`). The operations have a trace of
their own because every implementation replays `session.json` whole: a metered step
added there fails each gate that does not offer it. A gate that comes to offer them
replays both.
