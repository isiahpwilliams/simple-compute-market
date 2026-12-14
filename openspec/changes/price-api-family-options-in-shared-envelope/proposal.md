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
  option's asset with fractions admitted, stated on each settlement clause and
  hashed by each mechanism's option builder. An option without usage rates
  serializes and hashes as today.
- **One asset per option.** The model card's `rate_card` is removed, its asset
  with it; each option's asset is the only statement of what it is priced in,
  and one listing's options may name different assets. Inference prices only
  through settlement options; its accepted-escrow path is retired, and its
  storefront publishes no escrow a clause compiles.
- **Exact charges.** A charge is one exact ceiling over the whole sum, in whole
  base units; a grant pins the selected option's price, which the delivery hands
  the issuance projection.
- **Exact quantities.** Quantities, balances, amounts and the pinned request
  charge are uint256 values: wherever the family writes one — responses, signed
  request bodies, digests, evidence, provision terms — a JSON integer within
  2^53-1 and text beyond, and either form accepted wherever it reads one;
  `TEXT` columns at the authority with a uint256 guard, credits held in the quota
  ledger's exact dimensions, exact arithmetic in the gate ports and the buyer.
- **Filtering.** The inference filter specification's version 3 bounds the
  prompt and completion usage rates through the option, co-requiring
  `option_asset` so the bound and the asset hold in one option.

## Capabilities

### Modified Capabilities

- `inference`: the rate card leaves the model card; usage rates sit in each
  option's price; the charge derivation, pinned terms, flat-charge guard and
  discovery read them.
- `api-family`: quantities, balances and charges are exact beyond 2^53 on the
  wire, in digests, at rest and in the gate ports; an Alkahest escrow buys an
  option of a listing that publishes no accepted escrow, and the Agreement
  records that option.
- `negotiation-protocol`: an option's price may carry usage rates, covered by its
  identity, which are not negotiated rates.
- `deal-lifecycle`: a settlement option's price may carry a `usage` list.
- `settlement-configuration`: an option's price may carry a `usage` list, which
  a publication clause carries to the mechanism that compiles it.
- `test-compatibility`: the inference deal's materialization carries the
  selected option's price.
- `site-capacity`: dimension accounting is exact at uint256 magnitudes, and a
  declared or claimed amount beyond its bound is refused with nothing written.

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

- Touched: core's settlement price model and option identity; the settlement
  publication clause (`kit/settlement-runtime`); the Alkahest kit's
  option-identity payload and the Arkhai-payments kit's option price; the family
  selling library's escrow publication, issuance projection and the listing its
  negotiation policies read; the family buying library's settlement selection,
  which reads the listing its escrow stage names; the API family's Alkahest selling and buying
  packages, which read an options-only listing through a view of its options'
  escrows and record the matched option; the inference domain's listing models, codec,
  charge derivation, materialization, filter specification, storefront offers,
  gateway and buyer plugin; the api family's purchase shape, contracts, issuance
  digest and evidence, authority and its migrations, gate ports and buying
  library; the authority's and the Arkhai-payments stage's quota claims, which
  hold credits as a ledger dimension, leaving `kit/site`'s schema unchanged;
  `kit/site`'s dimension arithmetic, exact in a 100-digit context, and the bound
  its declared and claimed amounts are refused beyond, an incompatible change to
  what it accepts and so a minor bump, a resource whose stored capacity or hold an
  earlier version left beyond the bound computed with nowhere until repaired.
- Wire: an inference listing's prices move into each option's `price.usage`;
  quantities and balances beyond 2^53-1 become decimal-digit text, values within
  it unchanged.
- Database: the api-family authority's balance, quantity, amount and
  request-charge columns become `TEXT` by an appended migration, which runs at
  every api-family authority; no compute site migrates.
- Compatibility: read against `marketplace-v0.4.0`, which carries the
  API-credits wheels and nothing of inference or `domains/api`. API credits'
  persisted state rolls forward, its released middleware, buyer and storefront
  parse the new wire forms, and its released digests stay byte-identical; their
  requests, signed under `arkhai.market-request-signature.v2`, are refused at
  admission as `marketplace-identity` requires and the operator handbook says.
  Inference owes none.

## Permanent documentation impact

- [x] Existing subsystem specification — `inference`, `api-family`,
      `negotiation-protocol`, `deal-lifecycle`, `settlement-configuration`,
      `test-compatibility` and `site-capacity`; at promotion, the `inference` Purpose's "rate card"
      and the api-family scenario title "Metering reads the accepted card",
      which a delta cannot rename, are reworded to the accepted terms; the
      `inference` and `api-family` companions.
- [x] `docs/development/ARCHITECTURE.md` — the rate card term gives way to
      usage rates; the configured offer's row.
- [x] `docs/development/ROADMAP.md` — the inference goal's gap row and current
      state.
- [x] `docs/operator-handbook.md` — the authority's migration at upgrade.

### Knowledge to promote

- D1: usage rates sit in an optional `usage` list in the option's price —
  `openspec/specs/negotiation-protocol/spec.md`,
  `openspec/specs/deal-lifecycle/spec.md`,
  `openspec/specs/settlement-configuration/spec.md`; the term in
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
- D6: inference prices only through settlement options, publishing no compiled
  escrow, its usage rates stated per clause —
  `openspec/specs/inference/spec.md`, `openspec/specs/settlement-configuration/spec.md`;
  the offer's clause usage in the `inference` companion; an Alkahest escrow
  buying an options-only listing through a view of its options' escrows —
  `openspec/specs/api-family/spec.md`, and the view, its gate and the rejected
  alternatives in the `api-family` companion's "Mechanism stages".
- D7: one exact ceiling over the whole charge; the flat-charge guard reads the
  option — `openspec/specs/inference/spec.md`.
- D8: every family writer uses D9's rule, and every reader accepts both forms
  permanently — `openspec/specs/api-family/spec.md`.
- D9: canonical forms, signed request bodies included, keep a JSON integer
  within range — `openspec/specs/api-family/spec.md` and its companion.
- D10: storage holds any uint256 value, the one-step rebuild's contract, and
  credits held as a quota-ledger dimension — `openspec/specs/api-family/spec.md`
  and its companion; the upgrade in `docs/operator-handbook.md`; the ledger's
  exact arithmetic and its bound — `openspec/specs/site-capacity/spec.md`, and
  why the bound counts places, not digits, in the `site-capacity` companion.
- D11: the gate ports and the buyer compute exactly —
  `openspec/specs/api-family/spec.md`.
- D12: the filter specification's version 3 and `option_asset` —
  `openspec/specs/inference/spec.md`.
- D13: no permanent destination — where a model lives in code is the code's.
- D14: a grant pins the selected option's price, which the delivery hands the
  projection; the gateway charges each key its pinned rate —
  `openspec/specs/inference/spec.md`, `openspec/specs/api-family/spec.md`,
  `openspec/specs/test-compatibility/spec.md`.
- D15: no permanent destination — it records that API credits' own
  requirements do not change.
- D16: no permanent destination — a coordination note on another change's row.
- D17: no permanent destination — the boundary of this change against
  `settle-inference-through-arkhai-payments`.

## Status

Design settled. Starter proposal taken from the SCM maintainers' design review
of the inference fork (2026-11-11).
