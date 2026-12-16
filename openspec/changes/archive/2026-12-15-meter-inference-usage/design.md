# Design — meter inference usage behind any ingress

## Context

An inference key is charged a flat amount per request today. The gateway
(`arkhai_api_gateway/app.py`) checks the request's
`model`, verifies the key through the bearer gate, runs the verification hook,
and charges `gate.charge(verified)` — the key's pinned `request_charge` — before
it forwards. The authority refuses any other amount on a pinned key as
`charge_mismatch` (`domains/api/authority/src/arkhai_api_authority/keys_service.py`,
`KeysService.consume`), so a charge measured from a response cannot reach the
ledger through `consume`; the roadmap's inference goal says so ("a charge
measured from usage needs routes of its own") and states the consumption rule
metering needs: reserve a worst-case charge, run the request, and settle from
measured usage. The gateway executable (`inference_gateway_service`)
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
decisions. The triage of design review 03 amended D1–D5, D7–D9, D11 and D14–D16
on the same delegation; each amendment names its finding, `03 F<n>`. The
triage of design review 06 amended D4, D5 and D7–D9 on the same delegation,
each amendment naming its finding, `06 F<n>`. The triage of implementation
review 18 amended D3, D6, D7, D9 and D15 on the same delegation, each amendment
naming its finding, `18 F<n>`, that of implementation review 35 D2, D3 and
D5, `35 F<n>`, and that of implementation review 45 D2, D8 and D9, `45 F<n>`.
The triage of pre-closeout review 51 amended D4, D5 and D8 on the same
delegation, `51 F<n>`.

### D1 — The meter is the upstream the deployment's own ingress forwards to

The metering service is a plain HTTP service. A deployment's ingress — any
ingress — routes buyers' requests to it; it admits each request, forwards it
to the model server, measures the response, and settles. It terminates no TLS,
balances no load and routes no host: those stay the ingress's.

The meter must be in the response path. It forces
`stream_options.include_usage` on a streamed request, which rewrites the
request, and when a client disconnects it closes the upstream at the last usage
the server reported, or drains it where the server reports usage only at the
end (D5), each a reading of the response the client no longer receives; no
component outside the response path can do either. The proposal's "no reverse proxy in the marketplace"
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
`404 model_not_found` before anything is charged. A configuration naming one
`route_id` twice is refused at startup. Two configured routes with one served
name are known only once the authority's routes are read, so they leave a
starting meter unready, its health naming both (35 F3). The route's registered
address is the address the deployment's ingress exposes for the meter.

A running meter can read the same clash, the second route registered since it
started. The name then stays with the route serving it while that route is
enabled, and is otherwise not served; the meter applies the rest of the read and
logs the clash at each one (45 F2). So every withdrawal takes effect, and a
provider's mistake in one registration does not stop the keys sold on a working
route. Rejected: keeping every route as last read (a withdrawn route stays
served, and its buyers charged, until a restart); serving the clashing name by
neither route (stops a working model's keys).

`GET /v1/models` lists the served model names of the enabled routes it is
configured for, and nothing else (03 F11).

The meter builds one gate per configured route, each with that route's service
and resource as its scope, so each keeps the verification cache and scope the
gate keeps today and the gate's interface is unchanged. The storefront's and
the registry's addresses are configured once for the meter; a route's `402`
purchase pointer is its served model name with those two addresses, and names
no listing, since the meter reads none and a buyer finds the listing by its
served model (03 F2). Rejected: a scope and pointer passed per call, which
changes the gate's interface and its cache's key for no caller that needs it.

The meter limits no model server's concurrent requests (35 F4). It waits for a
connection after the reserve, so a limit shared by every route would let one
model's long streams leave another's requests waiting with credits held. Each
model server queues its own requests, and each request's hold bounds its wait.
Rejected: a limit per route, refused before the reserve (a setting and a refusal
no deployment has asked for; its trigger is a model server that needs one); one
shared limit as a setting (one model still starves another).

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
{"ok": true, "held": 3, "balance": 1999240, "available": 1999237, "hold_seconds": 600}
```

```json
{"ok": false, "reason": "insufficient_credits", "balance": 5, "available": 2, "required": 3}
```

The authority prices the bound itself, with the domain's charge derivation
over the price the key's first grant pins, and holds the result when the key's
free allowance — its balance less its live holds — covers it. Every reserve
answer states the free allowance as `available`, beside `balance` and, on a
refusal, `required`, so a refusal under concurrent holds explains itself
without giving `balance` a second meaning (03 F5). After the response, the
meter settles the measured usage:

```json
POST /api/v1/keys/inf_7Qx2mL/settle
{"request_id": "req_01JF7Q4M8X2K",
 "service": "llama-3.1-8b-instruct", "resource_id": "route-llama-8b",
 "usage": {"prompt_tokens": 1203, "completion_tokens": 311,
           "cached_prompt_tokens": 0, "image_units": 0, "outcome": "completed"}}
```

```json
{"ok": true, "charge": 2, "debited": 2, "balance": 1999238, "position": 42}
```

Settle derives the charge, debits at most the hold plus the free allowance,
releases the hold, records the debit as the key's consumption event — so the
key read's `recent_usage` lists metered debits as it lists consumes — and
records and signs the usage report, the amount debited in it (D7), in one
transaction. A charge beyond what it may debit is the provider's loss (D17),
and the report states both figures (03 F1).

A request identity names one request on one key (03 F3). It is a safe opaque
reference, the family's form, which every domain's usage record can carry, so
no hold is made under an identity its settle could not record; another form is
refused as unreadable (18 F4). Each operation treats it as follows:

- **Reserve.** An unknown or out-of-scope key is refused as a consume's is,
  and so is a revoked one: revocation stops new requests. A reserve repeated
  under an identity already held answers the existing hold; one whose bound or
  scope differs from the hold's is refused `request_mismatch`, with nothing
  written; one under an identity already settled is refused
  `request_settled`.
- **Settle.** An unknown key, or a scope other than the key's, is refused. A
  settle is otherwise admitted whatever the key's status, so usage a revoked
  key's request already consumed is still recorded, debited and reported. A
  settle with no live hold — its hold lapsed and closed, or never made —
  debits from the free allowance alone. A settle repeated with the usage it
  recorded answers the recorded outcome and debits nothing; one with other
  usage, or another scope, is refused `request_mismatch`, with nothing written.
  Each usage record is therefore debited once.

A domain whose service root composes no usage contribution serves neither
route. On a key of a domain that does, the authority refuses `consume` and each
batched consume item `metered_key`, uncharged, so settle is the only debit path
and every debit is held, reported and in the storefront's ledger (03 F6).
Amounts follow the pricing change's wire forms (its D8, D9) and are stored as
its D10 stores them.

A hold lapses at a deadline the authority records from its own clock plus its
hold period, a named setting of the authority (`metering.hold_seconds`). The
reserve answers that period as a duration, `hold_seconds`, never as an
instant, so the meter needs no clock agreement with the authority: the meter
takes its own deadline as the instant it sent the reserve plus `hold_seconds`,
less its settle margin — the worst case of its bounded settle retries and the
authority's answer time, derived term by term — and cuts off a forwarded
request it is still reading at that deadline (D5), so its settle reaches the
authority before the hold lapses, as "The party that must react has the later
deadline" asks (03 F8). A lapsed hold no longer counts against the allowance,
and is deleted when the key is next reserved or settled; a settle deletes the
hold it closes, so the holds table keeps only open holds and needs no
retention (03 F12). The meter builds what it forwards before it reserves, so a
request it cannot forward holds nothing, and settles `failed` on any error of
its own after the reserve, so none leaves a hold to lapse (35 F2). No sweeper
worker runs. Rejected: a route renewing a hold
while its stream runs (a fourth operation for what a deadline the meter derives
decides); a startup check comparing the meter's configured timeout with the
authority's period (two services' configurations, checked by neither).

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
  `context_length` for each prompt the request carries — one for a chat
  request, and for a completions request one where its `prompt` is a string or
  a list of token ids, and k where it is a list of k strings or of k token-id
  lists (06 F3), a token id taking at least one byte of the body, so the byte
  bound holds for every form; and the route's `context_length` for each prompt
  where a chat message
  carries any content part that is not text, such as an image or audio;
- completion tokens: the number of prompts times the greater of `n` and
  `best_of` times the least of the request's own limit where it gives one, the
  route's `max_completion_tokens` where registered, and its `context_length`.
  The request's limit is its `max_completion_tokens` or its `max_tokens`, and the
  greater of the two where it gives both: a model server honours one of them
  (vLLM's chat endpoint the first, its completions endpoint the second), so the
  lesser would let a buyer reserve one token and be served many;
- cached prompt tokens: none; the authority prices the prompt bound at the
  higher of the prompt and cached-prompt rates;
- image units: none (D11).

The body is read as UTF-8 alone, and refused in any other encoding: a JSON
parser accepts UTF-16 and UTF-32 too, and the byte length bounds the prompt only
in UTF-8. Byte-level tokenizers produce at most one token per byte, and the
body's JSON overhead covers a chat template's added tokens. A non-text part's tokens are
not bounded by its bytes — an image URL of a few dozen bytes becomes hundreds
of prompt tokens — but no prompt exceeds the model's context, so the route's
`context_length` bounds it; a prompt list yields completions for each prompt,
and `best_of` generates candidates beyond `n` (03 F4). Where the bound still
falls short, the overrun is the provider's loss (D17). Rejected: refusing
non-text parts, prompt lists and `best_of`, which reverses D11's admission of
images in chat for a bound a few lines compute. A buyer whose balance is
below a large route's bound sets `max_tokens`, and the `402` states the
balance and the amount required. A body the meter cannot read, one nested too
deeply to parse among them, and one asking for so many choices that its bound
passes the integers a signed request carries, are refused `400` before the key
is verified (51 F4).

Rejected: the model's tokenizer, or vLLM's `/tokenize` (a per-model dependency,
not part of the OpenAI interface, against D19's thin meter); `context_length`
alone (refuses balances that would have covered the request).

### D5 — Streams, disconnects and failures

- **Usage reporting.** The meter sets `stream_options.include_usage` on every
  streamed request, and strips the final usage-only chunk from the relayed
  stream when the client did not ask for it, so a client receives the stream
  it requested.
- **Disconnect.** A route's configuration states whether its model server
  reports usage on every chunk as vLLM does, cumulative for the chunk's own
  choice (`continuous_usage`, false by default); for such a route the meter also
  requests
  `stream_options.continuous_usage_stats` and strips the per-chunk usage the
  client did not ask for. When a client disconnects mid-stream from such a
  route, the meter closes the upstream, which stops generation, and settles
  `cancelled` from the usage the server reported: the last of each choice,
  their completion tokens summed and each prompt's tokens counted once, since
  only the stream's final chunk reports the whole response (35 F1). The buyer
  pays for what was produced before it left, and the provider generates
  nothing for no one; tokens generated between a choice's last chunk and the
  close are the provider's loss. For a route whose server reports usage only at
  the end, the meter drains the upstream to its end and settles `cancelled` with
  the
  measured counts, the only measurement such a server gives; the hold already
  covers the drained maximum (03 F7).
- **Deadline.** A request the meter is still reading at its deadline (D3) is
  cut off: the meter closes the upstream, and a streamed client's stream ends
  where it stands (06 F1).
  - On a `continuous_usage` route it settles `cancelled` from the usage the
    server reported, as on a disconnect.
  - On another route a streamed request — relayed, or drained after a
    disconnect — settles `cancelled` with as many completion tokens as the
    content-bearing deltas the meter read and no prompt tokens. Every such
    delta carries at least one whole token, since a detokenizer holding back an
    incomplete character sends no delta and adds the token to the next, so
    the count is a lower bound of what was produced: the buyer pays at least
    for every token the meter read and never for one not produced. Reasoning is
    content, in `reasoning` as vLLM streams it or in `reasoning_content`, its
    earlier name (51 F1). Rejected: counting any text field a delta carries
    (could charge for a field holding no token).
  - A request that is not streamed, or whose stream has not begun, has relayed
    nothing: the meter answers it `504` and settles it `unmeasured` (35 F3).
  - Where the reserve answers a `hold_seconds` no longer than the meter's
    settle margin, the meter forwards nothing, answers `503`, and leaves the
    hold to lapse unsettled within that margin: nothing was served, so nothing
    is reported.

  The cut-off is a move a buyer can provoke — a large `max_tokens` on a slow
  or loaded route — so the free service it leaves is bounded, as
  `adversarial-design.md`, "A move that is cheap to make and costly to suffer
  is priced, or its abuse is bounded", asks. On a `continuous_usage` route the
  loss is the tokens each choice generated after its last reported chunk, and
  the work on every prompt none of whose choices had reported usage yet, all of
  them where the client left or the cut-off fell before any chunk did; an
  option's request rate prices that, since every `cancelled` request pays it
  (35 F1). On another, it is a cut-off stream's prompt and the tokens its
  counted deltas carried beyond one each. On either, for a request that is not
  streamed, or whose stream has not begun, it is the work until the deadline,
  of which the buyer receives nothing. Each request's loss
  is bounded by what the route can generate within one hold, and an operator
  makes that last loss unreachable by setting `metering.hold_seconds`
  above the route's longest generation, which the operator handbook states.
- **Upstream failure.** A non-2xx answer, or a transport failure before a
  stream begins or before another answer is read whole, settles `failed` and is
  charged nothing. A stream its model server breaks off settles `cancelled`, as
  a cut-off one does, from the usage reported or the deltas read: the buyer
  received that part (35 F3).
- **No usage reported.** A 2xx answer with no usage block settles under a new
  outcome, `unmeasured`, charged nothing: the provider's loss for a model server
  that did not report what it consumed. Inference is unreleased, so adding the
  value owes nothing.

Rejected: draining every route on disconnect (charges a cancelled stream as a
completed one and runs the model for no reader, against the companion's "a
cancelled request is charged for what was produced"); aborting and counting
relayed chunks on a disconnect (an estimate, where draining gives a
measurement; at the deadline no measurement is left, so the count is the
charge, 06 F1); aborting and settling at the hold (charges the worst case);
settling a cut-off at the bound the hold priced (charges output the buyer never
received, pays the provider in full for its own slowness, against "Silence
never pays", and signs counts nobody measured, 06 F1); settling every
cut-off on a route without `continuous_usage` `unmeasured` (a stream outliving
the hold is free on the default route, 06 F1); requesting `continuous_usage_stats` of every
server (not part of the OpenAI interface, so a server that does not know it
may refuse the request); on a `continuous_usage` route, reading a request of
several choices to its end (generates for no one), refusing it (D4 prices it),
or charging one choice's usage and stating the loss (a buyer repeats it at
will) (35 F1); settling a stream its model server broke off `failed` (gives
away what the buyer received, 35 F3); charging the pre-flight estimate when
usage is
missing (charges more than the derived amount, against the roadmap's
completion test).

### D6 — The gate reserves and settles; the gateway library is removed

The Python bearer gate gains `reserve(verified, request_id, bound)` and
`settle(request_id, usage)`, the bound and the usage passed as opaque JSON so
the gate stays free of any domain. A settle the authority does not answer is
retried a bounded number of times; one still unsettled is the provider's loss
when its hold lapses. The admission core's answer that a repeat's first attempt
is still in progress, or ended with no recorded outcome, answers nothing of the
settle, so it is retried too (18 F1). The gateway library, `arkhai-api-gateway`, is removed,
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
derived charge, the amount the authority debited, and the grant and
fulfillment identities: secret-free, as the evidence format already holds. The
evidence body gains `debited`, which its validator requires to be at most
`charge`; it is less only where the key's allowance could not cover the charge
(D3), and the difference is the provider's loss. The debit is signed beside
the charge because it is what the storefront's ledger charges (D8): no rule
the storefront applies by itself reproduces it, since the storefront sees
neither the live holds nor the order of a top-up against a settle (03 F1). The
inference evidence format is unreleased, so the field is owed nothing.
Rejected: the debit as an unsigned field of the report read beside the
evidence, which leaves the figure a ledger charges with no signature of its
own.

Each party keeps the records that protect it (`adversarial-design.md`,
"Questions a design answers", 6): the authority keeps every report it signed
for its configured retention, without limit by default (below; 06 F2),
proving to the storefront and to a buyer what it measured and debited; the
storefront keeps each report it read beside its ledger entry, proving what it
charged and why. The buyer keeps no report in version 1, which has no dispute
procedure to bring one to; that gap is unowned in
`openspec/changes/README.md`, under the inference goal, its trigger the first
dispute over a metered charge (03 F9).

The authority serves its reports to `seller` by position:

```json
GET /api/v1/usage-reports?after=41&limit=100
{"reports": [{"position": 42, "evidence": "<canonical signed usage evidence>"}],
 "next": 42}
```

Positions are assigned under the authority's write lock, so none commits
behind one a reader has seen, and densely, so a reader that finds one missing
knows it was pruned. The report table's retention is configured
(`metering.report_retention_days`), with no limit by default: reports are
evidence a reader may need indefinitely (03 F12). A report the storefront has
not read is still owed to it, so the retention never prunes it, as
`persistence.md`, "State kept for notification or audit is retained by time",
requires of a row still owed: the authority records the highest position the
`seller` has read after, at most its last report's, since a read after a
position acknowledges every report up to it, and prunes only reports at or below
that position and past their age (18 F2). Only the `seller`'s read acknowledges:
request authentication admits the operator on every route, so the binding
passes the admitted caller's role to the read, and an operator inspecting the
reports moves no position (24 F1). Rejected: the age limit alone, with
the operator setting it above the storefront's read lag (a storefront down
longer than the retention loses reports for good); an exception to the rule
(the read names its position, so the authority knows what is owed); an
acknowledgement the storefront sends apart from its read (a second wire element
and a step in the ledger's loop, for the one reader the role already names).

An authority sells through one storefront in version 1, as the stack and the
lane compose it: its `seller` role trusts that storefront's identity and at
most one overlapping rotation identity (`TrustedIdentitySet`), so the read
serves every report to the one storefront that issued every grant, and is not
filtered by grant (06 F4). Its trigger is an authority selling through a second
storefront: grants then record the principal that issued them, and the read
serves each `seller` only its own grants' reports, since otherwise each
storefront reads the other's buyers' usage and records it as refused.

Rejected: a push through a `tools/eventing` consumer to a storefront callback
route — the api family's first eventing system and a new storefront route, for
records the storefront can read whenever it runs. A pull read of durable signed
records has its precedent in the site's capacity feed, which
`docs/development/ARCHITECTURE.md`, "Events", names as a mechanism outside the
eventing system.

### D8 — The storefront keeps a commercial ledger of reported usage

The family's `selling` library gains the ledger, driven by an optional usage
contribution in `SellingContributions`; API credits contributes none and runs
no ledger. The bundle names no consumption rule, which no code read: API
credits' charge is the amount its gate is configured with, and a metered key's
follows from its pinned price (D11) (51 F2). Rejected: a metered member of the
rule, a statement beside this contribution that could contradict it. A
storefront loop pulls the authority's reports from its last
position, verifies each with the domain's verifier against the grant it issued
and the price it recorded at acceptance, derives the charge itself from the
report's usage and that price, and records each key and request once. It
charges the amount the report says the authority debited, never more, and
records its own derived charge beside it: where the derived charge exceeds the
debit, the entry records the difference as the provider's loss (D17), charged
to no one. A report whose `charge` differs from the storefront's own
derivation, like one that does not verify, is recorded as refused, with its
reason, and charges nothing; a report for a grant the storefront did not
issue is refused so, since in version 1 the storefront issued every grant its
authority holds (D7, 06 F4), and such a report shows a defect or a storefront
restored from before the sale, not another storefront's sale. So the ledger's charges are the authority's
debits by construction, and its own derivation is the check on them (03 F1).
A report missing from a dense run of positions is recorded as a gap, naming
the positions (D7).

The instant a report says it was recorded decides nothing in the ledger (45 F1).
It is the authority's claim, read from the authority's clock, and nothing the
ledger records depends on it: the signature shows whose report it is, the
position orders it and shows none is missing, and the grant gives its price. A
refusal is final, so judging that instant against the storefront's clock would
lose, for good, the charge of every report read while the two clocks differed.
Rejected: stopping at a report dated ahead and reading it again later (one wrong
date holds up every later charge); a tolerance equal to the signed answer's skew
(two constants that must agree, for a check that protects nothing). Trigger: a
use of the instant itself, such as billing by period.

The ledger keeps every entry, refused ones included,
without limit: it is the storefront's commercial record (03 F12). The ledger's
tables sit in `selling`'s migration chain under the domain's table prefix;
that chain has never been released.

Rejected: charging the storefront's own derivation capped at the key's
remaining purchase, which drifts from the authority's figure whenever a charge
overruns a hold beside another live hold, or a top-up is issued before the
report of a capped settle is read (03 F1).

Consequence of D17 and of "each party derives for itself"
(`docs/development/ARCHITECTURE.md`, "Deciding which party is authoritative"):
the storefront derives every charge for itself, and records what the provider
debited.

### D9 — A buyer's key read states the ledger beside the authority's balance

The storefront key read of `report-api-family-balances-to-buyers` gains an
optional `ledger` object, which the storefront fills for a key of a domain
that meters usage:

```json
{"key_id": "inf_7Qx2mL", "status": "active", "balance": 1999238,
 "ledger": {"purchased": 2000000, "charged": 762, "remaining": 1999238},
 "scope": {"service": "llama-3.1-8b-instruct", "resource_id": "route-llama-8b"},
 "route": {"base_url": "https://llm.provider.example/v1", "enabled": true},
 "recent_usage": []}
```

`balance` stays the authority's figure, which for a metered key is its
remaining allowance, and the gate's `402 balance` keeps that meaning; a
metered refusal adds `available`, the free allowance, beside it (D3, 03 F5).
The ledger's figures carry names of their own, as "One name per concept"
requires. `charged` is the sum of what the authority reported it debited
(D8), so in version 1, where the allowance equals the purchase, `remaining`
and `balance` agree once the storefront has read every report, whatever holds
were live and whenever a top-up was issued (03 F1), unless a report was
refused or its position recorded as a gap: the authority debited it and the
ledger charged nothing, so `remaining` stays above `balance` by that debit for
good (06 F2). Neither happens in a correct deployment. A refusal shows a defect
in the authority, a price mismatch, a storefront restored from before it made
the sale, or an authority identity the storefront stopped trusting before it had
read the last report signed under it (45 F1). A
gap shows a report pruned before the storefront read it, which the retention
never does (D7, 18 F2), so it shows a storefront that lost its position
(restored from an older backup, say) and read after it again. The operator
learns of each from the warning the storefront logs as it records it, and the
operator handbook says what each reason means; no route lists the entries, a gap
unowned in `openspec/changes/README.md` (45 F4). A buyer's key read shows the two figures and not the cause in version
1: passing the reports, refused ones included, to the buyer is the unowned
buyer's-record row's (D7). An API-credits key carries no `ledger`.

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
rates. The inference projection therefore pins no per-request charge on the
issuance subject — the option's request rate, zero admitted, stays in the
pinned price the derivation reads — so issuance never meets the subject's
floor of one, and `verify` returns no charge for a metered key, whose debits
are settle's alone (D3, 03 F6). Rejected: pinning the request rate as the
charge and keeping `consume` open (a second debit path that holds nothing and
reports nothing, and an issuance that fails for a zero rate). A publication guard refuses an option with a non-zero image rate,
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
`domains/inference`, replaces the gateway executable, `arkhai-inference-gateway-service`. Its time
control follows the gateway's, but its settings do not: the meter loads every
setting through the shared configuration loader, as the inference service and
storefront do — its routes as the `[[routes]]` table of D2, each with its
`continuous_usage` flag (D5), the storefront and registry addresses (D2), its
authority, its time as `time.source`, and its control token in a secret
profile — and its image sets only the resolver variables
(`configuration.md`, "Application settings stay out of the environment";
03 F10). Rejected: the gateway's `INFERENCE_GATEWAY_*` environment variables
renamed, which a new executable has no reason to keep and an exception row
would have to justify.

Convention: the gateway service's composition; the inference service's
settings.

### D15 — Compatibility

The authority's holds, usage-report and report-read tables are created by
migrations appended to its released chain, additive, so an API-credits
database gains three empty tables. A further migration rebuilds `grant_terms`
with its request charge nullable, copying every row unchanged, so a grant may
pin terms and no charge (D11); like the exact-amounts rebuild before it, it
runs on a database no other version of the service has open, and an older image
refuses the migrated database as ahead. The family's issuance request admits
terms without a charge for every domain, which API credits, whose storefront
pins a charge on every grant, never sends. `consume` and `verify` are
unchanged for API-credits keys (18 F3); the
`metered_key` refusal reaches only keys of a domain that meters, which no
release carries, and so does the usage evidence's `debited` field. The gate takes a minor
version bump for its new operations. The gateway library, the gateway
executable, the inference distributions and the family's selling library are
absent from `marketplace-v0.4.0`, so their removal or change owes no
retirement.

### D16 — Implementation cadence

Three rounds, one session each, each reviewed before the next:

1. **The authority and the gate**: reserve, settle, holds, signed usage
   reports carrying the debit and their read, the `metered_key` refusal,
   inference's usage contribution to the authority, the gate's reserve and
   settle, and the metered conformance trace.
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

## Settled in implementation

What the sections settled where a decision above left a choice, or where the code
showed another shape. The decisions stand as amended; these are their detail.

- **Metering reaches the service with the gateway's removal (D16).** Composing
  the contribution refuses every consume on an inference key `metered_key`, the
  gateway's among them, so the composition, its bindings and its service-level
  tests moved from the authority's section to the one that removes the gateway
  (owner's decision, workflow log seq 27 and 29).
- **The wire shapes (D3).** A refusal of reserve or settle takes the family's
  shape, its `error` beside the amounts, rather than D3's illustrative
  `{"ok": false, "reason": …}`. Every reserve answer for a known key in scope
  carries `available`; an unknown or out-of-scope key answers `balance` 0 alone.
  A repeated reserve answers the seconds its hold has left. An authority that
  composes no metering answers both routes `404`, and one that meters answers an
  unreadable bound or usage `422`.
- **What outlives a pruned report (D3, D7).** A settle's debit is recorded as the
  consumption event `settle:<request_id>`, which pruning leaves, so a repeat after
  its report is pruned is refused `request_settled`. A zero debit leaves no event,
  and such a request is settled anew once its report is pruned, again for nothing.
- **The gate's part (D6).** The gate maps a request identity to its key from
  reserve until settle or release, since a settle names the request alone.
  `release`, which the decision did not name, sends nothing and leaves the hold to
  lapse; without it the map would keep every reservation the meter does not serve.
  A settle's attempts repeat one signed request, and are bounded: three attempts a
  second apart by default, `settle_budget_seconds` being the longest they can take.
  The meter's margin (D5) is that budget.
- **What counts as an answer (D6).** A reserve refused for credit is `402` with the
  amounts, and does not mark the key exhausted, since it depends on the bound. Any
  `4xx` naming no reason is a refusal of the call (`call_refused`, `502`), and is
  not sent again. `408`, `429`, and the admission core's `request_in_progress` and
  `exact_retry_outcome_unknown` are no answer, since something other than the
  authority's decision spoke. An admitted answer missing an amount cannot be read;
  the amount is never taken as 0. A closed gate refuses a reserve and still sends a
  settle.
- **The order of the meter's work (D2, D5).** The bound and the forwarded request
  are built before the reserve, so nothing the meter cannot build leaves a hold.
  The forwarding runs as work the meter tracks, shielded from the client's
  cancellation, so every reserved request is settled or released.
- **The meter's path and its model server's profile (D2, D14).** The executable is
  `domains/inference/meter-service`, since `make check-architecture` reads a path
  ending in a role word as an executable composition. The configuration loader adds
  each layer's `routes` to the earlier layers', so the stack's model server is a
  profile of its own, chosen by `INFERENCE_MODEL_PROFILE`; a later layer could not
  replace a route.
- **Event-stream framing is read in the domain package (D14).** An event-stream
  parser answers fields, and the relay passes on the bytes it received.
- **The ledger's storage and loop (D8).** One table, `<prefix>_usage_ledger`, holds
  an entry for each position read or run of positions missing, so the ledger's
  position is its highest entry and cannot disagree with it. A report's grant is
  found by its key and the fulfillment identity derived from the negotiation,
  since the Alkahest stage records its attestation's identifier where the delivery
  names its fulfillment. A delivery still open counts as issued, since its buyer
  already holds a live key. A page is recorded before the next is read, since a
  read acknowledges what came before it. The loop reads at the capacity poll
  interval, so the ledger adds no setting.
- **`remaining` is never below zero (D9).** An operator may raise a key's balance by
  an adjustment, which is no purchase, so a key can be charged past its purchases.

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
  presented at another offering's gateway"), and the key read's model. The
  added inference requirement "An inference grant pins no per-request charge"
  (D11) is then folded into the projection requirement as the pricing change
  leaves it, and the api-family pinned-charge requirement ("A key is scoped to
  its first grant") gains the `metered_key` refusal beside `charge_mismatch`.
- **Test levels**, provisional. The authority's reserve, settle, lapsed holds
  and report read at integration level against its database, concurrency
  included, with each reserve and settle case of D3 (a revoked key's settle, a
  changed repeat, a settle with no hold, an overrun beside another live hold)
  and the `metered_key` refusal; the meter at integration level over a stub
  model server — streamed and unstreamed, a disconnect on a
  `continuous_usage` route and on another, a stream cut off at its deadline on
  each kind of route, an unstreamed request cut off (`504`), a `hold_seconds`
  within the settle margin (`503`), an upstream failure, a missing usage
  block, an unlisted model, a request with an image part, a prompt list, a
  token-id prompt and `best_of`, two routes' gates; the
  gate's operations through the metered trace; the storefront's ledger at
  integration level over a stubbed report read, including a report under
  another price, a capped debit and a gap in positions; the inference lane's
  deal charged by the stub's fixed usage.
- **Documentation**, provisional: the `inference`, `api-family`,
  `market-composition`, `test-compatibility` and `deployment-state`
  specifications and companions, both specifications' purposes, which name the
  gateway; `docs/development/ARCHITECTURE.md`'s runtime service map, authority
  rows and family-kit distribution count; `docs/development/TESTING.md`'s
  metered trace; `docs/development/DEPLOYMENT_AND_CONFIG.md`'s time-source row
  and inference stack; `docs/guidance/repository/published-packages.md`'s
  distribution table and `manifests/release-components.json` (the gateway's two
  components out, the meter's in); the operator handbook's inference
  description, which states that `metering.hold_seconds` is set above each
  route's longest generation (06 F1); the roadmap's inference gap row (03 F14).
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

| Accepted decision | Permanent location |
|---|---|
| D1 — the meter is the upstream the deployment's own ingress forwards to | `openspec/specs/inference/spec.md`, "The metering service admits a request against its grant before the model server", "The buyer's credential stops at the meter", "Streaming responses are relayed unbuffered" and "The meter and buyer carry verification seams for a later proof" (archive); `openspec/specs/deployment-state/spec.md`, "Local inference stack composition" (archive); `openspec/specs/inference/architecture.md#role-composition-over-the-family-kit`, `#one-listing-one-served-model` and `#verification-seams`; `docs/development/ARCHITECTURE.md#runtime-service-map` |
| D2 — one meter, its routes from its configuration and the authority | `openspec/specs/inference/spec.md`, "One meter serves the routes its configuration names" and "The inference authority refuses an unscoped call" (archive); `openspec/specs/inference/architecture.md#role-composition-over-the-family-kit`; `docs/operator-handbook.md#the-inference-meter` (written with the code) |
| D3 — a reserve before the model server and a settle after | `openspec/specs/api-family/spec.md`, "The authority admits metered usage by reserve and settle" and "A key is scoped to its first grant" (archive); `openspec/specs/api-family/architecture.md#the-gate` ("Metered requests"); `docs/development/ARCHITECTURE.md#one-name-per-concept` (`usage hold`) |
| D4 — an upper bound without a tokenizer | `openspec/specs/inference/spec.md`, "The pre-flight bound is computed without a tokenizer" (archive); `openspec/specs/inference/architecture.md#the-bound-a-request-is-admitted-on` |
| D5 — streams, disconnects and failures | `openspec/specs/inference/spec.md`, "The meter measures what each response consumed" and "Usage record and deterministic charge derivation" (archive); `openspec/specs/inference/architecture.md#what-a-response-is-charged` and `#current-limits` |
| D6 — the gate reserves and settles, and the gateway library goes | `openspec/specs/api-family/spec.md`, "The gate reserves and settles metered requests" and the removal of "A gateway in front of a model server is one family library" (archive); `openspec/specs/test-compatibility/spec.md`, "A metered conformance trace pins reserve and settle" (archive); `openspec/specs/api-family/architecture.md#the-gate` and `#conceptual-model` (ten distributions); `docs/development/ARCHITECTURE.md#family-kits`; `docs/guidance/repository/contract-conformance.md#cross-language-contract-conformance`; `docs/development/TESTING.md` (the inference lane's paragraph names the trace); `docs/guidance/repository/published-packages.md` (its distribution table, written with the code) |
| D7 — signed usage reports, pulled by position | `openspec/specs/api-family/spec.md`, "The authority signs each usage report and serves them by position" (archive); `openspec/specs/inference/spec.md`, "Usage evidence is secret-free" (archive); `openspec/specs/api-family/architecture.md#usage-reports-and-the-commercial-ledger` and `#current-limits` (one storefront, no buyer's copy); `openspec/specs/inference/architecture.md#evidence`; `docs/development/ARCHITECTURE.md#events` and `openspec/specs/eventing/architecture.md` (the reports outside the eventing system) |
| D8 — the storefront's commercial ledger | `openspec/specs/api-family/spec.md`, "A storefront keeps a commercial ledger of reported usage" and "A domain contributes through one typed bundle per side" (archive); `openspec/specs/api-family/architecture.md#usage-reports-and-the-commercial-ledger` and `#contribution-bundles`; `docs/operator-handbook.md#the-inference-meter` and `docs/guidance/repository/deterministic-tests.md` (its loop, both written with the code) |
| D9 — a buyer's key read states the ledger | `openspec/specs/api-family/spec.md`, "A buyer reads its own keys through its storefront" and "The buying library reports a principal's keys" (archive); `openspec/specs/api-family/architecture.md#a-buyers-key-reads` |
| D10 — no renewal | `openspec/specs/api-family/architecture.md#current-limits` |
| D11 — the charge derives from the pinned price alone | `openspec/specs/inference/spec.md`, "The issuance projection names the served model and pins the accepted terms" and "A listing publishes no image rate the meter cannot count" (archive); `openspec/specs/api-family/spec.md`, "The issuance subject may carry accepted terms" (archive); `openspec/specs/inference/architecture.md#the-price-at-issuance`, `#role-composition-over-the-family-kit` (the guard) and `#current-limits`; `openspec/specs/api-family/architecture.md#current-limits` (terms pinned and no charge) |
| D12 — implementation waits for two changes | No permanent destination: it orders this change's own work |
| D13 — `market-composition` admits a commercial ledger | `openspec/specs/market-composition/spec.md`, "Marketplace roles hold no payment ledger" (archive); `docs/development/ARCHITECTURE.md#authority-boundaries` |
| D14 — the parsing in the domain package, the meter beside it | `openspec/specs/inference/spec.md`, "Inference roles are composed from independent distributions" and "Each inference party, the meter included, sets its time through its own control" (archive); `openspec/specs/test-compatibility/spec.md`, "Every party in a lane shares one lane time the scenario sets" and "The inference lane runs every party on lane time" (archive); `openspec/specs/inference/architecture.md#role-composition-over-the-family-kit`; `openspec/specs/injected-time/architecture.md` and `openspec/specs/test-compatibility/architecture.md` (the meter among the parties); `docs/development/DEPLOYMENT_AND_CONFIG.md` (written with the code). No `configuration.md` for inference: each key's meaning is in the service's own `settings.toml`, the companion names the tables, and the operator's part is the handbook's |
| D15 — compatibility | No permanent destination beyond the migrations `docs/development/DEPLOYMENT_AND_CONFIG.md` names (written with the code): it records what no release carries |
| D16 — implementation cadence | No permanent destination: it orders this change's own work |
| D17 — the provider's allowance and the storefront's ledger | `openspec/specs/api-family/spec.md`, "A key's grant is a spending allowance enforced at admission" (archive); `openspec/specs/api-family/architecture.md#usage-reports-and-the-commercial-ledger`; `docs/development/ARCHITECTURE.md#authority-boundaries` |
| D18 — a grant is an allowance, not a window | `openspec/specs/api-family/spec.md`, "A key's grant is a spending allowance enforced at admission" (archive); `openspec/specs/api-family/architecture.md#conceptual-model` |
| D19 — the meter is written here | No permanent destination: who writes the meter is no property of the system; the question put to the maintainers stays under "Open Questions" and in this change's index row |
| Settled in implementation | `openspec/specs/api-family/architecture.md#the-gate` and `#usage-reports-and-the-commercial-ledger`, and `openspec/specs/inference/architecture.md#role-composition-over-the-family-kit`, where a reader needs it; the rest is the code's |
| The lane's tests | `docs/development/TESTING.md` (the inference lane, the lane time); `openspec/specs/test-compatibility/architecture.md` |
| Roadmap currency | `docs/development/ROADMAP.md`, Goal 10: this change's gap row removed; the current state states the meter, reserve and settle, the signed reports, the storefront's ledger and the key read's; the paragraph on what is reusable rewritten to it; the end-to-end lane's gap row reduced to what is still open |
| Campaign index currency | `openspec/changes/README.md`: this change's row `in closeout`, its notes rewritten, then linked to its archive directory; unowned rows for the buyer's record of usage reports and the report read filtered by storefront; the goal's graph lines unchanged, its dependents released at archive cleanup |

The archive writes the `spec.md` of `inference`, `api-family`,
`market-composition`, `test-compatibility` and `deployment-state` from the five
deltas. After it, the Purposes of `inference` and `api-family`, which name the
gateway, and the api-family scenario "A key is presented at another offering's
gateway", none of which a delta can rename, are reworded in the permanent
specifications. So is the text found there behind the code: in `api-family`, the
`request_settled` refusal after pruning, what the gate answers an unanswered or
refused reserve, its `release`, the routes its client calls, the refusal of a bound
or usage the domain cannot read, and the ledger's refusal of a request already
charged (the last two by closeout review 58, F2); in `inference`,
the meter's `503` before its routes are read and where its authority does not
answer, its `502` for a model server it cannot reach, and the hold too short to
settle; in `test-compatibility`, the deal path's refusal by bound and the trace's
settle still in progress.
