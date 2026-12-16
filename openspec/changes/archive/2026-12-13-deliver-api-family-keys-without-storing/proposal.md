## Why

An api-family storefront keeps every delivered key's bearer secret, in plain
text, in a private result table of its own database, and returns it on every
read of a settlement's status. The provider's authority issued the key and
keeps only its hash. A storefront is the commercial party, not the key's
authority, and a compute storefront stores no credential: it reads one live
for each answer. A stored copy outlives the secret's rotation and is read for
longer, by more people, than the secret was meant to reach.

## What Changes

- **The storefront keeps no bearer secret.** The private result table, and
  the progress column naming it, are removed by one migration of the family's
  storefront chain, which also clears what a released API-credits storefront
  stored (design D5, D6).
- **A buyer's read of a delivery carries a secret only when the authority
  delivers one.** On the buyer's own read of a ready delivery, the storefront
  repeats the delivery's issuance at the authority, which already rotates and
  returns the secret of a new key no one has used and returns none after use;
  the storefront passes it through and stores nothing, and no call the
  storefront makes without the buyer re-delivers it (D1, D2). A read the
  authority does not answer is refused whole (D3).
- **A parked escrow obligation recovers its credential from the authority**
  once an operator resolves it, where today it relies on the storefront's
  stored copy (D4).
- **The buyer's private store is the durable copy** of a delivered secret, and
  a buyer that reads a delivery more than once ends with the newest, working
  secret (D7).

## Capabilities

### Modified Capabilities

- `api-family`: a storefront stores no delivered secret and re-delivers it
  from the authority; the recovery of an obligation whose outcome is unknown.
- `api-credits`: its storefront persists no private credential, and its
  released storefront's stored secrets are cleared.
- `buyer-orchestration`: what a buyer keeps of a delivered credential, and
  which of several reads' secrets it keeps.

## Non-Goals

- No change to how a key is scoped, consumed, or metered.
- No rotation a buyer or seller asks for.
- No change to the authority's code, wire, or schema: its repeat issuance
  already re-delivers an unused key's secret.

## Dependencies and Related Changes

- **Depended on** `inventory-api-family-routes`, which reworked the same
  issuance path and left the stored secret in place; it is archived on this
  branch.
- The SCM maintainers' design review of 2026-11-11 states this in
  `inventory-api-family-routes`' starter proposal; it is its own change
  because it alters the escrow recovery path and state a release wrote.
- `price-api-family-options-in-shared-envelope` appends to the authority's
  migration chain and this change to the storefront's; both edit the selling
  library's issuance (design, "How this change meets the changes running
  beside it").
- `report-api-family-balances-to-buyers` declares the refusals
  `key_authority_unavailable` and `key_authority_refused`, which this change
  uses with the same meaning; whichever lands second takes the first's
  declaration.

## Impact

- Touched: the api family's selling library (issuance, re-delivery, settlement
  composition, migrations) and its two mechanism stages; the buying library
  (the credential store's per-run lock and its messages), its two mechanism
  stages, and the two buyer plugins composing them, each taking a minor
  version bump; both api-family storefronts' composition wiring; the
  API-credits storefront's recorded schema baseline. The api family's contracts only if this change lands before
  `report-api-family-balances-to-buyers` (design D8).
- Wire: no shape changes; a buyer's read of a delivery may be refused `503
  key_authority_unavailable` or `502 key_authority_refused`. Database: the
  storefront's private result table and progress column are removed by an
  appended migration, which compacts the database. Compatibility: read against
  `marketplace-v0.4.0`, which stores secrets in the API-credits storefront; a
  released delivery whose resource has no route is refused until its seller
  registers one; no compatibility path is owed.

## New paths

- `domains/apicredits/storefront/tests/fixtures/released_deliveries/` — a
  new-key delivery's settlement evidence and recorded request digest from each
  release since the storefront chain's floor (tasks 3.4).
- `domains/api/contracts/src/arkhai_api_contracts/storefront_routes.py` — the
  read's two refusal codes, created only if
  `report-api-family-balances-to-buyers` has not landed first (design D8;
  tasks 1.1).

## Permanent documentation impact

- [x] Existing subsystem specification — `api-family`, `api-credits`,
      `buyer-orchestration`, and the `api-family` and `api-credits`
      companions.
- [x] `docs/development/ARCHITECTURE.md` — that no storefront stores a
      credential holds for the api family too.
- [x] `docs/development/DEPLOYMENT_AND_CONFIG.md` — "Migrations at startup"
      lists the migration and its compaction.
- [x] `docs/operator-handbook.md` — the backup taken before the upgrade holds
      the cleared secrets, and the compaction needs free disk.
- [x] `docs/development/ROADMAP.md` — Goal 10's gap row leaves its table.

### Knowledge to promote

- D1: re-delivery by the authority's repeat issuance, and its limits, the
  request digest's reproduction among them — `openspec/specs/api-family/spec.md`;
  the `api-family` companion's "Mechanism stages" and "Current limits";
  `docs/development/ARCHITECTURE.md`, "Fulfillment status and results".
- D2: which reads re-deliver, and that no call without the buyer does —
  `openspec/specs/api-family/spec.md`; `openspec/specs/api-credits/spec.md`,
  "Payment progress and credentials remain separate".
- D3: a read the authority does not answer, or refuses, is refused —
  `openspec/specs/api-family/spec.md`; the `api-family` companion's "Current
  limits" for a released delivery with no route.
- D4: the parked obligation's recovery — `openspec/specs/api-family/spec.md`,
  "Escrow delivery is retried without repeating an effect"; the `api-family`
  companion's "Mechanism stages".
- D5: the migration clearing the stored secrets, and its compaction —
  `openspec/specs/api-credits/spec.md`; `docs/development/DEPLOYMENT_AND_CONFIG.md`,
  "Migrations at startup"; `docs/operator-handbook.md`, the upgrade's backup
  and free disk.
- D6: no storefront carrier holds a secret — `openspec/specs/api-credits/spec.md`
  and the `api-credits` companion's "Secret handling", "Failure and
  compensation" and "Payment composition and recovery".
- D7: the buyer's store keeps the newest secret, its lock and its messages —
  `openspec/specs/buyer-orchestration/spec.md`; the gate's cached verification
  of a rotated-away secret in the `api-family` companion's "Current limits".
- D8: no permanent destination — the compatibility reading belongs to this
  change's release, and the release record carries the versions.
- D9: no permanent destination — it lists where the other decisions go.

## Status

Design settled.
