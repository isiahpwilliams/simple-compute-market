# Design — api-family prices in the shared envelope, exact beyond 2^53

## Context

An inference listing states its consumption price in the model card's
`rate_card`: integers in base units of an `asset` the card names beside the
settlement option's own (`domains/inference/src/arkhai_inference/listings/models.py`,
`InferenceRateCard`), and the listing codec refuses an option in any other asset
(`listings/pricing.py`, `validate_listing_rates`). Whole base units cannot name a
fraction of one: on a two-decimal currency (`USD/2`, a cent as its base unit)
$0.075 per million tokens is 7.5 base units and is unrepresentable
(`openspec/specs/inference/architecture.md`, "Recorded limits").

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
`domains/inference`. Inference is owed no compatibility; API credits' persisted
state, its released middleware, buyer and storefront are. The compute site ledger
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
The edits are `SettlementPrice`, the Alkahest kit's own option-identity payload
(`settlement_config.py`, which hashes `price` itself) and the new readers. The
option identity covers `usage` when present (negotiation-protocol, "Deterministic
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

The offer states the usage rates in base units of each option's asset, beside its
clauses (provisional; planning may place it):

```toml
[[offers]]
served_model_name = "stub-instruct"
display_name      = "Arkhai stub instruct"
settlement_clauses = [
  { mechanism = "alkahest.v1", asset = "0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0", rate = "0.000000000000000001", per = "credit", mechanism_input = { chain = "anvil", escrow_kind = "erc20_escrow_obligation_default" } },
]
usage = { "0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0" = { million_prompt_tokens = "0", million_completion_tokens = "0", request = "1" } }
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

### D8 — Responses carry decimal-digit text; requests accept an integer or text

The authority's responses carry every quantity, balance, consumed amount and
charge as decimal-digit text. Its requests — issuance, consume, batched consume,
adjust — and the purchase shape's `quantity` accept a JSON integer or decimal-digit
text, refusing a boolean, a fraction, a sign, an exponent or surrounding space. The
released middleware reads `int(...)` of the text and sends integers the authority
keeps accepting. A sender that may meet a released receiver — the buyer's provision
terms, read by a released storefront — sends a JSON integer within 2^53 − 1 and
decimal-digit text beyond it, the canonical rule of D9. Accepting text only was
rejected: it refuses the released middleware. A JSON integer within range on every
response was rejected: two wire forms for one field.

### D9 — Canonical forms keep a JSON integer within range and use text beyond

In the issuance request digest, the signed issuance evidence and the provision
terms, a value within RFC 8785's integer domain stays a JSON integer, and a value
beyond it is decimal-digit text. Every digest a released stack computed, and every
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

`kit/site`'s `capacity_buckets.total_units` and `capacity_reservations.units` are
service-maintained mirrors of one dimension; the `capacity`/`dimensions` JSON is
the ledger's source of truth (`kit/site/src/market_site/ledger.py`). Their migration
is a mirror rebuild to `TEXT` that leaves the ledger's semantics, and the compute
ledger's, unchanged; the dimension values a JSON body carries are already exact.
Each service runs its own copy of the `kit/site` schema, so the migration runs at
every deployed compute site as well as at each api-family authority: it is planned
under `docs/guidance/repository/migrations-at-startup.md` with a migration-chain
test from the released schema. A SQL aggregate over a mirror moves into Python only
as far as the mirrors need. Keeping `INTEGER` with a bound was rejected: it caps an
18-decimal purchase at about 9.2 tokens.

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
its request charge with that option's request rate. The materialization carries the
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
   identity, the Alkahest kit's identity payload, the inference codec, offer
   configuration and retired escrow path, the charge derivation and flat-charge
   guard, the pinned terms, the filter specification's version 3, the buyer
   plugin's bounds, and the documents. All of it is unreleased form.
2. **Exactness** (D3, D4, D8–D11): the authority's and purchase shape's wire
   forms, the canonical digests, the authority's and `kit/site`'s migrations with
   their migration-chain tests, the gate ports and the buyer's arithmetic. These
   touch released forms.

## Notes for planning

- The raw readers of `price.rates` the owner's check found stay unchanged under D1;
  a test proves an option with `usage` reaches each mechanism reader with the same
  `rates` it had.
- Under D10, the `kit/site` migration is appended to its own chain, so every host's
  chain carries it; the compute provisioner's migration-chain test runs it from the
  released schema.
- A compatibility test proves the released API-credits buyer and middleware read
  the authority's and storefront's new responses (D8).

## Open Questions

None.

## Design promotion record

Filled at closeout.
