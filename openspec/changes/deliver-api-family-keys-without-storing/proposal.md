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
  delivers one.** The storefront repeats the delivery's issuance at the
  authority, which already rotates and returns the secret of a new key no one
  has used and returns none after use; the storefront passes it through and
  stores nothing (D1, D2). A read the authority does not answer is refused
  whole (D3).
- **A parked escrow obligation recovers its credential from the authority**,
  where today it relies on the storefront's stored copy (D4).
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

- Touched: the api family's selling library (issuance, progress projection,
  settlement composition, migrations) and its two mechanism stages; the buying
  library (the per-run lock and a message); both api-family storefronts'
  composition wiring.
- Wire: no shape changes; a buyer's read of a delivery may be refused `503
  key_authority_unavailable` or `502 key_authority_refused`. Database: the
  storefront's private result table and progress column are removed by an
  appended migration. Compatibility: read against `marketplace-v0.4.0`, which
  stores secrets in the API-credits storefront; no compatibility path is owed.

## Permanent documentation impact

- [x] Existing subsystem specification — `api-family`, `api-credits`,
      `buyer-orchestration`, and the `api-family` and `api-credits`
      companions.
- [x] `docs/development/ARCHITECTURE.md` — that no storefront stores a
      credential holds for the api family too.
- [x] `docs/operator-handbook.md` — the backup taken before the upgrade holds
      the cleared secrets.
- [x] `docs/development/ROADMAP.md` — Goal 10's gap row leaves its table.

### Knowledge to promote

- D1: re-delivery by the authority's repeat issuance, and its limits —
  `openspec/specs/api-family/spec.md`; the `api-family` companion's
  "Mechanism stages" and "Current limits"; `docs/development/ARCHITECTURE.md`,
  "Fulfillment status and results".
- D2: which reads re-deliver — `openspec/specs/api-family/spec.md`.
- D3: a read the authority does not answer is refused —
  `openspec/specs/api-family/spec.md`.
- D4: the parked obligation's recovery — `openspec/specs/api-family/spec.md`,
  "Escrow delivery is retried without repeating an effect"; the `api-family`
  companion's "Mechanism stages".
- D5: the migration clearing the stored secrets —
  `openspec/specs/api-credits/spec.md`; `docs/operator-handbook.md`, the
  upgrade's backup.
- D6: no storefront carrier holds a secret — `openspec/specs/api-credits/spec.md`
  and the `api-credits` companion's "Secret handling".
- D7: the buyer's store keeps the newest secret —
  `openspec/specs/buyer-orchestration/spec.md`.
- D8: no permanent destination — the compatibility reading belongs to this
  change's release, and the release record carries the versions.
- D9: no permanent destination — it lists where the other decisions go.

## Status

Design settled.
