## Why

Inference cannot go to market without card payments through Stripe. The
inference storefront composes only the Alkahest stage, so its startup check
refuses `arkhai.payments.v1`, though the api family's selling library for that
mechanism exists and API credits composes it. No api-family role reads a payment
reversal, so a reversed payment leaves the credits it bought standing.

## What Changes

- **Arkhai payments beside Alkahest.** The inference storefront and buyer
  compose `arkhai.payments.v1` beside Alkahest, with a dispute policy; the startup
  check, which refuses any mechanism the storefront does not compose, then admits
  it.
- **A purchase is a once-only payment part** funding a block of credit, as API
  credits sells today; a payment clause carrying a recurring preset, a period
  or a setup is refused at startup.
- **Earnings held through the dispute window** the option states, by the once
  part's existing hold.
- **Manual disputes** follow the period-billing goal's minimum: a buyer command
  files a case over held earnings at the Agreement's dispute authority, with the
  authority-signed usage reports the storefront relays to the key's owner, which
  the buyer keeps as it reads its key, as evidence; an operator rules it.
- **A reversed payment.** The ruling sets the money; the storefront reads each
  purchase's reversals from the payment authority and, once a purchase is wholly
  reversed, cancels its unused allowance at the authority (a partial reverse
  leaves the allowance intact), through an idempotent
  cancellation that derives the unused allowance first-in-first-out across a
  key's top-ups. The same applies to API credits, including a seller's own refund
  after issuance.

## Capabilities

### Modified Capabilities

- `inference`: listings may settle through `arkhai.payments.v1`; the buyer
  composes a verifying payment stage.
- `api-family`: a wholly reversed payment cancels the purchase's unused allowance,
  attributed first-in-first-out by the authority; the authority's cancellation
  route; a payment option is once-only; the buyer's `dispute` command and the
  storefront's usage-report read; the commercial ledger's `cancelled` figure.
- `deal-lifecycle`: api-family roles read a payment purchase's reversals as well
  as composing the authority list.

`api-credits` takes no requirement change: its reversal rule is the family's.

## Non-Goals

- No periodic reserve-then-settle billing: it needs a payments-service
  contract that does not exist yet.
- No change to the payments service or the dispute authority.
- No reading of dispute records by an api-family storefront, and no respondent
  appends: a ruling reaches a purchase through the reverse it applies.

## Dependencies and Related Changes

- **Depends on** `price-api-family-options-in-shared-envelope` (implementation):
  a fiat price needs the shared envelope's decimal usage rates, options-only
  publication and the pinned price.
- **Depends on** `meter-inference-usage` (implementation): its signed usage
  reports are the dispute evidence, its commercial ledger records the
  cancellation, and its settle is a debit the attribution covers.
  `report-api-family-balances-to-buyers` arrives with it.
- Replaces the inference goal's scope exclusion of a fiat option.

## Impact

- Touched: the inference storefront's composition and configuration and its
  buyer plugin; the api family's authority (attribution and cancellation), the
  payment selling stage (the reversal pass, the refund's cancellation, the
  clause check), the selling library (the usage-report read, the ledger's
  `cancelled`), and the payment buying stage (the `dispute` command); the
  inference and API-credits lane scenarios.
- Wire: the authority's `POST /api/v1/grants/{fulfillment_id}/cancel`; the
  storefront's `GET /api/v1/keys/{key_id}/usage-reports`; the ledger's
  `cancelled`. Database: the authority's `grant_cancellations` and the
  storefront's `<prefix>_payment_reversals`, by additive migrations to released
  chains.

## Permanent documentation impact

- [x] Existing subsystem specification — `inference`, `api-family` and
      `deal-lifecycle`, and the `inference`, `api-family`, `api-credits` and
      `deal-lifecycle` companions.
- [x] `docs/development/ARCHITECTURE.md` — the reversal rule in "Settlement
      servicing".
- [x] `docs/development/DEPLOYMENT_AND_CONFIG.md` — the inference stack's
      payments configuration.
- [x] `docs/development/TESTING.md` — the inference lane's payment storefront and
      scenario.
- [x] `docs/development/ROADMAP.md` — the inference goal's gap row.

### Knowledge to promote

- D1: the reversal pass over payment purchases — `openspec/specs/api-family/spec.md`
  and its companion's "Mechanism stages".
- D2: a whole reversal cancels the purchase's unused allowance once, a partial
  reverse leaving it intact, the ruling setting the money — `openspec/specs/api-family/spec.md`;
  `docs/development/ARCHITECTURE.md`, "Settlement servicing"; the `api-credits`
  and `deal-lifecycle` companions' current limits.
- D3: first-in-first-out attribution derived at the authority —
  `openspec/specs/api-family/spec.md` and its companion's conceptual model.
- D4: the authority's cancellation route — `openspec/specs/api-family/spec.md`.
- D5: the storefront's reversal record and its migration —
  `openspec/specs/api-family/spec.md`.
- D6: the ledger's `cancelled` figure — `openspec/specs/api-family/spec.md`.
- D7: inference composes the payment stage — `openspec/specs/inference/spec.md`
  and its companion; `docs/development/DEPLOYMENT_AND_CONFIG.md`.
- D8: the verifying payment stage — `openspec/specs/inference/spec.md`.
- D9: a payment option is a once-only purchase — `openspec/specs/api-family/spec.md`.
- D10: the buyer's `dispute` command and the usage-report read —
  `openspec/specs/api-family/spec.md` and its companion;
  `openspec/specs/deal-lifecycle/spec.md`; the `api-credits` companion's sentence
  that API-credit roles compose no buyer case-filing path
  (`openspec/specs/api-credits/architecture.md`), replaced.
- D11: no permanent destination — sequencing against two other changes.
- D12: no permanent destination — where the other decisions are documented.
- D13: no permanent destination — held by the migrations and their tests.
- D14: the inference lane's payment scenario — `docs/development/TESTING.md`.
- D15: no permanent destination — the implementation cadence.

## Status

Design settled. Starter proposal taken from the SCM maintainers' design review
of the inference fork (2026-11-11); the reversal rule is the owner's decision
on that review.
