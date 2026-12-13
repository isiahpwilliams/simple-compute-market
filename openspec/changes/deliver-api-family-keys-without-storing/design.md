## Context

An api-family storefront keeps every delivered key's bearer secret in plain
text. `persist_delivery` (`arkhai_api_selling.issuance`) writes it through
`PrivateResultRepository` (`arkhai_api_selling.evidence_store`) into the
family table `<prefix>_private_results`, which the family baseline creates
(`arkhai_api_selling.migrations`), and `project_progress` reads it back into
`tenant_credentials.secret` on every owner read of a settlement: the escrow
stage's `settle` and `status`, and the payment stage's `_payload`.

The storefront keeps it because the escrow stage's issuance never runs inside a
buyer's request: `SettlementCoordinator.start` issues in a background task
(`kit/settlement-runtime/src/market_settlement_runtime/jobs.py`), so the
secret arrives where no buyer is listening. The escrow stage's park keeps the
credential before the park commits (`keep_credential` in
`arkhai_api_selling_alkahest.stage`), and `api-family`'s "Escrow delivery is
retried without repeating an effect" requires it readable from the private
result while the obligation waits for an operator.

The authority already re-delivers. A repeat of an issuance — the same
fulfillment identity and request digest — is answered by `KeysService._reissue`
(`domains/api/authority/src/arkhai_api_authority/keys_service.py`), which
rotates and returns a new secret for a new key no consumption has touched,
and returns none once the key has been used or for a top-up, as `api-credits`'
"Idempotent credit issuance" states: "An unused new-key retry MAY rotate its
secret; a retry after use MUST NOT reveal one." The request digest does not
cover the capacity reservation, so a repeat needs none. The issuance route's
exact retry is `RERUN` (`arkhai_api_contracts.routes`), so the authority's
admission core records no answer carrying a secret.

`ARCHITECTURE.md`, "Fulfillment status and results", says of compute:
"Credentials are fetched live for each read, and neither the aggregate nor a
storefront stores one." The maintainers' review (stated in
`inventory-api-family-routes`' starter proposal) leaves the storefront the
commercial party, never the key's authority.

The release this change is measured against is `marketplace-v0.4.0`. Its
API-credits storefront, and that of `marketplace-v0.3.0`, the storefront
chain's floor, store secrets in `api_credit_private_results`; inference has not
been released. Both api-family storefronts migrate through the family's one
chain, whose list of migrations after the baseline is empty.

## Goals / Non-Goals

**Goals:** no api-family storefront stores a bearer secret; a buyer's read of a
delivery carries a secret only when the authority hands one over; a parked
escrow obligation recovers its credential from the authority; the stored
secrets a release wrote are cleared; the buyer's private store is the durable
copy, and a buyer that reads a delivery more than once ends with a working
secret.

**Non-goals:** how a key is scoped, consumed, or metered; a rotation a buyer or
seller asks for; any change to the authority's code, wire, or schema.

## Decisions

The owner settled every decision through the orchestrating session under a
standing delegation, conforming each to `docs/development/ARCHITECTURE.md` and
the maintainers' review and preferring the smallest conforming option. The
owner added to D2 and D7 how a buyer's repeated and overlapping reads behave.

### D1 — A secret is re-delivered by the authority's existing repeat issuance

On a buyer's read of a delivery, the storefront repeats the delivery's issuance
request at the authority through its `seller` client — the request
`prepare_issuance_request` builds from the recorded settlement evidence, the
same fulfillment identity and request digest, with no capacity reservation and
the result version issuance names — and passes through the secret the answer
carries, storing none. While the key is unused, each repeat rotates its secret;
once it has been used, or for a top-up, the answer carries no secret, ever. The
authority's code, wire, and schema are unchanged.

This makes `ARCHITECTURE.md`'s "fetched live for each read, and neither the
aggregate nor a storefront stores one" hold for the api family, with the
authority, which already holds the key's hash, as the one party that produces
a secret.

Limits, stated in the `api-family` companion:

- Every read that re-delivers rotates an unused key's secret, so only the
  secret of the last repeat the authority committed works; an earlier one
  stops working. D2 bounds which reads rotate, and D7 how the buyer keeps the
  newest.
- Until the buyer first uses the key, the seller's storefront can obtain a
  secret by repeating the issuance, as it can read the stored copy today.
  Once the key is used, no party can.

Rejected:

- **The authority keeps a readable copy** for its owner. It moves the stored
  copy rather than removing it, changes the hash-only key record and its
  migration, adds an owner-facing read to the authority, and has no copy for
  keys already issued.
- **Delivering once, in the response that issued.** The escrow stage's
  issuance runs in a background task with no buyer request open, so it would
  still need storage or re-delivery.
- **A dedicated re-delivery route at the authority.** A wire change and an
  admission row for nothing the repeat lacks.

### D2 — Which reads re-deliver

`project_progress` is the one projection every owner read of a delivery passes
through: the escrow stage's settle and status, and the payment stage's settle
and status. It re-delivers when the delivery's key mode, read from its
settlement evidence, is `new` and its recorded progress names an issued key — a
`key_id` in its public result — which holds for a `ready` delivery and for an
escrow delivery parked with its grant standing (D4). It re-delivers nothing for
a delivery still `provisioning` before issuance answered, for one `failed`, or
for a top-up.

So a buyer that polls status while a delivery is pending rotates nothing until
issuance has answered: its polls read progress alone. From the read that first
finds the key issued, every read rotates the unused key's secret and carries
the new one.

The issuing call's own secret is discarded where it is received — `fulfill`
drops it from its result — and the read that answers re-delivers, so a payment
settle that issues inline makes two authority calls. One path serves every
read.

Rejected: passing through, in the response that issued, the secret that
issuance returned, a second path for one authority call; and a request field by
which the buyer asks for re-delivery, so that a plain status read rotates
nothing, a wire change in every stage's status body.

### D3 — A read the authority does not answer is refused whole

When the repeat gives no readable answer — a transport failure, a `5xx`,
`route_not_registered`, or an answer that does not parse or does not answer the
request (`result_mismatch`) — the read is refused `503
key_authority_unavailable`, naming the condition. When the authority refuses
the repeat definitely, the read is refused `502 key_authority_refused`, naming
the authority's reason. A read is never answered `ready` without the secret it
could not obtain, which the buyer would take as a delivery that returns none.

```json
{"detail": "key_authority_unavailable: the key's authority gave no readable answer; read the delivery again"}
```

The codes, and the split between them, are those of
`report-api-family-balances-to-buyers` (its D2 and D5), with the same meaning:
the storefront relays the key's authority and presents nothing as current when
it gives no readable answer (`ARCHITECTURE.md`, "Storefront capacity
boundary": an authority that cannot be reached has said nothing). The buyer's
poll treats either as a failed status call, and the run's `settle`, run again,
reads the delivery again.

Rejected: answering the recorded progress without the secret and with a
marker, which every buyer would have to tell apart from a used key's answer.

### D4 — A parked obligation recovers its credential from the authority

Where the escrow stage parks an obligation whose attestation outcome is
unknown, it first records the delivery's public record — key id, address
issued, and balance — as `provisioning` progress, in place of the credential,
so the grant is known to stand. A buyer's read of the parked delivery
re-delivers by D2. No re-drive issues while the obligation is parked
(unchanged). Once an operator resolves the park, the re-drive repeats the
issuance, which rotates an unused key's secret, and the buyer's next read
carries the current one, as the stored copy was overwritten before.

### D5 — One appended migration clears the stored secrets

The family chain's first migration after its baseline, in
`arkhai_api_selling.migrations.MIGRATIONS`, sets `PRAGMA secure_delete=ON` on
its connection, so freed pages are overwritten, deletes every row of
`<prefix>_private_results`, drops the table and its owner index, and drops
`<prefix>_issuance_progress.credentials_ref`. It applies to API credits and
inference alike; the baseline is not edited, so a new database creates the
table and the migration drops it.

No expand-and-contract step is taken: no two versions of a service share its
database (`docs/guidance/engineering/migrations.md`, "No two versions share a
database"), so no reader of the table survives the upgrade, and the migration
fails forward with the backup taken before the upgrade
(`docs/guidance/repository/migrations-at-startup.md`, "Migrations fail
forward"). That backup holds the secrets the table held; the operator handbook
says to destroy it once the upgrade is verified.

Rejected: keeping the table empty, a dead table named for what it no longer
holds; and keeping `credentials_ref`, a column naming a table that no longer
exists.

### D6 — The secret leaves every storefront carrier

`PrivateResultRepository`, its `private_results` field on
`SellingSettlementComposition`, and both storefronts' container wiring of it
are removed. `fulfill` returns no secret in `tenant_credentials`, the escrow
stage's `FulfillmentOutcome.private_result` carries none, and `persist_delivery`
records the public result alone. The only secret a storefront handles is the
one a read's repeat returns, passed through in that read's answer.

### D7 — The buyer's store keeps the newest secret

The buyer's private store is the durable copy of a delivered secret. A save
replaces a run's record atomically, so the store holds the secret of the last
read it saved.

To make the last read saved the newest, the buying library serializes, per
run, every settlement read that can carry a secret with the save of what it
carried: a command holds the run's lock in the credential store from its first
settlement read until it has saved what its reads delivered, so a second
command reading the same run waits, and within one command reads are made in
order. A buyer that polls, or that runs two commands over one run, therefore
ends with the secret of the last repeat its reads caused, which is the one that
works. Reads from two stores — the same principal on two machines — are not
serialized: the store whose read rotated last holds the working secret, the
other holds one that stops working, and while the key is unused a read through
either re-delivers a working one. A key is consumed only through the secret
that works, so a stale stored secret is refused before the key is used, and a
read after the refusal re-delivers.

A read of a new-key delivery that carries no secret, because the key has been
used, leaves the stored copy untouched, and the buyer is told its stored copy
is the credential (`credentials show`) rather than that the delivery returned
no secret, which now describes a top-up alone.

Rejected: a rotation counter on the authority's answer for the buyer to order
secrets by, a change to the authority's wire and record, which D1 avoids.

### D8 — Compatibility with `marketplace-v0.4.0`

The status body's shape is unchanged: `tenant_credentials.secret` was optional
and stays so. A read may newly be refused `502` or `503` (D3). The stored
secrets are cleared (D5). A released delivery whose key is unused is
re-delivered with a fresh secret on its buyer's next read, and one whose key
was used carries none, its buyer having used it. A released buyer reads the
same body. No compatibility path is owed. `arkhai-api-selling`,
`arkhai-api-selling-alkahest`, `arkhai-api-selling-arkhai-payments` and
`arkhai-api-buying` take the minor bump
`docs/guidance/repository/package-versions.md` gives each; the authority and
its contracts are unchanged.

### D9 — Specification and documentation

`api-family` gains the requirement that a storefront keeps no bearer secret and
re-delivers from the authority, and its escrow requirement's park changes;
`api-credits`' delivery and progress requirements stop persisting private
credentials; `buyer-orchestration` states the store as the durable copy and
the newest-secret rule. `ARCHITECTURE.md`'s "Fulfillment status and results"
extends its rule to the api family; the `api-credits` companion's "Secret
handling" and the `api-family` companion's "Mechanism stages" and "Current
limits" are rewritten; the operator handbook gains the backup note.

### How this change meets the changes running beside it

- **`price-api-family-options-in-shared-envelope`** appends a migration to the
  authority's chain and changes how a balance and quantity are carried; this
  change appends to the storefront's chain and changes neither, so the chains do
  not race for order. Both edit `arkhai_api_selling.issuance`, a textual merge.
  Re-delivery reuses `submit_issuance` and `IssuanceResult` in whatever exact
  form that change gives them.
- **`report-api-family-balances-to-buyers`** relays the authority's key records
  without a secret and falls back to the buyer's `credentials_delivered`
  events; neither is affected. This change uses its `key_authority_unavailable`
  and `key_authority_refused` codes with the same meaning: whichever lands
  second takes the first's one declaration in `arkhai_api_contracts` rather than
  declaring them again.

### Implementation cadence

One round, implemented in one session, then closeout: the re-delivery in
`selling` and its two stages, the park's record, the carriers' removal, the
migration, and the buyer's lock and message. The pieces share one path and one
test fixture.

## Risks / Trade-offs

- [A status read writes at the authority] → only for an issued, unused new key;
  a pending poll rotates nothing (D2), and a used key is never rotated.
- [Two overlapping reads] → the buyer serializes its own (D7); reads from two
  stores leave one stale secret, recovered by another read while the key is
  unused.
- [The pre-upgrade backup holds the secrets] → the operator handbook directs
  destroying it once the upgrade is verified.

## Notes for planning

Provisional, for planning and review to confirm or move:

- **Test levels.** Re-delivery, the used-key read, a top-up, a pending poll that
  rotates nothing, and both refusals at integration level against a stubbed
  authority, in `selling`'s tests; the parked read in `selling-alkahest`'s; the
  migration in the family's migration-chain test from the floor fixture,
  proving the rows, table, index and column gone; the buyer's per-run lock, two
  overlapping commands ending with the later secret, and the used-key message
  by unit tests in `buying`. The lanes run unchanged.

## Open Questions

None.
