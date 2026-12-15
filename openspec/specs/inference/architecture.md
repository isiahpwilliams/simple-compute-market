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

A listing is derived from one route the provider's operator registers at the inference
authority, so the served model's facts are the route's: its `inference.route.v1`
resource block states the model identity, served name, weights, interface style,
limits, quantization, architecture, supported parameters and provenance, and the card
publishes them as registered. What the storefront adds is commercial — a display name,
and the settlement clauses whose options carry the prices — from its configured offer
for the route's `served_model_name`. Two builds of one model are two routes with one
`model_id` and two served names, and so two listings. The route's address is the one
buyers call: the metering service's, or that of the deployment's ingress in front of
it. Registering the model server's own address would send a buyer's key past the
meter, which alone admits only paid requests. The card states no address; a buyer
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

Issuance pins the selected option's price. The accepted Agreement names the option its
buyer selected; the settlement stage carries it in the delivery, and the issuance
projection fills the grant's accepted terms with that option's `price` and the
listing's attestation, and their digest. It pins no request charge: a key's request
rate, zero among the rates admitted, is one of the rates its price states and its
settled charge derives from, and a charge pinned beside it would be a second statement
of one price, on a debit path that holds nothing and reports nothing. A domain that
pins the option, as inference does, refuses settlement evidence that names none before
anything is issued, so every inference key pins a price. The materialization is the
record of that grant, carrying the accepted listing and the selected option, and its
codec refuses a price other than the one the option's `option_id` was derived from. A
grant that records the price it was issued under lets a seller's republication reprice
new purchases only: credits already bought consume at the rate the buyer saw when
paying, after the settlement mechanism has closed and the buyer has no other recourse.
A top-up under another option's price is refused by the rule that a key is scoped to
its first grant's terms digest.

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
got nothing; and an `unmeasured` one, whose usage nothing reported, costs nothing,
because a charge no measurement supports is one no party can check. A record's prompt
tokens exclude the cached prompt tokens it counts separately, where the model server's
own usage block counts them as a subset, so the meter takes them out.

### The bound a request is admitted on

What a request costs is known only once its response is complete, so the meter admits
it on an upper bound (`preflight_bound` in `arkhai_inference.openai`), computed from
the request body and the route's served facts. A prompt token takes at least one byte
of the body, so the body's length bounds the prompt, up to the route's
`context_length` for each prompt the request carries; a chat part that is not text is
bounded by the whole context, since an image's address of a few bytes may become
hundreds of tokens. Completions are bounded for each prompt and each choice or
candidate by the least of the request's own limit, the route's and the context. Where
a request gives both of the interface's limits the greater counts, since a model
server honours one of them and which depends on the endpoint. The byte bound holds for
UTF-8 alone, so a body in another encoding is refused, as is one no bound can be
computed for, before the key is verified.

The bound is deliberately loose. A tokenizer would tighten it at the price of a
dependency on each model's own, and no model server offers one through the OpenAI
interface. A buyer whose balance is below a large route's bound states a lower
`max_tokens`; the refusal names the balance, what is free of it, and what the request
required. Cached prompt tokens are unknown beforehand, so the authority prices the
prompt's bound at the dearer of the two prompt rates (`price_bound` in
`arkhai_inference.usage.metering`).

### What a response is charged

The meter reads usage from the model server and asks for it whatever the client asked:
it sets `stream_options.include_usage` on every streamed request and relays to the
client only the usage the client itself asked for. It settles one record for each
reserved request:

| How the response ended | Outcome | Charged |
|---|---|---|
| Answered in full, its usage reported | `completed` | the usage reported |
| Answered in full, no readable usage | `unmeasured` | nothing |
| The client left a stream | `cancelled` | on a `continuous_usage` route, the usage last reported for each choice, the model server's work stopped there; on another, the stream read to its end and the usage it then reports |
| A stream cut off at the meter's deadline, or broken off by its model server | `cancelled` | the usage last reported for each choice, or, where none was, a completion token for each choice of each chunk carrying generated content, and no prompt tokens |
| Not answered, or a stream not begun, at the deadline (`504`) | `unmeasured` | nothing |
| The model server refused, could not be reached, or broke off an unstreamed answer | `failed` | nothing |
| An error of the meter's own after the reserve | `failed` | nothing |

A route's `continuous_usage` names one form of report: usage on every chunk, cumulative
for that chunk's own choice, as vLLM's `continuous_usage_stats` gives it. The meter
sums the choices' last reports and counts each prompt once. A server whose chunks count
every choice together is not such a one, since the sum would charge a buyer for more
than was produced.

The deadline exists because a usage hold lapses. The authority answers a hold's period
as a duration, so the two need no clock agreement: the meter stops reading a request
that long after it sent the reserve, less the longest a settle and its retries can
take, and its settle arrives while the hold still stands. A hold period no longer than
that margin leaves no time to serve anything, so such a request is answered `503`
with nothing forwarded. Forwarding and settling run apart from the client's
connection, so a client that leaves neither loses nor avoids its settle.

### Evidence

The authority signs each settled record as usage evidence. It carries the record, the
pinned price, the derived charge, the amount the authority debited, and the grant and
fulfillment identities, and never the bearer secret, the prompt, the completion, or the
response. `debited` is at most `charge`, and less only where the key could not cover
the charge; the difference is the provider's loss. It is signed beside the charge
because no reader can derive it: it depends on the key's other holds and top-ups at
that instant. Verification binds a body to the grant and the request its consumer
expects, since a body is self-consistent for any of each, and judges no report by the
instant it states, which is the authority's claim and decides nothing the report is
used for.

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
What differs between the two domains is the listing and how a request is charged.

The domain binds the family's shapes and does not copy API credits' roles. The
roles of a market selling prepaid bearer access are one machinery, shared
whole: issuance and its digests, the authority's key service and ledger, the
storefront's settlement composition, and the buyer flows do not depend on what
is served. So the family's vocabulary and kit hold them, and a domain
contributes its listing schema, its route's resource block and publication, its
materialization, the pricing and the verifying of metered usage where it meters any, and
its wiring.

An inference storefront is its own executable on the storefront shell,
registered as a storefront domain as API credits is, and not one of the compute
contributions the VM storefront executable selects. Its listing therefore binds its route's quota
resource in the authority's ledger and the pool the route is declared in, not a
compute shape's capacity binding.

## Role composition over the family kit

Four distributions compose the market, each a thin root over the family kit:
the storefront, the authority service, the metering service, and the buyer
plugin. The issuance label and the accepted-terms payload live in the domain
package, because two roots use each and one composition root cannot import
another: the storefront and the service compose the label, the storefront builds the
terms payload, and the service prices a key's usage from it. The reading of the OpenAI
interface lives there too (`arkhai_inference.openai`), apart from the executable that
relays it.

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

The listing's prices are its settlement options', each compiled from one settlement
clause of the configured offer. A clause states its asset, its rate and its `usage`
list, and the mechanism's option builder copies the list into the option's `price`
before deriving its `option_id`, so each option's usage rates are its own clause's and
two options in one asset — one token on two chains — may differ. A per-offer usage map
keyed by asset could not tell those two apart, and adding the list after the option is
built would leave the Alkahest builder's own identity hash and core's to agree after
the fact. The storefront publishes no accepted escrow: an accepted escrow carries no
price, so a listing publishing one beside an option would state a price-less term the
codec refuses. Its container composes the selling library with no escrow mechanism,
and the library then drops the escrow wire, and its demand, that the Alkahest builder
compiles beside each option, which stay under the option's own
`settlement.accepted_escrow`. An escrow buys such an option through a view of the
listing that the API family's Alkahest packages build ([API family, "Mechanism
stages"](../api-family/architecture.md#mechanism-stages)). Some pairs of options one
escrow proposal cannot tell apart — two on one chain and escrow contract in different
tokens, or two equal in chain, escrow contract, literal fields and release condition —
and a guard on the compiled options (`MeteredTerms` in
`inference_storefront.option_guard`) refuses a listing carrying one, naming both
options, rather than publish an option no buyer can buy. The same guard refuses an
option with an image rate other than zero, since the meter counts no image units and
the rate would state a price never charged.

The storefront's issuance projection names the served model as the digested service,
so a grant is bound to what the meter admits in a request's `model` field; the
convergent `model_id` stays in the accepted listing the kit pins, and the address is
the route's, which issuance returns and the delivery records. Its public-result
extension places the contract's materialization in the delivery, built from the
accepted listing and the selected option with the settlement reference the delivery
context carries, so the public record cannot show a buyer a rate they did not accept.

The storefront settles through two mechanisms, `alkahest.v1` and `arkhai.payments.v1`,
each the family's stage for it (`SELLER_STAGES` in `inference_storefront.container`). Its
settlement composition passes the dispute policy its configuration and registries give,
with the mediation interface, so a payment option names a dispute authority from the
storefront's list; the storefront composes no watch or respondent, so it answers no case
itself. A buyer who pays by card needs no wallet, and a payment option may be priced in
an asset finer than the cent, such as `USD/6`. Once-only clauses, the reversal pass and
the cancellation of what a reversed purchase left unspent are the family's ([API family,
"Mechanism stages"](../api-family/architecture.md#mechanism-stages)).
`inference-storefront check-payments` proves the storefront's access to its payments service
([settlement configuration](../settlement-configuration/configuration.md#settlement-consumer-configuration-and-cutover)),
and `payment_reconciliation_interval`, 30 seconds by default, paces the loop that advances
card purchases and reads their reversals.

The accepted terms then exist in three places, each with one role and all bound by one
digest: the storefront's accepted-listing artifact, which is the issuance input and
the seller's record; the authority's `grant_terms` row, which every bound and every
settled usage is priced from; and the public materialization, which is the buyer's and
an auditor's copy.

The storefront starts without its dependencies. It refuses at startup only what
waiting cannot repair — an unset authority address, a missing signing
credential or authority trust set, an unreadable capacity configuration, a
settlement priority naming a mechanism it does not compose — and otherwise
waits: derivation waits for the authority, the chain probe owns the chain
clients, and readiness reports a chain that does not answer. Its `listings`
command is a client of the running storefront. The seller is one
account, the one its wallet key signs as.

The authority service is the family authority composed under the inference label, on
its own database, which the family authority chain builds. It composes inference's
metering (`build_metering`), so it holds and settles usage and signs its reports, and
refuses a fixed charge on an inference key (`metered_key`): [API family, "The
gate"](../api-family/architecture.md#the-gate) and ["Usage reports and the commercial
ledger"](../api-family/architecture.md#usage-reports-and-the-commercial-ledger). It
has no shared-secret gate behind its signed authentication and refuses to start
without a signing credential and a trusted role.

The storefront reads those reports on a loop of its own, `usage-ledger`, and
contributes the verifier that holds each to the grant it issued and the price that
grant pins (`inference_storefront.usage_reporting`). It is off the request path: a
storefront that is down delays its ledger and no buyer's request.

The metering service (`domains/inference/meter-service`) is the plain HTTP upstream a
deployment's own ingress forwards buyers' requests to. It terminates no TLS and routes
no host, which an ingress already does, and it stands in the response path because the
usage it charges is in the response. It serves chat completions, completions and the
list of its models, the last and its health ungated. One meter serves every route its
configuration names, each entry giving what the authority does not hold: the model
server's private address, its credential, and whether it reports usage continuously.
Everything else is read from the authority's routes as `service`, at the start and on
a period, so a route withdrawn there stops being served and a served fact is stated
once. It answers `503` until it has first read them. A request's `model` names its
route, and an unlisted one is refused `404` before anything is verified. Each route has
a gate of its own, scoped to the route, so a key sold for one model is refused for
another at the authority and not by a check the meter could forget.

Two configured routes under one model name leave no way to tell which a request means.
A starting meter that reads two stays unready, naming them, since neither has a better
claim; a running one leaves the name with the route already serving it and applies the
rest of what it read, so a mistake in one registration stops no other model.

For a request it admits, the meter verifies the key, runs the verification hook, builds
what it will forward, reserves the bound, and only then forwards, under the route's own
credential: of the buyer's headers only the content type and the accepted types pass, so
the buyer's key stops here. What it forwards is built before the reserve, so a request
it cannot forward holds nothing. It keeps no store: a meter that dies loses the
settles of the requests it was serving, whose holds lapse uncharged.

Its settings are in its own `settings.toml`, which documents each, under the prefix
`INFERENCE_METER`: the `[[routes]]` table, the `[authority]` it signs toward with the
settle's attempts and the routes' refresh, the `[market]` addresses a refused buyer is
pointed at, the `[upstream]` connection, and `[time]`. Each configuration layer's
routes are added to the earlier layers'. The operator's part, the hold period among
it, is the operator handbook's ["The inference
meter"](../../../docs/operator-handbook.md#the-inference-meter).

The buyer plugin fills the family's buying contributions and compiles its
discovery filters from the specification the registry serves, so it encodes no
rule pairing a rate bound with an asset. Its two settlement stages, Alkahest and
Arkhai payments, carry one purchase-time verification hook, which each runs before it
selects an option and before it proposes (`arkhai_inference_buyer.verification`), so
paying by card skips no check paying by escrow makes. The payment stage reads the buyer's
account from `[inference].payer_account`. The plugin mounts the family's `dispute`
command beside its `keys`, and contributes the verifier of the reports both use.

## Verification seams

The contract fixes where a proof attaches; the roles carry the seams a first proof
format needs, each admitting everything. The meter runs a hook per request, after the
key is verified and before its bound is reserved, so a refusal holds and charges
nothing, with the key's accepted terms and their digest and no current terms: a
listing's options may state different prices, so no one current price stands for the
offering, and a proof verifies against the accepted price and attestation the
authority holds for the key. The buyer plugin runs a hook before it proposes
settlement, with the listing's attestation envelope. The meter's image is built from a
digest-pinned base, the input a measurement of it needs. No proof `kind` is defined.

## Current limits

- The meter counts no image units, so no option may state an image rate; an image given
  to a chat completion is counted in the model server's prompt tokens.
- A retried request is charged twice: the meter gives each request it receives an
  identity of its own, and reads none from its client.
- A stream cut off on a route without `continuous_usage` is charged no prompt tokens,
  and an unstreamed request cut off is charged nothing, though the model server did the
  work. The operator sets the hold period above the route's longest generation.
- A request a model server answers in full without reporting usage is served free, as
  `unmeasured`.
- A bound is an upper bound for the byte-level tokenizers and templates in use, not a
  proof for every model: usage beyond the hold and the key's free allowance is the
  provider's loss.
- The meter limits no model server's concurrent requests; each server queues its own.
- A buyer learns of its metered requests through its storefront. It keeps the signed
  reports the storefront relays and verifies each, but one the storefront leaves out
  shows no gap, since positions count every key's requests.
- A republished price reaches new keys only. A key keeps the price its first
  grant accepted, and a top-up under other terms is refused, so one balance
  never mixes two prices.
- One seller is the only claimant in a deal. The storefront's settlement
  composition is the kit's obligation list unmodified, so a second claimant,
  such as a model owner, is an addition to that list and not a new mechanism.
- A card purchase is paid once, for credits. Billing by the period is refused at
  startup.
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
- Identifier convergence is a SHOULD. Two sellers may name the same weights
  differently; the derivation function, `model_family`, and an operator's
  narrowed specification mitigate it. Misrepresentation — a wrong derivation,
  `self-hosted` while proxying, one model named while another is served — is
  not detected.
- The surface is `openai.v1`, chat completions and completions. Embedding,
  image-generation, audio, and batch endpoints are outside it, so the usage
  record has one shape.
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
