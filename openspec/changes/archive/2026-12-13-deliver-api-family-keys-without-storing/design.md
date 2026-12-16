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
Design review 03's triage amended D1–D5, D7–D9 on the owner's dispositions,
each amendment naming its finding (`03 F<n>`): under the owner's word on 03
F1, only an owner's read re-delivers and the payment reconciler never does.

### D1 — A secret is re-delivered by the authority's existing repeat issuance

On an owner's read of a delivery (D2), the storefront repeats the delivery's issuance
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
- The storefront cannot tell a used key from an unused one without asking, so
  every owner read of a `ready` new-key delivery, used or not, repeats the
  issuance, and depends on today's code re-deriving the request digest the
  grant was issued under: `prepare_issuance_request` builds the subject through
  the current projection, and the authority refuses a differing digest
  (`fulfillment_conflict`), which D3 answers `502` on every read. A
  requirement holds it: a delivery recorded under the floor's evidence
  reproduces its grant's request digest, proven from the floor fixture, so a
  later change to the projection or the digest's inputs is caught rather than
  turning older deliveries unreadable (03 F7).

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

Only an owner's read re-delivers: the authenticated buyer's own settle or
status call, under either mechanism — the escrow stage's settle and status, and
the payment stage's settle and status routes. `project_progress` stays a read
of recorded progress alone and never calls the authority. Re-delivery is a
separate step of the selling library that those four owner-read paths take
after projecting, and no other caller takes: the payment stage's `settle` takes
from its caller whether it answers the owner, and its reconciler
(`reconcile_once`), which advances deals without the buyer, says it does not,
so a reconciliation that completes an issuance re-delivers nothing (03 F1). A
re-drive completing an issuance whose outcome was unknown — the
reconciliation's, an owner read's, or the escrow stage's once an operator
resolves a park — does repeat it, before the delivery is `ready`, and drops
the secret it returns, so the first `ready` owner read still carries the
secret that works (08 F1).

An owner's read re-delivers when the delivery is `ready`, its key mode, read
from its settlement evidence, is `new`, and its recorded progress names the
issued key — a `key_id` in its public result. It re-delivers nothing for a
delivery `provisioning`, whether issuance has not yet answered or an escrow
obligation is parked with its grant standing (D4), for one `failed`, or for a
top-up (03 F3).

So a buyer that polls status while a delivery is pending, or parked, rotates
nothing: its polls read progress alone. From the read that first finds the
delivery `ready`, every owner read rotates the unused key's secret and carries
the new one, and no rotation happens that the buyer's read does not receive.

The issuing call's own secret is discarded where it is received — `fulfill`
drops it from its result — and the owner's read that answers re-delivers, so a
payment settle that issues inline for the buyer makes two authority calls. One
path serves every owner read. The buyer keeps a settle answer that is already
terminal as the delivery and reads no status after it, so the secret a settle
answer carries is the one it stores rather than one a following poll rotates
away (08 F3): the payment stage's settle and both stages' resumes do so
through the buying library. The escrow buy runs the kit's settle sequence,
which polls after its answer; its settle starts an issuance the storefront
makes in the background, so the answer carries no secret unless a retried
submit finds the delivery already `ready`, and then the poll's rotated secret
is the one stored.

Rejected: re-delivering inside `project_progress`, which the payment
reconciler also reaches, so a reconciliation would rotate a secret nobody
receives and could leave the buyer holding a dead one (03 F1); keeping it there
and giving the reconciler a settle that does not project, which leaves the
hazard to the projection's next caller; passing through, in the response that
issued, the secret that issuance returned, a second path for one authority
call; and a request field by which the buyer asks for re-delivery, so that a
plain status read rotates nothing, a wire change in every stage's status body.

### D3 — A read the authority does not answer is refused whole

When the repeat gives no readable answer — a transport failure, a `5xx`, or an
answer that does not parse or does not answer the request (`result_mismatch`)
— the read is refused `503 key_authority_unavailable`, naming the condition.
When the authority refuses the repeat definitely, the read is refused `502
key_authority_refused`, naming the authority's reason. A read is never answered
`ready` without the secret it could not obtain, which the buyer would take as a
delivery that returns none.

`route_not_registered` is a definite refusal only the seller resolves, so it is
`502`. The repeat asks for the addressed result version, as issuance does, and
`KeysService._reissue` resolves an address before it rotates: a grant that
recorded none — one a `marketplace-v0.4.0` storefront made — whose resource now
has no route is refused until the seller registers one, and reading again does
not change that (03 F2).

Rejected for that case: repeating with the unaddressed result version 1, which
needs no route, because `docs/release-handbook.md` retires version 1 in the
release after the one first carrying version 2, after which every re-delivery
would be refused `result_version_unsupported`.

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
so the grant is known to stand. Neither a re-drive nor a read repeats the
issuance while the obligation is parked: a buyer's read of the parked delivery
answers `provisioning` and carries no secret (D2). Once an operator resolves
the park, the re-drive repeats the issuance and the delivery becomes `ready`;
the buyer's first read after that carries the current secret.

The shipped buyer keeps a delivery only from a terminal answer
(`wait_for_settlement` returns only a `ready` or `failed` body), so the stored
copy a parked read returns today is discarded too; no buyer loses a credential
it could have used during the park (03 F3).

Rejected: re-delivering on a parked read, which would rotate the secret on
every poll while the buyer discards it, while an operator may be deciding to
revoke the key, and would contradict D2's pending-poll rule (03 F3).

### D5 — One appended migration clears the stored secrets

The family chain's first migration after its baseline sets `PRAGMA
secure_delete=ON` on its connection, so the pages it frees are overwritten,
deletes every row of `<prefix>_private_results`, drops the table and its owner
index, drops `<prefix>_issuance_progress.credentials_ref`, and restores
`secure_delete` as it found it. It applies to API credits and inference alike;
the baseline is not edited, so a new database creates the table and the
migration drops it.

It declares `frees_space=True`, so the migrate command compacts the database
with `VACUUM` once the chain has applied, and a compaction that fails stays
owed for the next run (`market_schema_migrations.engine.Migration`). A
re-drive's rotation rewrote a stored secret in place, so an earlier secret may
sit in a page SQLite freed before this migration ran, which `secure_delete`
does not reach and the compaction removes by rewriting every page from the
live rows. This follows the contact-exchange custody migration
(`DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup"), which met the same
problem for contacts (03 F4).

A migration's body takes only its connection, and the family's tables are
named from the storefront's prefix, so the migration cannot live in a
module constant. `arkhai_api_selling.migrations` replaces `MIGRATIONS` with
`family_migrations(table_prefix)`, which `storefront_chain` composes in its
place as it already builds the baseline from the prefix. The migration's ID is
one, shared by both storefronts, whose baselines already tell their databases
apart (03 F5).

No expand-and-contract step is taken: no two versions of a service share its
database (`docs/guidance/engineering/migrations.md`, "No two versions share a
database"), so no reader of the table survives the upgrade, and the migration
fails forward with the backup taken before the upgrade
(`docs/guidance/repository/migrations-at-startup.md`, "Migrations fail
forward"). That backup holds the secrets the table held; the operator handbook
says to destroy it once the upgrade is verified, and that the compaction needs
free disk of about the database's size.

Rejected: keeping the table empty, a dead table named for what it no longer
holds; keeping `credentials_ref`, a column naming a table that no longer
exists; `secure_delete` without the compaction, which leaves a secret in a
page freed earlier (03 F4); and a body that discovers `*_private_results` from
`sqlite_master`, which guesses its tables (03 F5).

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

Because only the buyer's own reads re-deliver (D2), every rotation of an unused
key's secret is caused by a read whose answer reaches the buyer: no seller-side
call — the payment reconciler completing an issuance, or the escrow stage's
re-drive — rotates a secret after the buyer's read without the buyer receiving
it. To make the last read saved the newest, the buying library serializes, per
run, every settlement read that can carry a secret with the save of what it
carried: a command holds the run's lock in the credential store from its first
settlement read until it has saved what its reads delivered, so a second
command reading the same run waits, and within one command reads are made in
order. A buyer that polls, or that runs two commands over one run, therefore
ends with the secret of the last repeat its reads caused, which is the one the
authority accepts. Reads from two stores — the same principal on two machines
— are not serialized: the store whose read rotated last holds the working
secret, the other holds one the authority refuses, and while the key is unused
a read through either re-delivers a working one.

The lock is a `CredentialStore` operation, a context manager holding the run's
lock file (`<run_id>.lock`, beside the run's record) under `flock`. A second
command blocks on it, printing once that it is waiting for another command
reading the run; the wait is bounded by the holder's own settlement timeout,
after which it saves what it has and releases the lock, and by the holder's
process ending, which releases an `flock`. The store's doubles in
`domains/api/buying-alkahest/tests/integration/test_resume.py` and
`domains/inference/buyer/tests/test_delivered_credential.py` implement it (03
F11).

The authority refuses a rotated-away secret at once, but a gate that verified
it before the rotation may keep admitting it until its cached verification
expires (`verify_ttl_seconds`), and with batched flushes its charges reach the
authority later. A re-read before the key's first use therefore also
invalidates a secret the buyer may already have put into a client, which
today's stored copy did not. When a read's secret replaces a different stored
secret, the buyer says that the earlier secret no longer works and names
`credentials show`; the `api-family` companion's "Current limits" states the
read-before-use limit and the gate's TTL (03 F6).

A read of a new-key delivery that carries no secret, because the key has been
used, leaves the stored copy untouched, and, where the store holds the run's
secret for that key, the buyer is told its stored copy is the credential
(`credentials show`) rather than that the delivery returned no secret. A
resumed deal does not carry its key mode, so a new-key run whose secret was
never saved, or whose record cannot be read, has no stored copy to name and
is told no secret was returned, as a top-up is (08, the 4.3 handoff).

Rejected for the lock: refusing a second command at once, which the owner's
"a second command reading the same run waits" rules out; and waiting silently,
which leaves a user unable to tell a wait from a hang (03 F11).

Rejected: a rotation counter on the authority's answer for the buyer to order
secrets by, a change to the authority's wire and record, which D1 avoids.

### D8 — Compatibility with `marketplace-v0.4.0`

The status body's shape is unchanged: `tenant_credentials.secret` was optional
and stays so. A read may newly be refused `502` or `503` (D3). The stored
secrets are cleared (D5). A released delivery whose resource has a route is
read as any delivery is: one whose key is unused is re-delivered with a fresh
secret on its buyer's next read, and one whose key was used carries none, its
buyer having used it. A released delivery whose resource has no route — its
grant recorded no address — is refused `502 key_authority_refused` naming
`route_not_registered` until its seller registers the route (D3, 03 F2). A
released buyer reads the same body. No compatibility path is owed.

`arkhai-api-selling`, `arkhai-api-selling-alkahest`,
`arkhai-api-selling-arkhai-payments` and `arkhai-api-buying` take the minor
bump `docs/guidance/repository/package-versions.md` gives each. The authority
is unchanged. Its contracts are unchanged if `report-api-family-balances-to-buyers`
lands first; if this change lands first, it declares `key_authority_unavailable`
and `key_authority_refused` in `arkhai_api_contracts.storefront_routes`, where
that change declares them, and `arkhai-api-contracts` takes its minor bump, and
that change then reuses the declaration (03 F9).

### D9 — Specification and documentation

`api-family` gains the requirement that a storefront keeps no bearer secret and
re-delivers from the authority on an owner's read, and the requirement that a
delivery recorded under the floor reproduces its request digest, and its
escrow requirement's park changes; `api-credits`' delivery and progress
requirements stop persisting private credentials; `buyer-orchestration` states
the store as the durable copy and the newest-secret rule, and its "Buyer
evidence is separate from private delivery" stops promising that the private
result stays available to its caller. `ARCHITECTURE.md`'s "Fulfillment status
and results" extends its rule to the api family; `DEPLOYMENT_AND_CONFIG.md`'s
"Migrations at startup" lists the migration and its compaction; the
`api-credits` companion's "Secret handling", "Failure and compensation" and
"Payment composition and recovery" and the `api-family` companion's "Mechanism
stages" and "Current limits" are rewritten; the operator handbook gains the
backup and free-disk note (03 F8).

### How this change meets the changes running beside it

- **`price-api-family-options-in-shared-envelope`** appends a migration to the
  authority's chain and changes how a balance and quantity are carried; this
  change appends to the storefront's chain and changes neither, so the chains do
  not race for order. Both edit `arkhai_api_selling.issuance`, a textual merge.
  Re-delivery reuses `submit_issuance` and `IssuanceResult` in whatever exact
  form that change gives them. That change's D14 changes the projection the
  repeat re-derives its request through; whichever of the two lands second
  keeps the test that a delivery recorded under the floor reproduces its
  grant's request digest passing (D1).
- **`report-api-family-balances-to-buyers`** relays the authority's key records
  without a secret and falls back to the buyer's `credentials_delivered`
  events; neither is affected. This change uses its `key_authority_unavailable`
  and `key_authority_refused` codes with the same meaning: whichever lands
  second takes the first's one declaration in `arkhai_api_contracts` rather than
  declaring them again.

### Implementation cadence

One round, implemented in one session, then closeout: the re-delivery in
`selling` and its two stages' owner reads, the park's record, the carriers'
removal, the migration, and the buyer's lock and messages. The pieces share one path and one
test fixture.

## Risks / Trade-offs

- [A status read writes at the authority] → only an owner's read of a `ready`,
  unused new key; a pending or parked poll rotates nothing, a reconciliation
  never does (D2), and a used key is never rotated.
- [Two overlapping reads] → the buyer serializes its own (D7); reads from two
  stores leave one stale secret, recovered by another read while the key is
  unused.
- [A re-read invalidates a secret already in a client] → the buyer says so
  when a read replaces its stored secret, and a gate may admit the earlier one
  until its cached verification expires (D7).
- [Re-delivery depends on re-deriving the request digest] → a requirement and
  a test from the floor fixture hold it (D1).
- [A released delivery whose resource has no route is unreadable] → refused
  `502` naming `route_not_registered` until the seller registers the route
  (D3, D8).
- [The pre-upgrade backup holds the secrets] → the operator handbook directs
  destroying it once the upgrade is verified.

## Notes for planning

Provisional, for planning and review to confirm or move:

- **Test levels.** Re-delivery on an owner's read, the used-key read, a top-up,
  a pending poll that rotates nothing, both refusals, and `route_not_registered`
  as `502`, at integration level against a stubbed authority, in `selling`'s
  tests; the payment reconciler completing an issuance with no repeat, and the
  buyer's later read carrying the secret that works, in
  `selling-arkhai-payments`'s; the parked read carrying no secret and repeating
  nothing, then the first read after resolution carrying it, in
  `selling-alkahest`'s; the migration in the family's migration-chain test from
  the floor fixture, proving the rows, table, index and column gone, the
  compaction owed and run, and no secret the fixture stored left anywhere in
  the migrated file's bytes; a delivery recorded under the floor fixture
  reproducing its grant's request digest, and a released delivery whose
  resource has no route refused `502`; the buyer's per-run lock, its waiting
  message, two overlapping commands ending with the later secret, the
  replaced-secret message and the used-key message by unit tests in `buying`.
  The lanes run unchanged.
- **Baselines.** The API-credits storefront's recorded schema baseline
  (`domains/apicredits/storefront/tests/fixtures/baseline/schema.json`) records
  `credentials_ref` and the private results table; it is re-recorded, as
  `inventory-api-family-routes` re-recorded it, so "API credits composes the
  api family kit" diffs empty (03 F8).

## Open Questions

None.

## Implementation notes

Rationale and limits from implementation and its reviews, kept here when the
task notes were compressed at closeout.

- **The park's resolution is tested from its result.** The settlement runtime
  has no call that lifts a park (`complete_fulfillment` refuses a parked
  operation as a lost lease), so the escrow stage's resolution case writes the
  parked operation's journal row `succeeded` with a receipt and proves what
  follows the operator's resolution, not the resolution itself.
- **A refused re-delivery is not retried within one status read.** The payment
  stage's `status` swallows a `5xx` refusal of its own settle and reads again;
  `RedeliveryRefusal`, the `SettlementRefusal` subclass `redeliver` raises, is
  re-raised instead, so a refused read repeats the issuance once.
- **The migration's freed-page proof uses a stand-in.** A release capped a
  stored secret at 512 bytes, so the upgrade case rotates one in place from an
  oversized secret, whose overflow pages go to the freelist unwritten. It shows
  that the compaction removes what a freed page held, not that a release's
  rotation freed one; the documents say a secret "may" sit in such a page.
- **The released-delivery records hold evidence and digest alone.** They were
  produced by each release's published `arkhai-apicredits-storefront`,
  constrained to its tag's lock, in throwaway environments; their README holds
  the recipe. The progress row's public result in the test is written in the
  shape the test gives it.
- **A store that cannot be locked refuses before any read.** A read the store
  could not keep would rotate an unused key's secret into a run that cannot
  hold it, so the lock's refusal ends the run before the first settlement read
  (exit 5 on a resume, "Buy failed" on the escrow buy, a `failed` result from
  the payment buy's `settle_negotiation`), and `settle --from` recovers once
  the store is fixed.
- **Within one process the lock is taken once.** A second `flock` from the same
  process on a newly opened descriptor would wait on the first forever, so
  `SettlementReads` takes the lock on its first `hold()` only and releases it
  on close.
- **The buyer tells a used key's read by its store.** A resumed deal does not
  carry its key mode, so `record_delivery` names the stored copy only when the
  store holds a secret for the run's key, and its callers pass nothing new.
- **Each path takes the lock just before its first settlement read**, after the
  escrow is funded or the mandate approved, so no command waits on a
  confirmation prompt or an escrow creation.
- **`fulfill`'s parse failure carries no parser text.** Pydantic quotes the
  input in its message, secret included, and `persist_delivery` records the
  result message as `reason`.
- **Test-before cannot isolate a dependency's bumped wheels.** A project's
  reinit upgrades to the highest version in the copied wheelhouse, so a
  test-before of a buying stage installs the checkout's newer buying wheels.
- **Declined in the fresh-context checks:** treating the request binding's own
  `ValueError` as an unparsable answer (the request is the one
  `prepare_issuance_request` validated); moving the operator handbook's entry
  into "What the upgrade from v0.3.0 changes" (it follows the API-credit pair's
  routes upgrade); deduplicating the two stages' two-commands cases (each
  drives its own stage's resume); and replacing module-level patches in
  `test_buy_session.py` and `test_settle_credentials.py` with constructor seams
  (the technique of those files' existing cases).

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 — re-delivery by the authority's repeat issuance, and its limits | `openspec/specs/api-family/spec.md`, "A storefront keeps no bearer secret and re-delivers it from the authority" and "A recorded delivery reproduces its request digest" (written by the archive); `openspec/specs/api-family/architecture.md#mechanism-stages` and `openspec/specs/api-family/architecture.md#current-limits`; `docs/development/ARCHITECTURE.md#fulfillment-status-and-results` |
| D2 — only an owner's read re-delivers | `openspec/specs/api-family/spec.md` (as D1); `openspec/specs/api-credits/spec.md`, "Payment progress and credentials remain separate" (written by the archive); `openspec/specs/api-family/architecture.md#mechanism-stages`; `openspec/specs/api-credits/architecture.md#payment-composition-and-recovery` |
| D3 — an unanswered read is refused `503`, a definite refusal `502` | `openspec/specs/api-family/spec.md` (as D1); `openspec/specs/api-family/architecture.md#mechanism-stages`, and "Current limits" for a released delivery with no route |
| D4 — a parked obligation recovers its credential from the authority | `openspec/specs/api-family/spec.md`, "Escrow delivery is retried without repeating an effect" (written by the archive); `openspec/specs/api-family/architecture.md#mechanism-stages`; `openspec/specs/api-credits/architecture.md#failure-and-compensation` |
| D5 — one appended migration clears the stored secrets and compacts | `openspec/specs/api-credits/spec.md`, "An upgraded storefront holds no stored secret" (written by the archive); `docs/development/DEPLOYMENT_AND_CONFIG.md#migrations-at-startup` and the operator handbook, "The stored secrets of an API-credit storefront" (`docs/operator-handbook.md#the-stored-secrets-of-an-api-credit-storefront`), both written in section 3; `openspec/specs/api-credits/architecture.md#secret-handling` |
| D6 — no storefront carrier holds a secret | `openspec/specs/api-credits/spec.md`, "Verified settlement fulfillment" (written by the archive); `openspec/specs/api-credits/architecture.md#secret-handling`, `openspec/specs/api-credits/architecture.md#failure-and-compensation` and `openspec/specs/api-credits/architecture.md#payment-composition-and-recovery`; `openspec/specs/api-family/architecture.md#mechanism-stages` |
| D7 — the buyer's store keeps the newest secret | `openspec/specs/buyer-orchestration/spec.md`, "A buyer keeps the newest delivered secret" and "Buyer evidence is separate from private delivery" (written by the archive); `openspec/specs/api-family/architecture.md#mechanism-stages` for the lock and messages and `openspec/specs/api-family/architecture.md#current-limits` for the gate's cached verification; `openspec/specs/buyer-orchestration/architecture.md` for the durable copy |
| D8 — compatibility with `marketplace-v0.4.0` | No permanent destination: the compatibility reading belongs to the release, and the release record carries the versions; the released delivery with no route is D3's limit |
| D9 — specification and documentation | No permanent destination: it lists where the other decisions go |
| The roadmap (5.5) | `docs/development/ROADMAP.md#goal-10--sell-metered-inference-as-its-own-market-domain`: the gap row leaves the table, and the current state says no storefront keeps a delivered key's secret |
| The change index (5.6) | This change's row in `openspec/changes/README.md`, `in closeout` with its notes rewritten; the Goal 10 graph unchanged; the unowned row for the API-credit qualification script (18 F2) |
