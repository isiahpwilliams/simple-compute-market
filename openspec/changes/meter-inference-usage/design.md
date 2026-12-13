# Design — meter inference usage behind any ingress

## Context

An inference key is charged a flat amount per request today. The gateway
(`domains/api/gateway/src/arkhai_api_gateway/app.py`) checks the request's
`model`, verifies the key through the bearer gate, runs the verification hook,
and charges `gate.charge(verified)` — the key's pinned `request_charge` — before
it forwards. The authority refuses any other amount on a pinned key as
`charge_mismatch` (`domains/api/authority/src/arkhai_api_authority/keys_service.py`,
`KeysService.consume`), so a charge measured from a response cannot reach the
ledger through `consume`; the roadmap's inference goal says so ("a charge
measured from usage needs routes of its own") and states the consumption rule
metering needs: reserve a worst-case charge, run the request, and settle from
measured usage. The gateway executable (`domains/inference/gateway-service`)
reads one listing from the storefront and serves one model. Nothing fills an
`InferenceUsageRecord` or signs `InferenceUsageEvidenceBodyV1`
(`domains/inference/src/arkhai_inference/usage/`), as the inference companion's
"Current limits" records.

The maintainers' design review of the inference fork (2026-11-11) asks that "a
metering and authorization service that any ingress can call" replace the
gateway, takes no position on the ingress itself, places listings, prices, the
balance ledger and buyers' balance reads on the storefront, which is never on
the request path, and places routes, keys and request authorization with the
provider.

Two changes run beside this one:

- `price-api-family-options-in-shared-envelope` (in implementation on its
  branch) moves usage rates into each settlement option's `price.usage` list
  (its D1), derives a charge as one exact ceiling over decimal rates (its D7),
  makes a grant pin the selected option's price (its D14), carries quantities
  and balances exactly in the uint256 domain on the wire and at rest (its D3,
  D8–D10), and makes inference publish settlement options only (its D6). Its
  D16 noted on this change's row that this design reads it before settling the
  charge derivation.
- `report-api-family-balances-to-buyers` (archived on its own branch) adds a
  storefront key read relaying the authority's owner read, a buyer `keys`
  command, and the authority's balance on a gate's `402`. Its D9 leaves to this
  change any move of the balance's source.

The release this change is measured against is `marketplace-v0.4.0`. Its tree
carries nothing under `domains/api` or `domains/inference`: inference, the
gateway library and the family's selling library are owed no compatibility.
The authority's migration chain is released, as API credits' service.

## Decisions

Every decision below was settled by the owner, answered by the orchestrating
session under the owner's standing delegation, each as recommended and each
conforming to `docs/development/ARCHITECTURE.md` and the maintainers' review.
D17–D19 are the owner's own decisions from their handoff, stated as proposed
decisions.

### D1 — The meter is the upstream the deployment's own ingress forwards to

The metering service is a plain HTTP service. A deployment's ingress — any
ingress — routes buyers' requests to it; it admits each request, forwards it
to the model server, measures the response, and settles. It terminates no TLS,
balances no load and routes no host: those stay the ingress's.

The meter must be in the response path. It forces
`stream_options.include_usage` on a streamed request, which rewrites the
request, and it drains the upstream when a client disconnects, which reads the
response after the client has gone (D5); no component outside the response
path can do either. The proposal's "no reverse proxy in the marketplace"
therefore means what the review means: the gateway's binding to one listing per
process and its library in the family go (D6), and no gateway product is
depended on. Neither the storefront nor any marketplace product is on the
request path; the meter is the provider's, beside its model servers.

Rejected:

- **An ingress callout** (`ext_proc` or `ext_authz`): ties the meter to one
  ingress product.
- **A two-call admit-and-report API the ingress fills**: cannot force
  `include_usage` or drain a stream portably; every ingress would need its own
  plugin.

### D2 — One meter serves the routes its configuration names

The meter's configuration lists the routes it serves, each with its private
upstream and credential reference:

```toml
[[routes]]
route_id = "route-llama-8b"
upstream_base_url = "http://vllm-llama-8b:8000/v1"
upstream_credential_file = "/run/secrets/upstream-llama-8b"

[[routes]]
route_id = "route-qwen-7b"
upstream_base_url = "http://vllm-qwen-7b:8000/v1"
```

It reads the authority's routes as `service` (`GET /api/v1/routes`, which
already admits that role) and refreshes them on a period. It maps a request's
`model` to the one enabled configured route whose `served_model_name` it is,
sends that service and route as the key scope on every authority call, and
answers a model with no such route — unknown, unconfigured or withdrawn —
`404 model_not_found` before anything is charged. A configuration naming two
routes with one served name is refused at startup. The route's registered
address is the address the deployment's ingress exposes for the meter.

Convention: the gateway's configured upstream and credential file. Rejected:
the upstream in the route document, which would make the authority hold the
provider's private addresses and change the route model.

### D3 — Metered admission is a reserve before the model server and a settle after

The gate verifies the key as it does today, from its cache or the authority,
and the verification hook runs on the key's accepted terms. The meter then
asks the authority to reserve the request's upper-bound charge, signed as
`service`:

```json
POST /api/v1/keys/inf_7Qx2mL/reserve
{"request_id": "req_01JF7Q4M8X2K",
 "service": "llama-3.1-8b-instruct", "resource_id": "route-llama-8b",
 "bound": {"prompt_tokens": 1840, "completion_tokens": 512,
           "cached_prompt_tokens": 0, "image_units": 0}}
```

```json
{"ok": true, "held": 3, "balance": 1999240, "expires_at": "2026-12-12T15:17:11Z"}
```

```json
{"ok": false, "reason": "insufficient_credits", "balance": 2, "required": 3}
```

The authority prices the bound itself, with the domain's charge derivation
over the price the key's first grant pins, and holds the result when the key's
free allowance — its balance less its live holds — covers it. After the
response, the meter settles the measured usage:

```json
POST /api/v1/keys/inf_7Qx2mL/settle
{"request_id": "req_01JF7Q4M8X2K",
 "service": "llama-3.1-8b-instruct", "resource_id": "route-llama-8b",
 "usage": {"prompt_tokens": 1203, "completion_tokens": 311,
           "cached_prompt_tokens": 0, "image_units": 0, "outcome": "completed"}}
```

```json
{"ok": true, "charged": 2, "balance": 1999238, "position": 42}
```

Settle derives the charge, debits at most the hold plus the free allowance,
releases the hold, and records and signs the usage report (D7), in one
transaction. A charge beyond what it may debit is the provider's loss (D17).
Settle is idempotent on the key and request identity: a repeat answers the
recorded outcome and debits nothing, so each usage record is debited once.
Reserve and settle are judged for scope, an unknown key and a revoked key as
`consume` is; a domain whose service root composes no usage contribution
serves neither. Amounts follow the pricing change's wire forms (its D8, D9)
and are stored as its D10 stores them.

A hold lapses at a deadline the authority records from its own clock plus a
configured period. A lapsed hold no longer counts against the allowance, and
is closed when the key is next reserved or settled; no sweeper worker runs. A
settle arriving after its hold lapsed still debits what the allowance has free.

Rejected:

- **Admitting while the allowance is positive and debiting afterwards**:
  concurrent requests overrun the allowance.
- **Pricing in the meter and sending an amount**: the authority holds both the
  pinned price and the ledger, so it secures the charge, as the api-family
  companion's "The gate" holds for `charge_mismatch`.
- **A sweeper worker reclaiming holds**: a worker, its controls and its lane
  time for what a deadline read at the next call decides.

### D4 — The pre-flight estimate is an upper bound computed without a tokenizer

The bound the meter reserves is computed from the request body and the route's
served facts alone:

- prompt tokens: the request body's UTF-8 byte length, capped at the route's
  `context_length`;
- completion tokens: `n` times the least of the request's
  `max_completion_tokens` or `max_tokens` where given, the route's
  `max_completion_tokens` where registered, and its `context_length`;
- cached prompt tokens: none; the authority prices the prompt bound at the
  higher of the prompt and cached-prompt rates;
- image units: none (D11).

Byte-level tokenizers produce at most one token per byte, and the body's JSON
overhead covers a chat template's added tokens. Where the bound still falls
short, the overrun is the provider's loss (D17). A buyer whose balance is
below a large route's bound sets `max_tokens`, and the `402` states the
balance and the amount required.

Rejected: the model's tokenizer, or vLLM's `/tokenize` (a per-model dependency,
not part of the OpenAI interface, against D19's thin meter); `context_length`
alone (refuses balances that would have covered the request).

### D5 — Streams, disconnects and failures

- **Usage reporting.** The meter sets `stream_options.include_usage` on every
  streamed request, and strips the final usage-only chunk from the relayed
  stream when the client did not ask for it, so a client receives the stream
  it requested.
- **Disconnect.** When a client disconnects mid-stream, the meter drains the
  upstream to its end and settles `cancelled` with the measured counts: the
  model produced those tokens. The hold already covers the drained maximum.
- **Upstream failure.** A non-2xx answer, or a transport failure before an
  answer, settles `failed` and is charged nothing.
- **No usage reported.** A 2xx answer with no usage block settles under a new
  outcome, `unmeasured`, charged nothing: the provider's loss for a model server
  that did not report what it consumed. Inference is unreleased, so adding the
  value owes nothing.

Rejected: aborting the upstream on disconnect and counting relayed chunks
(an estimate, not a measurement); charging the pre-flight estimate when usage
is missing (charges more than the derived amount, against the roadmap's
completion test).

### D6 — The gate reserves and settles; the gateway library is removed

The Python bearer gate gains `reserve(verified, request_id, bound)` and
`settle(request_id, usage)`, the bound and the usage passed as opaque JSON so
the gate stays free of any domain. A settle the authority does not answer is
retried a bounded number of times; one still unsettled is the provider's loss
when its hold lapses. `domains/api/gateway` and its distribution are removed,
and the inference request and usage parsing moves under `domains/inference`
(D14).

A metered conformance trace sits beside the shared session trace under
`domains/api/gate-ports/conformance/`, and the Python gate replays it. The
TypeScript and Rust replays are `qualify-inference-market`'s, as its proposal
states. The shared session trace is unchanged, since every runner fails on an
assertion it does not check (`report-api-family-balances-to-buyers`, D6).

Consequence of D3; convention: the gate's separable verify and charge steps.

### D7 — The authority signs each usage report; the storefront pulls them by position

Settle signs the settled record as `SignedInferenceUsageEvidenceV1`, with the
authority's signing credential and in settle's transaction, carrying the
record, the pinned price as the pricing change leaves the evidence, the
derived charge and the grant and fulfillment identities: secret-free, as the
evidence format already holds. The authority serves its reports to `seller`
by position:

```json
GET /api/v1/usage-reports?after=41&limit=100
{"reports": [{"position": 42, "evidence": "<canonical signed usage evidence>"}],
 "next": 42}
```

Positions are assigned under the authority's write lock, so none commits
behind one a reader has seen.

Rejected: a push through a `tools/eventing` consumer to a storefront callback
route — the api family's first eventing system and a new storefront route, for
records the storefront can read whenever it runs. A pull read of durable signed
records has its precedent in the site's capacity feed, which
`docs/development/ARCHITECTURE.md`, "Events", names as a mechanism outside the
eventing system.

### D8 — The storefront keeps a commercial ledger of reported usage

The family's `selling` library gains the ledger, driven by an optional usage
contribution in `SellingContributions`; API credits contributes none and runs
no ledger. A storefront loop pulls the authority's reports from its last
position, verifies each with the domain's verifier against the grant it issued
and the price it recorded at acceptance, derives the charge itself, and
records each key and request once, charging the lesser of the charge and the
key's remaining purchased amount. A report that does not verify is recorded as
refused, with its reason, and charges nothing. The ledger's tables sit in
`selling`'s migration chain under the domain's table prefix; that chain has
never been released.

Consequence of D17 and of "each party derives for itself"
(`docs/development/ARCHITECTURE.md`, "Deciding which party is authoritative").

### D9 — A buyer's key read states the ledger beside the authority's balance

The storefront key read of `report-api-family-balances-to-buyers` gains an
optional `ledger` object, which the storefront fills for a key of a domain
that meters usage:

```json
{"key_id": "inf_7Qx2mL", "status": "active", "balance": 1999238,
 "ledger": {"purchased": "2000000", "charged": "762", "remaining": "1999238"},
 "scope": {"service": "llama-3.1-8b-instruct", "resource_id": "route-llama-8b"},
 "route": {"base_url": "https://llm.provider.example/v1", "enabled": true},
 "recent_usage": []}
```

`balance` stays the authority's figure, which for a metered key is its
remaining allowance, and the gate's `402 balance` is unchanged. The ledger's
figures carry names of their own, as "One name per concept" requires. In
version 1 `remaining` and `balance` agree once the storefront has read every
report. An API-credits key carries no `ledger`.

Rejected: the ledger's figure as `balance` (one name, two concepts); no ledger
in the read (leaves the ledger with no reader, against the review's buyers'
balance reads on the storefront).

### D10 — No renewal in version 1; revocation is the existing seller route

A grant's allowance equals the purchase (D17), so a top-up's issuance is what
raises it, and the storefront renews nothing. Revocation is the authority's
existing seller-role `revoke`. A renewal operation is deferred (Open
Questions).

### D11 — The charge is the pricing change's derivation over the pinned price

A charge is `price-api-family-options-in-shared-envelope`'s D7 derivation —
one exact ceiling over the whole sum, zero for a failed record — over the
price its D14 pins on the key's first grant; an `unmeasured` record is charged
zero too. Its flat-charge guard is retired: a listing publishes with token
rates. A publication guard refuses an option with a non-zero image rate,
since the meter counts no image units and the proposal declares image metering
a non-goal; an image in a chat request is counted in the model server's prompt
tokens.

### D12 — Implementation waits for the pricing and balance-report changes

`price-api-family-options-in-shared-envelope` and
`report-api-family-balances-to-buyers` are dependencies gating implementation:
D3 and D11 stand on the pricing change's price, derivation and wire forms, and
D9 amends the report change's key read. Neither is on this branch's base yet.

### D13 — `market-composition` admits a storefront's commercial ledger

"Marketplace roles hold no payment ledger" keeps its rule and gains one
admission: a storefront MAY keep a commercial ledger of the usage a provider's
authority reported for keys it sold, priced by the storefront itself; it is no
payment ledger and moves no money. `docs/development/ARCHITECTURE.md`'s api-family
authority row names grant allowances and metered usage reports in place of
credit balances, and a row makes the storefront the authority for its
commercial ledger.

### D14 — The parsing in the domain package, the meter beside it

The OpenAI request, stream and usage parsing — the request's model, stream
flag and bounds, the forced `include_usage`, the usage block in a body and in
a server-sent-event stream — lives in `arkhai_inference.openai`, in the
domain package. A new meter executable, its own distribution under
`domains/inference`, replaces `domains/inference/gateway-service`; its time source, time control and control
token follow the gateway's, under settings renamed `INFERENCE_METER_*`.

Convention: the gateway service.

### D15 — Compatibility

The authority's holds and usage-report tables are created by migrations
appended to its released chain, additive, so an API-credits database gains two
empty tables and `consume` and `verify` are unchanged. The gate takes a minor
version bump for its new operations. The gateway library, the gateway
executable, the inference distributions and the family's selling library are
absent from `marketplace-v0.4.0`, so their removal or change owes no
retirement.

### D16 — Implementation cadence

Three rounds, one session each, each reviewed before the next:

1. **The authority and the gate**: reserve, settle, holds, signed usage
   reports and their read, inference's usage contribution to the authority,
   the gate's reserve and settle, and the metered conformance trace.
2. **The meter**: the OpenAI parsing, the meter executable, the estimate,
   streams, disconnects and failures, the gateway's removal, the image-rate
   guard, the inference stack and lane.
3. **The ledger and the documents**: the storefront's ledger and its loop, the
   key read's `ledger`, the `market-composition` amendment and the permanent
   documents.

### D17 — The ledger is split between the provider's allowance and the storefront's commercial ledger

Decided by the owner, proposed: the provider's authority keeps each key's
figure as a grant allowance it enforces synchronously, equal in version 1 to
the full purchase; the storefront keeps a commercial ledger fed by the
provider's signed usage reports, which it prices (D7, D8). Usage admitted
beyond a grant is the provider's loss. `market-composition`'s "a storefront …
records … never a balance" is amended (D13).

### D18 — A grant is a spending allowance, not a time window

Decided by the owner, proposed: a grant bounds what a key may spend, and
carries no period.

### D19 — The meter is written here

Decided by the owner, proposed: a thin meter is written in this repository
(D14) rather than an imported metering product; LiteLLM is not imported. The
maintainers' review leans towards importing LiteLLM's core, so the choice is
raised with them (Open Questions).

## Notes for planning

- **Before implementation.** Neither dependency is on this branch's base:
  `report-api-family-balances-to-buyers` is archived on its own branch, in a
  draft pull request into `feat/compose-inference-domain-stack`, and the
  pricing change is in implementation. Before implementation starts, the
  orchestrating session brings those branches into this one, or the landing
  branch once they have merged there. The deltas under `specs/` are then
  rebased onto the specifications as the two changes leave them: the inference
  requirements the pricing change modifies (the charge derivation, the
  projection and the flat-charge guard), the requirements left naming the
  gateway that this delta does not modify (the inference projection's "the
  model name the gateway admits", the api-family scope scenario "A key is
  presented at another offering's gateway"), and the key read's model.
- **Test levels**, provisional. The authority's reserve, settle, lapsed holds
  and report read at integration level against its database, concurrency
  included; the meter at integration level over a stub model server —
  streamed and unstreamed, a disconnect, an upstream failure, a missing usage
  block, an unlisted model; the gate's operations through the metered trace;
  the storefront's ledger at integration level over a stubbed report read,
  including a report under another price; the inference lane's deal charged by
  the stub's fixed usage.
- **Documentation**, provisional: the `inference`, `api-family`,
  `market-composition`, `test-compatibility` and `deployment-state`
  specifications and companions; `docs/development/ARCHITECTURE.md`'s runtime
  service map, authority rows and family-kit distribution count;
  `docs/development/TESTING.md`'s metered trace; the roadmap's inference gap
  row.
- **Dependents.** `qualify-inference-market`'s proposal settles a response
  with no usage block from the pre-flight estimate; D5 charges it nothing, and
  that change's design follows this one.

## Open Questions

- **Importing LiteLLM's core instead of the thin meter (D19).** For the
  maintainers, whose review leans towards importing it. Revisited when they
  answer, or when the thin meter must parse an interface beyond OpenAI
  version 1.
- **Renewing a grant (D10).** Revisited when an allowance smaller than the
  purchase is wanted — a storefront limiting a provider's exposure, or
  postpaid use.

## Design promotion record

Filled at closeout.
