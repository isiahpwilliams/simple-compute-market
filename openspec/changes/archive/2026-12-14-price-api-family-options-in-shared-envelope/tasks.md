# Tasks

Each section ends at its verification point. Every section bumps, once per change,
the version of each distribution it changes, which `make check-version-bumps` holds
against the landing branch
([`package-versions.md`, "Versioning policy"](../../../docs/guidance/repository/package-versions.md#versioning-policy)),
and runs `change-workflow run pre-commit price-api-family-options-in-shared-envelope`
before its commit. The workspace lock follows any dependency bound a section raises
(`make lock`, the repository's after-functional-change hook).

## 1. Core: an option's price may state usage rates

Delivers the `usage` list in core's settlement price and its place in the option
identity (D1, D2, D13); implements negotiation-protocol "A priced option may state
usage rates", "Deterministic option identity" and "Uint256-safe negotiation values",
and deal-lifecycle "A settlement option states price, settlement and lifecycle".
Touches `core/src/market_core/schemas.py` (package `market-core`).

- [x] 1.1 Add the usage entry model beside `RateValue` and an optional `usage` list to
      `SettlementPrice` (D1, D13): `per` a canonical lowercase unit, at most once per
      list; `value` non-negative decimal text without an exponent, fractions admitted,
      refusing a JSON number, a sign, an exponent or a binary float (D2); an empty or
      absent list omitted from the serialized option, so `derive_settlement_option_id`
      hashes `usage` only when present. Core names no `per` vocabulary: which units a
      domain requires is its codec's (D1). Verify with unit tests in
      `core/tests/unit/test_settlement_options.py`: negotiation-protocol scenarios
      "Usage rates change", "An option states no usage rates" (a released option's
      fixture serializes and hashes byte-identically) and "A usage entry is
      malformed"; deal-lifecycle "A priced option states usage rates".
      Done: `UsageRate` and `UsageRates` (each `per` once) in `market_core.schemas`;
      `SettlementPrice.usage` is omitted when empty and a stated `null` refused.
      `value` stays the stated text, which the option ID hashes; a reader parses it
      with `Decimal(text)`. Unit (`test_settlement_options.py`) pins a released
      option's ID `c4bffde9…` and serialized price from `marketplace-v0.4.0`.
- [x] 1.2 Prove the raw readers of `price.rates` are unchanged by a `usage` list
      (design.md, "Notes for planning"; negotiation-protocol "A mechanism reads an
      option with usage rates", "A selected option carries a fractional usage rate"):
      unit cases where an option carrying `usage` is read by `amount_rate_quote`
      (`kit/settlement-runtime/tests/unit/test_buyer_presentation.py`), the buyer's
      terms (`kit/settlement-runtime/tests/unit/test_buyer_terms.py`), Alkahest's
      proposal normalization (`kit/alkahest/tests/unit/test_proposal_normalization.py`)
      and contact exchange's has-rates checks
      (`kit/contact-exchange/tests/unit/test_settlement_config.py`), each reading the
      `rates` it reads without the list and filling no obligation field from a usage
      entry. These readers change no code; a case that fails is a defect this section
      fixes in the reader.
      Done, no reader changed. Unit: `test_buyer_presentation.py`
      (`amount_rate_quote`, `compute_disclosure`), `test_buyer_terms.py`,
      `test_proposal_normalization.py` (Alkahest's shared rate reader; normalization
      reads accepted escrows, which carry no price) and contact exchange's
      `test_settlement_config.py` (a usage-priced option has no rates and is refused
      by its asset). "A selected option carries a fractional usage rate" is shown at
      `domains/api/selling/tests/unit/test_pricing.py`.
- [x] 1.3 Verification point: `core/tests/unit/test_settlement_options.py` and the four
      kit suites of 1.2 (unit); `make -C core test` and the kit packages' suites
      touched. End-to-end: `e2e_credits_deal` and `e2e_credits_payment_deal` exercise
      options without usage, which must serialize as before; no scenario yet
      publishes an option with usage (section 7 adds it to `e2e_inference_deal`).
      Done: `make -C core test` (`test-core` 203); `kit/settlement-runtime` 324,
      `kit/alkahest` 467, `kit/contact-exchange` 148, `kit/policy` 97,
      `kit/arkhai-payments` 363, `kit/config` 273, `kit/negotiation-runtime` 63 and
      `domains/api/selling` 373 passed. End-to-end not run here; validation's
      pipeline evidence stands for it.

Notes (section 1): bumping `arkhai-core` to 0.9.0 cascades patch bumps through the
exact pins on it; section 1 set `kit/settlement-runtime` 0.10.0, `kit/alkahest`
0.15.0 and `kit/arkhai-payments` 0.11.0 at once for section 2's features, and
`arkhai-inference-storefront` reaches 0.3.0 in section 6. A core edit needs `make
dist-core` before `kit/settlement-runtime`'s suite sees it.

The host's known failures, which every later section's checks meet: on this macOS
host `make validate-local` (the pre-commit's functional hook) stops at
`test-bare-metal-iac`, whose tests read Linux's `/proc/self/fdinfo` (a package this
change does not touch), and `make -k test` past it fails only where the host is not
Linux or the failure predates the change: `test-provisioning-iac`
(`test_gpu_eligibility.py`), `test-e2e-unit` (`test_vm_guest_isolation.py`,
`socket.AF_PACKET`) and `test-release-tooling`'s `test_publish_matrix.py`
(`published-packages.md` lists `arkhai-kit-site-client` where the packages declare
`arkhai-api-contracts`; the change moves only versions). The pre-commit's skills
check fails on the `engineering-guidance-intake` skill's missing Codex link, as at
planning. The relock's `tomlkit` 0.15.3 in `provisioning/compute/uv.lock` is `make
lock`'s output.

From review 17's triage (17 F8): `UsageRate`'s docstring says an exponent and a sign
are refused and the text is hashed as stated, so `"7.5"` and `"7.50"` are one rate
under two option IDs; the pattern is unchanged.

## 2. Kit: a publication clause carries usage rates to the option builders

Delivers the clause's `usage` and its hashing by each mechanism's builder (D1, D6);
implements settlement-configuration "Settlement options keep mechanism-owned
parameters opaque" and its scenario "A publication clause states usage rates".
Touches `kit/settlement-runtime/src/market_settlement_runtime/publication.py`,
`kit/alkahest/src/market_alkahest/settlement_config.py` and
`kit/arkhai-payments/src/market_arkhai_payments/settlement_config.py`.

- [x] 2.1 Add an optional `usage` list of section 1's entries to
      `SettlementPublicationClause` (still `extra="forbid"`), validated by the core
      model, and accept it from the clause's TOML table and its CLI-edge compiler
      (D6). Verify with unit cases in
      `kit/settlement-runtime/tests/unit/test_publication_rates.py`: a clause with
      usage round-trips; a malformed usage entry is refused naming it.
      Done: the clause's `usage` is core's `UsageRates`, omitted from its dump when
      empty; the CLI-edge form is one `usage.<per>=<value>` term per rate. Unit
      (`test_publication_rates.py`): every input form compiles alike; each malformed
      entry is refused naming it. `kit/settlement-runtime` 332 passed.
- [x] 2.2 Copy a clause's `usage` into the `price` the Alkahest builder hashes into
      `option_id` (its hand-built identity payload) and returns, and into the
      Arkhai-payments builder's `SettlementPrice` (D6). Verify with unit cases in
      `kit/alkahest/tests/unit/test_settlement_config.py` and
      `kit/arkhai-payments/tests/test_settlement_config.py`: an option compiled from a
      clause with usage carries it, and its `option_id` equals core's
      `derive_settlement_option_id` over the same option (design.md, "Notes for
      planning"); two clauses in one asset with different usage compile to two
      options with different IDs; a clause without usage compiles to the option and
      ID it compiled to before.
      Done: the Alkahest builder adds `usage` to its identity payload's price only
      when stated, and no escrow wire carries it; the Arkhai-payments builder and,
      outside the plan, its recurring preset's `build` pass it to `SettlementPrice`.
      Unit: `kit/alkahest`'s `test_settlement_config.py`, `kit/arkhai-payments`'
      `tests/test_settlement_config.py` and `tests/test_presets.py` (IDs equal core's
      derivation; different usage, different IDs). No test pins a builder's
      pre-change ID; that rests on unchanged payload code and section 1's pin.
      `kit/alkahest` 470, `kit/arkhai-payments` 366 passed. Outside the plan: contact
      exchange refuses a clause stating usage
      (`kit/contact-exchange/tests/unit/test_settlement_config.py`), and
      `kit/alkahest` declares `arkhai-kit-settlement-runtime>=0.10.0`.
- [x] 2.3 Verification point: the three kit suites of 2.1–2.2 (unit). End-to-end:
      `e2e_credits_deal` and `e2e_credits_payment_deal` publish clause-compiled
      options without usage, unchanged; section 7's `e2e_inference_deal` publishes
      one with usage.
      Done: the three suites above. End-to-end scenarios as planned; none ran here.

Notes (section 2): the Alkahest builder's tests patch its token resolver and escrow
address lookup at module level, as its existing cases do. The CLI-edge
`usage.<per>=<value>` term is described by no document yet
(`openspec/specs/cli-query-language/architecture.md` lists mechanism, asset, rate
and unit), and 15.9 names only `settlement-configuration/configuration.md`; left for
closeout's promotion.

## 3. The selling library: no compiled escrow, and the selected option reaches the projection

Delivers the family's two seams for inference (D6, D14); implements api-family "The
issuance subject may carry accepted terms" (the selected option). Touches
`domains/api/selling/src/arkhai_api_selling/listings.py`, `issuance.py`,
`contributions.py`, `carryover.py`, `negotiation.py`, and the API-credits
storefront's projection in
`domains/apicredits/storefront/src/apicredits_storefront/container.py`.

- [x] 3.1 With `escrow_mechanism=None`, `OfferSettlementTerms` drops the escrow wires
      a clause compiles and their demands, as it already refuses supplied ones; a
      storefront naming a mechanism publishes as today (D6, 03 F1). Verify with
      cases in `domains/api/selling/tests/unit/test_listings.py` (unit) and
      `domains/api/selling/tests/integration/test_publication.py` (library
      integration): an Alkahest clause under `None` yields its option and no
      accepted escrow; under `alkahest.v1` it yields both, as before.
      Done: under `None`, `OfferSettlementTerms` empties the compiled escrow wires
      before demands are derived. Unit (`test_listings.py`); library integration in
      `tests/integration/test_settlement_composition.py`, beside its composition
      fixtures (`test_publication.py` composes no settlement), a stub mechanism
      standing in for Alkahest, which the library does not depend on.
- [x] 3.2 `settlement_evidence` records the accepted Agreement's selected settlement
      option in the delivery, and `Delivery` carries it as an optional field, so
      evidence a released store holds without it still parses; `IssuanceProjection`
      takes the selected option beside the listing resource, optional, and the
      callers that read only the subject's service and resource
      (`carryover.py`, `negotiation.py`) pass none; the API-credits projection
      ignores it (D14, 03 F3). Verify with cases in
      `domains/api/selling/tests/unit/test_issuance.py` (unit): the delivery carries
      the Agreement's option; stored evidence without the field parses. The
      API-credits storefront's
      `domains/apicredits/storefront/tests/unit/test_settlement_fulfillment.py`
      passes unchanged, and the API-credits pins in
      `domains/api/tests/unit/test_issuance_pins.py` stay byte-identical.
      Done: `Delivery.settlement_option` is a `SettlementOption`, validated
      against its ID when read. `IssuanceProjection` is a protocol taking the
      resource and an optional positional option, passed where a delivery issues
      and `None` elsewhere; every projection, the inference storefront's and the
      test bundles' outside the plan's list included, accepts it. Unit
      (`test_issuance.py`); no test drives `carryover.py` or `negotiation.py`, which
      pass `None` explicitly. The API-credits `test_settlement_fulfillment.py` and
      `test_issuance_pins.py` pass unchanged.
- [x] 3.3 Verification point: the suites of 3.1–3.2 (unit and library integration)
      and `make -C domains/api test`. End-to-end: `e2e_credits_deal` and
      `e2e_credits_payment_deal` (API credits' publication and issuance unchanged);
      `e2e_inference_deal` exercises the seams once section 7 composes them.
      Done: `domains/api/selling` 381 passed; every `test-api*` target of
      `domains/Makefile` (the gate ports' Rust tests included), `test-apicredits`
      and `test-inference` pass. `make -C domains/api test` runs only the vocabulary
      package; the family's suites are the `test-api*` targets.
      `arkhai-api-selling` takes 0.9.0. End-to-end not run here.

- [x] 3.4 (Added on the return from round 1, against the reviewed design, 09.)
      The selling library's `EscrowAcceptance` protocol gains
      `negotiation_listing(record)`, the listing its policies negotiate against.
      `resolve_opening` and `resolve_continuation` give the negotiation runtime
      that listing as `listing` and the stored record as `listing_record`. An
      escrow acceptance that does not define the method negotiates against the
      record (D6, "The seller"). The stored, hashed and accepted listing stays the
      record. Verify with unit cases in
      `domains/api/selling/tests/unit/test_negotiation_opening.py`:
      - an escrow acceptance answering a different listing has its policies, the
        reference amount and the round-zero normalization read that listing,
        while the Agreement's `listing_hash` is the record's digest;
      - an acceptance without the method negotiates against the record itself,
        the same object.

      Done: `build_negotiation_runtime` reads `negotiation_listing` once with
      `getattr`. Unit (`test_negotiation_opening.py`), at an opening and at a
      resumed thread's acceptance: the round hook, round-zero normalizer, shape
      guard and reference amount read the view; `accept` receives the record as
      `listing_record`; `listing_hash` and the saved accepted listing are the
      record's. Without the method the round hook receives the record itself.
- [x] 3.5 Rewrite `OfferSettlementTerms`' docstring
      (`domains/api/selling/src/arkhai_api_selling/listings.py`). It still ends
      "the seller's selection matches options alone, so a buyer loses no choice",
      which round 1 proved false. The rewrite describes the drop under
      `escrow_mechanism=None` and that the escrow path reads the options' escrows
      through the escrow acceptance's `negotiation_listing` (D6, 09 F4).
      Done: the docstring describes the drop and the escrow path reading the
      options' escrows through `negotiation_listing`.
- [x] 3.6 Verification point: `domains/api/selling` (unit and library
      integration) and the `test-api*` targets of `domains/Makefile`.
      `arkhai-api-selling` already took this change's bump (0.9.0). End-to-end:
      `e2e_credits_deal` and `e2e_credits_payment_deal`, whose escrow acceptance
      negotiates against the record as before; `e2e_inference_deal` once
      sections 3a, 6 and 7 compose the view.
      Done: `domains/api/selling` 384 passed; `make -C domains test-api` passed.
      End-to-end not run here.

Notes (section 3): the selling library's drop of compiled escrows under
`escrow_mechanism=None` had no promotion destination in
`openspec/specs/api-family/architecture.md` ("Escrow handling"); left for closeout.
The family's packages install `arkhai-api-selling` from the shared wheel directory,
so a selling edit needs `make -C domains/api/selling build` before their suites see
it. `EscrowAcceptance` declares `negotiation_listing`, read with `getattr`, so an
acceptance without it still composes; nothing type-checks `domains/`. Host checks as
section 1's notes record.

From review 17's triage (17 F2): `Delivery.settlement_option` stays optional;
reading evidence without it is permanent behaviour, not a compatibility path (D14).
`SellingContributions.pins_selected_option`, where set, makes `delivery()` refuse
evidence naming no option before anything is issued. Unit:
`tests/unit/test_issuance.py` (fails at `9333b157a`, which lacks the field), and
`domains/apicredits/storefront/tests/unit/test_issuance_pins.py` (the released
delivery yields every recorded pin byte for byte).

## 3a. The API family's Alkahest packages buy an options-only listing through a view

Added on the return from round 1, against the reviewed design (09). Delivers an
Alkahest escrow purchase of a listing that publishes options only, and the
Agreement recording the matched option (D6, "Buying an options-only listing
through an Alkahest escrow"; D14). Implements api-family "An Alkahest escrow buys
an option of a listing that publishes no accepted escrow". Touches:
- `domains/api/selling-alkahest/src/arkhai_api_selling_alkahest/`
  (`negotiation.py`, and a new `listing_view.py`);
- `domains/api/buying/src/arkhai_api_buying/` (`stages.py`, `buy.py`,
  `settlement_composition.py`);
- `domains/api/buying-alkahest/src/arkhai_api_buying_alkahest/` (`stage.py`, and
  a new `listing_view.py`).

`kit/alkahest` and `kit/policy` are unchanged.

- [x] 3a.1 Write the seller's view in a new `listing_view` module of
      `arkhai_api_selling_alkahest` (D6, "The view"):
      - it applies to a listing record carrying `alkahest.v1` options whose
        `accepted_escrows` is absent or empty, as a list or as stored text;
      - it returns a copy whose `accepted_escrows` are those options'
        `settlement.accepted_escrow` entries in option order, and whose `demands`
        are those entries' demands, deduplicated in order;
      - any other listing is returned as the same object.

      `AlkahestEscrowAcceptance` answers `negotiation_listing` with the view.
      `offer` and `accept` pass the view of `acceptance.listing_record` to the
      kit. Verify with unit cases in
      `domains/api/selling-alkahest/tests/unit/test_negotiation.py`, over the
      shared fixture
      `domains/api/tests/fixtures/alkahest/options_only_listing.json` (the listing
      and its expected view):
      - the view equals the fixture's;
      - a listing with accepted escrows is returned as itself;
      - the plan built from a proposal for an option's escrow releases under that
        option's demand.

      Done: `listing_view.py` holds `alkahest_options`, `publishes_options_only`
      and `negotiation_listing`, reading lists or stored JSON text. The fixture
      holds four options (two on one escrow contract and token differing only in
      demand, a payments option, one on a second contract) and the expected view
      of three escrows and two demands. Unit (`test_negotiation.py`) as planned.
- [x] 3a.2 On the view's path only, `accepted_escrow_artifacts` records as the
      Agreement's settlement the listing option whose accepted escrow the
      authorized proposal is (chain, escrow contract, literal fields, and a demand
      equal to the authorized condition), and the selection names its
      `option_id`. A proposal matching more than one option is refused
      `escrow_option_ambiguous` before anything is recorded (D6, "The Agreement";
      D14).

      The package also names the unbuyable pairs of options that the inference
      guard (6.2) refuses (D6, "Options one proposal cannot tell apart", 09 F2):
      - two options on one chain and escrow contract whose literal fields differ;
      - two options equal in chain, escrow contract, literal fields and demand.

      Verify with unit cases in `test_negotiation.py`:
      - "An inference option is bought through its escrow": the artifacts' option
        is the listing's, with its usage rates;
      - "A proposal matches two options";
      - two options differing only in demand are matched apart;
      - the pair helper names each unbuyable pair and passes release models on one
        clause and one token on two chains;
      - with accepted escrows, the synthesized option is recorded as before.

      Done: `option_for_escrow(listing, proposal)` matches with the kit's
      `require_accepted_escrow` and `authorized_release_condition`, refusing
      `escrow_option_ambiguous` or `escrow_not_in_accepted_set`, which the
      acceptance raises as `OfferUnfulfillableError` before any artifact is
      returned. `unbuyable_option_pairs` names each pair `escrow_contract_shared`
      or `escrow_indistinguishable`. Unit (`test_negotiation.py`) as planned, plus
      a proposal pairing one option's escrow with another's demand, refused
      `escrow_not_in_accepted_set`; release models are tested as the demands one
      clause compiles (by recipient, by arbiter), not the models themselves.
- [x] 3a.3 The buying library's `BuyerStage` protocol gains
      `negotiation_listing(listing)`; a stage that does not define it reads the
      listing itself. The settlement composition asks its escrow stage for that
      listing. `select_settlement_for_matches` resolves the proposal against it
      and keeps a copy of it, not of the raw match (D6, "The buyer", 09 F1).
      Verify with unit cases in
      `domains/api/buying/tests/unit/test_buy_selection.py`:
      - "The buy command selects an options-only inference listing": the listing
        is kept, its proposal resolves to the option's escrow, and the kept
        listing carries the options' demands;
      - a listing with accepted escrows selects and keeps as before.

      Done: `BuyerSettlementComposition.negotiation_listing` asks its escrow stage
      with `getattr`; `select_settlement_for_matches` takes `negotiation_listing=`.
      Unit (`test_buy_selection.py`) as planned, the listing skipped without the
      hook; `test_settlement_composition.py`. No test runs the buy command's
      wiring; `e2e_inference_deal` exercises it first.
- [x] 3a.4 Write the buyer's view in a new `listing_view` module of
      `arkhai_api_buying_alkahest`.
      `AlkahestBuyerStage` answers `negotiation_listing` with it and applies it in
      the buy session's `propose`, in `proposal`, `listing_record` and
      `listing_rows` (D6, "The buyer"). Verify:
      - unit cases in `domains/api/buying-alkahest/tests/unit/test_buy_session.py`
        and `test_listing_rows.py`, over the shared fixture of 3a.1, the view
        equal to the fixture's and to the seller's;
      - the library-integration case
        `domains/api/buying-alkahest/tests/integration/test_resume.py`, "A buyer
        resumes an options-only purchase": the recorded release conditions name
        the option's demand, and the derived escrow equals the seller's plan.

      The inference buyer's `VerifyingAlkahestStage`
      (`domains/inference/buyer/src/arkhai_inference_buyer/verification.py`)
      delegates to these unchanged. `domains/inference/buyer/tests/` passes.

      Done: the buyer's view is its own one-function copy (D6). Unit
      (`test_buy_session.py`, `test_listing_rows.py`): the view equals the
      fixture's, which the seller's suite asserts too. Library integration
      (`test_resume.py`): the recorded release conditions name the option's demand,
      and the resumed escrow carries the seller's plan's `obligation_data`.
      `domains/inference/buyer/tests/` 29 passed.
- [x] 3a.5 Pin API credits' path (D6, D14; api-family "An API-credits purchase is
      accepted through its escrow"; design.md, "Notes for planning"). Record from
      the landing branch's code at this change's merge base:
      - an API-credits Alkahest acceptance's Agreement bytes
        (`agreement.model_dump_json(exclude_none=True)`, `listing_hash` included),
        in a new fixture, `alkahest_agreement_pins.json`, under
        `domains/apicredits/storefront/tests/fixtures/`;
      - the buyer's release-conditions record for that listing, in the same file.

      The application-integration case
      `domains/apicredits/storefront/tests/integration/test_alkahest_agreement_pins.py`
      drives the acceptance through the typed client with fixed identities and
      timestamps and matches both byte for byte.

      Done: the case serves the storefront's routes over migrated SQLite at an
      `InjectedTime` of 2026-01-01T00:00:00Z; the negotiation id, drawn at random,
      is pinned as `<negotiation_id>`. The storefront's dev group gains
      `arkhai-api-buying-alkahest>=0.3.0`. Recorded at 2524b0fbd from a clean `git
      archive` with every wheel built from it (`test-before`'s wheelhouse would
      install the checkout's versions; section 3a's notes). Passes at this
      section's code.
- [x] 3a.6 Verification point:
      - `domains/api/selling-alkahest`, `domains/api/buying` and
        `domains/api/buying-alkahest` (unit and library integration);
      - `make -C domains/apicredits test` (application integration, 3a.5);
      - `domains/inference/buyer/tests/`.

      Bump `arkhai-api-selling-alkahest`, `arkhai-api-buying` and
      `arkhai-api-buying-alkahest` once each. The inference storefront's
      negotiation suite proves the view's path at application integration in
      section 6, the first application to compose an options-only listing.

      End-to-end: `e2e_credits_deal` and `e2e_credits_payment_deal` (the path
      with accepted escrows, unchanged); `e2e_inference_deal` once sections 6
      and 7 compose the view.

      Done: `domains/api/selling-alkahest` 50, `domains/api/buying` 74 and
      `domains/api/buying-alkahest` 35 passed; `make -C domains/apicredits test`
      passed; `domains/inference/buyer` 29 passed. Bumps:
      `arkhai-api-selling-alkahest` 0.4.0, `arkhai-api-buying` 0.5.0,
      `arkhai-api-buying-alkahest` 0.3.0; floors `arkhai-api-selling>=0.9.0`,
      `arkhai-api-buying>=0.5.0`, and `arkhai-core>=0.5.0` now declared by
      `arkhai-api-buying-alkahest`. The new cases fail against the round's base.
      End-to-end not run here.

Notes (section 3a): a proposal pairing option 3's escrow with option 2's demand
passes the kit's authorization and `offer`, and is refused
`escrow_not_in_accepted_set` at `accept` alone, before any Agreement; review 17's
triage (17 F5) kept that, D6 now saying so. For two options differing only in demand
the buyer's selection keeps the first one's artifact (the kit's
`selected_settlement_artifact`), but the stage's proposal and recorded release
conditions carry every demand and the seller matches by demand, so the purchase
settles under the option the buyer's condition names.

Outside the plan: `AlkahestBuyerStage` takes an injected `create_escrow`, the seam
the resume case funds through. Outside this change, and owned by
`build-test-before-environments` (review 17): `scripts/test_before.py` seeds the
earlier commit's wheelhouse from the checkout's, so a bumped internal dependency
installs the checkout's wheel and cannot be tested at the earlier commit. The shared fixture stays
in `domains/api/tests/fixtures/alkahest/`, as planned. Host checks as section 1's
notes record; `make -C domains test-api` passed.

## 4. The inference vocabulary: usage rates in each option, exact charges

Delivers the inference contract without a rate card (D2, D4, D5, D7, D14); implements
inference "One listing is one served model", "Purchase is priced in
settlement-asset base units", "Usage rates are exact decimal text in each option's
price", "Usage record and deterministic charge derivation", "Usage evidence is
secret-free", and the REMOVED "Rate card is integer-valued and carried to issuance".
Touches `domains/inference/src/arkhai_inference/` (`listings/models.py`,
`listings/pricing.py`, `usage/models.py`, `usage/evidence.py`, `schema.py`,
`domain_runtime.py`).

- [x] 4.1 Remove `InferenceRateCard` and the card's `rate_card`; the listing codec
      refuses a card carrying one, a listing carrying an accepted escrow, and an
      option without exactly one amount rate of one per credit or without its prompt
      and completion usage rates; options may name different assets, each read in
      its own (D5, D6). The inference `per` vocabulary is `million_prompt_tokens`,
      `million_completion_tokens`, `million_cached_prompt_tokens`, `image` and
      `request`, an omitted optional rate read as zero (D1). Verify with unit cases in
      `domains/inference/tests/test_listing_models.py` and
      `domains/inference/tests/test_pricing.py` for the purchase requirement's
      scenarios ("Listing offers an accepted escrow", "Listing takes payment in a
      second asset", "Two options in one asset carry different usage rates", "Option or
      escrow advertises no amount rate, or two") and the one-listing requirement's
      "Listing carries a rate card" and "Listing omits a required field".
      Done: `extra="forbid"` refuses a `rate_card` by name;
      `validate_listing_rates(options, escrows)` refuses any accepted escrow and
      holds each option's price alone (`validate_price`). Outside the plan, an
      option with a second obligation rate is refused too (an unbounded field, and
      free text in a pinned price). `usage_rates(price)` reads each unit as an
      exact `Fraction`; `non_request_priced_rate` takes a price and admits a whole
      request rate up to uint256. Unit (`test_listing_models.py`, `test_pricing.py`,
      `test_request_priced.py`): the codec's half of each scenario (the clause's
      half is sections 2 and 6, the rate bound's section 5), plus "A USD price below
      a cent per million tokens", "A usage rate is malformed" and an 18-decimal
      rate. The escrow half of "Option or escrow advertises no amount rate, or two"
      is now "Listing offers an accepted escrow".
- [x] 4.2 Derive a record's charge from the pinned price's usage rates as one exact
      ceiling over the whole sum on exact decimals, never through float or a
      fixed-precision context (D7, D4); usage evidence carries the pinned price in
      place of the card. Verify with unit cases in `domains/inference/tests/test_usage.py`
      ("Cached prompt tokens are priced at their own rate", "Streamed response is
      cancelled midway", "Fractional rates are rounded once", "Upstream fails to
      answer") and `domains/inference/tests/test_usage_evidence.py` (the evidence
      scenarios, with an eighteen-decimal price above 2^53 signing and verifying).
      Done: `derive_charge(record, price)` sums `Fraction`s under one `math.ceil`.
      The usage evidence bodies carry `price: SettlementPrice`, held by
      `validate_price`, so its rate slots carry no free text. Unit (`test_usage.py`,
      `test_usage_evidence.py`, both failing against section 3's commit): the
      scenarios, a rate a 28-digit `Decimal` context would lose, and an 18-decimal
      price at 10^21 per million signing and verifying. The price's `asset` is free
      text, as the card's was; bounding it is not in this section.
- [x] 4.3 `accepted_terms` takes the selected option's `price` and the listing's
      attestation, and the materialization codec carries the accepted listing and the
      selected option, refusing a price other than that option's or a missing listing
      (D14). Verify with unit cases in `domains/inference/tests/test_label_and_terms.py`
      and the materialization cases in
      `domains/inference/tests/test_domain_conformance.py` ("Handoff carries a price
      other than the selected option's", "Handoff omits the accepted listing"), and the
      shared domain conformance harness passing.
      Done: `accepted_terms(card, option)` is `{"price", "attestation"}`;
      `InferenceMaterialization` requires `listing_resource` and
      `settlement_option`, held by `validate_option`, whose identity binds its
      price. The delta's "that option MUST be one of the listing's" was not
      delivered (the model card holds no options); review 17's triage (17 F3)
      amended the delta (notes below). Unit (`test_label_and_terms.py`;
      `test_domain_conformance.py`, failing 5 against section 3's commit).
- [x] 4.4 Verification point: `domains/inference/tests/` (unit) and `make -C
      domains/inference test` for the domain package. End-to-end: none until section
      7 composes the vocabulary into the storefront; `e2e_inference_deal` then covers
      it.
      Done: `make -C domains/inference test-domain` 215 passed.
      `arkhai-inference-domain` takes 0.4.0 with `arkhai-core>=0.9.0`.

Notes (section 4): `make lock` moved the domain's dependents to 0.4.0 at this
commit, so their suites failed until sections 5–7 adapted them and raised their
bounds. The inference service's `tests/integration/test_canonical_client.py` writes a
`rate_card` into opaque grant terms and passes unchanged. Within round 1 a request
rate beyond 2^53 − 1 published but failed at the issuance digest, until section 8.

From review 17's triage (17 F3): 4.3's "Not delivered" is settled by amending the
delta: the materialization carries the option the Agreement selected, whose
`option_id` binds its price, and `test_domain_conformance.py` refuses one repriced.

## 5. The inference filter specification's version 3, and the buyer's bounds

Delivers discovery through the option (D12); implements inference "Discovery under
the inference schema identity" and "The buyer plugin discovers by model card under
the inference schema". Touches `domains/inference/registry/filter-spec.yaml` and
`domains/inference/buyer/src/arkhai_inference_buyer/cli.py`.

- [x] 5.1 Write the specification's version 3 as D12 gives it: `prompt_rate_max` and
      `completion_rate_max` on `price.usage`, each `requires: [option_asset]`;
      `option_asset` replacing `settlement_asset`; the served shape describing
      `price.usage` and no `rate_card`; `rate_card_asset`, `prompt_credits_max` and
      `completion_credits_max` removed. Verify with application-integration cases
      through the registry's client in
      `core/registry/tests/integration/test_inference_spec.py` ("Buyer bounds a rate",
      "Buyer bounds a fractional rate", "The asset and the rate are met by different
      options", "Buyer bounds a rate without naming an asset", a listing with a
      `rate_card` refused at publication) and `core/registry/tests/unit/test_filter_spec.py`
      for the specification's load.
      Done: `filter-spec.yaml` at version 3 with D12's filters verbatim. Outside
      D12's list, the escrow `token` and `token_exclude` filters and the
      `accepted_escrows` description are removed (on an escrow-less listing they
      matched any asset), and the served card is `additionalProperties: false`, so
      a later optional card field needs the specification's edit; review 17 kept
      both, the card's codec being `extra="forbid"` already. The units an option must state stay the
      codec's. No registry code changed. Application integration
      (`test_inference_spec.py`, 20 passed through `RegistryClient` on SQLite; the
      PostgreSQL variants skip without `ARKHAI_TEST_POSTGRES_URL`): the planned
      scenarios, `7.5` matching and `7.51` not, and an 18-decimal rate bounded
      exactly. Unit (`test_filter_spec.py`, parsing with the registry's
      `jsonpath_ng.ext`). `make -C core/registry test`: 368 unit, 375 integration
      passed.
- [x] 5.2 The buyer plugin offers the option-asset filter and the two rate bounds,
      compiled from the served specification, and refuses an unpaired bound before
      sending. Verify with `domains/inference/buyer/tests/test_discovery_routing.py`
      and `test_listing_helpers.py` (unit), including "Buyer bounds a rate without
      naming an asset".
      Done: version 3 gives the plugin `option_asset`, `prompt_rate` and
      `completion_rate`; the card's "Per request" column and "Rate asset" and
      "Request charge" details are gone, the card stating no price. Unit
      (`test_discovery_routing.py`, `test_listing_helpers.py`); `make -C
      domains/inference test-buyer` 29 passed. `arkhai-inference-buyer` takes 0.2.0
      with `arkhai-inference-domain>=0.4.0`.
- [x] 5.3 Verification point: the suites of 5.1–5.2. End-to-end: `e2e_inference_deal`
      discovers by model on the inference registry once section 7 publishes under
      version 3.
      Done: as 5.1 and 5.2. End-to-end as planned.

Notes (section 5): the filter specification packaged in the registry image changes
with no registry version bump, as earlier changes to it took none. The buyer showed
no option's usage rates; review 17's triage (17 F1) added a "Usage rates (<option>)"
row per option to the family buying library's `listing show` (`usage_rows`,
`domains/api/buying/src/arkhai_api_buying/listing.py`; unit
`domains/api/buying/tests/unit/test_listing.py`, 3 cases); API credits' view and the
list view are unchanged.

## 6. The inference storefront: offers by clause, no escrow, the selected option pinned

Replanned against the reviewed design (09) on the return from round 1. The work in
progress `5c2bf2ba4` committed is kept and verified here; "Notes (section 6)"
below records it. Delivers the storefront's publication, purchase and issuance
under the new vocabulary (D6, D7, D14). Implements:
- inference "Purchase is priced in settlement-asset base units" (the guard on
  options that cannot both be bought);
- inference "Only request-priced options are publishable without metered
  consumption", replacing the REMOVED "Only request-priced rate cards are
  publishable without metered consumption";
- inference "The issuance projection names the served model and pins the
  accepted terms";
- inference "The delivery's public result carries the accepted card";
- inference "Issuance identifiers are inference-labelled and agree across the
  boundary";
- api-family "An Alkahest escrow buys an option of a listing that publishes no
  accepted escrow", at application integration.

Touches `domains/inference/storefront/src/inference_storefront/` (`container.py`,
`model_card.py`, `option_guard.py`, `issuance.py`, `materialization.py`), its
configurations `storefront.inference.toml` and `storefront.inference.lane.toml`,
and its test parties `tests/integration/deal_parties.py`.

- [x] 6.1 The container passes `escrow_mechanism=None` and no offer-escrow builder.
      An offer states its settlement clauses, each with its `usage`, as D6's
      sketch, and no `rate_card`, `token` or `chain`; the model card carries no
      rate card (D6). Both configurations take that form; confirm the lane
      token's decimals before keeping the offers' `rate` of one base unit. Verify:
      - unit: `domains/inference/storefront/tests/unit/test_contributions.py` and
        `test_model_card.py`;
      - application integration: `tests/integration/test_publish_reconcile.py`,
        "A clause-compiled listing publishes no escrow" (the published listing
        has its option, with usage, and no accepted escrow).

      Done: the container leaves `escrow_mechanism` unset and builds no offer
      escrow; both configurations state one `alkahest.v1` clause with `usage`. The
      lane token `0x9fe4…a6e0` is the development chain's MockERC20, recorded as 18
      decimals (`e2e-tests/tests/e2e/roles/scenarios/vms/test_buy_oneshot_buyer_cli.py`),
      so `rate = "0.000000000000000001"` is one base unit per credit; confirmed from
      that record, not a lane run. Unit and application integration pass as
      planned; `test_alkahest_wallet.py` reads the recipient under the option's
      own escrow demand.
- [x] 6.2 The request-priced option guard (`option_guard.py`) refuses, naming what
      it refuses (D7; D6, 09 F2):
      - a non-zero token or image rate;
      - a request rate that is not a whole number of at least one;
      - a listing with either unbuyable pair of Alkahest options, through 3a.2's
        helper.

      A whole request rate up to the uint256 domain publishes, as do release
      models on one clause. Verify with:
      - unit: `tests/unit/test_option_guard.py`;
      - application integration: `tests/integration/test_option_guard_refusal.py`,
        covering "A per-token rate is configured", "A free or fractional request
        rate is configured", "Two Alkahest options share an escrow contract" and
        "Two Alkahest options cannot be told apart".

      Done: `unbuyable_refusal` names the first pair `unbuyable_option_pairs`
      finds, and `RequestPricedTerms` refuses with it after the rate check; the
      storefront takes `arkhai-api-selling-alkahest>=0.4.0`. Unit
      (`test_option_guard.py`, 17) and application integration
      (`test_option_guard_refusal.py`, 6: each refusal recorded
      `payload_unbuildable` naming the rate or both option IDs, nothing published;
      a request rate past 2^53 publishes). One token on two chains is shown at
      unit only, the suite configuring one chain.
- [x] 6.3 The deal parties (`tests/integration/deal_parties.py`) propose the
      selected option's accepted escrow under its demand. The storefront's
      negotiation and settlement suites pass against the published options-only
      listing (D6). Prove at application integration, through the typed client:
      - "An inference option is bought through its escrow" and "The stored
        listing is the published record", in
        `tests/integration/test_materialization_delivery.py`: the Agreement's
        settlement is the listing's option with its usage rates, and its
        `listing_hash` is the stored record's digest;
      - "A proposal names an escrow no option offers": refused
        `escrow_not_in_accepted_set`, nothing recorded;
      - "One clause offers two release models": with two release models offered,
        the listing publishes, and a buyer proposing either release condition
        buys that condition's option.

      Done: `open_negotiation` proposes an option's accepted escrow under its
      demand. Application integration (`test_materialization_delivery.py`): "An
      inference option is bought through its escrow" (the stored listing carries
      no accepted escrow; `listing_hash` is its digest) and "A proposal names an
      escrow no option offers" (refused, no negotiation listed). "One clause offers
      two release models" is not built: this storefront delivers only the
      recipient model, so it never offers two; review 17's triage restated it
      (17 F4, section 6's notes).
- [x] 6.4 The projection fills the accepted terms from the selected option's price
      and the listing's attestation, and the request charge from that option's
      request rate; the public result's materialization carries the selected
      option (D14). Regenerate the inference case of
      `domains/api/tests/fixtures/pins/issuance_pins.json` (inference was never
      released); its API-credits cases stay byte-identical. Run the api-selling
      suites against `DeliveryContext.settlement_option`. Verify with:
      - unit: `tests/unit/test_issuance_projection.py` and
        `tests/unit/test_materialization.py`;
      - application integration:
        `tests/integration/test_materialization_delivery.py` ("Two options of one
        listing are purchased") and
        `tests/integration/test_reprice_before_fulfillment.py` ("The seller
        reprices between acceptance and fulfillment").

      Done: the inference case of `issuance_pins.json` is regenerated with the
      selected option's price and no attestation; every changed line lies in it.
      Unit: `test_issuance_projection.py` (with "Two options of one listing are
      purchased") and `test_materialization.py`. That scenario is not built at
      application integration: two buyable options need two chains, which the
      suite does not configure. Fulfillment, called directly over a migrated
      database as the suite's issuance tests are, pins and carries the selected
      option; `test_reprice_before_fulfillment.py` pins the option accepted at 3
      after a reprice to 9. The api-selling suites pass against
      `DeliveryContext.settlement_option`.
- [x] 6.5 Verification point: `make -C domains/inference/storefront test` (unit and
      application integration), `domains/api/tests/unit/test_issuance_pins.py`, and
      the `test-api*` targets of `domains/Makefile`. End-to-end:
      `e2e_inference_deal` (section 7 updates its assertions).

      Done: `make -C domains/inference/storefront test` 130 passed;
      `test_issuance_pins.py` 27 passed; every `test-api*` suite passed. The
      gateway service failed 19 on the retired rate card until section 7.
      End-to-end not run here.

Notes (section 6): the section first stopped at `5c2bf2ba4` on a design defect: an
Alkahest purchase is accepted only on the escrow path, which reads the listing's
`accepted_escrows` and `demands`, so every proposal against an options-only listing
was refused (the storefront suite failed 19), and the Agreement recorded a
synthesized `{asset, rates: []}` option. The return (workflow log seq 15, 16)
settled it with D6's view, installed in section 3a; the options weighed are D6's
rejected alternatives. Outside the plan: `DeliveryContext.settlement_option` in
`arkhai-api-selling`, which fulfillment fills so the public result can carry the
option, and `arkhai_inference.listings.request_charge` in the domain. The guard wraps
`OfferSettlementTerms` as `RequestPricedTerms` because a family publication guard
sees only the card, so a refusal is recorded `payload_unbuildable`. The storefront
takes 0.3.0. A selling-alkahest edit needs `make -C domains/api/selling-alkahest
build` and a resync before the storefront sees it. Host checks as section 1's notes
record. The fresh-context check's findings were fixed; declined: reading the stored
listing through a route (none serves the record whole) and running a settlement for
the fulfillment cases.

From review 17's triage:
- 17 F2: the storefront's bundle sets `pins_selected_option`; the delta gains
  "Settlement evidence names no selected option"
  (`tests/integration/test_issuance_request.py`, failing at `9333b157a`).
- 17 F4: the delta's scenario is restated as "Two options differ only in release
  condition", proven by `test_option_guard.py`'s
  `test_options_a_proposal_tells_apart_publish`; buying apart is api-family's.
- 17 F6: the storefront raises `arkhai-core>=0.9.0` and
  `arkhai-kit-settlement-runtime>=0.10.0`; outside the plan, the inference buyer
  raises `arkhai-api-buying>=0.5.0`, `arkhai-api-buying-alkahest>=0.3.0` and
  `arkhai-core>=0.9.0`; each lock changed only those specifiers.

## 7. The inference gateway and the end-to-end deal

Delivers the gateway's per-key charge and the lane's deal under the new price (D14,
D17); implements inference "The gateway admits only paid requests for listed models"
and test-compatibility "Inference end-to-end deal path". Touches
`domains/inference/gateway-service/src/inference_gateway_service/offering.py` and
`e2e-tests/tests/e2e/roles/scenarios/inference/test_inference_deal_buyer_cli.py`.

- [x] 7.1 The offering's default charge is zero and its `current_terms` absent; each
      key is charged the request charge its grant pins (D14, 03 F3). Verify with
      `domains/inference/gateway-service/tests/unit/test_offering.py` (unit) and the
      application-integration case
      `tests/integration/test_gateway_against_authority.py` ("A listing's options
      charge different request rates": two keys bought through two options are each
      charged their own option's rate).

      Done: `project` charges no default and states no current terms; a card
      still carrying a `rate_card` is refused as not an inference listing. Unit
      (`test_offering.py`, `test_config.py`). Application integration
      (`test_gateway_against_authority.py`, over the real inference authority in
      process): options charging 1 and 3, each key charged its own (balances 99
      and 97); keys are issued to the authority directly, the purchase being the
      storefront's and the lane's. The gateway service takes 0.2.0 with
      `arkhai-inference-domain>=0.4.0` and `arkhai-core` in its dev group.
- [x] 7.2 Update `e2e_inference_deal` so that:
      - the buyer's `buy` selects the options-only listing and proposes its
        option's escrow (api-family "The buy command selects an options-only
        inference listing");
      - the delivered materialization carries the selected option's price;
      - discovery uses the version-3 filters;
      - its charges read the option's request rate. Verify by running the inference lane locally
      as `docs/development/VALIDATION_RUNBOOK.md` runs a lane, or record that the
      pipeline evidence of validation stands for it.

      Done: discovery and both buys query with the version-3 filters
      (`option_asset` in the lane token, `prompt_rate<=0 completion_rate<=0`); the
      delivered option is asserted an Alkahest option in the lane token with
      request charge 1. The options-only listing and the escrow proposal are not
      asserted by the scenario; the lane's buy shows them, and sections 3a and 6
      assert them. Not run: validation's pipeline evidence stands for it.
- [x] 7.3 Verification point: the gateway suites of 7.1 and `make -C
      domains/inference test`. End-to-end: `e2e_inference_deal`, which publishes,
      discovers, settles through Alkahest and charges under an option with usage
      rates.

      Done: the gateway service 41 passed (40 after a duplicate case was
      removed); `make -C domains/inference test` passed whole. End-to-end not run
      here.

Notes (section 7): host checks as section 1's notes record; `make check-repository`
passed. The fresh-context check's findings were fixed. It also found
`openspec/specs/inference/architecture.md` still saying the gateway compares a grant
against the listing's "current rate card and attestation"; left for closeout's
promotion. With no current terms, the API gateway's verification hook receives none
for inference (the default hook admits every verified key).

Review 17's triage fixes (sections 1, 3, 3a, 4, 5, 6) were checked:
`domains/api/selling` 385, `domains/api/buying` 77, `domains/inference/storefront`
131, `domains/apicredits/storefront` 305 and `domains/inference/buyer` 29 passed;
`change-workflow run test-before` at `9333b157a` failed each new case and passed
`test_issuance_pins.py`; `openspec validate --strict` and `make check-repository`
passed. The fresh-context check's three findings were settled (D14, section 6's
notes, and 15.9's duplicate destination merged).

## 8. The family vocabulary: exact quantities and one canonical rule

Delivers exact values in the family's vocabulary and contracts (D3, D8, D9);
implements api-family "The purchase shape admits two key dispositions and an exact
quantity", "The issuance subject may carry accepted terms" (the charge's domain) and
"Quantities and balances are exact beyond 2^53" (wire and canonical forms). Touches
`domains/api/src/arkhai_api/` (`purchase.py`, `issuance.py`, `evidence.py`) and
`domains/api/contracts/src/arkhai_api_contracts/` (`models.py`, `carriers.py`).

- [x] 8.1 One family helper writes a uint256 value as a JSON integer within 2^53 − 1
      and decimal-digit text beyond, and reads either form, refusing a boolean,
      fraction, sign, exponent or surrounding space (D8, D9). Every family model that
      carries a quantity, balance, amount, adjustment or request charge reads and
      writes through it: `PurchasePayload.quantity`, `IssuanceRequest`,
      `IssuanceResult`, the evidence bodies, the contract models and carriers; the
      request charge's cap rises to uint256 (D7). Verify with unit cases in
      `domains/api/tests/unit/` and `domains/api/contracts/tests/unit/test_models.py`
      ("A quantity is not an exact integer", "A quantity beyond the JSON-safe range
      is purchased"), updating the contracts' OpenAPI baseline
      (`domains/api/contracts/tests/fixtures/baseline/openapi.json`) to the
      integer-or-text schema.

      Done: `arkhai_api.amounts` holds the rule (`write_amount`, `read_amount`,
      `read_signed_amount`, `canonical_amounts`, and the pydantic types `Amount`,
      `PositiveAmount`, `SignedAmount`). `AdjustRequest.delta` admits a leading
      minus (a rollback adjusts by `-quantity`); leading zeros read as their value.
      Every listed model is typed through it and, outside the plan,
      `RouteCapacity.units` (section 11 reserves 10^20). `MAX_REQUEST_CHARGE` is
      gone. The published schema is `anyOf` an integer (no 2^256 maximum, which a
      served OpenAPI document renders as a float) and digit text of at most 78
      characters (79 signed). Unit: `domains/api/tests/unit/test_amounts.py`,
      `test_purchase.py`, contracts `test_models.py` and `test_carriers.py`; the
      OpenAPI baseline updated. The authority's route-document problem case now
      refuses `units: "1.5"`. `arkhai-api` takes 0.4.0 and `arkhai-api-contracts`
      0.7.0, with `arkhai-api>=0.4.0`.
- [x] 8.2 The issuance request digest, the signed evidence, the provision terms and the
      accepted-terms digest's input use the rule (D9). Verify with
      `domains/api/tests/unit/test_issuance_pins.py`: every API-credits pin
      byte-identical ("A released digest is recomputed"), and a new case "A quantity
      beyond the canonical integer domain is digested".

      Done: `_request_digest` writes the quantity and charge by the rule, either
      form digesting alike; the evidence signs its JSON-mode dump;
      `accepted_terms_digest` digests `canonical_amounts` of the terms, which
      `IssuanceRequest` carries. Unit (`test_issuance_pins.py`): every pin
      byte-identical; 10^20 credits and a 10^16 charge digested. It and
      `test_purchase.py` fail against the round's base on their assertions.
- [x] 8.3 Verification point: `make -C domains/api test` for the vocabulary and
      contracts packages. End-to-end: `e2e_credits_deal`, whose values are within
      range and must be unchanged.

      Done: the vocabulary 127 and contracts 133 passed, and every consuming
      package passed on the rebuilt wheels. End-to-end not run here.

Notes (section 8): host checks as section 1's notes record; `make check-repository`
passed. The fresh-context check's findings were fixed. The authority's list
responses (`KeyListResponse`, `GrantListResponse`, `UsageListResponse`) are untyped
dictionaries, so section 10 writes their values by the rule in its builders. Two
flakes outside these packages passed on rerun: the VM storefront's
`test_watchdog_buy.py::test_a_purchase_never_delivered_times_out_in_its_clocks_time`,
and the API-credits service's compatibility-record fixture, whose adjust and exact
retry are signed at the wall clock's second and refused as changed content when the
second turns between them.

## 9. The family client and gate: signed bodies and readers

Delivers exact signed request bodies and exact readers in the family's client and
gate (D8, D9); implements api-family "Quantities and balances are exact beyond 2^53"
(signed bodies, readers). Touches `domains/api/client/src/arkhai_api_client/client.py`
and `domains/api/gate/src/arkhai_api_gate/` (`signing.py`, `client.py`).

- [x] 9.1 The storefront client's issuance and adjust bodies and the gate's verify,
      consume and batched consume bodies serialize values through section 8's rule
      before signing; the gate's `_whole` and every response reader accept both forms
      (D8, D9). Verify with `domains/api/gate/tests/test_signing.py`,
      `test_client.py`, `test_contract_parity.py` and the client's
      `domains/api/client/tests/unit/` cases ("A signed request beyond the canonical
      integer domain"; a body within range signs byte-identically).

      Done: the client's adjust body is `AdjustRequest`'s and its rollback reads
      through `read_amount`, re-exported by the contracts (the client's allowlist
      admits the contracts, not the vocabulary). The gate, depending on httpx and
      the time source alone, spells the rule locally in `client.py` (`_wire_amount`,
      `_whole`), held equal to `write_amount` by a parity case. Unit (gate):
      `test_client.py` (a 10^19 consume and batch; a within-range consume's
      bytes) and `test_contract_parity.py`; `test_signing.py` takes no case, as
      `AuthoritySigning.sign` canonicalizes what the client builds. Unit (client):
      `test_request_binding.py` (a 10^20 issuance, a −10^20 adjustment). The new
      signing cases fail at the round's base with `CanonicalizationError`. `arkhai-api-gate` and `arkhai-api-client` take
      0.3.0; floors: selling `arkhai-api-client>=0.3.0`, the inference gateway
      service and `arkhai-api-gateway` (0.1.1) `arkhai-api-gate>=0.3.0`, the
      service roots in section 10.
- [x] 9.2 Verification point: the suites of 9.1 (unit) and `make -C domains/api test`.
      End-to-end: `e2e_credits_deal` (signed consumes within range, unchanged).

      Done: the gate 140, client 63, `arkhai-api-gateway` 50 and `make -C
      domains/api test` 127 passed, and their dependents on the rebuilt wheels.
      End-to-end not run here.

Notes (section 9): host checks as section 1's notes record; `check-packaging` and
`make check-repository` passed. The fresh-context check's findings were fixed.
Declined: driving the rollback reading through `rollback_issuance` with a transport
double; the reading is a pure function.

Notes (section 9, the triage of implementation review 38): 38 F3 — the API-credits
service's composed-service harness, `test_signed_authority.py`, gains "amounts beyond
2^53 cross the signed boundary exactly": the real `AuthorityClient` and
`TokensClient` against the composed service carry an issuance of 10^20, consumes of
10^19 and an adjustment of −10^19 exactly. It passes at the round's head too, being
coverage, not a fix.

## 10. The authority: exact storage, guard and responses

Delivers the authority's storage and arithmetic (D3, D8, D10); implements api-family
"Quantities and balances are exact beyond 2^53" (storage, guard, responses) and its
scenarios "An eighteen-decimal purchase is issued and consumed", "A released storefront
reads an issuance result", "A released middleware consumes", "A released authority
database is migrated" and "A balance would leave the uint256 domain". Touches
`domains/api/authority/src/arkhai_api_authority/` (`migrations.py`, `models.py`,
`keys_service.py`, `route_services.py`).

- [x] 10.1 Append the one-step migration that rebuilds `api_keys.balance`,
      `credit_grants.quantity` and `result_balance`, `consumption_events.amount` and
      `grant_terms.request_charge` as decimal-digit `TEXT`, carrying every row's value
      unchanged, under the contract D10 argues
      ([`migrations-at-startup.md`](../../../docs/guidance/repository/migrations-at-startup.md));
      the models read and write those columns as exact integers. Verify with
      `domains/api/authority/tests/integration/test_migrations.py` (library
      integration) and the migration-chain test from the released floor
      (`domains/apicredits/service/tests/integration/test_migrations.py`, over
      `domains/apicredits/service/tests/fixtures/v0_3_0_floor/`) with keys, grants,
      consumption events and pinned charges whose values read back unchanged and a
      balance beyond 2^63 − 1 stored afterwards.

      Done: `EXACT_AMOUNTS` (`20261213_001_exact_amounts`), the chain's last
      migration, rebuilds the four tables in one transaction (a copy with `TEXT`
      amount columns filled by `CAST(... AS TEXT)`, the original dropped, the copy
      renamed, indexes recreated); a fresh chain's schema equals the models'. The
      models map the columns through `ExactInteger`, which binds and reads a
      Python `int` and refuses anything else (unit, `tests/unit/test_models.py`).
      Library integration: the authority's `test_migrations.py` and the
      API-credits service's `TestTheExactAmounts` (from the v0.3.0 floor's DDL,
      brought to the migration before by id) carry a key at 2^63 − 1, a grant and
      pinned charge at 2^53 + 1, an adjustment of −7 and a consumption unchanged,
      then store 10^20 + 1. The service's schema baseline was rewritten from a
      fresh chain, and the replay-table, floor-adoption and restart cases moved
      with it.
- [x] 10.2 Issuance, top-up and `adjust` refuse a resulting balance beyond the uint256
      domain, naming it; consume and verify compute exactly; every response writes
      values through section 8's rule (D3, D8). Verify with
      `domains/api/authority/tests/integration/test_keys_service.py` ("An
      eighteen-decimal purchase is issued and consumed", "A balance would leave the
      uint256 domain") and, through the typed client,
      `domains/apicredits/service/tests/integration/test_compat_baseline.py`: the
      recorded baseline responses byte-identical ("A released storefront reads an
      issuance result", "A released middleware consumes" with an integer `amount`),
      and the delivered result a released API-credits buyer reads unchanged for
      values within range (design.md, "Notes for planning").

      Done: issuance and top-up compute the resulting balance before the quota is
      committed, and they and `adjust` refuse one beyond 2^256 − 1 with a
      `ValueError` naming the bound (the issue route 422, adjust 409). Every
      `AuthorityRouteService` answer, refusals and the untyped lists included,
      passes through `canonical_amounts`. Library integration
      (`test_keys_service.py`): a balance past 2^63 consumed exactly and answered
      as text; "A balance would leave the uint256 domain" refused with nothing
      changed, 2^256 − 1 admitted. "An eighteen-decimal purchase is issued and
      consumed" (10^20) was handed to section 11, the quota's `INTEGER` units
      holding at most 2^63 − 1. Unit (`test_route_services.py`). Application
      integration (new `test_released_readers.py`): the released-reader scenarios
      are shown at the within-range wire their readers parse, JSON integers; no
      released reader runs here. `test_compat_baseline.py` passes unchanged.
- [x] 10.3 Verification point: `make -C domains/api test`, `make -C domains/apicredits
      test` and `make -C domains/inference test` for the two service roots (library
      and application integration). End-to-end: `e2e_credits_deal`,
      `e2e_credits_payment_deal` and `e2e_inference_deal` against the migrated
      authority.

      Done: the authority 294, `make -C domains/api test` 127, and `make -C
      domains/apicredits test` and `make -C domains/inference test` whole passed.
      `arkhai-api-authority` takes 0.5.0, the API-credits service root 0.11.0 and
      the inference service root 0.3.0, each raising its floors on the authority,
      contracts, vocabulary, gate and client. End-to-end not run here; each lane
      starts on a fresh database, so the chain tests alone prove a release
      database's rewrite.

Notes (section 10): host checks as section 1's notes record; `check-packaging` and
`make check-repository` passed. Outside the plan:
`docs/development/DEPLOYMENT_AND_CONFIG.md`'s "Migrations at startup" names the
chain's new end, describes the rebuild and places the replay table just before it;
D10's rationale is closeout's to promote to the api-family architecture companion.
Two fresh-context checks' findings were fixed. Declined: merging the authority's and
the service's migration cases (the authority ships no floor; each service root holds
one); moving `ExactInteger`'s round trip out of unit tests; and declaring an
exception against `persistence.md`'s "Schema changes", which D10 settled.

## 11. The authority's quota: credits held as a ledger dimension

Handoff from section 10: "An eighteen-decimal purchase is issued and consumed"
(issue 10^20, consume 10^16, the balance `"99990000000000000000"`) is this
section's to prove, in `test_keys_service.py` over a resource declaring more than
2^63 − 1 credits, once the quota holds credits as a dimension: the site ledger's
`INTEGER` mirrors refused it before. What 11.1 reads, found while section 10's
check ran: v0.3.0's API-credit service composed the ledger with its default
`units` mirror and claimed `{"units": quantity}`, its storefront's seed
registered `capacity={"units": total_units}`, and the v0.3.0 ledger refuses a
declaration naming no dimension and writes `dimensions` on every reservation;
11.1 still owes its migration-chain case.

Delivers the credits-as-dimension quota composition (D10, 03 F6); implements api-family
scenarios "A purchase beyond 2^63 reserves quota" and "A released authority's quota
rows are read". Touches `domains/api/authority/src/arkhai_api_authority/routes.py` and
`keys_service.py`, and
`domains/api/selling-arkhai-payments/src/arkhai_api_selling_arkhai_payments/stage.py`.

- [x] 11.1 Prove, before any code changes, that every quota bucket a released
      authority holds carries `capacity` and every reservation `dimensions`: read the
      floor's DDL (`v0_3_0_floor/ddl.sql`) and the ledger the release shipped
      (`git show marketplace-v0.4.0:kit/site/src/market_site/ledger.py`), and prove
      it with a migration-chain case from the released API-credits schema whose
      quota rows were written by the released service's reserve path (design.md,
      "Notes for planning"). Record the evidence in this task's note. If a released row can lack them,
      stop: the backfill the design review weighed is a design decision, and the
      change returns to design.

      Done, before any code changed: no released row lacks them. The floor's DDL
      declares `capacity_buckets.capacity JSON NOT NULL`; every release's ledger
      (`marketplace-v0.2.0` through `marketplace-v0.4.0`) writes `dimensions` on
      every reservation, and no released migration nulls it; v0.3.0's storefront
      seed declared `capacity={"units": total_units}`, and its service claimed
      `{"units": quantity}` under the default `units` mirror. Library integration:
      the API-credits service's `test_migrations.py`, `TestTheReleasedQuotaRows`.
      Found beside it and recorded as unowned in `openspec/changes/README.md`: a
      0.2 release's ledger keyed an API-credit reservation `gpu_count`, uncharged
      since 0.3.0 (the mirror's rename changes nothing for it); and the ledger's
      28-digit `Decimal` rounding, since fixed (38 F1, section 11's notes).
- [x] 11.2 The authority's quota composition names a mirror dimension it never
      declares, so its buckets carry no `total_units` and its reservations no mirrored
      units; the authority and the Arkhai-payments stage's purchase-time hold claim and
      read credits through `dimensions` and `capacity`; `kit/site`'s schema is
      unchanged (D10; 38 F1's fix later made its arithmetic exact).
      Verify with `domains/api/authority/tests/integration/test_routes.py` and
      `test_keys_service.py` ("A purchase beyond 2^63 reserves quota"), a case over a
      database built as 11.1 built it ("A released authority's quota rows are read"),
      and `domains/api/selling-arkhai-payments/tests/` for the hold.

      Implemented, then checked as it stood after design settled the return
      (section 11's notes). The vocabulary names the credit dimension once,
      `arkhai_api.purchase.CREDIT_DIMENSION` (`units`). `RouteLedger` composes the
      site ledger with the mirror `unmirrored`, which nothing declares or claims
      (a caller's own `mirror_dimension` is refused); its `register_resource`
      counts a legacy scalar `total_units` as credits and refuses one disagreeing
      with its `capacity`. `KeysService._commit_quota` and the Arkhai-payments
      stage's hold claim `{"dimensions": {units: quantity}}`. The selling
      library's quota guard, listing-source check, `QuotaCapacity.availability`
      (which both storefront containers give the derivation), capacity-event
      reconciler and failure-policy reopen read a snapshot row's `available`.
      Left, recorded as unowned in `openspec/changes/README.md`: the
      `most_available` placement ranks sites by `available_units`. Library
      integration: the authority's `test_keys_service.py` ("An eighteen-decimal
      purchase is issued and consumed", section 10's handoff; "A purchase beyond
      2^63 reserves quota") and `test_routes.py`; the API-credits service's
      `TestTheReleasedQuotaRows`. Unit: `test_stage.py`, `test_capacity.py`,
      `test_failure_policy.py`. `arkhai-api-selling-arkhai-payments`
      takes 0.1.1; it and the selling library raise `arkhai-api>=0.4.0`; the
      API-credits storefront raises `arkhai-api-selling>=0.9.0` and
      `arkhai-api-selling-arkhai-payments>=0.1.1`.
- [x] 11.4 (Added after design review 28; D10, "The released API-credits storefront
      is owed none of these readers".) Pin what the authority does not do for the
      released scalar readers. In `domains/api/authority/tests/integration/test_routes.py`
      (library integration, a real `RouteLedger`):
      - a credit resource's snapshot row carries `available` and no
        `available_units`;
      - a claim naming `units` and no `dimensions` reserves nothing on a credit
        resource.

      No compatibility path is added. The released storefront's requests are
      refused at admission, as the handbook's "Upgrading an API-credit pair to
      routes" says.

      Done: `test_routes.py` `TestTheScalarReadings` (library integration, the
      real `RouteLedger`): a route's snapshot row carries `capacity` and
      `available` and no `available_units`, and a `units`-only claim reserves
      nothing; both fail at 11.1's commit (`b98c04994`). Added from the
      fresh-context check: `test_keys_service.py` "a hold of other credits
      conflicts with the purchase" (refused `fulfillment_conflict`), a guard that
      passes at 11.1's commit too. The unreachable `bool` guards in
      `_held_credits` and `capacity.available_credits` were removed.
- [x] 11.3 Verification point: `make -C domains/api test` and `make -C
      domains/apicredits test`. End-to-end: `e2e_credits_deal` and
      `e2e_credits_payment_deal` (quota reserved and released per purchase).

      Done, after design settled the return, on a rebuilt wheelhouse: the
      vocabulary 127, the authority 303, selling 387 and selling-arkhai-payments
      10 passed; `make -C domains/apicredits test` and `make -C domains/inference
      test` passed whole. End-to-end not run here: the lanes exercise the
      composition but assert nothing on the quota (a failed purchase-time hold is
      logged and the issuance reserves afresh), so the library-integration cases
      are the quota's evidence.

Notes (section 11): renaming the mirror reached beyond the plan's three files: every
`available_units` reader serving the API-family storefronts reads nothing for a
credit resource. The owner, through the orchestrating session, took the wider scope
(option A) that 11.2 records, the storefront readers recorded in D10 as a
consequence, not a new decision; it needed no further version bump.

During 11.2's check the change returned to design: the `marketplace-v0.4.0`
API-credits storefront reads only `available_units` and claims a bare `units`, so it
could not sell against the new authority. Settled by design (28 F1; D10, "The
released API-credits storefront is owed none of these readers"): the direction at
workflow log seq 50 to serve it from the authority's ledger is withdrawn, as every
authority refuses its v2-signed requests at admission. The resolution adds no code;
11.4 pins the behaviour, and 11.2 and 11.3 were checked as they stood. The
`most_available` row in `openspec/changes/README.md` stays unowned. Host checks as
section 1's notes record. Declined from the fresh-context check:
`register_resource`'s legacy-scalar reading (D10 settles it), moving the
`mirror_dimension` refusal out of the route cases, and replacing `test_stage.py`'s
hand-written runtime double.

Notes (section 11, the triage of implementation review 38), both outside the plan,
D10 recording each:
- 38 F1: `kit/site` computes dimension sums, differences and the projection
  digest's normalization in `market_site.exact`'s context, trapping `Inexact`,
  where the default 28-digit context rounded a quota past 10^28; the unowned row is
  retired. Library integration: `kit/site`'s `test_ledger.py`, the authority's
  `test_keys_service.py` "a quota past 28 digits is left exactly"; unit:
  `test_projections.py`.
- 38 F2: the issuance and the purchase-time hold build their claim through
  `arkhai_api.purchase.credit_claim`, which the authority's "a purchase beyond 2^63
  reserves quota" uses too. Unit: `domains/api/tests/unit/test_purchase.py` and
  `test_stage.py`.

Notes (section 11, the triage of pre-closeout review 44, against `0680e455d`), on the
owner's decision (alternative (a)), D10 recording it:
- 44 F1 (blocking): 38 F1's guard counted coefficient digits, so `1e-90` was
  admitted and its hold broke every later snapshot. `market_site.exact.carried`
  now bounds every amount by the places its digits occupy (an integer part of at
  most 78 digits, at most 18 fractional digits), called by `_to_decimal`,
  `_to_decimal_nonneg`, `_requested_units` and `_declared_amount`, refusing with
  nothing written; the context is 100 digits; both reserve paths compute what they
  leave (`_available_after`) before writing. Library integration: `kit/site`'s
  `test_ledger.py`, over `2**300`, `1E+79`, `1e-90`, `1E-19`, the bound's edges and
  a patched-off bound; unit: `test_declarations.py`. Left as it is: a declared
  `Decimal` within the bound whose float at rest is beyond it (only an in-process
  caller can pass one) is refused when read back, before `register_resource`
  commits.

Correction: 38 F1 and 44 F1 recorded `arkhai-kit-site` 0.15.1; review 49's triage
(49 F2, section 14's notes) made it 0.16.0, still the change's one bump.

## 12. The gate ports carry values exactly

Delivers exact TypeScript and Rust ports (D11); implements api-family scenario "A gate
port reads a balance beyond 2^53". Touches `domains/api/gate-ports/typescript/src/`,
`domains/api/gate-ports/rust/src/` and `domains/api/gate-ports/conformance/session.json`.

- [x] 12.1 The TypeScript port carries balances and amounts as `bigint`, parsing a
      response's integer or text without `Number`; the Rust port uses an exact
      unsigned type with no `i64` or `f64` path; both refuse a value they cannot carry
      and send amounts by section 8's rule; the conformance session carries a balance
      beyond 2^53 (`"9007199254740993"`). Verify with `make -C domains/api
      test-middleware` (the ports' own suites over the shared session) and the Python
      gate's `domains/api/gate/tests/test_conformance.py`.

      Done. TypeScript: the client's results, `ConsumeItem`,
      `TokensApi.consume`, the gate's estimate and `GateConfig`'s amounts are
      `bigint`, parsed through a `JSON.parse` reviver reading each integer from
      its source digits (Node ≥ 22.6, the package's `engines`). Rust: the same
      fields are `u128`, with no `f64` path; a value beyond 2^128 − 1 is refused,
      as its README says. Both read a JSON integer or 1–78 digit text, refuse
      anything else as unreadable, and send amounts by section 8's rule. Outside
      the plan, both ports' flush requeues an item reported `batch_unavailable`,
      or left out of the answer, under its own idempotency key, as the Python
      gate's `_settle_batch` does (before, a fresh key could debit twice, and an
      omitted item was never billed). Unit: TypeScript 31 (`test/client.test.ts`,
      `test/gate.test.ts`); Rust 16 and the adapter's 2 (no Rust test drives
      `TokensClient`'s request mapping). `test-before` runs pytest only; at the
      base neither port typechecks or compiles. The conformance session's
      `ak_large` passes in all three languages, but synchronously it shows only
      that each client accepts the text form; the ports' unit tests carry the
      exactness (`conformance/README.md`). The TypeScript package and the Rust
      crate take 0.2.0, which `make check-version-bumps` does not hold. Declined
      from the fresh-context checks and recorded as unowned in
      `openspec/changes/README.md`: the ports answer an unusable authority as a
      refusal of the key where the Python gate answers 503 `credits_unavailable`;
      and the conformance session pins neither exact holding nor the amounts'
      wire forms (a redesign of the trace).
- [x] 12.2 Verification point: `make -C domains/api test-middleware` and `make -C
      domains/api test`. End-to-end: none; no lane runs a port.

      Done: `make -C domains/api test-middleware` (TypeScript 31 passed; Rust
      16 unit, 2 adapter, 1 conformance passed) and `make -C domains/api test`
      (127 passed). End-to-end: none, confirmed; no lane runs either port.

Notes (section 12, handoff): the Python gate's `_settle_batch` stays the reference
for the ports' flush.

## 13. Core buyer scaling is exact

Delivers exact scaling of per-unit prices by a quantity (D11); implements api-family
scenario "A buyer scales a price by a large quantity" at its core half. Touches
`core/buyer/src/core_buyer/negotiation_client.py`.

- [x] 13.1 `scaled_base_units` and the negotiation request's `unit_count` scale an
      integer quantity exactly, by integer or exact rational arithmetic rather than a
      default-context `Decimal` or a float; a fractional `unit_count` a compute caller
      passes keeps its present result, and a resume state that recorded one reads as
      before. Verify with unit cases in `core/buyer/tests/unit/` (a 10^20 quantity at
      one base unit per credit scales to exactly 10^20; a VM fractional count is
      unchanged).

      Done. `scaled_base_units` and `display_to_base_units` (the same 28-digit
      rounding, fixed outside the task's letter) compute on exact rationals read
      by one helper, `exact_amount` (`Fraction(Decimal(str(value)))`), refusing a
      non-integral or negative product or a non-finite value (infinity, which
      escaped as `OverflowError` before, included). The VM buyer's `_exact_price`
      now imports `exact_amount`, so the core buyer takes 0.12.0 (it was 0.11.1
      in this change) and the VM buyer's floor rises to it. `unit_count` is passed
      to `scaled_base_units` and echoed unchanged; a resume reads the prior
      totals (read from the code; no test drives a resume or the negotiation
      request, which has no transport seam). Unit
      (`core/buyer/tests/unit/test_uint256_wire_amounts.py`,
      `TestScalingIsExactAtAnyMagnitude`): the 30-digit, NaN and infinity cases
      fail at the round's base, while 10^20 fits 28 digits and pins the scenario.
      `make -C domains/vms/buyer test` 349 and `make -C domains/vms/storefront
      test` passed.
- [x] 13.2 Verification point: `make -C core test`. End-to-end: the VM lane's buyer
      scenarios (`e2e-tests/tests/e2e/roles/scenarios/vms/test_buy_oneshot_buyer_cli.py`),
      which scale per-unit prices and must be unchanged.

      Done: `make -C core test` whole (core buyer 366). End-to-end not run here;
      the VM lane's prices scale through `display_to_base_units`, which the unit
      cases cover.

Notes (section 13, handoff): the fresh-context check found a first version,
`Fraction(str(value))`, accepting rational text (`3/2`); both buyers now share
`exact_amount`. Callers pass prices as floats or base-unit integers and counts as
floats, ints or None, never text.

## 14. The api-family buyer passes exact quantities, and an inference deal beyond 2^53

Delivers the family buyer's exact quantities and the acceptance boundary's
end-to-end evidence (D11, D17); implements api-family "A buyer scales a price by a
large quantity" and inference "Buyer purchases a balance of an eighteen-decimal
token", "A balance beyond the JSON-safe range is issued" and "A request rate beyond
the JSON-safe range is configured". Touches `domains/api/buying/src/arkhai_api_buying/`
(`buy.py`, `negotiate.py`), `domains/api/buying-alkahest/src/arkhai_api_buying_alkahest/stage.py`,
the inference lane's storefront configuration and `e2e_inference_deal`.

- [x] 14.1 The buying library and its Alkahest stage pass the quantity as an integer,
      never through `float`, and resume states read as before. Verify with
      `domains/api/buying/tests/unit/` and `domains/api/buying-alkahest/tests/unit/`
      cases ("A buyer scales a price by a large quantity").

      Done. `buy` and `negotiate` pass `int(quantity)`, a resumed run's
      per-credit bounds scale through core's `scaled_base_units`, and the Alkahest
      stage gives its settle hook `int(run.quantity)`; resumes read as before
      (`test_payment_cli_resume_uses_recorded_selection_without_fresh_admission`
      unchanged). No case drives a resume beyond 2^53 or `buy`'s `int(quantity)`
      alone. Application integration:
      `domains/apicredits/buyer/tests/test_negotiate_cli.py` "a quantity beyond
      2^53 opens at its exact amount" (10^20 + 1; the commands are closures only a
      domain's buyer composes). Unit:
      `domains/api/buying-alkahest/tests/unit/test_buy_session.py` "settlement
      scales by the quantity as an integer". Both fail at the round's base (with
      `TEST_BEFORE_DIST=dist-domains`). No further bump.
- [x] 14.2 The inference lane prices a request beyond 2^53 base units (a request rate
      of `10000000000000000` in `storefront.inference.lane.toml`) and
      `e2e_inference_deal` buys a quantity beyond 2^53, asserting the delivered
      balance and each charge exactly. First confirm the lane's buyer holds enough of
      the lane token (`dev-env`); if it cannot, record why in this task's note and
      prove the purchase at application integration in
      `domains/inference/storefront/tests/integration/test_materialization_delivery.py`
      instead (D17).

      Done, end to end; the fallback was not needed. The lane's buyer is funded
      1,000 × 10^18 base units (`dev-env/generate_state.py`, `FUNDING`). The lane's
      `stub-instruct` offer charges `10000000000000000` a request and its route's
      quota in `routes.inference.lane.yaml` is 10^18; the full stack keeps 10^8 and
      a request rate of 1, and `test_domain_stack_configuration.py` and
      `e2e-tests/tests/unit/test_lane_time_profiles.py` hold the lane to the stack
      but for those (58 passed). `e2e_inference_deal` buys 4 × 10^16 + 1 credits,
      asserts the balance and the 10^16 charge exactly, four requests then a 402,
      and a top-up to 3 × 10^16 + 1; the odd balances, which a double cannot
      hold, are the exactness evidence. Not run here (the lane's Compose project
      and ports are shared on this host); it collects. `TESTING.md` says what it
      asserts.
- [x] 14.3 Verification point: `make -C domains/api test`, `make -C
      domains/inference test`. End-to-end: `e2e_inference_deal` (an 18-decimal-token
      purchase and charges beyond 2^53, settled through Alkahest), `e2e_credits_deal`
      and `e2e_credits_payment_deal`.

      Done, on a rebuilt wheelhouse: `make -C domains/api test` 127,
      `domains/api/buying` 77, `domains/api/buying-alkahest` 36,
      `domains/apicredits/buyer` 76 and `make -C domains/inference test` whole
      passed; `make -C e2e-tests test-unit` passed but for the host's Linux-only
      `test_vm_guest_isolation.py` and the two lane-hold cases that collect it.
      End-to-end not run here.

Notes (section 14, handoff): only the lane sells beyond 2^53. The fresh-context
check's findings were fixed; declined: moving the negotiation case into
`domains/api/buying/tests/unit/` (no doubles there to drive the command) and a
settle-hook seam for the Alkahest stage (a refactor beyond this section). The
inference lane's first run is the first evidence that a deployed stack holds amounts
past 2^53; validation's local and pipeline lanes run it.

Notes (the triage of implementation review 38, against `33fe2c128`): 38 F1 and F2
are in section 11's notes, F3 in section 9's, and:
- 38 F4: the inference storefront raises `arkhai-api>=0.4.0` and
  `arkhai-api-client>=0.3.0`, and the API-credits storefront
  `arkhai-api-client>=0.3.0` (its test-only `arkhai-api` floor unchanged); both
  relocked.
- 38 F5: on the owner's word the `local` waiver's condition (workflow log seq 31)
  is restated as "touches domains/bare_metal only through dependency pins,
  versions and locks"; the bare-metal storefront (788) and buyer (88) suites
  pass at the fix's head.

Evidence: `kit/site` 482, the authority 304 and every dependent suite passed;
`test-before` at `33fe2c128` fails the new `kit/site`, authority and credit-claim
cases.

Notes (the triage of pre-closeout review 44, against `0680e455d`): 44 F1 is in
section 11's notes, and:
- 44 F2: a `site-capacity` delta modifies "Multidimensional capacity accounting" to
  state the bound, the exactness of integral amounts within it and the refusal
  with nothing written (two scenarios); the proposal and D10 name it, and 15.9
  gains its destination and merge.
- 44 F3: the restated `local` waiver holds at this fix; it was the orchestrating
  session's to append to the workflow log beside seq 31 before this fix's
  validation.

Evidence: `kit/site` 499 and its dependents' suites, the bare-metal storefront and
buyer included, passed; `test-before` at `0680e455d` fails `test_ledger.py` 11 and
`test_declarations.py` 4. `check-version-bumps` refused a second bump, so the fix
stayed in 0.15.1 (0.16.0 after 49 F2).

Notes (the triage of pre-closeout review 49, against `d16295e2c`):
- 49 F1: on the owner's word (relayed), a resource whose stored capacity or hold a
  released `kit/site` (0.14.0, 0.15.0) left beyond the bound is excluded from
  offering, scheduling, admission and settlement and logged
  (`_stored_beyond_bound`, `_log_capacity_beyond_bound`); the operator's view
  reports its stored capacity (`_stored_capacity`) with nothing available; a
  re-declaration, or releasing the hold, repairs it, and a deal held on it waits.
  D10, the `site-capacity` delta (two scenarios) and the proposal's Impact say so.
- 49 F2: `arkhai-kit-site` takes 0.16.0 in place of 0.15.1, still the change's one
  bump; the authority's and both API services' floors are `>=0.16.0`, and `make
  lock` relocked the fifteen projects naming it, two bare-metal ones within the
  `local` waiver's condition (seq 80).

Evidence: `kit/site` 504 and its dependents' suites passed; `test-before` at
`d16295e2c` fails `test_ledger.py` 5.

In each of the three rounds the fresh-context check's findings were fixed (one
declined in round 44, recorded in section 11's notes), and `change-workflow run
pre-commit` ended with the host's known failures only (section 1's notes), with
`openspec validate --strict` and `make check-repository` passing.

## 15. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts),
in that guidance's order. Closeout changes documentation only; a part needing a code
edit returns the change to implementation.

- [x] 15.1 **Comment hygiene.** `change-workflow check change-names
      price-api-family-options-in-shared-envelope`, `change-workflow check
      task-references price-api-family-options-in-shared-envelope`, and `make
      check-comment-hygiene`.
      Done: all three passed. The comments the change added (base `2524b0fbd` to
      `e854c6936`) were read for history wording and for naming a change, review or
      migration; none does. The "released" wording in tests and the ledger describes
      what a released version stored, the compatibility the code holds now.
- [x] 15.2 **Import placement.** Every import sections 1–14 (3a included) and their review rounds
      added is module-level, or its note records why not.
      Done: no function-local Python import was added; the only nested imports
      are the Rust test modules' `use super::*;`, which are module-level to `mod
      tests`.
- [x] 15.3 **Documentation compliance.** Re-check D1–D17 against the placement rules
      and the destinations 15.9 names; the deltas state current behaviour and record
      no decision history.
      Done: each decision's destination follows the placement tables
      (`openspec/README.md`, "Documentation placement"; `AGENTS.md`,
      "Documentation placement"): normative rules in the deltas, rationale in the
      companions, the term in `ARCHITECTURE.md`, the upgrade in the operator
      handbook, D13 and D15–D17 nowhere. The deltas state current behaviour; their
      "Reason"/"Migration" lines on removed requirements are the archive's form.
      The `DEPLOYMENT_AND_CONFIG.md`, `TESTING.md` and gate-port README edits the
      implementation made describe the current state. Every promoted text was
      written without wording relative to the change.
- [x] 15.4 **Narrative compression.** Shorten the notes of sections 1–14 (3a included) and their
      review rounds to what a later reader needs.
      Done: the notes of sections 1–14 shortened from 2,537 lines of file to
      1,429, keeping final behaviour, evidence, deferrals with where each is
      recorded, the owner's decisions and waivers, finding ids and destinations;
      the host limitation is stated once, in section 1's notes. Nothing needed to
      move into `design.md`: the alternatives and rationale dropped were D6's and
      D10's already. Two notes that read as open were closed against review 17:
      the served card's `additionalProperties: false` and the escrow `token`
      filters' removal were kept, and the `scripts/test_before.py` wheelhouse
      seeding is `build-test-before-environments`'.
- [x] 15.5 **Roadmap currency.** In `docs/development/ROADMAP.md`'s Goal 10, remove
      this change's gap row and absorb its result into the current state (usage rates
      in each option's price, no rate card, quantities and balances exact beyond 2^53),
      and rewrite the paragraph on a monetary `asking_rate` per million tokens to what
      the usage rates now make of it; name the update in the design-promotion record.
      Done: the gap row removed; the current state states usage rates in each
      option's price, no price on the card, the version-3 filter specification,
      the pinned selected option, and exactness beyond 2^53; the `asking_rate`
      paragraph now says a fiat option's rate is already monetary within its
      asset, and cross-asset comparison stays with the client; the completion test
      reads usage rates. Named in the design-promotion record.
- [x] 15.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, its notes rewritten; the
      unowned row for `rate_card.asset` that it owned is gone; the inference goal's
      graph lines unchanged, since dependents are released at archive cleanup;
      `change-workflow check index`; name the update in the design-promotion record.
      Done: the row `in closeout`, its notes rewritten to the validated result
      (validation 54 at `e854c6936`); the unowned `rate_card.asset` row was
      already gone, removed when the change was opened; the graph unchanged;
      `change-workflow check index` passed. Named in the design-promotion record.
- [x] 15.7 **Packaging.** `make check-packaging`, then `make check-architecture-change
      CHANGE=price-api-family-options-in-shared-envelope`; the change owns no
      architecture row. `make check-agent-skills` only if the change touched
      `.agents/`, `.claude/` or `.codex/`.
      Done: `change-workflow run pre-archive` ran both, passing at `e854c6936`:
      `make check-packaging` (locks, installs, build constraints, layers, scope,
      dependencies, kinds, release components, wall-clock reads all OK) and `make
      check-architecture-change`, which found no architecture row the change
      owns. The change touched none of `.agents/`, `.claude/`, `.codex/`, so
      `make check-agent-skills` did not run.
- [x] 15.8 **End-to-end pipeline.** Record the latest passing validation's pipeline
      run, with `e2e_inference_deal`, `e2e_credits_deal` and `e2e_credits_payment_deal`
      as the scenarios that exercise the change, and the VM buyer scenario of 13.2.
      Done: validation 54 passed at `e854c6936`, the pre-closeout commit the
      closeout commit carries, closeout changing no code: pipeline run
      49357317817 concluded success — e2e-inference `e2e_inference_deal` 1 passed
      (an eighteen-decimal purchase and charges beyond 2^53, tasks 5.3, 14.3),
      e2e-apicredits `e2e_credits_deal` and `e2e_credits_payment_deal` 4 passed
      (the api-family buyer and signed consumes), e2e-vm 1258 passed, among them
      13.2's buyer scenarios (`test_buy_oneshot_buyer_cli.py`, exact core buyer
      scaling) and 14.2's lane scenario, and e2e-bare-metal and the native
      Ansible gate succeeded. Helm passed (14 scenarios); the local kind was
      waived by the owner (workflow log seq 80), its condition holding; CI was
      not owed. No section owes an observation to validation.
- [x] 15.9 **Promotion.** Write, and complete the design-promotion record in
      `design.md` for each of D1–D17:
      - `docs/development/ARCHITECTURE.md`, "Shared vocabulary and identities" ›
        "Terms": the **Rate card** row gives way to a **Usage rate** row (D1, D2), and
        the **Configured offer** row states settlement clauses carrying usage rates
        (D6).
      - `openspec/specs/inference/architecture.md`: "One pricing layer" (why usage
        rates sit in `price.usage`, not `price.rates` or a card; base units with
        fractions; each option self-contained — D1, D2, D5), its "The rate card at
        issuance" retitled "The price at issuance" (D14), "Comparing prices" (D12),
        "Usage, charge, and evidence" (one ceiling — D7), "Role composition over the
        family kit" (offers by clause, no compiled escrow — D6), and "Current limits"
        (the one-cent and second-asset limits removed; a finer asset for finer charges
        — D4).
      - `openspec/specs/api-family/architecture.md`: "The accepted listing and the
        issuance projection" (the delivery's selected option, optional for a released
        storefront's evidence and refused when missing under `pins_selected_option` —
        D14, 17 F2), "Service roots and
        the capacity profile" (exact `TEXT` storage, the one-step rebuild's contract,
        credits as a quota dimension — D3, D10), "Mechanism stages" (an options-only listing bought
        through the Alkahest packages' view, its gate, the two `negotiation_listing`
        hooks, the Agreement's matched option and the unbuyable pairs, with the
        rejected alternatives — D6), "The gate" (exact readers and ports,
        one canonical rule — D8, D9, D11) and "The gateway" (per-key charge — D14).
      - `openspec/specs/settlement-configuration/configuration.md`, "Settlement
        consumer configuration and cutover": a publication clause's `usage` (D6).
      - `openspec/specs/cli-query-language/architecture.md`, "Publication uses the
        same clause carrier": a clause's `usage.<per>=<value>` term (D6; 17 F7).
      - `openspec/specs/api-family/architecture.md`, "Negotiation, publication, and
        lifecycle" › "Escrow handling": the drop of the escrow wires a clause compiles,
        and their demands, under `escrow_mechanism=None` (D6; 17 F7).
      - `openspec/specs/inference/architecture.md`, "Verification seams": the gateway's
        hook receives the key's accepted terms and no current rate card (D14; 17 F7).
      - `docs/operator-handbook.md`, a new "The authority's exact-amount migration"
        under "Upgrading an API-credit pair to routes": the upgrade rebuilds the
        authority's amount columns and takes the backup the migrations require (D10).
      - `openspec/specs/site-capacity/architecture.md`, "Private accounting": the
        ledger's exact decimal context, and why an amount is bounded by the places
        its digits occupy rather than by its count of digits (D10; 44 F1, F2).
      - The spec deltas merge by the archive (15.12) into
        `openspec/specs/{inference,api-family,negotiation-protocol,deal-lifecycle,settlement-configuration,test-compatibility,site-capacity}/spec.md`;
        after it, reword the `inference` Purpose's "rate card" and the api-family
        scenario title "Metering reads the accepted card" to the accepted terms, which
        no delta can rename.
      - D13, D15, D16 and D17 have no permanent destination, as the proposal records.
      None of the touched capabilities has an `index.md`; `make check-spec-index
      CHANGE=price-api-family-options-in-shared-envelope`.
      Done: every destination above written, and the design-promotion record
      completed for D1–D17. Beyond the list: the inference companion's "Market
      shape", "One listing, one served model", "Identities and the admission
      authority" and the gateway paragraph of "Role composition over the family
      kit" no longer speak of a rate card; the api-family "The gateway" states an
      inference offering's absent default charge and current terms; the operator
      handbook's section also tells an operator how to repair a site resource
      stored beyond the ledger's bound (D10, 49 F1); the CLI and
      settlement-configuration texts were the two 17 F7 left for closeout. `make
      check-spec-index` passed.
- [x] 15.10 **Guidance placement.** The plan adds no guidance edit; confirm the
      change made none, or read each against the layer test and adjacency and
      record the reading; then `make check-guidance` and `change-workflow check
      guidance`.
      Done: the implementation edited no guidance file. Closeout's promotion added
      one paragraph to a capability guidance file,
      `openspec/specs/settlement-configuration/configuration.md` (a clause's
      `usage`): it pertains to that capability alone and sits beside its
      specification, as the layer test and adjacency place it. `make
      check-guidance` and `change-workflow check guidance` passed.
- [x] 15.11 **Documentation citations.** `make check-doc-citations
      CHANGE=price-api-family-options-in-shared-envelope` and `make check-citations
      CHANGE=price-api-family-options-in-shared-envelope`, every citation resolved;
      then `change-workflow openspec validate
      price-api-family-options-in-shared-envelope --strict`.
      Done: `make check-doc-citations` (10 documents) and `make check-citations`
      passed; the workflow's own citation check is disabled here
      (`defaults.citations`); `change-workflow openspec validate --strict` found
      the change valid. `change-workflow run pre-commit` on the promoted state passed
      every check but the skills check, which fails on the missing
      `.codex/skills/engineering-guidance-intake` link at this change's base, as
      section 1's notes record; the change touches no skill, and the gap is now an
      unowned row of `openspec/changes/README.md`.
- [x] 15.12 **Archival.** `change-workflow openspec archive
      price-api-family-options-in-shared-envelope -y`, merging the deltas; then read
      each permanent `spec.md` it touched against the shipped code and fix text behind
      it there.
      Done: archived to `openspec/changes/archive/2026-12-14-price-api-family-options-in-shared-envelope/`,
      the deltas merging (no `--skip-specs`: no permanent `spec.md` held them
      before): `api-family` +2 ~2, `deal-lifecycle` ~1, `inference` +2 ~10 −2,
      `negotiation-protocol` +1 ~2, `settlement-configuration` ~1, `site-capacity`
      ~1, `test-compatibility` ~1. Each changed requirement is one a delta names,
      once, as the delta states it, and no other requirement moved. Fixed after
      the merge: the `inference` Purpose prices through each option's usage rates;
      the api-family scenario "Metering reads the accepted terms"; and, read
      against `arkhai_api.amounts`, "Quantities and balances are exact beyond
      2^53" states an adjustment as a signed integer whose minus a reader admits,
      and states the within-range form as the JSON integer a released reader
      parses rather than relative to the requirement. The index row links the
      archive directory.

      Closeout review 56's fixes, on the owner's word:
      - 56 F1: the operator handbook's "The authority's exact-amount migration"
        says the log names the resource, not the hold, and that the operator
        re-declares the capacity or releases a hold against it beyond the bound;
        `_log_capacity_beyond_bound` names only `backing_resource_id`.
      - 56 F2: `domains/inference/storefront/tests/unit/test_materialization.py`'s
        module docstring names the accepted card and the option the key was sold
        under, as its source module's does, in place of a rate card. A docstring
        alone, outside the plan's sections.
      - Evidence: the unit suite `tests/unit/test_materialization.py` of
        `domains/inference/storefront` passed (4). `change-workflow run pre-commit`
        passed every check but the skills check, as 15.11 records; `make
        check-repository` closed "OK: every check of
        price-api-family-options-in-shared-envelope passed", and `openspec
        validate --specs --strict` 33 passed. A fresh-context check of the diff
        against `a16d7fe6f` found both edits true to the code (`ledger.py`'s log
        and `_stored_beyond_bound`, the ledger tests of both repairs, the
        materialization tests) and to `comments.md`, and the diff limited to the
        two files; it noted the handbook still gives no way to find the hold,
        which the log does not name, and nothing was changed for that.
