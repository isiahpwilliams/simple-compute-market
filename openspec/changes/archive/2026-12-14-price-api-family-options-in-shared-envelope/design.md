# Design — api-family prices in the shared envelope, exact beyond 2^53

## Context

An inference listing states its consumption price in the model card's
`rate_card`: integers in base units of an `asset` the card names beside the
settlement option's own (`domains/inference/src/arkhai_inference/listings/models.py`,
`InferenceRateCard`), and the listing codec refuses an option in any other asset
(`listings/pricing.py`, `validate_listing_rates`). Whole base units cannot name a
fraction of one: on a two-decimal currency (`USD/2`, a cent as its base unit)
$0.075 per million tokens is 7.5 base units and is unrepresentable
(`openspec/specs/inference/architecture.md`, "Current limits").

One credit is one base unit of the settlement asset, and the purchased quantity
enters the issuance request digest, which is RFC 8785 canonical JSON and refuses
an integer beyond 2^53 − 1 (`domains/api/src/arkhai_api/issuance.py`,
`_request_digest`); the per-request charge is capped at the same bound
(`MAX_REQUEST_CHARGE`). An 18-decimal-token purchase therefore stops at about
0.009 tokens. Nothing else states that ceiling, and nothing would hold a larger
value: the authority's `api_keys.balance`, `credit_grants.quantity` and
`result_balance`, `consumption_events.amount` and `grant_terms.request_charge` are
SQLite `INTEGER` columns (`domains/api/authority/src/arkhai_api_authority/migrations.py`)
whose running sum nothing guards (`keys_service.py`, issuance and `adjust`); every
purchase reserves `units = quantity` in the quota ledger, whose
`capacity_buckets.total_units` and `capacity_reservations.units` are `INTEGER` too
(`kit/site/src/market_site/migrations.py`); the TypeScript gate port reads a balance
through `Number` and the Rust port through `i64` with an `f64` fallback
(`domains/api/gate-ports/`); and the buyer turns the quantity into a float
(`domains/api/buying/src/arkhai_api_buying/buy.py`, `negotiate.py`;
`domains/api/buying-alkahest/src/arkhai_api_buying_alkahest/stage.py`).

The option's price is already a shared envelope: core's `SettlementPrice`,
`{asset, rates}`, whose `rates` entries are `{field, per, value}` with `value` a
whole uint256 count of base units naming the obligation field a mechanism fills
(`core/src/market_core/schemas.py`). The `{asset, rate, per}` decimal-text entries
the proposal compared it with are a different layer: the pricing hints
(`kit/resource-pools-contracts/src/market_resource_pools_contracts/hints.py`), the
VM's family rates read from them (`domains/vms/listings/src/arkhai_vms_listings/pricing_resolution.py`),
and the settlement publication clause (`kit/settlement-runtime/src/market_settlement_runtime/publication.py`),
each of which a mechanism converts to base units when it builds an option
(`kit/alkahest/src/market_alkahest/settlement_config.py`).

The release this change is measured against is `marketplace-v0.4.0`
(`docs/guidance/repository/package-versions.md` names release tags as the release
record). Its tree carries the five API-credits wheels — among them
`apicredits-service` 0.8.0, whose balance and quantity columns are `INTEGER`, and
`apicredits-middleware` 0.1.2, which reads a balance with `int(data.get("balance") or 0)`
and sends a consume `amount` as a JSON integer — and nothing under `domains/api` or
`domains/inference`. Inference is owed no compatibility. API credits is owed its
persisted state, and the new wire forms must parse in its released middleware,
buyer and storefront. Their requests are not owed: each signs under
`arkhai.market-request-signature.v2`, which every authority, the storefronts
included, refuses at admission (`openspec/specs/marketplace-identity/spec.md`;
the operator handbook's "Upgrading an API-credit pair to routes"). The compute site ledger
runs `kit/site`'s schema in every deployed compute site, which is released.

The maintainers' review asks that token rates sit in the option's price and
`rate_card.asset` go, that "quantities and balances are carried exactly beyond 2^53
(decimal text on the wire, a column that does not overflow at rest)", and that "an
inference listing priced in USD and one priced in an 18-decimal token both
publish, filter and settle exactly".

## Decisions

### D1 — Usage prices sit in a `usage` list inside the option's price

An option's `price` gains an optional `usage` list of `{per, value}` entries, beside
`asset` and `rates`. `value` is exact decimal text; `per` names what the rate
prices. The list is omitted from the serialized option when it is empty, so every
option that states no usage rates serializes, and hashes to its `option_id`,
exactly as today.

```json
"settlement_options": [{
  "option_id": "…",
  "settlement": {"schema": "alkahest.v1", "accepted_escrow": {"…": "…"}},
  "price": {
    "asset": "0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0",
    "rates": [{"field": "amount", "per": "credit", "value": "1"}],
    "usage": [
      {"per": "million_prompt_tokens", "value": "150000000000000000"},
      {"per": "million_completion_tokens", "value": "600000000000000000"},
      {"per": "million_cached_prompt_tokens", "value": "75000000000000000"},
      {"per": "request", "value": "0"}
    ]
  }
}]
```

The `per` vocabulary is `million_prompt_tokens`, `million_completion_tokens`,
`million_cached_prompt_tokens`, `image` and `request`, each at most once. The
inference domain's codec, not core, says which entries an inference option must
carry: the prompt and completion rates; a cached-prompt, image or request rate it
omits is read as zero.

Every mechanism and every buyer reader that reads `price.rates` is untouched: a
usage entry is not in `rates`, so `RateValue`'s uint256 check, Alkahest's
obligation filling, `amount_rate_quote`'s and the bare-metal stages' refusal of a
non-amount rate, the direct dictionary readers and the "has rates" checks of the
contact-exchange mechanism and the buyer's terms all read what they read today.
The edits are `SettlementPrice`, the publication clause that carries an offer's
usage rates to the option builders (D6), the Alkahest kit's own option-identity
payload (`settlement_config.py`, which hashes `price` itself), the Arkhai-payments
builder's `SettlementPrice`, and the new readers. The option identity covers
`usage` when present (negotiation-protocol, "Deterministic
option identity"), so a buyer's selection pins the usage rates with the rest of the
price.

This meets the review's intent — one statement of the price, the option's asset
the only asset, no `rate_card.asset` — while departing from its literal wording,
which puts the token rates in `price.rates`. In core, `price.rates` means the
obligation fields a mechanism fills; a usage rate fills none, and entries there
would be read as obligation fields by every reader above.

Decided by the owner, answered by the orchestrating session under the owner's
standing delegation, against the recommendation to place `field: "usage"` entries
in `price.rates` behind accessors that return only obligation rates (rejected: the
raw readers listed above bypass those accessors, so each would need to change).

Rejected also: a domain rate card without an asset in the model card (no core
change, but a listing stays priced in one asset and the price is not in the
option's envelope); deferring (blocks `settle-inference-through-arkhai-payments`).

### D2 — A usage rate is in base units of the option's asset, fractions admitted

A usage value is non-negative decimal text without an exponent, in base units of
the option's `price.asset`, and may carry a fraction: $0.075 per million tokens on
`USD/2` is `"7.5"`; 0.15 tokens per million on an 18-decimal token is
`"150000000000000000"`. Display units were rejected: every reader — the registry,
the authority, a meter, the buyer — would need the asset's exponent, which for an
Alkahest asset is chain metadata none of them hold, and a registry bound would
compare figures whose scale it cannot see. The offer's configuration states the
same base-unit figures it publishes, as today's `rate_card` does.

### D3 — Quantities and balances are exact uint256 values

A purchased quantity, a key's balance, a grant's quantity and resulting balance, a
consumed amount, an adjustment and a pinned request charge are integers in the
uint256 domain, carried without loss through the wire (D8), the digests (D9),
storage (D10), the gate ports and the buyer (D11). This is the review's literal
requirement. The smaller alternative — a credit worth a seller-chosen whole number
of base units, keeping quantities within 2^53 and adding only a running-sum guard —
removes the 0.009-token cap and touches no released form, but carries quantities
and balances exactly only below 2^53, so it does not meet the review's wording;
the owner asked that the change follow the review.

### D4 — A balance is whole base units; each charge rounds up

Balances and charges stay whole base units of the key's asset; a charge derived
from fractional rates rounds up to a whole base unit per charge (D7). Fractional
balances were rejected: every consumption amount, port and column would carry a
fraction, while every settlement amount is whole anyway. On `USD/2` the smallest
charge is a cent; a seller who wants finer charges prices in a finer asset, such as
`USD/6`, which the payments mechanism admits.

### D5 — Each option carries its own asset and usage rates

An inference listing's options are each self-contained: an option's usage rates are
in its own asset, and options on one listing may name different assets. The
one-asset rule — every option and escrow token naming the card's asset — is
retired. Keeping it would repeat identical usage rates in every option, a second
statement of one price, and `settle-inference-through-arkhai-payments` would have
to lift it to offer a USD option beside a token option.

### D6 — Inference publishes settlement options only

An accepted escrow carries no price envelope, so an inference listing prices only
through settlement options: its Alkahest offer publishes an `alkahest.v1` option
compiled from a settlement clause, and the offer's `token`/`chain` accepted-escrow
path is retired for inference, as is the codec's escrow branch. The codec refuses a
listing carrying an accepted escrow. API credits keeps its escrow path. Inference
was never released, so nothing is owed to the retired path.

The Alkahest builder returns the escrow wire it compiles from a clause beside the
option (`alkahest_option_builder`), and the family selling library's
`OfferSettlementTerms` adds those wires, and their demands, to the listing
(`domains/api/selling/src/arkhai_api_selling/listings.py`). The library already
reads `escrow_mechanism=None` as "this storefront publishes no accepted escrows",
for escrows an offer supplies; with `None` it also drops the escrow wires a clause
compiles and their demands, and the inference storefront's container passes
`None`. Each option keeps its escrow and demand under its own
`settlement.accepted_escrow`. API credits and the VMs' storefronts, which name a
mechanism, publish as today. Rejected: the Alkahest builder dropping escrow wires
for every clause-compiled option (it changes the released API-credits listings,
which read them); the codec admitting the compiled escrow (a price-less escrow
stays beside the option). (03 F1)

**Buying an options-only listing through an Alkahest escrow.** Alkahest accepts a
purchase only on its escrow path. Its registration has no accepted-obligation
builder, so a buyer's `settlement_selection` of an Alkahest option is refused
`settlement_selection_requires_plan`
(`domains/api/selling/src/arkhai_api_selling/negotiation.py`). That path reads the
listing's `accepted_escrows` and top-level `demands`, and an options-only listing
has neither. The API family's own Alkahest packages therefore read such a listing
through a view, and nothing else about it changes:

- **The view.** `arkhai-api-selling-alkahest` and `arkhai-api-buying-alkahest` each
  build the view from a listing record that carries `alkahest.v1` options and whose
  `accepted_escrows` is absent or empty, as a list or as its stored text. The view
  is a copy of the record with two fields replaced:
  - `accepted_escrows`: those options' `settlement.accepted_escrow` entries, in
    option order;
  - `demands`: those entries' `demand`s, deduplicated, in order.

  A listing with accepted escrows is its own view, the same object. API credits
  always publishes accepted escrows, because its compiled escrows equal its
  options' (`kit/alkahest/src/market_alkahest/settlement_config.py`,
  `alkahest_option_builder`). The VMs and bare metal never use these packages. So
  each of them takes today's path: its published listing, its Agreement and its
  buyer's release-conditions record are byte for byte what they were. Its stored
  settlement evidence is not: every family purchase's evidence now carries the
  selected option (D14). (09 F3)

  The view is never stored, hashed or published. The record is what the seller
  stores, hashes into the Agreement's `listing_hash`, and records as the accepted
  listing.

  Each package holds its own one-function copy of the view. Both are tested over
  one options-only listing fixture and must produce the same view.

  `kit/alkahest`'s `require_accepted_escrow`, `authorized_release_condition`,
  `escrow_proposal_from_accepted_entry` and
  `normalize_proposal_against_accepted_escrows` are shared with the VMs and bare
  metal and stay unchanged. They are given the view wherever they were given the
  listing.
- **The seller.** The family selling library's `EscrowAcceptance` protocol gains
  `negotiation_listing(record)`, the listing its policies negotiate against.
  `AlkahestEscrowAcceptance` answers it with the view; an escrow acceptance that
  does not define it negotiates against the record. The library resolves an
  opening and a continuation with that view as the negotiation runtime's `listing`
  and the stored record as its `listing_record`. Every reader of the policy-facing
  listing therefore reads the view:
  - the round-zero guard's normalization (`escrow_proposal_step`);
  - the seller's reference amount and `proposal_uses_scalar_amount`, through
    `kit/policy`'s `selected_settlement_artifact`;
  - `escrow_shape_guard`, which every family seller chain runs;
  - `accept_exact_listing`, where an operator configures it.

  For an options-only listing, each of these behaves as it would for a listing
  whose accepted escrows are its options' escrows. A proposal on an option's chain
  and escrow contract, with that entry's literal fields, passes, and the reference
  amount scales that entry's rate. Any other proposal is refused as today:
  `escrow_not_in_accepted_set`, `escrow_field_mismatch`, or
  `exact_listing:escrow_not_in_accepted_set`. `kit/policy` is unchanged.

  `AlkahestEscrowAcceptance.offer` and `accept` build the view of
  `acceptance.listing_record` and pass it to the kit's authorization and plan
  materialization, so the plan's release condition is the option's demand.

  This hook and the buying library's twin of it (below) are the two changes
  outside the two Alkahest packages. The guards above run in the selling
  library's default chain against the runtime's `listing`, so without the hook no
  Alkahest-package change can reach them.
- **The Agreement.** This applies on the view's path only. `accepted_escrow_artifacts`
  records as the Agreement's settlement the listing option whose accepted escrow
  the authorized proposal is. "Is" means the same chain, escrow contract and
  literal fields, and a demand equal to the authorized condition, compared as the
  kit compares them. This replaces the `{asset, rates: []}` option it synthesizes
  from the proposal, and the selection names that option's `option_id`. The
  delivery's `settlement_option` (D14) therefore carries the option's price and
  usage rates.

  A proposal on no option's chain, escrow contract or literal fields, or under a
  release condition no option advertises, never reaches acceptance:
  `escrow_shape_guard` and the kit's authorization refuse it. One pairing an
  option's escrow with another option's release condition passes both, since the
  view lists every option's escrow and every option's demand, and is refused
  `escrow_not_in_accepted_set` at acceptance, before any Agreement is recorded;
  only a buyer proposing outside the family buyer's entries sends it. One that
  matches more than one option is refused `escrow_option_ambiguous` before
  anything is recorded. (17 F5) With accepted
  escrows, the synthesized option is recorded as today.
- **Options one proposal cannot tell apart.** Two kinds of pair cannot both be
  bought:
  - Two options on one chain and escrow contract whose literal fields differ, in
    their token say. `kit/policy` matches an escrow proposal to the first accepted
    entry on its chain and escrow contract and holds the proposal to that entry's
    literal fields, so a proposal for the second is refused
    `escrow_field_mismatch`.
  - Two options equal in chain, escrow contract, literal fields and demand. A
    proposal for either matches both, and is refused `escrow_option_ambiguous`.

  Two options that differ only in demand are bought apart. One clause offering
  two release models compiles them, on one escrow
  (`kit/alkahest/src/market_alkahest/settlement_config.py`,
  `alkahest_option_builder`). The shape guard passes either proposal against the
  first entry's equal literal fields. The kit authorizes its release condition
  against every demand the view advertises on the chain. The Agreement's match
  then tells the two apart by that demand.

  `arkhai-api-selling-alkahest` names the unbuyable pairs. The inference
  storefront's request-priced guard refuses to publish a listing that has one,
  naming both options. One token on two chains publishes, and so do tokens on
  different escrow contracts and release models on one clause. A listing's
  accepted escrows already have the first limit; this rule only states it.
  (09 F2)
- **The buyer.** `arkhai-api-buying-alkahest` applies the view wherever it reads
  the listing:
  - the buy session's `propose`, which picks a chain and an entry from
    `accepted_escrows`;
  - the stage's `proposal`, which authorizes the option's entry against the
    listing's demands through `escrow_proposal_from_accepted_entry`;
  - `listing_rows`;
  - `listing_record`, which records the listing's release conditions for a resumed
    run through `release_conditions_record`.

  Today `listing_record` keeps only the listing's top-level demands, which an
  options-only listing lacks. Through the view, a resumed run derives its escrow
  from the option's demand and holds it to the seller's plan.
  `prepare_selection` already builds its entries from the options.

  The family buying library also reads the listing before the stage does. Its
  `buy` command's `select_settlement_for_matches`
  (`domains/api/buying/src/arkhai_api_buying/buy.py`) resolves each listing's
  proposal to the accepted escrow it selects through `kit/policy`'s
  `selected_settlement_artifact`, which reads only the listing's
  `accepted_escrows`, and skips a listing that resolves to nothing. It then keeps
  a copy of the listing, its `accepted_escrows` narrowed to that entry, and
  negotiation hands that copy to the stage's `listing_record` for a resumed run.
  On the raw options-only listing, selection would skip every such listing, and
  the kept copy, which carries an accepted escrow and no top-level demand, would
  record no release condition. So the buying library gains the selling library's
  twin hook: its `BuyerStage` protocol gains `negotiation_listing(listing)`, the
  listing its escrow path reads, which `AlkahestBuyerStage` answers with the view.
  A stage that does not define it reads the listing itself. The settlement
  composition asks its escrow stage for that listing, and
  `select_settlement_for_matches` resolves the proposal against it and keeps a
  copy of it, not of the raw match. The kept listing therefore carries the
  options' demands, and a resumed run records the selected option's release
  condition. A listing with accepted escrows is its own view, so API credits'
  buyer selects and records as today. (09 F1)

  The inference buyer's `VerifyingAlkahestStage` and its session delegate to these
  after their attestation check. The API-credits buyer CLI composes the stage
  unchanged. Both read a listing with accepted escrows as before.

Rejected:
- Publishing the compiled escrows beside the options, and recording the option
  whose escrow the proposal matches. An escrow carries no price, so the listing
  would state a price-less term beside each option, which this decision refuses.
- An accepted-obligation builder for Alkahest, so that a buyer's selection is
  accepted. It reaches `kit/alkahest`, the buyer's selection path, and the escrow
  verification shared with the VMs: the largest change, for the same result.
- The view inside `kit/alkahest`'s functions. They are shared with the VMs and
  bare metal, whose listings would gain a path they never take.
- Storing the view as the listing. It changes `listing_hash` and the published
  listing.

This section was added on the return from the round-1 implementation (workflow
log seq 15). The owner, relayed by the orchestrating session under the owner's
standing delegation (seq 16), confirmed that return and directed this remedy:
gated, and kept in the domain's Alkahest packages.

An offer states its usage rates on each settlement clause, in base units of that
clause's asset. `kit/settlement-runtime`'s `SettlementPublicationClause` gains an
optional `usage` list of the core model's entries, and each mechanism's builder
copies it into the `price` it hashes into `option_id`: the Alkahest builder into
its identity payload, the Arkhai-payments builder into its `SettlementPrice`. Usage
is stated per clause, which is per option, as D5 requires, so two options in one
asset (one token on two chains) may differ. Rejected: a per-offer usage map in the
builder's resources (keyed by asset, so two options in one asset cannot differ);
adding `usage` after building and re-deriving `option_id` in the domain (the
Alkahest builder's hand-built hash and core's would have to agree byte for byte
after the fact). (03 F2) Provisional configuration; planning may place it:

```toml
[[offers]]
served_model_name = "stub-instruct"
display_name      = "Arkhai stub instruct"
settlement_clauses = [
  { mechanism = "alkahest.v1", asset = "0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0", rate = "0.000000000000000001", per = "credit", usage = [{ per = "million_prompt_tokens", value = "0" }, { per = "million_completion_tokens", value = "0" }, { per = "request", value = "1" }], mechanism_input = { chain = "anvil", escrow_kind = "erc20_escrow_obligation_default" } },
]
```

The purchase rate stays the codec's one base unit per credit: each option carries
exactly one amount rate, of one per credit, and a quantity is the base units bought.

### D7 — One exact ceiling over the whole charge; the flat-charge guard follows the option

A record's charge is the ceiling of the exact sum of each token count times its
per-million rate divided by one million, plus the image units times the image rate,
plus the request rate, computed on exact decimals; zero for a failed record. One
ceiling over the whole sum keeps the charge deterministic across implementations
(the inference companion's reason for integers) now that a rate may carry a
fraction. Until metering exists, an inference option publishes only with zero
token and image rates and a request rate that is a whole number of base units of at
least one; the request charge the grant pins and the gateway charges is that rate,
and its cap rises from 2^53 − 1 to the uint256 domain (D3).

### D8 — Every family writer uses D9's rule; every reader accepts both forms

The authority's responses, like every form the family writes (D9), carry each
quantity, balance, consumed amount and charge as a JSON integer within 2^53 − 1 and
as decimal-digit text beyond it. Every response a released reader can meet is
therefore byte-identical to today's: the released API-credits storefront reads the
issuance result through a `strict=True` model with integer `quantity` and
`balance` (`marketplace-v0.4.0:domains/apicredits/src/arkhai_apicredits/settlement/credits_client.py`,
`CreditIssuanceResult`), and no released database holds a value beyond 2^63 − 1.
The authority's requests — issuance, consume, batched consume, adjust — the
purchase shape's `quantity`, and every family client, gate and buyer reading a
response accept a JSON integer or decimal-digit text, refusing a boolean, a
fraction, a sign, an exponent or surrounding space. Rejected: always-text responses
(the released storefront refuses them, against the compatibility Context owes it);
always-text with the storefront and service upgraded together (drops that
compatibility); loosening only the authority's own client contract (leaves the
released storefront broken). (03 F4)

Accepting both forms is permanent behaviour, not a compatibility path: it is the
family's reading of the two forms its own canonical rule writes, so no retirement
is owed (`docs/guidance/engineering/retiring-compatibility.md`). (03 F9)

### D9 — Canonical forms keep a JSON integer within range and use text beyond

In every canonical form the family computes — the issuance request digest, the
signed issuance evidence, the provision terms, the accepted-terms digest's input,
and every request body a family party signs over RFC 8785 (the storefront client's
issuance and adjust requests, `domains/api/client/src/arkhai_api_client/client.py`;
the gates' verify, consume and batched consume bodies,
`domains/api/gate/src/arkhai_api_gate/signing.py`) — a value within RFC 8785's
integer domain stays a JSON integer, and a value beyond it is decimal-digit text.
Without the signed bodies, an issuance of 10^20 credits or a consume of D7's
10^16-base-unit request charge would fail at signing before the authority's
acceptance is reached (03 F5). Every digest a released stack computed, and every
pin in `domains/api/tests/fixtures/pins/issuance_pins.json`, stays byte-identical,
as the api family's rule that an absent field leaves digests byte-identical keeps
them. Always-text was rejected: every digest changes, and a released stack's
recorded digests would no longer be recomputed. A versioned digest was rejected: it
needs machinery to accept both versions. negotiation-protocol's rule that canonical
wire forms carry uint256 values as text covers negotiated scalars, which this
change does not touch.

### D10 — Storage holds any uint256 value

The authority's balance, quantity, result-balance, consumed-amount and
request-charge columns become decimal-digit `TEXT` through an appended migration
that rebuilds their tables, carrying every released row's value unchanged.
Arithmetic stays in Python under the authority's existing lock, and issuance,
top-up and `adjust` refuse a result beyond the uint256 domain, naming it.

The rebuild is non-additive, which `docs/guidance/engineering/persistence.md`,
"Schema changes", admits only through expand and contract or an explicit contract.
Expand and contract exists so that two versions of a service can share a database
while one replaces the other; here none can: no two versions of a service share its
database, a deployment stopping the old before the new opens it
(`docs/guidance/engineering/migrations.md`, "No two versions share a database"),
and the migrations after a chain's baseline fail forward with a backup taken before
every upgrade (`docs/guidance/repository/migrations-at-startup.md`, "Migrations fail
forward"). That contract admits the one-step rebuild. The authority's
migration-chain test runs it from the released API-credits schema's floor fixture
and proves every key's balance, grant's quantity and result balance, consumption
event's amount and pinned request charge reads back unchanged. Rejected: expand and
contract (doubled migrations and a retirement row, guarding against a shared
database the repository rules out). (03 F7)

The quota ledger keeps its schema. `kit/site`'s `capacity_buckets.total_units` and
`capacity_reservations.units` are service-maintained mirrors of one dimension the
composition root names; the `capacity`/`dimensions` JSON is the ledger's source of
truth, and its values serialize as Python integers, exact at any magnitude
(`kit/site/src/market_site/ledger.py`). The ledger computes with them exactly too:
its dimension sums and differences, and the projection digest's normalization, run
in a 100-digit decimal context that traps `Inexact`
(`kit/site/src/market_site/exact.py`), where the default context's 28 significant
digits would round a dimension past 10^28, ten billion tokens at eighteen decimals,
when a reservation is subtracted from it. Every declared capacity and claimed amount
is bounded where it is read by the places its digits occupy, not by how many digits
it has: an integer part of at most 78 digits, so any uint256 value, and at most 18
fractional digits, so an amount spans at most 96 digits and any sum or difference
of such amounts fits the context. An amount beyond the bound — `2**300`, or an
exponent form such as `1e-90` or `1E+79` — is refused, a declaration as
`invalid_amount` and a claim with a `ValueError` naming the bound, each 422 at the
routes, with nothing written. A reserve also computes what it leaves before it
writes its hold, refusing a result the context still cannot carry, so no claim
leaves a hold that breaks the site's later snapshots. A released `kit/site` (0.14.0,
0.15.0) accepted any finite non-negative amount, so a site upgraded from one may
store a declared capacity, or a hold against a resource, beyond the bound: such a
resource is offered, scheduled onto, admitted against and assigned for settlement
by nothing, and logged, as a row recording no pool is, so it stops no read of the
site's other resources; the operator's view reports its capacity as stored with
nothing available. Re-declaring it within the bound reads the stored row as it is
and repairs a capacity; releasing the hold repairs a hold. A deal already held on
such a resource waits for that repair. Nothing migrates (49 F1). The bound
refuses declarations and claims a released `kit/site` accepted — some of them, such
as a dimension whose every amount is near `1e-20`, computed exactly by 0.15.0 — so
it is an incompatible change to what the package accepts, and `kit/site` takes the
minor bump, 0.16.0, the change's one bump, the API-family authority's and both API
services' floors raised to it (49 F2). Rejected: refusing a stored row on read (one
row stops every read at its site, and its re-declaration with it); an upgrade note
telling operators to re-declare first (it rests on operators reading it, and a row
missed stays unrepairable); a patch bump argued as a bug fix (not every amount now
refused was mishandled). A non-integral amount is
stored as a float at rest, as before, so the exactness is for integral amounts,
which every credit and token dimension is. Rejected:
narrowing the exactness requirement to 28 significant digits (a ceiling inside the
denomination the change serves); computing a credit resource's availability in
`RouteLedger` with Python integers (a second copy of the kit's arithmetic) (38 F1);
bounding an amount by its count of digits (admits `1e-90`, whose difference from an
ordinary capacity the context cannot carry, and whose hold then broke every later
snapshot); only computing before the hold is written (a probe still matches a claim
its reserve refuses, and a declaration the context cannot carry is admitted);
only the bound (nothing catches a case it misses) (44 F1).
The api-family authority's quota
composition holds credits only as a dimension: it names a mirror dimension it never
declares, so its buckets carry no `total_units` and its reservations no mirrored
units, and it, and the Arkhai-payments stage's purchase-time hold
(`domains/api/selling-arkhai-payments/src/arkhai_api_selling_arkhai_payments/stage.py`),
claim and read credits through `dimensions` and `capacity` where they read `units`
today. So do the readers of a credit resource's availability that serve the
API-family storefronts, which read the snapshot's `available_units` today: the
selling library's quota guard (`arkhai_api_selling/negotiation.py`), its
listing-source check (`quota_listing.py`), and the listing derivation's
availability that both storefront roots take from `kit/capacity-publication`'s
`CapacityRuntime.availability()`. Each reads the credit dimension from a
snapshot row's `available` instead, through the selling library, and the kit
is unchanged. The authority and the purchase-time hold build their claim through one
vocabulary function, `arkhai_api.purchase.credit_claim`, so the hold the issuance
commits cannot diverge from the claim the issuance makes. (38 F2) This follows from credits being held as a dimension; with an
undeclared mirror, `available_units` reads nothing for a credit resource. A row whose `dimensions` or `capacity` is null is read through the mirror
(`ledger.py`, the fallbacks to `{mirror: units}`), so the plan proves from the
released schema's fixture that every released authority's quota rows carry them
before the mirror is renamed. No compute site migrates. `site-capacity` takes a
delta for the ledger's exactness and its bound, which every compute site composing
`kit/site` gets, and no other: the credit dimension is the authority's composition,
not the capability's. (44 F2) Rejected: widening the mirrors to `TEXT` (a released-schema rebuild at
every compute site for a value no compute site holds); keeping `INTEGER` mirrors
that carry credits with a bound (caps an 18-decimal purchase at about 9.2 tokens).
(03 F6)

The released API-credits storefront is owed none of these readers. The return from
section 11 (workflow log seq 49) found that the `marketplace-v0.4.0` storefront's
quota guard, listing-source check and purchase-time hold read only the scalar. The
orchestrating session's direction at seq 50 had the authority serve them from its
own ledger: the snapshot would report `available_units` again, and a `units`-only
claim would be read as credits. That direction is withdrawn (28 F1). It rested on a
false premise. The v0.4.0 storefront signs under `arkhai.market-request-signature.v2`,
and every authority refuses a version 2 request at admission
(`openspec/specs/marketplace-identity/spec.md`, "An authority MUST refuse a request
under `arkhai.market-request-signature.v2`";
`kit/authenticated-requests/src/market_authenticated_requests/core.py`, which
answers `400 unsupported_protocol`). So none of its requests reaches the ledger. The
operator handbook already says so ("Upgrading an API-credit pair to routes"). Even
admitted, its reserve would be refused, because its body carries no
`placement_key`, which `ReserveRequest` requires
(`kit/site/src/market_site/http_models.py`). The released storefront is owed its
persisted state, which the migration-chain proof above and D14's evidence reading
carry. Its requests are not owed, so the snapshot reports no `available_units` for a
credit resource, and a `units`-only claim stays refused.

### D11 — The gate ports and the buyer compute exactly

The TypeScript gate port carries balances and amounts as `bigint`, the Rust port as
an exact unsigned type with no `i64` or `f64` path, and the Python gate accepts
decimal-digit text; each refuses a value it cannot carry rather than rounding. The
buying library and its Alkahest stage scale prices by the quantity in exact integer
arithmetic, never through `float`. The ports' conformance session carries a balance
beyond 2^53.

### D12 — The inference filter specification's version 3 bounds usage rates through the option

```yaml
- {name: prompt_rate_max, query_name: prompt_rate, query_aliases: [prompt_rate_max], path: "$.settlement_options[*].price.usage[?(@.per=='million_prompt_tokens')].value", op: range, value_type: decimal_text, alias_kind: upper_bound, on_missing: fail, requires: [option_asset]}
- {name: completion_rate_max, query_name: completion_rate, query_aliases: [completion_rate_max], path: "$.settlement_options[*].price.usage[?(@.per=='million_completion_tokens')].value", op: range, value_type: decimal_text, alias_kind: upper_bound, on_missing: fail, requires: [option_asset]}
- {name: option_asset, path: "$.settlement_options[*].price.asset", op: in, value_type: string, on_missing: fail}
```

The asset filter MUST be named `option_asset`, replacing version 2's
`settlement_asset`, so the registry's same-option matching
(`core/registry/src/core_registry/api/filter_eval.py`, `_resolve` and `evaluate_all`)
requires a bound and its asset to hold in one and the same option; `decimal_text`
compares exactly. `rate_card_asset`, `prompt_credits_max`, `completion_credits_max`
and `settlement_asset` are removed, and the served shape describes `price.usage`
and drops `rate_card`. The specification's version rises from `2` to `3`; the
schema identity and its version are unchanged. Convention: the compute
specification's `option_asset`. Inference was never released, so the bump owes no
compatibility path.

### D13 — The usage-rate model lives in core beside the price model

The usage entry and its decimal-text validation live in `market_core.schemas`,
beside `SettlementPrice` and `RateValue`. No parser moves into a kit — the
decimal-text clause parsers already live in `kit/settlement-runtime` and
`kit/capability-pricing` — and the VM domain is untouched.

### D14 — A grant pins the selected option's price

The issuance projection fills the subject's accepted terms with the canonical JSON
of the selected option's `price`, the listing's attestation and their digest, and
its request charge with that option's request rate. The family's projection
receives the option: `Delivery` carries the settlement option the accepted
Agreement selected, which the settlement stage fills from the Agreement its
evidence names, and `IssuanceProjection` takes it beside the listing resource; API
credits' projection ignores it. For an Alkahest purchase of an options-only
listing, that option is the listing's own option, the one whose escrow the
accepted proposal is (D6, "Buying an options-only listing through an Alkahest
escrow"). Its `option_id`, price and usage rates are therefore those the buyer
selected from the published listing, and the projection pins that price. For a
listing with accepted escrows, the Agreement's option stays the one the escrow
path synthesizes, as today, and API credits' Agreement is byte-identical to its
form before this change. The settlement evidence every family purchase stores
gains the selected option, `settlement_option` in its `delivery` payload, API
credits' included, under the same schema version 1. (09 F3) The field stays
optional in the family's `Delivery`: `marketplace-v0.4.0`'s API-credits storefront
stored its evidence under that kind and version with no option, the storefront
adopts that table, and such evidence still issues, API credits' projection
pinning nothing. This is the system's permanent reading of that form, not a
compatibility path with a retirement: settlement evidence is retained and read for
its purchase's life, by the status projection and a re-driven delivery, so no
release can be named after which none is read. A domain whose projection pins the option sets the family
bundle's `pins_selected_option`, and its delivery refuses evidence naming none
before anything is issued; inference sets it, inference evidence never having
been released. (17 F2) The inference gateway no longer reads a charge or
terms from one option: each inference key is charged the request charge its grant
pins, which every inference issuance pins, so the offering's default charge is
zero, as the gateway service's unlisted path already sets it, and its
`current_terms` is absent, which the default verification hook admits. Rejected:
the projection reading the Agreement by digest itself (it gains I/O); a set of
every option's terms as `current_terms` (no proof format reads it). (03 F3) The materialization carries the
accepted listing and the selected option, and its codec refuses a price other than
that option's. A top-up whose selected option's price differs from the pinned one
is refused by the existing rule that a key is scoped to its first grant's terms
digest; no new rule is needed.

### D15 — API credits takes no requirement change of its own

API credits already prices through the envelope, with whole per-credit rates and no
usage rates. Its wire and storage change through `api-family` (D8–D10); its own
requirements are unchanged, and `api-credits` leaves the change's modified
capabilities.

### D16 — The overlap with metering is noted on `meter-inference-usage`'s row

`meter-inference-usage`'s delta prices consumption "by the grant's recorded card",
which D14 replaces with the selected option's price, and both changes edit the
charge derivation. A note on that change's row of the change index says its design
reads this one; no dependency is recorded. Decided by the owner, answered by the
orchestrating session under the owner's standing delegation, against the
recommendation to note it on this change's row.

### D17 — The acceptance boundary follows the settlement non-goal

The inference storefront composes only Alkahest (inference, "Alkahest is the only
inference settlement mechanism"), and fiat settlement for inference is
`settle-inference-through-arkhai-payments`'. This change proves that an
18-decimal-token inference listing publishes, filters, settles through Alkahest and
charges exactly beyond 2^53 base units, and that a `USD/2`-priced inference option
validates, filters and derives its charge exactly; settling a USD price for
inference is that change's.

### Implementation cadence

Two rounds, each one session, each reviewed before the next:

1. **The envelope** (D1, D2, D5–D7, D12–D14): core's `usage` list and option
   identity, the publication clause's `usage` and both mechanisms' builders, the
   selling library's dropping of compiled escrows, the projection's selected
   option and the gateway's offering, the API family's Alkahest packages'
   view of an options-only listing and the Agreement's matched option, with
   the selling and buying libraries' `negotiation_listing` hooks, the inference codec, offer
   configuration and retired escrow path, the charge derivation and flat-charge
   guard, the pinned terms, the filter specification's version 3, the buyer
   plugin's bounds, and the documents. All of it is unreleased form.
2. **Exactness** (D3, D4, D8–D11): the authority's and purchase shape's wire
   forms, the canonical digests and signed bodies, the authority's migration with
   its migration-chain test, the authority's credits-as-dimension quota
   composition, the gate ports and the buyer's arithmetic. These touch released
   forms. The two rounds stay one change, as the design session settled: the
   dependent `settle-inference-through-arkhai-payments` needs only round 1, and
   can be designed meanwhile, so its implementation waits on round 2's closeout;
   splitting at this boundary was weighed (03 F10) and declined as a second
   closeout for no change in what either half delivers.

## Notes for planning

- The raw readers of `price.rates` the owner's check found stay unchanged under D1;
  a test proves an option with `usage` reaches each mechanism reader with the same
  `rates` it had.
- Under D10, no `kit/site` migration is appended; a migration-chain test from the
  released API-credits schema proves its quota rows carry `capacity` and
  `dimensions` before the authority's mirror dimension is renamed.
- A compatibility test proves the released API-credits buyer, middleware and
  storefront parse the authority's and storefront's new wire forms (D8). It claims
  no released request reaches an authority, since each is refused at admission
  (D10).
- D6's view of an options-only listing is proven in both Alkahest packages over
  one fixture listing, and an inference listing is bought through its option's
  escrow end to end, at application integration through the inference
  storefront's negotiation suite and in `e2e_inference_deal`.
- A test pins an API-credits Alkahest acceptance to fixtures recorded from the
  landing branch's code before this change: the Agreement's bytes
  (`agreement.model_dump_json(exclude_none=True)`, `listing_hash` included) and
  the buyer's release-conditions record. This proves that a listing with accepted
  escrows takes today's path.
- The return amends the round-1 sections that met it: the selling library (the
  `negotiation_listing` hook beside the escrow drop and the delivery's option,
  and `OfferSettlementTerms`' docstring, which still says the seller's selection
  matches options alone and is rewritten to describe the drop and the view,
  09 F4), the inference storefront (the guard's refusal of the two unbuyable
  pairs of options, 09 F2, and the deal proposing the option's escrow), and the
  end-to-end deal. The Alkahest packages' view, the buying library's
  `negotiation_listing` hook and the Agreement's matched option are their own
  slice, between the selling library and the inference storefront (09 F1).
- The buying library's hook is proven where `buy` selects: an options-only
  listing is kept, its proposal resolves to its option's escrow, and the kept
  listing's release-conditions record names that option's demand; a listing with
  accepted escrows selects and records as before.
- An option compiled from a clause carrying `usage` hashes it in both builders;
  a test proves the Alkahest builder's hand-built identity and core's
  `derive_settlement_option_id` agree on it.

## Open Questions

None.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 — usage rates sit in a `usage` list inside the option's price | `openspec/specs/negotiation-protocol/spec.md`, "A priced option may state usage rates", "Deterministic option identity" and "Uint256-safe negotiation values" (archive); `openspec/specs/deal-lifecycle/spec.md`, "A settlement option states price, settlement and lifecycle" (archive); `openspec/specs/settlement-configuration/spec.md`, "Settlement options keep mechanism-owned parameters opaque" (archive); `docs/development/ARCHITECTURE.md#terms` (the **Usage rate** row, in place of **Rate card**); why `price.usage` and not `price.rates` or a card: `openspec/specs/inference/architecture.md#one-pricing-layer` |
| D2 — a usage rate is in base units of the option's asset, fractions admitted | `openspec/specs/inference/spec.md`, "Usage rates are exact decimal text in each option's price" (archive); `openspec/specs/inference/architecture.md#one-pricing-layer` (why not display units) |
| D3 — quantities and balances are exact uint256 values | `openspec/specs/api-family/spec.md`, "Quantities and balances are exact beyond 2^53" and "The purchase shape admits two key dispositions and an exact quantity" (archive); `openspec/specs/inference/spec.md`, "Purchase is priced in settlement-asset base units" and "Issuance identifiers are inference-labelled and agree across the boundary" (archive); `openspec/specs/api-family/architecture.md#service-roots-and-the-capacity-profile` and `#the-gate` |
| D4 — a balance is whole base units; each charge rounds up | `openspec/specs/inference/spec.md`, "Usage record and deterministic charge derivation" (archive); `openspec/specs/inference/architecture.md#usage-charge-and-evidence` (why balances stay whole) and `#current-limits` (a finer asset for finer charges) |
| D5 — each option carries its own asset and usage rates | `openspec/specs/inference/spec.md`, "Purchase is priced in settlement-asset base units" (archive); `openspec/specs/inference/architecture.md#one-pricing-layer` |
| D6 — inference publishes settlement options only, its usage rates per clause; an Alkahest escrow buys an options-only listing through a view | `openspec/specs/inference/spec.md`, "Purchase is priced in settlement-asset base units" (archive); `openspec/specs/settlement-configuration/spec.md`, "Settlement options keep mechanism-owned parameters opaque" (archive), and `openspec/specs/settlement-configuration/configuration.md#settlement-consumer-configuration-and-cutover` (a clause's `usage`); `openspec/specs/cli-query-language/architecture.md#publication-uses-the-same-clause-carrier` (the `usage.<per>=<value>` term); `openspec/specs/api-family/spec.md`, "An Alkahest escrow buys an option of a listing that publishes no accepted escrow" (archive); `openspec/specs/api-family/architecture.md#mechanism-stages` (the view, its gate, the two `negotiation_listing` hooks, the Agreement's matched option, the unbuyable pairs, the rejected alternatives) and `#negotiation-publication-and-lifecycle` ("Escrow handling": the compiled escrows dropped under `escrow_mechanism=None`); `openspec/specs/inference/architecture.md#role-composition-over-the-family-kit` (offers by clause, no compiled escrow, the publication guard); `docs/development/ARCHITECTURE.md#terms` (the **Configured offer** row) |
| D7 — one exact ceiling over the whole charge; the flat-charge guard reads the option | `openspec/specs/inference/spec.md`, "Usage record and deterministic charge derivation" and "Only request-priced options are publishable without metered consumption" (archive); `openspec/specs/inference/architecture.md#usage-charge-and-evidence` and `#current-limits` |
| D8 — every family writer uses one rule; every reader accepts both forms | `openspec/specs/api-family/spec.md`, "Quantities and balances are exact beyond 2^53" (archive); `openspec/specs/api-family/architecture.md#the-gate` (permanent behaviour, not a compatibility path) |
| D9 — canonical forms keep a JSON integer within range and use text beyond | `openspec/specs/api-family/spec.md`, "Quantities and balances are exact beyond 2^53" and "The issuance subject may carry accepted terms" (archive); `openspec/specs/api-family/architecture.md#the-gate` (the signed bodies, and why not always-text or a versioned digest) |
| D10 — storage holds any uint256 value; credits are a quota-ledger dimension; the ledger is exact and bounded | `openspec/specs/api-family/spec.md`, "Quantities and balances are exact beyond 2^53" (archive); `openspec/specs/api-family/architecture.md#service-roots-and-the-capacity-profile` (the `TEXT` columns, the one-step rebuild's contract, credits as a dimension, `credit_claim`); `docs/operator-handbook.md#the-authoritys-exact-amount-migration`; `docs/development/DEPLOYMENT_AND_CONFIG.md` (the authority chain's `20261213_001_exact_amounts`, written with the code); `openspec/specs/site-capacity/spec.md`, "Multidimensional capacity accounting" (archive); `openspec/specs/site-capacity/architecture.md#private-accounting` (the exact context, why the bound counts places rather than digits, and rows stored beyond it) |
| D11 — the gate ports and the buyer compute exactly | `openspec/specs/api-family/spec.md`, "Quantities and balances are exact beyond 2^53" (archive); `openspec/specs/api-family/architecture.md#the-gate`; `domains/api/gate-ports/typescript/README.md`, `domains/api/gate-ports/rust/README.md` and `domains/api/gate-ports/conformance/README.md` (written with the code) |
| D12 — the filter specification's version 3 and `option_asset` | `openspec/specs/inference/spec.md`, "Discovery under the inference schema identity", "One listing is one served model" and "The buyer plugin discovers by model card under the inference schema" (archive); `openspec/specs/inference/architecture.md#comparing-prices` |
| D13 — the usage-rate model lives in core | No permanent destination: where a model lives in code is the code's |
| D14 — a grant pins the selected option's price | `openspec/specs/inference/spec.md`, "The issuance projection names the served model and pins the accepted terms", "The delivery's public result carries the accepted card" and "The gateway admits only paid requests for listed models" (archive); `openspec/specs/api-family/spec.md`, "The issuance subject may carry accepted terms" (archive); `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal path" (archive); `openspec/specs/inference/architecture.md#the-price-at-issuance` (retitled from "The rate card at issuance") and `#verification-seams` (the hook receives the accepted terms and no current terms); `openspec/specs/api-family/architecture.md#the-accepted-listing-and-the-issuance-projection` (the delivery's selected option, optional, refused when missing under `pins_selected_option`) and `#the-gateway` (each key charged its pinned rate) |
| D15 — API credits takes no requirement change | No permanent destination: it records that API credits' own requirements do not change |
| D16 — the overlap with metering is noted on `meter-inference-usage`'s row | No permanent destination: the note on that row of `openspec/changes/README.md` |
| D17 — the acceptance boundary follows the settlement non-goal | No permanent destination: the boundary against `settle-inference-through-arkhai-payments`, whose row owns fiat settlement for inference |
| Roadmap currency | `docs/development/ROADMAP.md`, Goal 10: this change's gap row removed; the current state states usage rates in each option's price, no rate card, the version-3 filter specification, the pinned selected option, and quantities and balances exact beyond 2^53; the paragraph on a monetary `asking_rate` rewritten to what option usage rates make of it; the completion test's "rate cards" read as usage rates |
| Campaign index currency | `openspec/changes/README.md`: this change's row `in closeout`, its notes rewritten, then linked to its archive directory; the unowned `rate_card.asset` row it owned was already gone; the inference goal's graph lines unchanged, its dependent released at archive cleanup |

The archive writes the `spec.md` of `inference`, `api-family`,
`negotiation-protocol`, `deal-lifecycle`, `settlement-configuration`,
`test-compatibility` and `site-capacity` from the seven deltas; after it, the
`inference` Purpose's "rate card" and the api-family scenario "Metering reads the
accepted card", which no delta renames, are reworded to the accepted terms in the
permanent specifications.
