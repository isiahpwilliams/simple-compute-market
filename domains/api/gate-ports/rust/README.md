# arkhai-apicredits-middleware (Rust)

Seller-side gating middleware for the API-credits domain — the Rust
sibling of the Python reference, the api family's gate
(`domains/api/gate`, `arkhai-api-gate`), and the TypeScript port
(`../typescript`). It extracts the bearer key from the `Authorization`
header, verifies it against the credits service (short-TTL cache), meters
each request by consuming credits (synchronously near exhaustion,
optionally batched above a low-balance threshold), and maps a drained
key to a 402 whose body carries a `purchase` pointer (the re-purchase
loop). All verification and accounting authority stays in the service.

The behavioral contract — status codes, machine-readable bodies, and
per-step service-call counts — is shared with the Python and TypeScript
middlewares and pinned by `../conformance/session.json`.

Amounts — `amount_per_request`, `low_balance_threshold`, and every balance
and charge the client reads or sends — are `U256` (`ethnum::U256`, re-exported
by this crate), read exactly from a JSON integer or decimal-digit text, so the
port carries every amount of the api family's uint256 domain, up to 2^256 − 1,
as the Python reference does. An amount beyond it is refused, so an answer
carrying one is treated as no answer and the gate fails closed.

## Layout

- `src/config.rs` — `GateConfig` / `PurchasePointer` (+ `from_env`,
  `from_lookup`), plus a unit test for reading amounts from the
  environment.
- `src/client.rs` — `TokensClient` over `reqwest`, and the `TokensApi`
  trait the gate depends on, plus unit tests for reading and writing
  amounts.
- `src/gate.rs` — framework-neutral `TokenGate` (verify cache, balance
  estimate, batched-charge accumulator), `parse_bearer`,
  `key_id_from_secret`, plus unit tests for the batched-charge path and
  the `402`'s balance.
- `src/tower_layer.rs` — the tower/axum binding (`TokenGateLayer`),
  operating on `axum::body::Body` so it drops into any `Router`.

## Develop

```sh
cargo test       # unit + client + adapter + conformance suites
cargo clippy --all-targets
```

`tests/conformance.rs` is the reference harness: `tests/common/mod.rs`
stands up an in-process scripted credits service with `axum`, and the
test drives the **real** `reqwest` client against it, replaying
`../conformance/session.json` step for step and asserting the decision
plus the per-step verify/consume call counts — mirroring the Python
runner at the HTTP layer. `tests/client.rs` drives the client over HTTP
for how it reads a refusal's balance. `tests/adapter.rs` exercises the tower layer
end to end (valid key → app, exhausted key → 402, excluded path, missing
key → 401).
