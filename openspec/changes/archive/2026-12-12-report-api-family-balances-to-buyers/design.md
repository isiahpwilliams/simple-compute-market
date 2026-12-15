# Design — a buyer reads its api-family keys' balances

## Context

A key's balance, owner, scope and consumption are the domain's authority's
records (`docs/development/ARCHITECTURE.md`, "Authority boundaries"). Every
authority route that reads a key — `GET /api/v1/keys`, `GET
/api/v1/keys/{key_id}`, its grants and its usage — admits the `seller` role
alone, beside the operator, and `verify` admits `seller` and `service`
(`domains/api/contracts/src/arkhai_api_contracts/routes.py`). No route admits a
buyer, and no buyer configuration names a domain's authority: a buyer knows the
storefront it bought from, recorded in its run log as `seller_url` with the
storefront's `publisher_principals`.

A buyer therefore sees a balance twice: in the `credentials_delivered` event of
a purchase or top-up, and not at all on a refusal. The authority's refusal of a
consume carries the key's balance (`ConsumeRefusal`), and the gate drops it,
answering `402` with an error and a purchase pointer (`Gate._deny` in
`domains/api/gate/src/arkhai_api_gate/gate.py`). Inside the gate's
`exhausted_recheck_seconds` window the gate refuses `402` without asking the
authority, so it holds only the balance the authority reported at the refusal
that exhausted the key.

Since routes, a delivery records the address issuance returned, and a route's
address can change in place; a route is withdrawn by registering it
`enabled: false` and is never deleted, so its endpoint record outlives it. A
buyer has no way to learn either.

The authority's key listing, `KeysService.list_keys`, filters on `owner_id`
alone, while a key's owner is the canonical (scheme, identifier) pair
`_owner_admits` compares; `_owner_admits` admits a key with no recorded owner
to any principal.

The maintainers' review that proposed this change directs that the storefront
keep listings, prices, the balance ledger and buyers' balance reads, and never
be on the request path; that the provider own routes, keys and request
authorization; that buyers read their remaining balance through a storefront
route; and that the end-to-end tests assert balances through that route, with
distinct refusal codes and no wall-clock waits. Those tests are
`strengthen-inference-end-to-end`'s; the metering service, and any storefront
ledger, `meter-inference-usage`'s.

The release this change is measured against is `marketplace-v0.4.0`. It
carries API credits, with the bearer gate as `apicredits_middleware` in
Python, TypeScript and Rust, whose `402` body is `{error, purchase}`; it
carries no distribution under `domains/api` or `domains/inference`.

## Decisions

The owner settled every decision through the orchestrating session under a
standing delegation, conforming each to `docs/development/ARCHITECTURE.md` and
the maintainers' review, and preferring the smallest conforming option where
alternatives were close. The triage of design review 06 settled its findings
the same way; what each changed carries its label, `06 F<n>`.

### D1 — A buyer reads its keys through its storefront, which relays the authority

The buyer signs a read to the storefront it bought from; the storefront reads
the authority with its `seller` client and answers, signed by itself.

The buyer already holds the storefront's address and the principals it trusts
for it, so nothing is added to a listing or a delivery; the read answers for a
principal's keys at once; it is written once in `selling` for both domains;
and the authority stays off the buyer-facing surface, deployed seller-side.

The buyer reads the storefront's account of the authority's record. No
balance signed by the authority reaches anyone today: the storefront keeps no
copy of the authority's signed answer, as it keeps none of an issuance's. The
relay departs from `adversarial-design.md`, "An authority speaks for its own
records and nothing else", and this repository records such a departure as
deferred work (06 F4): its remedy — the storefront passing the authority's
signed answer through verbatim and naming the authority's principal to the
buyer, a record the buyer could verify without exposing the authority or
adding an admission role — is an unowned gap under Goal 10's campaign in
`openspec/changes/README.md`, and the companion's "Current limits" states the
limit and cites it.

Rejected:

- **An authority route admitting the key's owner.** The buyer would need the
  authority's address and principal in the delivery or the listing, every
  deployment would expose the authority to buyers, and its admission would
  gain a party role. Buyers reach market-wide authorities directly — the
  payment and dispute authorities — never a provider's, and no goal
  anticipates it.
- **A read by bearer key at the route's address**, answered by the gate from
  `verify`. It answers one key, cannot report the current address it is
  reached through, needs every gate port to serve a path inside a third
  party's application, and has no holder of a key without a marketplace
  principal to serve: every buyer flow is signed. A refusal's balance (D6)
  gives such a holder something should one appear.
- **Deferring**, which leaves the roadmap's gap and blocks
  `strengthen-inference-end-to-end`.

### D2 — The keys listed are the authority's, by exact owner; an unreachable authority refuses the read

The read lists every key the authority holds for the signer's canonical
principal. When the authority gives no readable answer, the storefront refuses
the whole read `503 key_authority_unavailable`, naming the condition, as
`listing_source_unavailable` names an unreachable source; it presents nothing
as current.

The authority decides which keys a principal owns, binding the canonical owner
at issuance, and the storefront keeps no balance
(`market-composition`, "Marketplace roles hold no payment ledger"). A buyer whose
storefront answers `503` reads its own record of its keys through its command
(D8).

Rejected:

- **Listing keys from the storefront's deliveries**, each enriched from the
  authority and marked unknown when it cannot be reached. It makes the
  storefront's records the source of which keys exist, needs a scan of
  settlement evidence or an indexed column on a table a release carries, and
  its degraded answer adds nothing the buyer's run log does not hold.
- **Both sources, or a `503` carrying the deliveries marked as delivered**,
  which cost the same scan for the same gain.

A buyer that keeps no run log has no record to fall back on during an outage.
The run log lives under the buyer's state directory, not its working
directory, and a buyer that lost it has usually lost its credential store too.

### D3 — The authority answers an owner's keys in one read

The authority serves `GET /api/v1/owners/{owner}/keys`, `owner` the principal
as the identity profile writes it, `<scheme>:<identifier>` (`principal_text`),
declared in `AUTHORITY_ROUTES` as plain data: operation `owner_keys_list`,
roles `seller`, `path_resource: owner`, `exact_retry` rerun. The operator is
admitted, as on every authority route. The authority reads the owner with
`principal_identity`, and refuses `400`, naming the owner, one that is not a
marketplace principal written as the profile writes it — an unknown scheme, an
identifier its scheme does not admit, or a non-canonical form (06 F5).

The whole owner is the request's signed resource (06 F1). A request to an
authority signs its operation, its `Market-Resource` and its query, never its
path (`market_identity.http_profile`, `sign_market_request`), and the typed
client makes one path parameter, the declaration's `path_resource`, the signed
resource (`arkhai_api_client.client._call`). A path carrying the scheme and the
identifier as two segments would sign the identifier alone; one segment
carrying both signs the owner whole, with no change to the client or to
admission. No identifier of either scheme contains `/`, and the client escapes
the segment.

It matches the stored owner's scheme and identifier exactly, so a key with no
recorded owner matches no principal and is never listed.

The answer is one snapshot of each key's balance, usage and route against
consumption and a route's registration (06 F3). It is read holding
`MUTATION_LOCK`, which a consume and a route's registration hold, and then the
capacity ledger's serialization, which a registration holds through its commit
and under which the ledger's read of the declarations runs — the order a
registration takes them in (`RouteLedger.register_resource`), and the
serialization `route_resource_inventory` reads a route and its endpoint record
under. A route's `enabled` is the ledger's declaration, which the authority's
own tables do not hold, so no one database session could give the snapshot.

A route of its own, rather than an owner filter added to `GET /api/v1/keys`:
the owner is then the route's own signed resource, bound as every other
authority read binds the object it reads, and one read replaces a key listing,
two reads per key and a route listing, read at different moments. Nothing is
served under `/api/v1/owners`.

Rejected: composing the existing `seller` reads with a scheme filter added to
`GET /api/v1/keys`, for the reasons above; composing them as they are, whose
owner filter is not an exact match; the scheme and identifier as two path
segments, which signs the identifier alone; a composite resource built from
two segments, which needs the client and the declaration to learn composite
resources; and the owner as a signed query on a dedicated route, which loses
the per-object resource binding every other authority read has (06 F1).

### D4 — Each key reports its status, balance, scope, route and recent usage

The authority's read and the storefront's route answer one wire model,
`OwnerKeysResponse`, declared in `arkhai_api_contracts`; the storefront passes
it through unchanged and keeps nothing of it.

```json
{"keys": [
  {"key_id": "inf_7Qx2mL",
   "status": "active",
   "balance": 1999240,
   "scope": {"service": "llama-3.1-8b-instruct", "resource_id": "route-llama-8b"},
   "route": {"base_url": "https://llm2.provider.example/v1", "enabled": true},
   "recent_usage": [
     {"amount": 1, "occurred_at": "2026-12-12T15:02:11+00:00"},
     {"amount": 1, "occurred_at": "2026-12-12T15:01:58+00:00"}]},
  {"key_id": "apc_k2Nf0a",
   "status": "revoked",
   "balance": 40,
   "scope": {"service": "geo-search", "resource_id": "route-geo"},
   "route": null,
   "recent_usage": []}]}
```

- `scope` is the key's first grant's service and resource: a key's scope, not
  a listing's, since top-ups from any listing in that scope land on it. It is
  `null` where that grant records no service or no resource, as a grant a
  v0.3.0 authority wrote may (06 F5).
- `route` is the endpoint record's `base_url` and the route's declared
  `enabled` for the scope's resource — the ledger's own stored value, which
  `enabled: false` withdraws, as `list_resources` reads it, not whether the
  site offers it now (06 F3). It is `null` where the scope is `null`, the
  resource has no endpoint record, or the resource has no declaration in the
  ledger (06 F5). A withdrawn route keeps its address, so `enabled` tells a
  buyer its key has nowhere to be served.
- `recent_usage` is the key's twenty most recent consumption events, newest
  first, each its amount and time.
- Keys are ordered by creation, then key id, as `list_keys` orders them.

Withheld: a consumption's idempotency key, which the gated application chose;
the grant list; and the accepted terms and request charge, which no caller
reads.

Rejected: paged usage, a contract no caller needs; the accepted terms or
charge, which would let a buyer count the requests left but are asked for by
nothing; and no usage, which drops what the change's acceptance boundary
names.

### D5 — The storefront route

Both api-family storefronts serve `GET /api/v1/keys`, signed by the buyer,
under the operation `buyer_keys_list`. Neither storefront serves that path
today.

- **Where it is declared.** The operation's name and path are declared once
  where `selling` and `buying` both import them, in `arkhai_api_contracts`, as
  the storefront client's `settlement_routes` declares the settlement
  operations both sides share; they are not among `AUTHORITY_ROUTES`. Its
  admission is a row of `selling`'s `ROUTES`
  (`arkhai_api_selling.admission`): `Declaration(_BUYER, RERUN)` with no
  target, since the signer is the owner and there is no other principal to
  refuse. The administrator is not admitted as the buyer.
- **Pieces.** The route service in `selling`'s route services, the binding in
  each storefront's controllers, and the buyer's typed call in `buying`, built
  on the shared declaration. The response model is D4's, in
  `arkhai_api_contracts`, so `arkhai-api-buying` gains a dependency on
  `arkhai-api-contracts`, a contracts package the buyer side may depend on
  (`docs/development/ARCHITECTURE.toml`).
- **Answers.** `200` with D4's model. `503 key_authority_unavailable` when the
  authority gives no readable answer — a transport error, a `5xx`, an answer
  that does not parse or cannot be authenticated. `502 key_authority_refused`,
  naming the authority's error, when the authority refuses the storefront's
  call. `503` while the storefront is not initialized, as its other routes
  answer. The split follows the gate's: `503 credits_unavailable` for a call
  with no readable answer, `502` for a refusal of the gate's own call
  (`Gate._charge_now`).

The route is a read off the request path.

Rejected: a per-key route, `GET /api/v1/keys/{key_id}` refusing another
owner's key `403`, which lists nothing.

### D6 — A refusal for exhausted credit states the balance the authority answered

The gate's `402 insufficient_credits` body carries `balance` when the
authority answered that request's charge with the refusal, the balance being
the one the refusal carried; a `402` the gate answers inside its recheck
window, without asking the authority, carries none.

```json
{"error": "insufficient_credits", "balance": 3, "purchase": {"storefront": "…", "registry": "…"}}
```

```json
{"error": "insufficient_credits", "purchase": {"storefront": "…", "registry": "…"}}
```

A refusal by the authority that carries no balance, or one that is not a
whole number, yields a `402` with no `balance`: an omitted balance states
nothing, and no gate states a number the authority did not (06 F6). Each
port's client carries the refusal's balance as absent rather than reading it
as `0`, as each does today (`_whole` in the Python client, `toInt` in the
TypeScript port, `as_i64` in the Rust port). The refusal stays a `402
insufficient_credits`: what the gate refuses is settled by the refusal's code,
as now.

The rule holds for the Python gate and its TypeScript and Rust ports, and the
shared conformance trace (`domains/api/gate-ports/conformance/session.json`)
pins the field on refusals the authority answered with a balance, its absence
on one answered without, and its absence inside the window. A step states the
body's balance as `expect.balance`: a whole number the body must carry, or
`null` for a body that must carry none; every runner checks it wherever a step
states it, so a runner that ignores the field fails rather than passes (06
F9). The trace's documents of what a step asserts — the conformance README's
"What a step asserts" and `docs/guidance/repository/contract-conformance.md` —
name the new assertion. A batched item refused after its request was served produces no body,
as now. The code stays `insufficient_credits`, distinct from `key_revoked`,
`key_out_of_scope` and `invalid_api_key`. The rule is stated in `api-family`'s
gate requirements; `inference`'s and `api-credits`' `402` sentences are read
with it and unchanged.

Rejected: the last balance the authority reported on every `402`, stale after
a top-up inside the window and so presented as current when it is not; the
same with an `as_of` time, a clock field for little gain; and no balance,
which leaves a holder of only the key nothing to read.

### D7 — No balance header on an admitted request

No component is required to report a balance in response headers. The service
that would — the metering service — is `meter-inference-usage`'s, which also
removes the gateway, and the gate's batching makes any balance it could state
on an admitted request an estimate.

Rejected: a gate header carrying its estimate, a conformance case in three
ports for a number that is not the authority's.

### D8 — The buyer command `keys`

The buying library registers `keys` in every domain's command group, beside
`credentials show` (`market inference keys`, `market credits keys`).

- It asks every storefront the buyer's delivery run logs for the domain
  record, once per storefront and buyer principal its delivery runs record,
  each read signed as that principal (14 F1): a buyer that bought from one
  storefront under two profiles is shown both profiles' keys, each named by
  the principal it was read as. `--seller-url` narrows it to one recorded
  storefront. A storefront the buyer has no run for is not asked, since the
  buyer has no principals to trust its answer with, and holds no key there.
- **Which principals verify an answer** (06 F2). A run's storefront and the
  principals it trusts are read from its events as
  `core_buyer.deal_helpers.load_deal_context` reads them: the `seller_url` of
  the run's agreed attempt — a `market buy` run that negotiated with several
  storefronts contributes only the one it agreed with — and the principals
  recorded with it, a later `publisher_trust_refreshed` event replacing them.
  Where several of one buyer principal's runs name one storefront, the run
  whose delivery was recorded last gives the principals. An answer verifies
  against them offline. One that does not authenticate is checked once more after the
  run's signed listing refresh (`arkhai_api_buying.common.
  make_run_publisher_principals_refresh`), recording `publisher_trust_refreshed`
  when the principals changed, as settle does, so a storefront that rotated its
  signing principal since the purchase is still read. A refresh that fails —
  the listing gone, the registry unreachable or no longer configured — or an
  answer that still does not authenticate is an unreadable answer, treated as
  a `503` is below.
- It prints each storefront's keys under the domain's label — balance, scope,
  route and recent usage — and `--json` emits D4's model per storefront and
  principal, each entry naming its `buyer_principal`.
- When a storefront answers `503`, or its answer cannot be authenticated, it
  prints that storefront's keys from the buyer's own `credentials_delivered`
  events — key id, delivered address, and balance at delivery — marked as the
  buyer's record and not current, and exits non-zero; any other refusal is
  reported by its code, also non-zero.

Rejected: a required storefront URL, which needs trust in a storefront the
buyer never bought from; and extending `credentials show`, which reads one run.

### D9 — The route states today's source alone

The specification states that the route answers the authority's record, and
so does the gate's `402 balance` (D6): both are the authority's balance of the
key. Where `meter-inference-usage`'s design moves a key's balance — making the
authority's a spending allowance and the storefront's a commercial ledger —
that change amends both the route's source and what the `402`'s `balance`
states, a public field in three gates (06 F7); nothing here presumes how it
reconciles a storefront ledger with `market-composition`'s "never a balance".
That change's proposal is corrected to say so: this change reads the
authority's balance, not a storefront ledger.

### D10 — Every wire change is additive; the gate libraries' result type is not

Against `marketplace-v0.4.0`: a new authority read, a new storefront route, an
optional field in the gate's `402` body, and a new buyer command; no stored
form changes and no migration runs. The gate libraries' public
`ConsumeResult.balance` becomes optional (14 F3) — an incompatible change to
the library type a caller reads in the Python gate, and a `TokensApi`
implementor builds in its TypeScript and Rust ports, carried by the minor bump
each takes before 1.0 (`arkhai-api-gate`, `@arkhai/apicredits-middleware` and
`arkhai-apicredits-middleware`). A reader of the earlier `402` body that
ignores an unknown field reads it unchanged. A storefront of this change
meeting an authority without the read answers `502 key_authority_refused`
with the authority's refusal, and nothing that worked before changes. No
compatibility path is owed. Each changed package takes its version bump as
`docs/guidance/repository/package-versions.md` gives it.

## Implementation cadence

One round, implemented in two sessions, then closeout:

1. **Session 1** — the authority's owner read (D3, D4), the storefront route
   in both api-family storefronts (D5), and the buyer command (D8).
2. **Session 2** — the gate's `402` balance in the Python gate and its
   TypeScript and Rust ports, and the conformance trace (D6).

The slices are independent and use different toolchains.

## Notes for planning

Provisional, for planning and review to confirm or move:

- **Test levels.** The authority's read at integration level against its
  database, including an owner-less key, a key of another scheme with the same
  identifier, an owner that is not a canonical principal, a grant naming no
  resource, a withdrawn route and a resource with no endpoint record. The
  storefront route at integration level over a stubbed authority, including
  both refusals and another principal's keys. The gate's field through the
  conformance trace in all three gates, a refusal without a balance included.
  The command by unit tests over run logs, including the `503` fallback, a
  rotated principal recovered by the refresh, and an answer no principal set
  verifies. Balance assertions in the lanes are
  `strengthen-inference-end-to-end`'s; the existing lanes run unchanged.
- **Documentation.** `api-family`'s specification; its companion's conceptual
  model and route-contract placement, where `buying` gains `contracts` among
  its dependencies, and its current limits: D1's relay, citing the unowned
  gap for its remedy, and D2's buyer without a run log. The conformance
  README's "What a step asserts" and `contract-conformance.md` for D6's
  `expect.balance`. The roadmap's Goal 10 gap row leaves its table at
  closeout. Planning settled the companion's destinations: a new section,
  "A buyer's key reads", for D1–D5 and D8, with "Conceptual model", "The
  gate" and "Current limits" as `tasks.md`'s closeout promotion names them.

## Implementation choices

Alternatives implementation and its fresh-context checks weighed and declined,
kept here from the section notes:

- **`run_storefront` mirrors `load_deal_context` rather than calling it.**
  That reader always refreshes over the network and requires the whole deal;
  the command calls it, unchanged, only on its refresh path. A shared run-log
  reader in `core_buyer` would change a reader the plan keeps unchanged.
  `run_storefront` takes the latest principals where `load_deal_context`
  refuses conflicting ones, so a conflicting log fails only on the refresh
  path.
- **`delivery_runs` reads each run log on its own**, not through
  `list_runs`, which fails on the first bad log; an incomplete migration still
  blocks.
- **The storefronts' doubles.** Each storefront suite keeps its own scripted
  authority, since they share no test package; a double answering an owner's
  keys mirrors the producer's API and re-implements no decision. The selling
  unit double follows that file's hand-written doubles rather than
  `AsyncMock`.
- **`storefront_transport` stays the command's network seam** rather than a
  builder factory; the typed call already takes the transport.
- **The typed call's two unit tests stay unit tests**, as 3.1 asks; both
  storefronts' integration tests hold the client ↔ route contract.
- **The per-language gate refusal tests** repeat what the trace pins; 4.2 asks
  for them.
- **The gateway's lower bound on the gate is not raised**: its code does not
  read the field, and a bound change would bump a package otherwise
  unchanged.
- **The owner read's `400` control**: the services' tests send only the
  rejected raw request; a raw happy-path control is not admitted by
  `integration-tests.md`, "No raw calls: the typed client is the contract"
  (14 F4).

## Design-promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 — a buyer reads its keys through its storefront, which relays the authority | `openspec/specs/api-family/spec.md#requirement-a-buyer-reads-its-own-keys-through-its-storefront`; `openspec/specs/api-family/architecture.md#a-buyers-key-reads`; the relayed account in `openspec/specs/api-family/architecture.md#current-limits`, citing the unowned gap in `openspec/changes/README.md` |
| D2 — the keys listed are the authority's, by exact owner; an unreachable authority refuses the read | `openspec/specs/api-family/spec.md#requirement-the-authority-answers-an-owners-keys` and `#requirement-a-buyer-reads-its-own-keys-through-its-storefront`; `openspec/specs/api-family/architecture.md#a-buyers-key-reads`; a buyer without a run log in `#current-limits` |
| D3 — the authority's owner read, its signed owner segment and its snapshot | `openspec/specs/api-family/spec.md#requirement-the-authority-answers-an-owners-keys`; `openspec/specs/api-family/architecture.md#a-buyers-key-reads` |
| D4 — what each key reports | `openspec/specs/api-family/spec.md#requirement-the-authority-answers-an-owners-keys`; `openspec/specs/api-family/architecture.md#a-buyers-key-reads`, with the strict model's rollout order (14 F2) |
| D5 — the storefront route, its declaration in `contracts`, `buying`'s dependency on `contracts` | `openspec/specs/api-family/spec.md#requirement-a-buyer-reads-its-own-keys-through-its-storefront`; `openspec/specs/api-family/architecture.md#a-buyers-key-reads` and `#conceptual-model` (the distribution table's `contracts` row and the dependency paragraph) |
| D6 — a refusal's balance in every gate | `openspec/specs/api-family/spec.md#requirement-a-refusal-for-exhausted-credit-states-the-authoritys-balance`; `openspec/specs/api-family/architecture.md#the-gate`; `domains/api/gate-ports/conformance/README.md#what-a-step-asserts`; `docs/guidance/repository/contract-conformance.md#cross-language-contract-conformance` |
| D7 — no balance header on an admitted request | none: the absence of a behaviour, recorded in the proposal's non-goals |
| D8 — the buyer command `keys` | `openspec/specs/api-family/spec.md#requirement-the-buying-library-reports-a-principals-keys`; `openspec/specs/api-family/architecture.md#a-buyers-key-reads` |
| D9 — the route states today's source alone | none: the specification states the current source, which D1 and D2 promote |
| D10 — wire changes additive; the gate libraries' result type is not | none: held by the version bumps |
| Roadmap currency | `docs/development/ROADMAP.md#goal-10--sell-metered-inference-as-its-own-market-domain`: the gap row "A buyer learns its balance only from a refusal" removed; the current state says how a buyer reads its keys and that a refusal for exhausted credit states the authority's balance |
| Campaign index currency | `openspec/changes/README.md`, the inference campaign: this change's row `in closeout`, its notes current and its link at the archive; graph and dependents unchanged until archive cleanup |

The capability index and `docs/development/ARCHITECTURE.md` are unchanged: no
capability is added and no authority moves.

## Open Questions

None.
