# Inference Architecture

The [normative contract](spec.md) defines the inference domain's vocabulary —
its listing, its pricing, its usage record and charge, its usage evidence, and
its discovery — and the roles that sell under it. This document explains the
shape of the market, how the roles compose the `api` family kit, and why each
part is cut as it is.

## Market shape

A seller serves a model and sells requests against it to many buyers at once. A
buyer compares sellers per model on context length, quantization, and price per
token, buys credits through any settlement mechanism the listing accepts, and
receives a bearer credential.

```text
model-card listing
      ↓ quantity-priced negotiation, one base unit per credit
verified settlement
      ↓ issuance pinning the selected option's price
key balance in the option asset's base units
      ↓ consumption priced by the pinned usage rates
usage record → deterministic charge → usage evidence
```

The domain owns the shapes a buyer compares on: a model card, the usage rates
each settlement option's price states, and a usage record. It does not decide
what a storefront sells or what it charges. Converting money into a balance is
the settlement mechanism's and is opaque to the domain; how a storefront prices
its balance against tokens is the storefront's declaration, made in each
option's usage rates; and whether two storefronts'
listings are comparable is whatever the operator of the registry they publish
to enforces. A registry is a model catalogue separated from payment, routing,
and the provider relationship, and nothing promises compatibility between
registries, nor within one unless its operator imposes it.

Inference is a domain beside API credits, not a field on its listing, because
the vocabulary differs and the meaning of a credit does not. An API-credits
listing names a service; nothing on it says what is served, at what context
length, in what quantization, or what a unit of usage costs. A model card on
that listing would make every seller of any API carry a context length, and one
buyer plugin interpret two comparison surfaces.

## One listing, one served model

The registry compares listings, not sellers, so each answer to "who serves this
model under this price with this context length" is a listing: a seller serving
six models publishes six, each carrying one model card. A catalogue of models
inside one listing would let a filter match on any entry, so a price bound on
one model would surface a listing because another model was cheap. One model
per listing makes every filter mean what it says.

A listing is derived from one route the provider's operator registers at the
inference authority, so the served model's facts are the route's: its
`inference.route.v1` resource block states the model identity, served name,
weights, interface style, limits, quantization, architecture, supported
parameters and provenance, and the card publishes them as registered. What the
storefront adds is commercial — a display name, and the settlement clauses
whose options carry the prices — from its configured offer for the route's
`served_model_name`. Two builds of one model are
two routes with one `model_id` and two served names, and so two listings. The
route's address is the one buyers call, and in the inference stack it is the
gateway's, which admits only paid requests: registering the model server's
address would send a buyer's key past it. The card states no address; a buyer
receives the route's at issuance.

### Model identity

`model_id` is asserted by the seller. The domain keeps no list of models: which
models are sold is the storefront's business, and which a registry admits is
its operator's. What the domain owns is a derivation rule, shipped as a pure
function, so two sellers of the same weights arrive at the same string without
anyone minting it:

- weights with a public upstream: the upstream owner and repository name,
  lowercased, with revision, branch, and quantization suffixes stripped;
- private weights: the model owner's namespace, not the seller's;
- a fine-tune: the fine-tuner's namespace, because it is different weights.

The rule is a SHOULD. A registry operator who wants convergence enforced
narrows `model_id` in the filter specification the registry serves, to an
enumeration or a pattern. That is curation in the right place, an operator's
policy outside the registry service, which never mints, resolves, or aliases an
identifier.

Quantization and context limits are explicit fields and not parts of the
identifier, so "every listing of this model" and "this model at fp8" are
each one query and one fact has one name. `artifact_ref` names the weights
served under any scheme, `artifact_digest` optionally pins them, and
`display_name` is a mutable label with no identity role. All are seller
assertions, as every published field is.

### Provenance and the model owner

`provenance` is required and filterable: `self-hosted`, or `resold` for a
listing fronting a model someone else hosts, which is a legitimate listing
stated as such. A listing may name a `model_owner` principal distinct from the
seller, for weights owned by a party that does not serve them. Nothing pays
that owner and the card has no royalty field: settlement already carries a
list of obligations each with its own payer and claimant, so paying a second
party is wiring a later domain adds, not a change to this card.

## One pricing layer

A listing states its price once, in its settlement options. Each option's
`price` carries its `asset`, its one amount rate of one base unit per credit,
and a `usage` list of the rates consumption is charged at: per million prompt,
completion and cached prompt tokens, per image unit, and per request. One credit
is one base unit of the option's asset, `quantity` at purchase is the number of
base units the buyer puts on the key, and the usage rates are prices in that
asset. The number a buyer sees in the option is the number a meter charges and
the number the balance is kept in, so there is one authoritative figure and a
rate bound in a registry query means what it says within an asset. Every
settlement mechanism, issuance path, and top-up flow applies unchanged, because
a purchase is still a quantity of credits at a per-credit rate, and the rate is
always one.

The usage rates sit in `price.usage`, not in `price.rates`. In core, `rates` are
the obligation fields a mechanism fills, and every reader of them — the uint256
check of a rate's value, Alkahest's obligation filling, the refusals of a
non-amount rate, the checks that an option has rates — would read a usage rate
as one. A usage entry fills no field, so a list of its own leaves every such
reader reading what it read before, while the option's identity covers the list,
and a buyer's selection pins the usage rates with the rest of the price. The model card carries no rate card: one would state the price a second
time, beside the option's, in an asset of its own, and the two could disagree.

A usage rate is in base units of its option's asset and may carry a fraction:
$0.075 per million tokens on `USD/2` is `"7.5"`, and 0.15 of an eighteen-decimal
token per million is `"150000000000000000"`. Display units would need every
reader — the registry, the authority, a meter, the buyer — to know the asset's
exponent, which for an Alkahest token is chain metadata none of them holds, and
a registry bound would compare figures whose scale it cannot see. A value is
exact decimal text without an exponent, read as a `Fraction`, never through
binary floating point, because canonical JSON has no number form above 2⁵³ − 1
and both the published listing and the usage evidence are signed canonically;
token counts stay plain integers, the magnitude living in the charge.

Each option is self-contained: its usage rates are in its own asset, and the
options of one listing may name different assets, so one listing can take an
eighteen-decimal token beside a fiat asset, each at its own rates. One asset for
every option would repeat identical rates in each, a second statement of one
price, and a rate bound would still read each option in its own asset. The codec
requires every option to advertise exactly one amount rate, of one per credit,
so no published price is left to a seller's configured floor, and requires the
prompt and completion rates, reading an omitted cached-prompt, image or request
rate as zero.

A credit as an abstract unit each seller denominates would break comparison:
one seller at one base unit per credit listing 500 credits per million tokens
and another at a hundred base units per credit listing 5 charge the same real
price and show numbers a filter cannot relate.

### The price at issuance

Issuance pins the selected option's price. The accepted Agreement names the
option its buyer selected; the settlement stage carries it in the delivery, and
the issuance projection fills the grant's accepted terms with that option's
`price` and the listing's attestation, their digest, and the request charge with
the option's request rate. A domain that pins the option, as inference does,
refuses settlement evidence that names none before anything is issued, so no
inference key pins no charge. The materialization is the record of that grant,
carrying the accepted listing and the selected option, and its codec refuses a
price other than the one the option's `option_id` was derived from. A grant that
records the price it was issued under lets a seller's republication reprice new
purchases only: credits already bought consume at the rate the buyer saw when
paying, after the settlement mechanism has closed and the buyer has no other
recourse. A top-up under another option's price is refused by the rule that a
key is scoped to its first grant's terms digest.

### Comparing prices

The registry filters on the authoritative figures: upper bounds on an option's
prompt and completion usage rates, compared exactly as decimal text, each
co-requiring `option_asset`, the option's `price.asset`, so the registry refuses
a bound without one. The registry's same-option matching holds a bound and its
asset in one and the same option, which is why the asset filter reads the
option and not the listing: a listing with a cheap option in one asset and a
dear one in another would otherwise match a bound in the dear one's asset. No
derived price field is published, because a derived figure can drift from what
it is computed from and a buyer accepting on it would be charged a price they
did not see. Comparing across assets needs an exchange rate the registry is no
authority on, and stays with the client.

## Usage, charge, and evidence

The charge a request costs is the kind of interpretation independent
implementations of a market must agree on, so the domain defines it as a pure
function of a usage record and a pinned price: the ceiling, to a whole base
unit, of the exact sum of each token count times its per-million rate over a
million, the image units times the image rate, and the request rate. One ceiling
over the whole sum, on exact decimals, keeps the charge deterministic though a
rate may carry a fraction, and is never more than the sum rounded part by part.
Balances and charges stay whole base units: every settlement amount is whole,
and a fractional balance would carry a fraction through every consumption
amount, port and column. A cancelled request is charged for what was produced,
because the seller did the work; a failed one costs nothing, because the buyer
got nothing. A record's prompt tokens exclude the cached prompt tokens it counts
separately, which matters to whatever fills a record from an upstream that
reports cached tokens as a subset.

Usage evidence carries the record, the pinned price, the derived charge, and
the grant and fulfillment identities, and never the bearer secret, the prompt,
the completion, or the response. Verification binds a body to the grant and the
request its consumer expects, since a body is self-consistent for any of each.

## Attestation

The model card may carry an attestation envelope, and usage evidence a digest
reference to a proof held elsewhere. The evidence carries a reference and not an
envelope because an opaque field in signed, durable evidence could carry a
prompt or a secret, and the format has to keep it secret-free whatever a
producer does. Both fix where a proof attaches, to the listing for what the
seller claims to run and to each usage record for what served a request, so a
trusted-execution proof lands as a new `kind` and not a change of shape.
Nothing verifies either, a value in the envelope is a seller's assertion, and
the registry exposes neither as a filter.

## Identities and the admission authority

A marketplace principal negotiates and buys; a bearer credential admits a
request; canonical ownership decides who may top up a key. The three stay
separate: the bearer credential is delivery of what was bought, and its balance
authorizes payment for nothing else. A deployment that adds a spending
authority does so beside these.

The usage record is the seam at which a rating or billing platform attaches,
downstream of the authority holding keys, grants, pinned prices, and
balances. Such platforms assume one merchant billing many customers and sit
outside the request path, so putting one on the admission path would make every
seller depend on a third party's availability to serve a request.

## Composition

Inference is a domain of the `api` family. Its provision intent is the family's
purchase shape bound under the inference kind, because the purchase layer is
the same as API credits': a quantity of credits onto a new or an existing key.
What differs between the two domains is the listing and the consumption.

The domain binds the family's shapes and does not copy API credits' roles. The
roles of a market selling prepaid bearer access are one machinery, shared
whole: issuance and its digests, the authority's key service and ledger, the
storefront's settlement composition, and the buyer flows do not depend on what
is served. So the family's vocabulary and kit hold them, and a domain
contributes its listing schema, its route's resource block and publication,
its publication guard, its materialization, and its wiring.

An inference storefront is its own executable on the storefront shell,
registered as a storefront domain as API credits is, and not one of the compute
contributions the VM storefront executable selects. Its listing therefore binds its route's quota
resource in the authority's ledger and the pool the route is declared in, not a
compute shape's capacity binding.

## Role composition over the family kit

Four distributions compose the market, each a thin root over the family kit:
the storefront, the authority service, the gateway executable, and the buyer
plugin. The issuance label and the accepted-terms payload live in the domain
package, because two roots use each and one composition root cannot import
another: the storefront and the service compose the label, and the storefront
and the gateway build the terms payload.

The storefront fills the family's selling contributions. It derives its cards
from routes and configured offers, with no publish request, publication
mapping, listing seed, or `publish` command: its route publication
(`route_model_card` in `inference_storefront.model_card`) fills a card's served
facts from the route's view, its display name from the configured offer, and
its resource, site and offering mode from the route, and refuses a configured
offer stating a served fact or any term the card does not know, a rate card
among them. A card is therefore bound to its
route's resource, and the derivation refuses one that names another resource
or service than its route's. The card carries no pool: the derivation resolves
the route's pool, and the listing's durable binding records it.

The listing's prices are its settlement options', each compiled from one
settlement clause of the configured offer. A clause states its asset, its rate
and its `usage` list, and the mechanism's option builder copies the list into
the option's `price` before deriving its `option_id`, so each option's usage
rates are its own clause's and two options in one asset — one token on two
chains — may differ. A per-offer usage map keyed by asset could not tell those
two apart, and adding the list after the option is built would leave the
Alkahest builder's own identity hash and core's to agree after the fact. The
storefront publishes no accepted escrow: an accepted escrow carries no price, so
a listing publishing one beside an option would state a price-less term the
codec refuses. Its container composes the selling library with no escrow
mechanism, and the library then drops the escrow wire, and its demand, that the
Alkahest builder compiles beside each option, which stay under the option's own
`settlement.accepted_escrow`. An escrow buys such an option through a view of
the listing that the API family's Alkahest packages build
([API family, "Mechanism stages"](../api-family/architecture.md#mechanism-stages)).
Some pairs of options one escrow proposal cannot tell apart — two on one chain
and escrow contract in different tokens, or two equal in chain, escrow contract,
literal fields and release condition — and the publication guard refuses a
listing carrying one, naming both options, rather than publish an option no
buyer can buy.

The storefront's issuance projection names
the served model as the digested service, so a grant is bound to what the
gateway admits in a request's `model` field; the convergent `model_id` stays in
the accepted listing the kit pins, and the address is the route's, which
issuance returns and the delivery records. Its public-result extension places
the contract's materialization in the delivery, built from the accepted listing
and the selected option with the settlement reference the delivery context
carries,
so the public record cannot show a buyer a rate they did not accept. The
storefront composes no dispute policy, because it settles through Alkahest
alone and reads no dispute authority.

The accepted terms then exist in three places, each with one role and all bound
by one digest: the storefront's accepted-listing artifact, which is the issuance
input and the seller's record; the authority's `grant_terms` row, which
consumption is charged against; and the public materialization, which is the
buyer's and an auditor's copy.

The storefront starts without its dependencies. It refuses at startup only what
waiting cannot repair — an unset authority address, a missing signing
credential or authority trust set, an unreadable capacity configuration, a
settlement priority naming a mechanism it does not compose — and otherwise
waits: derivation waits for the authority, the chain probe owns the chain
clients, and readiness reports a chain that does not answer. Its `listings`
command is a client of the running storefront. The seller is one
account, the one its wallet key signs as.

The authority service is the family authority composed under the inference
label, on its own database, which the family authority chain builds. It has no
shared-secret gate behind its signed authentication and refuses to start
without a signing credential and a trusted role.

The gateway executable is the address its route registers. It reads the
listing it fronts from the storefront that published it, since a registry's copy can lag a republication and the two are
deployed together. It finds the listing by the quota resource and served model
name it is configured with, reading every page of the storefront's open
listings and refusing readiness on zero or several matches, and retries until
the storefront has published. It validates the listing, refuses one that is not
request-priced, and projects it to the family's gateway offering, which charges
no default amount and states no current terms: each key is charged the request
rate its own grant pins, which verification returns, so the options of one
listing may charge different rates. It signs
toward the authority as the `service` role.

The buyer plugin fills the family's buying contributions and compiles its
discovery filters from the specification the registry serves, so it encodes no
rule pairing a rate bound with an asset. Its one settlement stage carries the
purchase-time verification hook.

## Verification seams

The contract fixes where a proof attaches; the roles carry the seams a first
proof format needs, each admitting everything. The gateway runs a hook per
request, after the key is verified and before it is charged, with the key's
accepted terms and their digest, and no current terms: a listing's options may
state different prices, so no one current price stands for the offering, and a
proof verifies against the accepted price and attestation the authority holds
for the key. The buyer plugin runs a hook before it
proposes settlement, with the listing's attestation envelope. The gateway image
is built from a digest-pinned base, the input a measurement of it needs. No
proof `kind` is defined.

## Current limits

- Consumption is a flat charge per request: the storefront publishes only
  options whose per-token and image rates are zero and whose request rate is a
  whole number of base units of at least one, any value in the uint256 domain,
  and the gateway charges each key its grant's pinned request rate. Pricing by
  measured usage replaces the guard and the charge together.
- A retried request is charged twice, as the family gate charges it.
- A republished price reaches new keys only. A key keeps the charge its first
  grant accepted, and a top-up under other terms is refused, so one balance
  never mixes two prices.
- A request straight after a top-up is refused until the gate's cached
  verification of the exhausted key expires.
- Alkahest is the one settlement mechanism. The storefront's settlement
  composition is the kit's obligation list unmodified, so a second claimant in
  a deal, such as a model owner, is an addition to that list and not a new
  mechanism.
- After each reconcile the storefront closes, at each registry, the open
  inference listings under its identity that it does not hold open. Two
  inference storefronts sharing one identity and one registry would close each
  other's listings.
- A listing publishes against a declared, finite quota, the backed value of
  the backing property every pool and listing declares. The quota is a sales
  cap and not capacity: a model server keeps serving after a seller's declared
  quota reaches zero and its listing leaves discovery. Admitting the unbacked
  value is a filter-specification version bump with the affected listings
  closed and republished, since backing is immutable for a durable listing; a
  seller who needs it is the trigger.
- Nothing fills a usage record or signs usage evidence: the vocabulary and its
  verifier exist, and no component meters a request.
- Identifier convergence is a SHOULD. Two sellers may name the same weights
  differently; the derivation function, `model_family`, and an operator's
  narrowed specification mitigate it. Misrepresentation — a wrong derivation,
  `self-hosted` while proxying, one model named while another is served — is
  not detected.
- The surface is `openai.v1`, chat completions and completions. Embedding,
  image-generation, audio, and batch endpoints are outside it, so the usage
  record has one shape; an image given as input to a chat completion is priced
  by the option's per-unit image rate.
- A charge is whole base units, rounded up once per record, so on an asset
  whose base unit is a cent the smallest charge is a cent. A seller who wants
  finer charges prices in a finer asset, such as `USD/6`, which the payments
  mechanism admits; the rates themselves may already carry a fraction of a base
  unit.
- The card states no `endpoint`: a buyer learns the address only from its
  delivery.

## Related contracts

- [Inference](spec.md)
- [API family](../api-family/spec.md)
- [API credits](../api-credits/spec.md)
- [Market composition](../market-composition/spec.md)
- [Registry discovery](../registry-discovery/spec.md)
- [Storefront publication](../storefront-publication/spec.md)
