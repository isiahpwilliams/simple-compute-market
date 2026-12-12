## Why

Inference states its price twice: the option must price one credit at one
base unit, and the model card's `rate_card` states whole base-unit rates with
an `asset` of its own. Two statements of one price can disagree, and whole
base units cannot name a fraction of one, so a per-token price on a fiat asset
is either unrepresentable or rounded. The numbers around the price are capped
unevenly: a purchase's credits stop at 2^53-1 because the issuance digest is
canonical JSON, so an 18-decimal-token purchase stops at about 0.009 tokens; a
key's balance and the quota ledger's units are 64-bit integer columns with no
guard on their running sum; the TypeScript and Rust gate ports parse a balance
through a JSON number; and the buyer scales prices through a float.

## What Changes

- **Usage rates in the shared envelope.** Prompt, completion and cached-token
  rates per million tokens, an image rate and any per-request charge go in the
  settlement option's `price`, as an optional `usage` list of `{per, value}`
  beside `asset` and `rates`, `value` exact decimal text in base units of the
  option's asset with fractions admitted. An option without usage rates
  serializes and hashes as today.
- **One asset per option.** The model card's `rate_card` is removed, its asset
  with it; each option's asset is the only statement of what it is priced in,
  and one listing's options may name different assets. Inference prices only
  through settlement options; its accepted-escrow path is retired.
- **Exact charges.** A charge is one exact ceiling over the whole sum, in whole
  base units; a grant pins the selected option's price.
- **Exact quantities.** Quantities, balances, amounts and the pinned request
  charge are uint256 values: decimal-digit text in responses, an integer or text
  in requests, a JSON integer within 2^53-1 and text beyond in canonical digests,
  `TEXT` columns at rest with a uint256 guard, exact arithmetic in the gate ports
  and the buyer.
- **Filtering.** The inference filter specification's version 3 bounds the
  prompt and completion usage rates through the option, co-requiring
  `option_asset` so the bound and the asset hold in one option.

## Capabilities

### Modified Capabilities

- `inference`: the rate card leaves the model card; usage rates sit in each
  option's price; the charge derivation, pinned terms, flat-charge guard and
  discovery read them.
- `api-family`: quantities, balances and charges are exact beyond 2^53 on the
  wire, in digests, at rest and in the gate ports.
- `negotiation-protocol`: an option's price may carry usage rates, covered by its
  identity.
- `site-capacity`: the scalar unit mirrors hold any uint256 value.
- `test-compatibility`: the inference deal's materialization carries the
  selected option's price.

## Non-Goals

- No change to how a charge is derived from a usage record beyond the
  representation of its rates and its one ceiling.
- No settlement mechanism change; settling a USD price for inference is
  `settle-inference-through-arkhai-payments`'.
- No change to API credits' own pricing, nor to the VM domain's family rates.

## Dependencies and Related Changes

- **Depends on** nothing open.
- Owns the change index's unowned row for `rate_card.asset`.
- Required by `settle-inference-through-arkhai-payments`, which prices in a
  fiat asset.
- `meter-inference-usage` prices consumption by the grant's pinned terms, which
  this change makes the selected option's price; its row notes that its design
  reads this one.

## Impact

- Touched: core's settlement price model and option identity; the Alkahest
  kit's option-identity payload; the inference domain's listing models, codec,
  charge derivation, materialization, filter specification, storefront offers,
  gateway and buyer plugin; the api family's purchase shape, contracts, issuance
  digest and evidence, authority and its migrations, gate ports and buying
  library; `kit/site`'s ledger migrations.
- Wire: an inference listing's prices move into each option's `price.usage`;
  quantities and balances become decimal-digit text in responses.
- Database: the api-family authority's balance, quantity, amount and
  request-charge columns, and `kit/site`'s unit mirrors, become `TEXT` by
  appended migrations, which run at every api-family authority and every
  compute site.
- Compatibility: read against `marketplace-v0.4.0`, which carries the
  API-credits wheels and nothing of inference or `domains/api`. API credits'
  persisted state rolls forward, its released middleware and buyer read the new
  responses, and its released digests stay byte-identical; inference owes none.

## Permanent documentation impact

- [x] Existing subsystem specification — `inference`, `api-family`,
      `negotiation-protocol`, `site-capacity` and `test-compatibility`; the
      `inference` and `api-family` companions.
- [x] `docs/development/ARCHITECTURE.md` — the rate card term gives way to
      usage rates; the configured offer's row.
- [x] `docs/development/ROADMAP.md` — the inference goal's gap row and current
      state.
- [x] `docs/operator-handbook.md` — the authority's and compute site's
      migrations at upgrade.

### Knowledge to promote

- D1: usage rates sit in an optional `usage` list in the option's price —
  `openspec/specs/negotiation-protocol/spec.md`; the term in
  `docs/development/ARCHITECTURE.md`, "Shared vocabulary and identities"; why
  not `price.rates` in the `inference` companion's "One pricing layer".
- D2: a usage rate is in base units, fractions admitted —
  `openspec/specs/inference/spec.md` and its companion.
- D3: quantities and balances are exact uint256 values —
  `openspec/specs/api-family/spec.md` and its companion.
- D4: whole base-unit balances, each charge rounded up —
  `openspec/specs/inference/spec.md`; the finer-asset note in the `inference`
  companion's limits.
- D5: each option carries its own asset and usage rates —
  `openspec/specs/inference/spec.md` and its companion.
- D6: inference prices only through settlement options —
  `openspec/specs/inference/spec.md`; the offer's usage table in the
  `inference` companion.
- D7: one exact ceiling over the whole charge; the flat-charge guard reads the
  option — `openspec/specs/inference/spec.md`.
- D8: decimal-digit text in responses, an integer or text in requests —
  `openspec/specs/api-family/spec.md`.
- D9: canonical forms keep a JSON integer within range —
  `openspec/specs/api-family/spec.md` and its companion.
- D10: storage holds any uint256 value; the site mirrors' rebuild —
  `openspec/specs/api-family/spec.md`, `openspec/specs/site-capacity/spec.md`;
  the upgrade in `docs/operator-handbook.md`.
- D11: the gate ports and the buyer compute exactly —
  `openspec/specs/api-family/spec.md`.
- D12: the filter specification's version 3 and `option_asset` —
  `openspec/specs/inference/spec.md`.
- D13: no permanent destination — where a model lives in code is the code's.
- D14: a grant pins the selected option's price —
  `openspec/specs/inference/spec.md`, `openspec/specs/test-compatibility/spec.md`.
- D15: no permanent destination — it records that API credits' own
  requirements do not change.
- D16: no permanent destination — a coordination note on another change's row.
- D17: no permanent destination — the boundary of this change against
  `settle-inference-through-arkhai-payments`.

## Status

Design settled. Starter proposal taken from the SCM maintainers' design review
of the inference fork (2026-11-11).
