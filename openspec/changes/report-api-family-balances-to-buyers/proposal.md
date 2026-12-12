## Why

A key's balance lives on the provider's authority, whose routes that read a
key admit the seller and an administrator, never the buyer. A buyer sees a
balance only in the credentials delivered at a purchase or top-up; after that,
a refusal for an exhausted balance says only that it is exhausted, because the
gate drops the balance the authority's refusal carries. A delivery records the
address issued with the key, which a later change of the route's address
leaves stale, and a buyer cannot learn that its key's route was withdrawn.
With no route to read a balance through, a test proves a charge by counting
requests until one is refused; the buyer route this change adds is what
`strengthen-inference-end-to-end` asserts every charge through.

## What Changes

- **An owner's keys at the authority.** A `seller`-role authority read answers
  every key a canonical principal owns, matched exactly on scheme and
  identifier, each with its status, balance, scope, its route's current
  address and whether the route is enabled, and its twenty most recent
  consumptions, in one snapshot. A key with no recorded owner is never listed.
- **A buyer key route.** Each api-family storefront serves `GET
  /api/v1/keys`, signed by the buyer, answering the authority's read for the
  signer unchanged and keeping nothing of it; an authority that gives no
  readable answer refuses it `503 key_authority_unavailable`, one that refuses
  the storefront `502 key_authority_refused`.
- **A buyer command**, `keys`, in every api-family domain's command group,
  asking each storefront its delivery run logs record and showing the buyer's
  own record, marked not current, where a storefront cannot answer.
- **Balance on refusal.** The gate's `402 insufficient_credits` states the
  balance the authority's refusal carried, in the Python gate and its
  TypeScript and Rust ports, held by the shared conformance trace; a refusal
  inside the gate's recheck window, made without asking the authority, or one
  whose refusal carried no balance, states none.

## Capabilities

### Modified Capabilities

- `api-family`: the authority's owner read, the storefront's buyer key route,
  the buying library's `keys` command, and a refusal's balance.

## Non-Goals

- No seller-side reporting change.
- No balance reads by a principal other than the key's owner.
- No balance in response headers: the metering service that would send them is
  `meter-inference-usage`'s.
- No read by bearer key alone, and no authority route a buyer calls.
- No storefront ledger: where a key's balance lives once metering prices
  usage is `meter-inference-usage`'s.

## Dependencies and Related Changes

- **Depends on** nothing open.
- `meter-inference-usage` may move the balance the route and the gate's `402`
  state; it amends both when it does.
- `inventory-api-family-routes` (archived) lets a route's address change in
  place and a route be withdrawn; this change is how a buyer learns either.
- `strengthen-inference-end-to-end` asserts every charge through this route.

## Impact

- Touched: the api family's contracts (the owner read's declaration, the
  shared key-listing model, the buyer route's operation), authority, client,
  selling library, buying library, the bearer gate and its TypeScript and Rust
  ports with the conformance trace; the API-credits and inference storefronts'
  controllers.
- Wire: one new `seller`-role authority route; one new buyer-signed storefront
  route; an optional `balance` in the gate's `402` body. Database: none.
- Dependencies: `arkhai-api-buying` depends on `arkhai-api-contracts`.
- Compatibility: read against `marketplace-v0.4.0`; every wire change is
  additive and no path is owed; the gate libraries' public
  `ConsumeResult.balance` becomes optional, an incompatible library change
  carried by their minor version bumps (design D10).

## Permanent documentation impact

- [x] Existing subsystem specification — `api-family` and its companion.
- [x] `docs/development/ROADMAP.md` — Goal 10's gap row "A buyer learns its
      balance only from a refusal" leaves its table, and the current state
      says how a buyer reads its balance.

### Knowledge to promote

- D1: a buyer reads its keys through its storefront, which relays the
  authority — `openspec/specs/api-family/spec.md`; the companion
  (`openspec/specs/api-family/architecture.md`), a new section "A buyer's key
  reads", and its "Current limits" for the relayed account, citing the
  unowned gap in `openspec/changes/README.md` (Goal 10's campaign) for the
  signed pass-through that would remedy it.
- D2: the keys listed are the authority's by exact owner, and an unreachable
  authority refuses the read — `openspec/specs/api-family/spec.md`; the
  companion's "A buyer's key reads", and its "Current limits" for a buyer
  without a run log.
- D3: the authority's owner read, its signed owner segment and its snapshot
  — `openspec/specs/api-family/spec.md`; the companion's "A buyer's key
  reads".
- D4: what each key reports — `openspec/specs/api-family/spec.md`; the
  companion's "A buyer's key reads".
- D5: the storefront route, its declaration's placement, and `buying`'s
  dependency on `contracts` — `openspec/specs/api-family/spec.md`; the
  companion's "A buyer's key reads", and in its "Conceptual model" the
  distribution table's `contracts` row and the dependency paragraph.
- D6: a refusal's balance in every gate — `openspec/specs/api-family/spec.md`;
  the companion's "The gate"; the trace's `expect.balance` in
  `domains/api/gate-ports/conformance/README.md`, "What a step asserts", and
  `docs/guidance/repository/contract-conformance.md`, "Cross-language
  contract conformance".
- D7: no permanent destination — that no component reports a balance in
  headers is the absence of a behaviour, recorded in this change's non-goals.
- D8: the buyer command `keys` — `openspec/specs/api-family/spec.md`; the
  companion's "A buyer's key reads".
- D9: no permanent destination — the specification states the route's
  current source, which D1 and D2 promote.
- D10: no permanent destination — compatibility of an additive wire change
  and of the gate libraries' changed result type, held by the version bumps.

## Status

Planned. Starter proposal taken from the SCM maintainers' design review
of the inference fork (2026-11-11).
