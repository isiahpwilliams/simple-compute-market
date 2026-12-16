# Middleware conformance fixtures

`session.json` is the shared behavioral contract for the API-credits
gating middleware. All three implementations reproduce this recorded
session exactly: Python (the api family's gate, `domains/api/gate`, the
reference, which also gates the e2e sample service), TypeScript
(`../typescript`), and Rust
(`../rust`). Keeping the trace in data (not in each language's test
code) is what makes "identical behavior across three languages" a
checkable claim rather than a hope.

`metered.json` is the contract for a gate's metered operations, reserve and
settle, which only the Python gate offers and replays. `session.json`
carries no metered step, so a gate without them still replays it whole.

## What a step asserts

Each step feeds one request's `Authorization` header to the gate and
checks:

- `expect.allowed` / `expect.status` — the gate's decision (allow → the
  request reaches the app; otherwise the deny status).
- `expect.error` — the machine-readable code in the deny body
  (`missing_api_key`, `invalid_api_key`, `key_revoked`,
  `insufficient_credits`). Clients dispatch on this, not the status.
- `expect.purchase` — whether the deny body carries the `purchase`
  pointer (present on exhaustion/revocation so a client can re-enter the
  buy loop; absent on missing/invalid-key denials, which are not a
  credit problem).
- `expect.balance` — the deny body's `balance`, where a step states it: a
  whole number the body must carry, the balance the service's refusal of
  that request's charge carried, or `null` for a body that must carry
  none — a refusal the gate made without calling the service, as for a key
  already known to be exhausted, or one whose service refusal stated no
  amount the api family writes. A runner tells an absent `expect.balance` from a stated
  `null` and checks every stated one, so a gate that drops the balance, or
  invents one, fails the step.
- `verify_calls` / `consume_calls` — how many calls to the tokens
  service this single step triggered. These pin the two stateful
  behaviors: a repeat of a verified secret skips `verify` (the short-TTL
  cache), while another secret under the same key id is verified and, if
  refused, leaves the cached one in place; and a key already
  known-exhausted denies with **zero** consume calls.
- `verified_secrets` — the exact secrets, in order, the step sent to
  `verify`. A harness records the `secret` of every verify request body
  and compares, so a gate that verifies a different secret than the one
  presented — the cached one, say — fails the step.

### A metered step

Each step of `metered.json` names its `action` and the step's
`request_id`, the request's identity on its key:

- `reserve` presents the step's `Authorization` to the gate's verify and
  reserves the step's `bound` on the verified key. `expect.allowed`,
  `expect.status`, `expect.error` and `expect.purchase` are asserted as a
  session step's are, an admitted reserve standing as allowed with status
  200, and `expect.balance`, `expect.available`, `expect.required`,
  `expect.held` and `expect.hold_seconds` as a session step's
  `expect.balance` is. An admitted reserve states the amount held, the
  key's balance, its free allowance after the hold and the hold's period,
  from which a composition derives its own deadline; a refusal for credit
  states the key's balance, its free allowance and what the bound
  requires.
- `settle` settles the step's `usage`, and `expect.result` names the
  fields the gate's result must carry: `ok`, and the settled `charge`,
  `debited`, `balance`, `position` and `duplicate`, or the refusal's
  `reason`.
- `release` forgets the step's reservation unsettled, for a request the
  composition did not serve; it sends nothing.

Each metered step also asserts:

- `verify_calls`, `reserve_calls` and `settle_calls` — the calls to the
  service the step triggered. A settle whose answer is lost is sent again,
  and so is one the service answers `409` with the `code`
  `request_in_progress` or `exact_retry_outcome_unknown`, the admission
  core's answer to a repeat whose first attempt is still running or ended
  unrecorded, which answers nothing of the settle; one never answered is
  sent `config.settle_attempts` times in all,
  `config.settle_retry_seconds` apart (0 in the trace); one the service
  refuses is not sent again.
- `sent` — the exact bodies, in order, the step sent to `reserve` and
  `settle`. The bound and the usage are the composition's, opaque to the
  gate, so a gate that rewrites either fails the step; a resent settle
  carries the same request identity and usage.

The trace covers a bound held and settled for less, a bound refused for
insufficient allowance, a settle whose answer is lost sent again under its
request identity and answered as a duplicate, a settle repeating an
identity the service recorded with other usage refused, and a hold left to
lapse: its request is released, sending nothing, and the next bound, which
the scripted service holds once the earlier holds have lapsed, is held on
the service's word alone, since the gate keeps no hold of its own. Last, a
settle the service never answers is sent `config.settle_attempts` times
and left unsettled, and a settle whose answer is lost and whose repeat the
service answers as still in progress is sent again and answered from the
recorded report.

## The scripted service

`service.verify[key_id]` and `service.consume[key_id]` are ordered
response lists; a harness replays them in order and repeats the last
entry once exhausted. In `metered.json`, `service.reserve[request_id]` and
`service.settle[request_id]` are such lists, keyed by the request identity
the body carries, each entry a `status` and `body`, or `{"lost": true}` for
an answer the harness drops after recording the request, as a connection
lost once the service had applied it. `verify` responses are always HTTP 200 (the real
service returns validity in the body); `consume` responses carry their
own `status` (200 on success, 402 on `insufficient_credits`). The gate
runs with `flush_interval_seconds = 0`, so every charge is a
synchronous consume and the call trace is deterministic.

An amount in a response — a balance, a consumed amount — is written as the
api family writes it: a JSON integer within 2^53 − 1 and decimal-digit text
beyond. `ak_large` answers a balance of `"9007199254740993"`, so every
harness's real client reads the text form; `ak_beyond_u128` answers 2^128 and
`ak_uint256_max` answers 2^256 − 1, so a port holding amounts in fewer than
256 bits refuses a key the authority issued and fails the step. That the gate then holds the
balance exactly, rather than as `9007199254740992`, is not visible in a
synchronous decision; each implementation's own tests pin it.

## Implementing a harness

1. Stand up a mock credits service that records `verify`/`consume` calls
   per key and the secret each verify sends, and replays the scripted
   responses, and drive the **real**
   HTTP client against it (not a stub) so request shape and response
   parsing are validated too. The three reference harnesses do this with
   `httpx.MockTransport` (Python) and a real in-process HTTP server
   (`node:http` in TypeScript, `axum` in Rust).
2. Build the gate from `config`.
3. For each step: snapshot the call counters and recorded secrets, call
   the gate with the step's `Authorization`, then assert the decision, the
   per-step call deltas, and the secrets the step verified.

The reference harnesses (identical structure in each language):

- Python — `domains/api/gate/tests/conformance_runner.py`, which also
  replays `metered.json`
- TypeScript — `typescript/test/conformanceRunner.ts`
- Rust — `rust/tests/conformance.rs` (+ `rust/tests/common/mod.rs`)

## Scope: this fixture does not cover service authentication

`session.json` pins the gate's *inbound* contract — the end user's
`Authorization` header, the allow/deny decision, the deny body, and the
verify/consume call counts. It says nothing about how a middleware
authenticates itself to the credits service on the way out.

That matters, because the two are no longer the same across
implementations. The credits service authenticates every non-health route
against a signed marketplace identity v2 envelope and signs every
response, including refusals. It accepts signed requests **or** the legacy
`X-Admin-Key` shared secret, never both, chosen by its own configuration.

- **Python** signs (`arkhai_api_gate.signing`), gated behind the
  `signed` extra. It works against either service configuration.
- **TypeScript** and **Rust** send the shared secret only. They work
  against a service that has not enabled signed authentication, and are
  refused by one that has — including the compose topology in this
  repository, where it is enabled.

So all three still reproduce this fixture exactly, and are still
behaviourally identical in everything it asserts. They are not
interchangeable deployments.

Closing that gap needs a validation path for the TypeScript and Rust
clients before signing support, because neither has an end-to-end scenario:
signing code for them could pass its own language's unit tests, satisfy
this fixture, and still be refused by a real service — which is precisely
the failure this fixture cannot see.
