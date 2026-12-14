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
      Done: `UsageRate` and the `UsageRates` list type (each `per` once) in
      `market_core.schemas`; `SettlementPrice.usage` omitted from the dump when
      empty; a stated `null` list is refused, as no form writes one. `value` stays
      the stated text, not a parsed number, since the option ID hashes the text
      (negotiation-protocol, "Deterministic option identity"); a reader parses it
      with `Decimal(text)`, exact without a context. Unit
      (`test_settlement_options.py`): the released-option case pins `c4bffde9…` and
      the serialized price `_option()` produced under `marketplace-v0.4.0`'s
      identical `derive_settlement_option_id`; the deal-lifecycle case compares an
      option with settlement parameters and a lifecycle, with and without usage.
      Against the round's base the file fails at collection (it imports
      `UsageRate`).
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
      Done, no reader changed. Unit: `amount_rate_quote` and `compute_disclosure`
      (the buyer's has-rates check lives there) give identical results with and
      without a fractional usage list, and an option with usage and no rate slot
      shows "No scalar amount price" (`test_buyer_presentation.py`); the buyer's
      default refusals and ranking are unchanged (`test_buyer_terms.py`);
      Alkahest's rate reader, which `primary_rate_value` and proposal
      normalization share, reads the amount rate from an option with usage, model
      or wire form, and none from a usage-only price
      (`test_proposal_normalization.py`; normalization itself reads accepted-escrow
      entries, which never carry the price, so no case there can meet a usage
      list); contact exchange's rate reader returns no rates for a usage-priced
      option, which its compatibility and billing then refuse by its asset, as
      they refuse an asset-only one (`test_settlement_config.py`). The
      negotiation-protocol scenario "A selected option carries a fractional usage
      rate" is shown at the api family's seller reference amount
      (`domains/api/selling/tests/unit/test_pricing.py`: the selected option with a
      `"7.5"` usage rate is priced by its amount rate alone); no negotiation round
      runs with one in this section.
- [x] 1.3 Verification point: `core/tests/unit/test_settlement_options.py` and the four
      kit suites of 1.2 (unit); `make -C core test` and the kit packages' suites
      touched. End-to-end: `e2e_credits_deal` and `e2e_credits_payment_deal` exercise
      options without usage, which must serialize as before; no scenario yet
      publishes an option with usage (section 7 adds it to `e2e_inference_deal`).
      Done: `make -C core test` (201, 355, 265, 120 passed; `test-core` 203 after the
      review fixes); unit and library-integration suites of every kit whose pin or
      code moved: `kit/settlement-runtime` 324, `kit/alkahest` 467,
      `kit/contact-exchange` 148, `kit/policy` 97, `kit/arkhai-payments` 363,
      `kit/config` 273, `kit/negotiation-runtime` 63; `domains/api/selling` 373.
      End-to-end: the scenarios are as planned; none ran in this session, and
      validation's pipeline evidence stands for them.

Notes (section 1): bumping `arkhai-core` to 0.9.0 moves the exact pins
(`arkhai-core==…`) in `core/registry`, `core/registry-client`, `kit/policy`,
`kit/contact-exchange`, `kit/settlement-runtime`, `kit/alkahest` and
`kit/arkhai-payments`, and each pin move cascades a patch bump through the exact pins
on those packages (the precedent is the `arkhai-core` 0.8.0 bump). Section 1 sets
`kit/settlement-runtime` 0.10.0, `kit/alkahest` 0.15.0 and `kit/arkhai-payments`
0.11.0 at once, the minor bumps section 2's features take, so their dependents' pins
move only once; `arkhai-inference-storefront` took 0.2.1 from the cascade, and
section 6's incompatible configuration takes it to 0.3.0, one step from the base.
`kit/settlement-runtime`'s environment installs core from the wheelhouse, so a core
edit needs `make dist-core` before the kit's suite sees it.

On this macOS host `make validate-local` (the pre-commit's functional hook) stops at
`test-bare-metal-iac`, whose ledger tests read Linux's `/proc/self/fdinfo`; that
package has no dependencies and no file this change touches. `make -k test` past it
fails only where the host is not Linux or the failure predates the change:
`test-provisioning-iac` (`test_gpu_eligibility.py`, 9 failed), `test-e2e-unit`
(`test_vm_guest_isolation.py` collects `socket.AF_PACKET`), and
`test-release-tooling`'s `test_publish_matrix.py` (4 failed: `published-packages.md`
lists `arkhai-kit-site-client` where `arkhai-api-selling`, the API-credits and the
inference storefronts declare `arkhai-api-contracts`; the change moves only versions,
not dependency names). The pre-commit's skills check fails on the `engineering-guidance-intake` skill's
missing Codex link, as at planning. The relock also moves
`tomlkit` 0.15.2 to 0.15.3 in `provisioning/compute/uv.lock`; it is the repository's
`make lock` output, kept as the hook wrote it.

From review 17's triage (17 F8): `UsageRate`'s docstring no longer says one value
has one spelling; it says an exponent and a sign are refused as forms a float or a
negative value takes, and that the text is hashed as stated, so `"7.5"` and `"7.50"`
are one rate under two option IDs. The pattern is unchanged.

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
      Done: the clause's `usage` is core's `UsageRates` (each unit once), omitted
      from the clause's dump when empty, so a clause without usage serializes as
      before. The CLI-edge form is one `usage.<per>=<value>` term per rate
      (`mechanism=… asset=… rate=1/credit usage.million_prompt_tokens=7.5`), in
      the order stated. Unit (`test_publication_rates.py`): a clause with usage
      compiles identically from a mapping, its JSON dump, the clause itself, a TOML
      table and the DSL; a clause without usage dumps no key; a number, exponent,
      sign, non-canonical unit, a unit stated twice and a malformed DSL term are
      each refused naming the usage value or unit. `kit/settlement-runtime`: 332
      passed.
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
      when stated, as core omits an empty list; no escrow wire carries it. The
      Arkhai-payments builder passes the clause's usage to its `SettlementPrice`,
      and so does its recurring preset's `build` (outside the plan's list, but the
      same builder's other path, which would otherwise drop a clause's usage).
      Unit: Alkahest (`test_settlement_config.py`) — the option carries the usage,
      its ID equals core's derivation and survives `SettlementOption` validation,
      no escrow wire or settlement parameter carries usage; two clauses in one
      token with different usage give two IDs; a clause without usage has no
      `usage` key and core's ID. Arkhai-payments (`tests/test_settlement_config.py`)
      — a `USD/2` once option with a `"7.5"` rate carries the usage, its ID equals
      core's derivation, and different usage gives a different ID; a clause with
      `usage = []` builds the option a clause without it builds;
      `tests/test_presets.py` — the recurring preset's option carries the clause's
      usage under core's ID. That a clause without usage compiles to the ID it
      compiled to before rests on the builders' unchanged payload code for such a
      clause and core's derivation, which section 1 pins for one released option;
      no test pins a builder's pre-change ID. `kit/alkahest` 470,
      `kit/arkhai-payments` 366 passed. Against section 1's commit the new
      Alkahest cases fail at the shared builder helper, which passes `usage` to a
      clause model without it, so that run shows the field's absence, not a
      builder dropping it.
      Outside the plan: contact exchange, which publishes a rateless introduction,
      now refuses a clause stating usage rates, as it refuses one stating a rate,
      rather than publishing an option without them
      (`kit/contact-exchange/tests/unit/test_settlement_config.py`); and
      `kit/alkahest` declares `arkhai-kit-settlement-runtime>=0.10.0`, the first
      clause with `usage`.
- [x] 2.3 Verification point: the three kit suites of 2.1–2.2 (unit). End-to-end:
      `e2e_credits_deal` and `e2e_credits_payment_deal` publish clause-compiled
      options without usage, unchanged; section 7's `e2e_inference_deal` publishes
      one with usage.
      Done: the three suites above. End-to-end scenarios as planned; none ran here.

Notes (section 2): the Alkahest builder's tests patch its token resolver and escrow
address lookup at module level, as the existing cases there do; the builder offers
no injected seam for either. The CLI-edge `usage.<per>=<value>` term is described by
no document yet: `openspec/specs/cli-query-language/architecture.md` lists a clause's
common fields as mechanism, asset, rate and unit, and closeout's promotion (15.9)
names only `settlement-configuration/configuration.md` for the clause's `usage`.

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
      Done: with `escrow_mechanism=None`, `OfferSettlementTerms` empties the
      escrow wires the composition compiled before demands are derived, so no
      demand follows them. Unit (`test_listings.py`, a fake composition returning a
      wire beside each option): under `None` the option and no escrow or demand;
      under a named mechanism the option, the wire and its demand. Library
      integration through a real `build_selling_settlement_composition` with a stub
      mechanism whose builder returns an option and its escrow wire, the clause
      compiled by the settlement registry: placed in
      `tests/integration/test_settlement_composition.py`, beside that file's
      composition fixtures, not `test_publication.py`, which composes no settlement;
      the stub stands in for Alkahest, whose kit the selling library does not
      depend on. Against section 2's commit the unit case under `None` fails.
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
      Done: `Delivery.settlement_option` is a `SettlementOption`, so a recorded
      option is validated against its ID when read; `settlement_evidence` records
      the Agreement's option. `IssuanceProjection` is a protocol taking the
      listing resource and the option, optional and positional;
      `issuance_subject` passes the delivery's option where a delivery issues
      (`delivery`, `prepare_issuance_request`, `fulfill`) and none
      elsewhere; `carryover.py` and `negotiation.py` pass `None`. The API-credits
      projection and, outside the plan's list here, the inference storefront's
      (section 6 makes it read the option) accept and ignore it, as do the
      projections of the selling, selling-alkahest and selling-arkhai-payments
      test bundles, since the library now calls every projection with two
      arguments. Unit (`test_issuance.py`): the delivery carries the Agreement's
      option; evidence without the field parses and issues; the projection
      receives the option through `prepare_issuance_request` and `fulfill`, `None`
      from evidence without it, and `None` from `issuance_subject` called without
      one, the default the publication-time callers (`derivation.py`,
      `quota_listing.py`) rely on; no test drives `carryover.py` or
      `negotiation.py`, which pass `None` explicitly. The first three cases fail
      against section 2's commit. The API-credits `test_settlement_fulfillment.py`
      passes unchanged and `test_issuance_pins.py` passes with its pins unchanged.
- [x] 3.3 Verification point: the suites of 3.1–3.2 (unit and library integration)
      and `make -C domains/api test`. End-to-end: `e2e_credits_deal` and
      `e2e_credits_payment_deal` (API credits' publication and issuance unchanged);
      `e2e_inference_deal` exercises the seams once section 7 composes them.
      Done: `domains/api/selling` 381 passed (unit and library integration); every
      api-family target of `domains/Makefile` (`test-api` through
      `test-api-gateway`, the gate ports' Rust tests included), `test-apicredits`
      and `test-inference` pass. `make -C domains/api test` runs only the
      vocabulary package's 81 cases; the family's suites are the `test-api*`
      targets of `domains/Makefile`. `arkhai-api-selling` takes 0.9.0: a
      projection must accept the second argument. End-to-end as planned; none ran
      here.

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

      Done: `EscrowAcceptance.negotiation_listing(record)`, documented as
      optional; `build_negotiation_runtime` reads it once with `getattr` and
      resolves an opening and a continuation with its answer as `listing` and
      the stored record as `listing_record`. Unit (`test_negotiation_opening.py`),
      through the runtime with an `AsyncMock` store and the library's default
      seller chain, the escrow acceptance answering a view that lists an escrow
      the record carries only under its option, with a listing resource of its
      own: at an opening (`start`), the round hook receives the view, the
      round-zero normalizer receives the view's escrows, the shape guard passes
      the proposal for that escrow, the opening's reference amount is 6 (the
      view's rate of 2 × 3 credits), the escrow's `accept` is handed the record,
      the Agreement's `listing_hash` is the record's digest, and the accepted
      listing saved is the record's resource, not the view's; at a buyer's
      acceptance of a resumed thread (`continue_negotiation`), the library's
      `reference_amount` hook reads the view (the acceptance message's
      `our_price` is 6), `accept` is handed the view as `listing` and the record
      as `listing_record`, and `listing_hash` is the record's digest. An
      acceptance without the method has the round hook receive the record object
      itself. Against the round's base the two view cases fail, the opening
      refused `escrow_not_in_accepted_set`.
- [x] 3.5 Rewrite `OfferSettlementTerms`' docstring
      (`domains/api/selling/src/arkhai_api_selling/listings.py`). It still ends
      "the seller's selection matches options alone, so a buyer loses no choice",
      which round 1 proved false. The rewrite describes the drop under
      `escrow_mechanism=None` and that the escrow path reads the options' escrows
      through the escrow acceptance's `negotiation_listing` (D6, 09 F4).
      Done: the docstring describes the drop, and that a mechanism accepting a
      purchase only on the escrow path reads the options' escrows through its
      escrow acceptance's `negotiation_listing`, the listing the seller's
      policies negotiate against, the stored record unchanged; without it every
      escrow proposal against such a listing is refused.
- [x] 3.6 Verification point: `domains/api/selling` (unit and library
      integration) and the `test-api*` targets of `domains/Makefile`.
      `arkhai-api-selling` already took this change's bump (0.9.0). End-to-end:
      `e2e_credits_deal` and `e2e_credits_payment_deal`, whose escrow acceptance
      negotiates against the record as before; `e2e_inference_deal` once
      sections 3a, 6 and 7 compose the view.
      Done: `domains/api/selling` 384 passed (unit and library integration);
      `make -C domains test-api`, every `test-api*` package's suite and the
      gate ports' tests, passed after `make -C domains/api/selling build`
      rebuilt the library's wheel its dependents install. End-to-end scenarios
      as planned; none ran here.

Notes (section 3): reading evidence without `settlement_option` is for evidence a
store recorded before the field existed; from this section every delivery is
written with it. Whether that reading is a compatibility path owing a retirement
row in the release handbook, or permanent because settlement evidence is retained
and may still be issued from, the design does not say (D14 states only that the
field is optional); left for the round's review and triage. The selling library's
dropping of compiled escrows under `escrow_mechanism=None` is family-library
behaviour that closeout's promotion (15.9) names no destination for in
`openspec/specs/api-family/architecture.md` ("Escrow handling"); left for closeout.

From the return: the family's packages install `arkhai-api-selling` from the shared
wheel directory, so a selling edit needs `make -C domains/api/selling build` before
their suites see it. `EscrowAcceptance` declares `negotiation_listing` for its
contract but the library reads it with `getattr`, so an escrow acceptance without it
(API credits' until section 3a) still composes; nothing type-checks `domains/`. The
pre-commit's functional hook stops at `test-bare-metal-iac` on this macOS host and
its skills check fails on the `engineering-guidance-intake` link, both as section 1
records; every other check passed.

From review 17's triage (17 F2): `Delivery.settlement_option` stays optional, which
settles the open note above. `marketplace-v0.4.0`'s API-credits storefront stored its
evidence under `api_credits.settlement-evidence.v1`, schema version 1, with no
option, and today's storefront adopts that table, so requiring the field would refuse
released evidence. Reading that form is permanent current behaviour, not a
compatibility path owing a retirement row: the evidence is retained and read for its
purchase's life (status, re-drive), so no retiring release can be named (D14).
Instead `SellingContributions` gains `pins_selected_option`
(default unset), and `delivery()` refuses evidence naming no option where it is set,
before anything is issued. D14 and the api-family delta say so. Tests:
- Unit (`tests/unit/test_issuance.py`): a bundle with the flag set refuses evidence
  without an option at `delivery` and `prepare_issuance_request`. It fails at
  `9333b157a`, where the field does not exist.
- Unit (`domains/apicredits/storefront/tests/unit/test_issuance_pins.py`): the
  released shape, the delivery as marketplace-v0.4.0 wrote it, yields every
  recorded issuance pin byte for byte. It passes at `9333b157a` too, as a
  regression pin should.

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
      and `negotiation_listing` (the view), reading `accepted_escrows` and
      `settlement_options` as lists or stored JSON text. `AlkahestEscrowAcceptance`
      answers `negotiation_listing` with it, and `offer` and `accept` hand the kit
      the view of `acceptance.listing_record`. The shared fixture is
      `domains/api/tests/fixtures/alkahest/options_only_listing.json`: four options
      (two alkahest options on one escrow contract and token differing only in
      demand, a payments option, and an alkahest option on a second escrow
      contract), and the expected view of three escrows and two demands. Unit
      (`test_negotiation.py`): the view equals the fixture's; a stored listing and
      one without an `accepted_escrows` key read the same; a listing with accepted
      escrows is returned as the same object; the plan built from a proposal for
      option 1's escrow pays its recipient arbiter under option 1's demand
      (`obligation_data`'s arbiter and its encoded recipient).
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

      Done: `option_for_escrow(listing, proposal)` matches the authorized proposal
      against each alkahest option's accepted escrow with the kit's
      `require_accepted_escrow` and `authorized_release_condition`, refusing
      `escrow_option_ambiguous` for two matches and `escrow_not_in_accepted_set`
      for none; `accepted_escrow_artifacts` takes the stored record as
      `listing_record=` and, when the record publishes options only, records that
      option (`SettlementOption.model_validate`) and its `option_id` as the
      selection; otherwise the synthesized `{asset, rates: []}` option as before.
      The acceptance turns either refusal into `OfferUnfulfillableError`, raised
      before any artifact is returned; the unit cases assert the refusal, not a
      store.
      `unbuyable_option_pairs` names each pair `escrow_contract_shared` or
      `escrow_indistinguishable` (`UnbuyablePair`). Unit (`test_negotiation.py`):
      an inference option bought through its escrow (the Agreement's option is the
      listing's, usage rates included, the selection names its `option_id`, the
      record unchanged); the two options differing only in demand matched apart;
      an ambiguous twin refused; a proposal pairing one option's escrow with
      another option's demand refused `escrow_not_in_accepted_set`; with accepted
      escrows, the synthesized option; the pair helper over a shared contract, an
      indistinguishable pair, demands differing by recipient and by arbiter (the
      shape release models compiled from one clause take, not the models
      themselves), one token on two chains, and the fixture's options.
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

      Done: `BuyerStage.negotiation_listing(listing)`, documented as optional;
      `BuyerSettlementComposition.negotiation_listing` asks its escrow stage with
      `getattr`, reading the listing itself when the stage lacks it;
      `select_settlement_for_matches` takes `negotiation_listing=`, resolves the
      proposal with `selected_settlement_artifact` against that listing and keeps
      a copy of it, and the buy command passes the composition's. Unit
      (`test_buy_selection.py`), calling `select_settlement_for_matches` with a
      hook answering the fixture's view: the options-only listing is kept, its
      proposal resolving to option 3's escrow on its own contract, the kept
      listing carrying both demands; without the hook the same listing is
      skipped; a listing with accepted escrows selects and keeps as before. No
      test here runs the buy command, so its wiring of the composition's hook is
      exercised first by `e2e_inference_deal` once sections 6 and 7 compose it.
      `test_settlement_composition.py`: the escrow path reads the listing its
      escrow stage answers.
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

      Done: the buyer's `listing_view.negotiation_listing` is its own
      one-function copy, as D6 decides, rather than a kit function.
      `AlkahestBuyerStage` answers `negotiation_listing`, and its buy session's
      `propose`, `listing_record` and `listing_rows` read the view. Unit
      (`test_buy_session.py`, `test_listing_rows.py`): the buyer's view equals the
      fixture's, the expected view the seller's suite asserts too, so the two views
      are shown equal through the one fixture; a buy proposes option 3's escrow; the
      proposal for a selected option 1 settles under option 1's condition; the
      listing record names the options' release conditions; the listing rows show
      the options' escrows. Library integration (`test_resume.py`, "A buyer resumes
      an options-only purchase"): a buyer home whose Alkahest section names the
      development address book, the stage composed with a recording
      `create_escrow`, the kept listing taken from `select_settlement_for_matches`
      with the stage's hook; the release conditions the stage records for the kept
      listing (`listing_record`, set on the resumed deal by the test as a run sets
      it) name the option's demand, and the escrow the resume funds from them
      carries the `obligation_data` of the plan the seller's
      `accepted_escrow_artifacts_from_proposal` derives from the view.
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

      Done: the case serves the storefront's negotiation and listing routes over a
      migrated SQLite database, with the test signers, a listing seeded under its
      own id with fixed timestamps in API credits' published shape (its accepted
      escrow and the Alkahest option the kit's builder compiles from it under the
      escrow's release condition), and an `InjectedTime` fixed at
      2026-01-01T00:00:00Z that the canonical client signs at and the storefront
      accepts at; the buyer reads the listing with `get_listing` and opens at the
      listed 300 for three credits. The negotiation's identifier is the one value
      the runtime draws at random (the API-credits composition exposes no
      `id_factory`), so the pinned bytes hold `<negotiation_id>` in its place.
      The release-conditions record is `AlkahestBuyerStage().listing_record` of
      the published listing, pinned as sorted JSON; the storefront's dev group
      gains `arkhai-api-buying-alkahest>=0.3.0` for it. Recorded at 2524b0fbd from
      a clean `git archive` of it, every wheel built from it (`make dist`), since
      `test-before` seeds its wheelhouse from the checkout and the checkout's
      higher versions win over the rebuilt ones. Application integration: passes
      at this section's code, as recorded at the merge base.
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

      Done: `domains/api/selling-alkahest` 50 passed, `domains/api/buying` 74
      passed, `domains/api/buying-alkahest` 35 passed (unit and library
      integration), after rebuilding their wheels; `make -C domains/apicredits
      test` passed (storefront 300, service 158, buyer 74, sample app 13, domain
      27), its storefront installing the bumped wheels; `domains/inference/buyer`
      29 passed. Bumps: `arkhai-api-selling-alkahest` 0.4.0,
      `arkhai-api-buying` 0.5.0, `arkhai-api-buying-alkahest` 0.3.0 (a new
      protocol method and module, and the stage's `create_escrow` argument).
      Floors: `arkhai-api-selling-alkahest` needs `arkhai-api-selling>=0.9.0`
      (the `negotiation_listing` hook), `arkhai-api-buying-alkahest` needs
      `arkhai-api-buying>=0.5.0` and now declares `arkhai-core>=0.5.0`, which
      its view imports. Against the round's base: `test_settlement_composition.py`'s new case
      fails; `test_negotiation.py` and `test_buy_session.py` fail at collection on
      the new `listing_view` modules, and `test_buy_selection.py`,
      `test_listing_rows.py`'s new case and `test_resume.py` on the absent fixture,
      which shows less. End-to-end scenarios as planned; none ran here.

Notes (section 3a): the design says a proposal that is no option's escrow never
reaches acceptance, but the view lists every option's escrow and every option's
demand independently, so a proposal pairing option 3's escrow with option 2's
demand passes the kit's authorization while matching no option. `accept` refuses
it `escrow_not_in_accepted_set`, since it matches no option; the escrow
acceptance's `offer`, which authorizes the seller's offer at an amount, matches no
option and so does not refuse it. Left for the round's review: whether the seller
should refuse it at the opening's shape guard or in `offer`.

The buying library's selection keeps the kit's `selected_settlement_artifact`,
which answers the first accepted escrow on the proposal's chain and contract. For
two options differing only in demand the kept artifact is therefore the first
one's; the stage's proposal and the recorded release conditions still carry every
demand, and the seller matches by demand, so the purchase settles under the
option the buyer's condition names.

Outside the plan: `AlkahestBuyerStage` takes an injected `create_escrow`, the
seam the resume case funds through; the stage called the module function
directly. `scripts/test_before.py` seeds the earlier commit's wheelhouse from the
checkout's, so a package the change bumped installs the checkout's wheel even when
`TEST_BEFORE_DIST` rebuilds it from the earlier commit, and an internal
dependency's code cannot be tested there; the pins were recorded from a clean
extraction instead. Recorded here for the round's triage as deferred work; the
script is the repository's workflow tooling, outside this change.

Checks: the pre-commit's functional hook stops at `test-bare-metal-iac` on this
macOS host and its skills check fails on the `engineering-guidance-intake` link,
as before; every other check passed, the packaging check included once
`arkhai-api-buying-alkahest` declared `arkhai-core`. `make -C domains test-api`
passed. The fresh-context check's findings were taken: the undeclared import, the
two lower bounds, the pins test's wording and listing shape, the release-model
pair case, and the notes above. The shared fixture stays in
`domains/api/tests/fixtures/alkahest/`, where the plan places it, though only the
sibling packages read it.

From review 17's triage (17 F5): the seller still refuses a proposal pairing one
option's escrow with another option's release condition at `accept` alone, before
any Agreement. D6's sentence now says so, and no code changed.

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
      Done: the card has no `rate_card`, so `extra="forbid"` refuses one by name;
      `validate_listing_rates(options, escrows)` refuses any accepted escrow and
      holds each option's price alone (`validate_price`): its only rate the amount
      rate, one per credit, the prompt and completion usage rates stated, no unit
      outside the vocabulary. An option with a second obligation rate beside its
      amount rate is now refused too, outside the plan's list: it would fill a field
      the unit-rate rule does not bound, and it let a pinned price carry free text
      (below).
      `usage_rates(price)` reads every inference unit as an exact `Fraction`, an
      omitted one zero; `non_request_priced_rate` now takes a price and admits a
      whole request rate up to uint256 (the guard section 6 composes). Unit
      (`test_listing_models.py`, `test_pricing.py`, `test_request_priced.py`): the
      codec's half of each named scenario — "Two options in one asset carry
      different usage rates" from options built by hand (the clause-to-option half
      is section 2's builder tests and section 6's storefront), "Listing takes
      payment in a second asset" as each option's rates read in its own asset (the
      rate bound's half is the registry's, section 5) — plus "A USD price below a
      cent per million tokens", "A usage rate is malformed" (negative, exponent,
      JSON number, refused by core's model through the codec) and an 18-decimal
      usage rate that validates and canonicalizes; publishing it under the
      publisher's signature is the storefront's (sections 6 and 7).
      The escrow half of "Option or escrow advertises no amount rate, or two" is now
      "Listing offers an accepted escrow": no escrow is admitted at all.
- [x] 4.2 Derive a record's charge from the pinned price's usage rates as one exact
      ceiling over the whole sum on exact decimals, never through float or a
      fixed-precision context (D7, D4); usage evidence carries the pinned price in
      place of the card. Verify with unit cases in `domains/inference/tests/test_usage.py`
      ("Cached prompt tokens are priced at their own rate", "Streamed response is
      cancelled midway", "Fractional rates are rounded once", "Upstream fails to
      answer") and `domains/inference/tests/test_usage_evidence.py` (the evidence
      scenarios, with an eighteen-decimal price above 2^53 signing and verifying).
      Done: `derive_charge(record, price)` sums `Fraction`s and takes one
      `math.ceil`. Unit (`test_usage.py`): the four scenarios, and a rate 10^-41
      above a whole number that a 28-digit `Decimal` context would lose.
      `InferenceUsageEvidenceBodyV1` and `ExpectedInferenceUsageEvidenceV1` carry
      `price: SettlementPrice`, held to an inference option's price by
      `validate_price`, so its rate slots are fixed names and carry no free text;
      verification compares it as it compared the card (`test_usage_evidence.py`: a
      canary in a rate's `field` or `per`, or a second rate, refused; a price with
      another usage rate or asset refused at verification; an 18-decimal price at
      10^21 per million signs, decodes and verifies). The price's `asset` is free
      text as the card's was; bounding it is not in this section. Against section 3's
      commit `test_usage.py` fails 15 cases and `test_usage_evidence.py` 19.
- [x] 4.3 `accepted_terms` takes the selected option's `price` and the listing's
      attestation, and the materialization codec carries the accepted listing and the
      selected option, refusing a price other than that option's or a missing listing
      (D14). Verify with unit cases in `domains/inference/tests/test_label_and_terms.py`
      and the materialization cases in
      `domains/inference/tests/test_domain_conformance.py` ("Handoff carries a price
      other than the selected option's", "Handoff omits the accepted listing"), and the
      shared domain conformance harness passing.
      Done: `accepted_terms(card, option)` is `{"price", "attestation"}`.
      `InferenceMaterialization` requires `listing_resource` and `settlement_option`
      and holds the option to `validate_option`. A price other than the selected
      option's is refused by the option's identity, which covers its price. Not
      delivered: the delta's "that option MUST be one of the listing's" — the
      accepted listing the materialization carries is the model card, which holds no
      options, so an option with another price and a recomputed identity validates;
      the storefront builds the materialization from the option the Agreement
      selected (section 6). Whether the materialization carries the listing's
      options or the delta is amended is left for the round's review and triage. Unit
      (`test_label_and_terms.py`: two options give two sets of terms;
      `test_domain_conformance.py`: the harness with a priced listing, a repriced
      option refused, an option without its completion rate refused, no listing
      refused). Against section 3's commit `test_domain_conformance.py` fails 5.
- [x] 4.4 Verification point: `domains/inference/tests/` (unit) and `make -C
      domains/inference test` for the domain package. End-to-end: none until section
      7 composes the vocabulary into the storefront; `e2e_inference_deal` then covers
      it.
      Done: `make -C domains/inference test-domain`, the domain package's target,
      215 passed; the directory's `test` also runs the service, storefront, buyer and
      gateway suites, which sections 5–7 move to the new vocabulary. End-to-end as
      planned. `arkhai-inference-domain` takes 0.4.0 and raises its bound to
      `arkhai-core>=0.9.0`, the first core carrying `usage`.

Notes (section 4): the domain's dependents declare lower bounds
(`arkhai-inference-domain>=0.3.0`), and `make lock` upgrades every internal
package, so from this commit the storefront, gateway-service and buyer lock 0.4.0
and their suites fail until sections 5–7 adapt them; each of those sections raises
its project's bound to `>=0.4.0`. The inference service's
`tests/integration/test_canonical_client.py` writes a `rate_card` into opaque
grant terms the authority stores without reading; it passes unchanged and is left
for section 7's look at the terms the gateway reads. The request-rate guard admits
the uint256 domain as D7 says, but until section 8 the issuance digest still
refuses a charge beyond 2^53 − 1, so such a listing publishes and its issuance
fails at the digest within round 1.

From review 17's triage (17 F3): task 4.3's "Not delivered" is settled by amending
the delta. The materialization carries the option the accepted Agreement selected,
whose `option_id` binds its price. The scenario "Handoff carries a price other than
the selected option's" names an option whose usage rates differ from those its ID
was derived from, which is the case `test_domain_conformance.py` refuses.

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
      Done: `filter-spec.yaml` at version 3 with D12's three filters verbatim.
      The escrow `token` and `token_exclude` filters and the `accepted_escrows`
      description are removed too, outside D12's list: the delta's discovery
      requirement does not name them, and on a listing that carries no escrow
      (D6) they matched every listing whatever its asset. The served card is
      `additionalProperties: false`, its properties exactly the domain card's, so a
      card carrying a `rate_card` is refused without the shape describing one —
      broader than D12's "drops `rate_card`": a later optional card field needs
      the specification's edit before a registry admits it; for the review to
      confirm or narrow. Each option's `price.usage` is described as `{per,
      value}` entries with core's patterns; the units an option must state stay
      the codec's, though the shape could require them with `contains`. No registry code changed: `evaluate_all` already matches every
      `$.settlement_options[...]` criterion and `option_asset` within one option.
      Application integration through `RegistryClient` against the SQLite
      registry (`test_inference_spec.py`, 20 passed), every listing published with
      no escrow: every declared filter finds the published listing; "Buyer bounds a rate" (an option in the asset lacking
      the rate excluded, another asset's cheaper option not matched), "Buyer bounds a
      fractional rate" (`7.5` matches, `7.51` not), "The asset and the rate are met by
      different options", "Buyer bounds a rate without naming an asset" (400, naming
      `option_asset`), an 18-decimal
      rate bounded exactly, and a card with a `rate_card` refused at publication and
      the dry run. The suite's PostgreSQL variants skip with no
      `ARKHAI_TEST_POSTGRES_URL`, as the repository's gate arranges. Unit
      (`test_filter_spec.py`): the specification loads at `(3, 1)`, names none of
      the retired filters, its shape refuses a `rate_card` and a negative, exponent
      or numeric usage value, and every `on_missing: fail` path resolves on a
      complete listing; the test's JSONPath parser is now `jsonpath_ng.ext`, the
      registry's own, since the plain parser has no filter expressions. Against
      section 4's commit `test_inference_spec.py` fails 11. `make -C core/registry
      test`: 368 unit and 375 integration passed.
- [x] 5.2 The buyer plugin offers the option-asset filter and the two rate bounds,
      compiled from the served specification, and refuses an unpaired bound before
      sending. Verify with `domains/inference/buyer/tests/test_discovery_routing.py`
      and `test_listing_helpers.py` (unit), including "Buyer bounds a rate without
      naming an asset".
      Done: the plugin compiles its filters from the served specification, so
      version 3 gives it `option_asset`, `prompt_rate` and `completion_rate`; its code
      changed only where it read the card's `rate_card`: the "Per request" column and
      the "Rate asset" and "Request charge" details are gone, since the card states
      no price. Unit (`test_discovery_routing.py`, against the repository's
      specification file): each rate bound without `option_asset` refused before
      sending, the pair compiled, a filter version 3 does not declare
      (`prompt_credits`, `rate_card_asset`, `settlement_asset`, `token`) refused as
      unknown;
      `test_listing_helpers.py`: the card's columns and details. Against section 4's
      commit `test_discovery_routing.py` fails 5. `make -C domains/inference
      test-buyer`: 29 passed. `arkhai-inference-buyer` takes 0.2.0 and
      `arkhai-inference-domain>=0.4.0`.
- [x] 5.3 Verification point: the suites of 5.1–5.2. End-to-end: `e2e_inference_deal`
      discovers by model on the inference registry once section 7 publishes under
      version 3.
      Done: as 5.1 and 5.2. End-to-end as planned.

Notes (section 5): the buyer's `show` and list commands render the card through
the plugin and the options through the family (`Unit price`) and the Alkahest
stage (`Accepted escrows`), none of which shows an option's usage rates, so a
buyer now reads them only from the raw listing; a `listing_rows` row of the
inference stage rendering each option's usage rates would restore what the
removed column showed, and is left for the round's review to place. The
filter specification packaged in the registry image changes with no registry
version bump, as earlier changes to it took none.

From review 17's triage (17 F1): the family buying library's `listing show` adds a
"Usage rates (<option>)" row per option stating usage rates, each value as the
option states it and in its asset (`usage_rows`,
`domains/api/buying/src/arkhai_api_buying/listing.py`). API credits' options state
none, so its view is unchanged; the list view is unchanged. Unit
(`domains/api/buying/tests/unit/test_listing.py`, 3 cases): it fails at `9333b157a`,
where the helper does not exist.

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

      Done, as the work in progress left it (Notes, below): the container leaves
      `escrow_mechanism` unset and builds no offer escrow; both configurations
      state one `alkahest.v1` clause with `usage` and no `rate_card`, `token` or
      `chain`. The lane token, `0x9fe4…a6e0`, is the development chain's
      MockERC20, which the repository records as reporting 18 decimals
      (`e2e-tests/tests/e2e/roles/scenarios/vms/test_buy_oneshot_buyer_cli.py`),
      so `rate = "0.000000000000000001"` is one base unit per credit; confirmed
      from that record, not by a lane run. Unit: `test_contributions.py`,
      `test_model_card.py` pass. Application integration:
      `test_publish_reconcile.py` passes, the published option carrying its
      escrow's token and its demand paying the seller wallet, with no accepted
      escrow or top-level demand; the wallet case of `test_alkahest_wallet.py`
      reads the recipient under the published option's own escrow demand.
      `test_contributions.py` no longer asserts the derivation's private terms;
      the derivation's refusals (6.2) show the guard composed.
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

      Done: `unbuyable_refusal` names the first pair
      `arkhai_api_selling_alkahest.listing_view.unbuyable_option_pairs` finds
      (`settlement options <id> and <id>: <reason>`), and `RequestPricedTerms`
      refuses with it after the rate check; the storefront takes
      `arkhai-api-selling-alkahest>=0.4.0`. Unit (`test_option_guard.py`, 17):
      each pair refused naming both option IDs, through the guard and through
      the terms; one token on two chains, tokens on two escrow contracts and two
      release conditions pass the guard, and one token on two chains passes the
      terms. Application integration (`test_option_guard_refusal.py`,
      6), a derivation pass through the admin client: per-token, free and
      fractional request rates refused naming the rate; two tokens on one escrow
      contract and two clauses one proposal names refused `payload_unbuildable`,
      the error naming two option IDs and the pair's reason, nothing published; a request rate past 2^53
      publishes. The test cards gain a second token in the token cache. One token
      on two chains is shown at unit only: the suite configures one chain.
      Against `e04427a3b` the refusal file fails at collection on the second
      token, which shows less.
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
      demand, the listing's one option or the one it is handed. The storefront's
      negotiation and settlement suites pass against the published options-only
      listing once section 3a's view is installed. Application integration
      (`test_materialization_delivery.py`, through the typed client): "An
      inference option is bought through its escrow", the Agreement's settlement
      the listing's option with its usage rates, the stored listing carrying no
      accepted escrow or demand, and `listing_hash` the digest of the stored
      record as the seller encodes it; "A proposal names an escrow no option
      offers", the option's escrow at another contract refused
      `escrow_not_in_accepted_set`, the administrator's negotiation list for
      the listing empty. "One clause offers two
      release models" is not built: the inference storefront delivers only the
      recipient model (`container.py`, `alkahest_stage`), so it never offers two,
      and the scenario names a configuration this storefront refuses; options
      differing only in release condition are bought apart at unit in section 3a
      and pass the guard here (unit). Left for the round's review.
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

      Done: the projection and materialization as the work in progress left them;
      the evidence helper of the tests carries the selected option as a delivery
      does. The inference case of `issuance_pins.json` is regenerated with the
      selected option's price (a token, one base unit per credit, zero token
      rates, a request rate of 1) and no attestation, its keys sorted as the
      file's are; the API-credits cases are unchanged, every changed line lying
      in the inference case. Unit: `test_issuance_projection.py` (with "Two
      options of one listing are purchased": the projection given each of two
      options pins its own price and request rate) and `test_materialization.py`
      pass. The plan places "Two options of one listing are purchased" at
      application integration too; it is not built there, since a clause
      compiles only the default escrow kind and two buyable options on one
      listing need two chains, which the suite does not configure. The
      storefront's fulfillment, called directly over a migrated database from
      verified evidence as the suite's issuance tests are: the public result's
      materialization carries the option the evidence names; the issuance
      request pins the selected option. Application integration
      (`test_reprice_before_fulfillment.py`): after a reprice to 9 the grant pins
      the option accepted at 3 and the materialization carries it.
      The api-selling suites pass against `DeliveryContext.settlement_option`.
- [x] 6.5 Verification point: `make -C domains/inference/storefront test` (unit and
      application integration), `domains/api/tests/unit/test_issuance_pins.py`, and
      the `test-api*` targets of `domains/Makefile`. End-to-end:
      `e2e_inference_deal` (section 7 updates its assertions).

      Done: `make -C domains/inference/storefront test` 130 passed (unit and
      application integration); `domains/api/tests/unit/test_issuance_pins.py`
      27 passed; every `test-api*` suite passed. `make -C domains/inference test`
      runs the domain (215), service (62), storefront and buyer suites, and
      stops at the gateway service, which fails 19 on the retired rate card that
      section 7 replaces. End-to-end as planned; none ran here.

Notes (section 6): work in progress, no task checked; the section stops on a design
defect and proposes a return to design.

The defect: D6 holds that with `escrow_mechanism=None` "each option keeps its
demand under its own `settlement.accepted_escrow`, and the seller's selection
matches options alone, so nothing is lost". For Alkahest it does not. The seller
accepts an Alkahest purchase only through its escrow path: Alkahest's
registration has no `accepted_obligation_builder`, so
`SellingComposition.accepted_obligation_dispatch` maps `alkahest.v1` to `None`, and
a buyer's `settlement_selection` is refused `settlement_selection_requires_plan`
(`domains/api/selling/src/arkhai_api_selling/negotiation.py`,
`_accepted_selection_artifacts`), as the API-credits storefront's
`test_an_exact_alkahest_selection_is_refused_with_nothing_recorded` already shows.
The escrow path matches the buyer's proposal against the listing's
`accepted_escrows` and its `demands` alone, which the switch drops, so every
proposal is refused `escrow_not_in_accepted_set`. The buyer's Alkahest stage
proposes the selected option's `settlement.accepted_escrow` as an escrow proposal
(`domains/api/buying-alkahest/src/arkhai_api_buying_alkahest/stage.py`,
`prepare_selection` and `proposal`), and `escrow_proposal_from_accepted_entry`
also authorizes its condition against the listing's `demands`
(`kit/alkahest/src/market_alkahest/proposals.py`). Evidence: with the storefront
publishing as 6.1 builds it, an opening proposing the published option's own
`accepted_escrow` is refused `escrow_not_in_accepted_set`; one sending its
selection is refused `settlement_selection_requires_plan`; and the storefront
suite fails 19, every negotiation in it refused `escrow_not_in_accepted_set`.

D14 meets a second gap on the same path: an accepted Alkahest escrow records as
the Agreement's settlement an option the seller synthesizes from the proposal,
with price `{asset, rates: []}`
(`domains/api/selling-alkahest/src/arkhai_api_selling_alkahest/negotiation.py`,
`accepted_escrow_artifacts`), not the listing's advertised option, so
`Delivery.settlement_option` (section 3) never carries the selected option's
usage rates, and the projection 6.3 builds would refuse it as not
request-priced.

The design decides how an Alkahest purchase of an inference listing selects an
option and how the seller learns which. Options, for the design session: (a) the
Alkahest escrow acceptance also admits a proposal matching the `accepted_escrow`
of one of the listing's options, authorizes its condition from that option's
`demand`, and records that advertised option as the Agreement's settlement, with
the buyer's release-condition check reading the option's demand likewise; (b)
inference keeps publishing the compiled escrows beside its options (the
alternative D6 rejects, since an escrow carries no price) and the acceptance
records the option whose `accepted_escrow` the accepted proposal matches; (c)
Alkahest gains an accepted-obligation builder so a buyer's selection is accepted
on the selection path, as the contact exchange's is, and the buyer's Alkahest
stage sends a selection. (a) keeps D6 and adds the matched option to the escrow
path API credits uses as well; (b) re-opens D6; (c) is the largest, reaching the
buying and selling Alkahest packages and the kit. Each reaches sections 3 and 7.

What is done, uncommitted until this commit and unverified as a whole: 6.1's
container (`escrow_mechanism` left unset, `listing_resource=route_model_card` with
no escrow settings, the family `publication_guards` removed), both configurations
stating one `alkahest.v1` clause with `usage`, `model_card.py`; 6.2's guard
(`rate_card_guard.py` moved to `option_guard.py`, `RequestPricedTerms` wrapping
`OfferSettlementTerms`, since a family publication guard sees only the card, so
a refusal is recorded `payload_unbuildable` naming the rate); 6.3's projection
(the selected option's price and the card's attestation, the request charge from
`arkhai_inference.listings.request_charge`, added to the domain, and nothing
pinned without an option) and `materialization.py`; and, outside the plan,
`DeliveryContext.settlement_option` in `arkhai-api-selling`, which the family's
fulfillment fills from the accepted delivery so the public result's extension
can carry the option. The storefront takes 0.3.0 and is relocked. Unit: the
storefront's unit suite passes 51 (`test_contributions.py`, `test_model_card.py`,
`test_option_guard.py`, `test_issuance_projection.py`, `test_materialization.py`);
`test_publish_reconcile.py` passes 10, the clause-compiled listing publishing its
option with usage and no accepted escrow. Not done: `test_option_guard_refusal.py`
is rewritten but not run; `test_materialization_delivery.py` still reads the
retired rate card and fails to collect; `deal_parties.py` proposes the option's
`accepted_escrow`, which the defect refuses; the inference issuance pin is not
regenerated; the api-selling suite is not run against `DeliveryContext`'s new
field. The offers' `rate = "0.000000000000000001"` assumes the lane token's 18
decimals, unconfirmed by a lane run.

From the return: the defect above is settled by D6's view, which section 3a
installs in both Alkahest packages; with it the storefront's suite, failing 19
before, passes whole, and the Agreement records the listing's option. The
storefront suite's packages install the family's wheels, so a selling-alkahest
edit needs `make -C domains/api/selling-alkahest build` and a resync before the
storefront sees it. The gateway service's suite fails until section 7.

Checks: the pre-commit's functional hook stops at `test-bare-metal-iac` on this
macOS host and its skills check fails on the `engineering-guidance-intake` link,
as before; every other check passed. The fresh-context check's findings were
taken: two inaccurate test comments, the unused `ESCROW` constant, a private
attribute asserted in `test_contributions.py`, the negotiation list read through
the administrator's client, the pin file's key order, and the notes above, with
a duplicate of the projection's unit case removed. Declined: the delivery case
reads the stored listing from the store, since its `listing_hash` digests the
stored record, which no route serves whole; and the fulfillment cases call the
service directly, as the suite's issuance tests already do, rather than running
a settlement for a public-result assertion the reprice case makes through the
client.

From review 17's triage:
- 17 F2: the storefront's bundle sets `pins_selected_option`, so evidence naming no
  option is refused before an issuance is requested. The inference delta's
  projection requirement gains that refusal and the scenario "Settlement evidence
  names no selected option". Application integration
  (`tests/integration/test_issuance_request.py`): the case fails at `9333b157a`,
  where the issuance proceeds.
- 17 F4: the delta's scenario is restated at the guard as "Two options differ only
  in release condition". `tests/unit/test_option_guard.py`'s
  `test_options_a_proposal_tells_apart_publish` proves it, and buying apart is
  api-family's.
- 17 F6: `pyproject.toml` raises `arkhai-core` to `>=0.9.0` and
  `arkhai-kit-settlement-runtime` to `>=0.10.0`, the first releases carrying
  `usage`. `make lock PROJECTS="domains/inference/storefront"` changed only the two
  specifiers. The fresh-context check found the inference buyer had the same
  defect, and it was fixed outside the plan: `domains/inference/buyer/pyproject.toml`
  raises `arkhai-api-buying` to `>=0.5.0` (the `negotiation_listing` hook and the
  usage rows), `arkhai-api-buying-alkahest` to `>=0.3.0` (the view) and
  `arkhai-core` to `>=0.9.0`, and its lock changed only those specifiers.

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

      Done: `project` validates the listing's card, charges no default and states
      no current terms; the card states no price, so the rate-card refusals are
      gone and a card still carrying a `rate_card` is refused as not an
      inference listing. Unit (`test_offering.py`, `test_config.py`): the offering
      projects its model, scope and pointer with a default charge of 0 and no
      terms, and the gate takes that 0 in place of a configured charge.
      Application integration (`test_gateway_against_authority.py`, the gateway
      over the real inference authority in process): "A listing's options charge
      different request rates", the fronted listing publishing options charging 1
      and 3 and a key issued under each, its grant pinning that option's terms,
      each charged its own on one request (balances 99 and 97); the other cases
      issue keys under an option's terms. The keys are issued to the authority
      directly, not bought: the purchase is the storefront's and the lane's. The
      gateway service takes 0.2.0 and `arkhai-inference-domain>=0.4.0`, and
      declares `arkhai-core` in its dev group for the tests' options. Against the
      round's base `test_offering.py` fails 4 and `test_config.py` 1, each
      crashing as the base's `project` reads the card's absent `rate_card`, not on
      the changed assertion; the integration file fails at collection on the
      cards' option builder. Each shows less than an assertion would.
- [x] 7.2 Update `e2e_inference_deal` so that:
      - the buyer's `buy` selects the options-only listing and proposes its
        option's escrow (api-family "The buy command selects an options-only
        inference listing");
      - the delivered materialization carries the selected option's price;
      - discovery uses the version-3 filters;
      - its charges read the option's request rate. Verify by running the inference lane locally
      as `docs/development/VALIDATION_RUNBOOK.md` runs a lane, or record that the
      pipeline evidence of validation stands for it.

      Done: discovery and both buys of the listing query the model with the
      version-3 filters, `option_asset` in the lane token with
      `prompt_rate<=0 completion_rate<=0`; the delivered materialization's
      option is asserted to be an Alkahest option in the lane token whose
      request charge is 1. That the listing publishes options only and the
      buyer proposes its option's escrow is not asserted by the scenario: the
      lane's buy succeeding through Alkahest shows it, as the storefront's
      application-integration suite (section 6) and the buying libraries'
      (section 3a) assert it. The scenario collects in the e2e environment, which takes
      `arkhai-inference-domain>=0.4.0`. Not run: the lane was not brought up
      here, so validation's pipeline evidence stands for it.
- [x] 7.3 Verification point: the gateway suites of 7.1 and `make -C
      domains/inference test`. End-to-end: `e2e_inference_deal`, which publishes,
      discovers, settles through Alkahest and charges under an option with usage
      rates.

      Done: the gateway service's suite 41 passed (unit and application
      integration); `make -C domains/inference test` passed whole: domain 215,
      service 62, storefront 130, buyer 29, gateway 41 (40 once the fresh
      check's duplicate refusal case was removed). End-to-end:
      `e2e_inference_deal`, as planned; not run here.

Notes (section 7): `change-workflow run pre-commit` ended with the host's known
failures only: `validate-local` stops at `test-bare-metal-iac` (its Linux `/proc`
tests on this macOS host) and the skills check at the Codex link of the
engineering-guidance-intake skill; `make check-repository` passed.
The fresh-context check found the integration case's fronted listing published no
options and its comments said the keys were bought, a duplicate refusal case in
`test_offering.py`, and 7.1's and 7.2's notes overstating; all were fixed. It also
found `openspec/specs/inference/architecture.md` still saying the gateway compares
a key's grant against the listing's "current rate card and attestation"; specs
are closeout's to edit, so that passage is left for closeout's promotion (15.9
does not name it yet). The gateway's offering keeps no current terms, so a
verification hook the API gateway runs receives none for inference (the default
hook admits every verified key); a key's charge and terms are its grant's alone.

Checks of review 17's triage fixes (sections 1, 3, 3a, 4, 5 and 6, whose notes
above name them):
- `make -C domains/api/selling test`: 385 passed (unit and library integration).
- `make -C domains/api/buying test`: 77 passed (unit).
- `make -C domains/inference/storefront test`: 131 passed (unit and application
  integration).
- `make -C domains/apicredits/storefront test`: 305 passed (unit and application
  integration).
- `make -C domains/inference/buyer test`: 29 passed (unit).

`change-workflow run test-before` at `9333b157a`:
- `test_issuance.py`'s refusal case fails (the field does not exist there).
- `test_listing.py` fails at import.
- `test_issuance_request.py`'s refusal case fails: the issuance proceeds.
- `test_issuance_pins.py` passes, as the released-evidence regression pin should.

`change-workflow run pre-commit` ended with the host's known failures only:
`validate-local` stops at `test-bare-metal-iac` (its Linux `/proc` tests on this
macOS host), and the skills check fails at the `engineering-guidance-intake` link.
`openspec validate --strict` and `make check-repository` passed.

The fresh-context check found three things:
- The released-evidence reader stated no retirement. It is settled as permanent
  current behaviour in D14 and section 3's note.
- The inference buyer's floors were short. They were raised outside the plan
  (section 6's note).
- Task 15.9 named one destination twice. It was merged.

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

      Done: `arkhai_api.amounts` holds the rule: `write_amount` (a JSON integer
      at magnitude within 2^53 − 1, decimal-digit text beyond), `read_amount`
      and `read_signed_amount`, `canonical_amounts` for a document whose
      integers are not typed one by one, and the pydantic types `Amount`,
      `PositiveAmount` and `SignedAmount`, which read either form and write by
      the rule in JSON mode. An adjustment is signed (a rollback adjusts by
      `-quantity`), so `AdjustRequest.delta` admits a leading minus, the one
      sign the reader admits; leading zeros are decimal digits and read as their
      value. Typed through it: `PurchasePayload.quantity` (the provision payload
      is held in JSON mode, so it carries the canonical form), `IssuanceRequest`,
      `IssuanceResult`, both evidence bodies, `IssuanceResponse`, `ConsumeRequest`,
      `ConsumeBatchItem`, `ConsumeOutcome`, `ConsumeRefusal`, `VerifyResponse`,
      `AdjustRequest`, `Materialization` and, outside the plan's list,
      `RouteCapacity.units`: a route's capacity is the credits it may sell, and
      section 11's scenario reserves 10^20 against a resource declaring more.
      `MAX_REQUEST_CHARGE` is gone; a request charge is a `PositiveAmount`. The
      published schema is `anyOf` an integer (with its minimum, no 2^256
      maximum: a served OpenAPI document renders that bound as a float) and
      digit text of at most 78 characters (79 signed). Unit:
      `domains/api/tests/unit/test_amounts.py` (new), `test_purchase.py` ("A
      quantity is not an exact integer", "A quantity beyond the JSON-safe range
      is purchased"), contracts `test_models.py` (the same two, an adjustment's
      sign, a route capacity beyond 2^53, the charge domain to 2^256 − 1) and
      `test_carriers.py` (a message's and materialization's quantity); the
      OpenAPI baseline's `IssuanceRequest`, `IssuanceResponse`,
      `ConsumeRequest`, `ConsumeBatchItem`, `AdjustRequest` and `RouteCapacity`
      components take the integer-or-text schema. The API-credits service's
      served-OpenAPI compatibility record, which reads that baseline, passes
      unchanged otherwise. Two tests outside the section moved with the
      contract: the authority's route-document problem case now refuses
      `units: "1.5"` (`invalid_value`), since `"100"` is a capacity.
      `arkhai-api` takes 0.4.0 and `arkhai-api-contracts` 0.7.0, with
      `arkhai-api>=0.4.0`.
- [x] 8.2 The issuance request digest, the signed evidence, the provision terms and the
      accepted-terms digest's input use the rule (D9). Verify with
      `domains/api/tests/unit/test_issuance_pins.py`: every API-credits pin
      byte-identical ("A released digest is recomputed"), and a new case "A quantity
      beyond the canonical integer domain is digested".

      Done: `_request_digest` writes the quantity and charge by the rule, and
      `issuance_request` reads both before digesting, so either form digests
      alike; the evidence signs its JSON-mode dump; `accepted_terms_digest`
      digests `canonical_amounts` of the terms and `IssuanceRequest` carries
      its terms in that form, so the body, what the authority records, and the
      digest agree. Unit (`test_issuance_pins.py`): every API-credits pin and
      the inference pin byte-identical; new "A quantity beyond the canonical
      integer domain is digested" (10^20 credits and a 10^16 charge as text,
      the wire form reading back to the same digest, a within-range text
      quantity giving the recorded digest), evidence beyond the domain signing
      and decoding, and accepted terms holding a large integer. Against the
      round's base (`change-workflow run test-before`), `test_purchase.py` fails
      8 and `test_issuance_pins.py` 4, each on its assertions, the recorded pins
      passing there as here.
- [x] 8.3 Verification point: `make -C domains/api test` for the vocabulary and
      contracts packages. End-to-end: `e2e_credits_deal`, whose values are within
      range and must be unchanged.

      Done: the vocabulary 127 passed, the contracts 133 (unit). The packages
      consuming them passed on the rebuilt wheels: the authority 279, client
      60, gate 121, selling 385, selling-alkahest 50, selling-arkhai-payments
      9, buying 77, buying-alkahest 35, the API-credits service 158 and
      storefront 305, the inference domain 29 and its service 40. End-to-end:
      `e2e_credits_deal`, as planned; not run here.

Notes (section 8): `change-workflow run pre-commit` ended with the host's known
failures only: `validate-local` stops at `test-bare-metal-iac` (its Linux `/proc`
tests on this macOS host) and the skills check at the Codex link of the
engineering-guidance-intake skill; the one history-wording hit it found in a
comment was reworded and `make check-repository` passed. The fresh-context check found the reader refusing a leading
zero, which the requirement does not list (now read as its value), the route
capacity missed (now an `Amount`), a module docstring framed as history
(rewritten), and the schema publishing no bound (the text branch takes its
length; the integer branch's 2^256 maximum was tried and dropped, as the served
OpenAPI renders it as a float). It also noted that the authority's list
responses (`KeyListResponse`, `GrantListResponse`, `UsageListResponse`) are
untyped dictionaries, so section 10 writes their values by the rule in the
authority's builders. Two flakes met on the way, neither touching these
packages, both passing on rerun: the VM storefront's
`test_watchdog_buy.py::test_a_purchase_never_delivered_times_out_in_its_clocks_time`,
and the API-credits service's compatibility-record fixture, whose adjust and its
exact retry are signed at the wall clock's second and are refused as changed
content when the second turns between them.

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

      Done: the storefront client's issuance body was already the request's
      JSON-mode dump, canonical by section 8; its adjust body is now
      `AdjustRequest`'s, and its rollback reads the issuance's quantity through
      `read_amount`, which the contracts' models module re-exports, since the
      client's allowlist admits the contracts and not the vocabulary. The
      gate depends on httpx and the time source alone, so it spells the rule
      locally in `client.py`, as it spells its routes: `_wire_amount` writes the
      consume amount and every batched item's amount, and `_whole` reads a JSON
      integer or digit text within the uint256 domain, refusing anything else
      as an unreadable answer. The gate's arithmetic was already Python
      integers. Unit (gate, the authority a verifying double behind
      `MockTransport`): `test_client.py` "A signed request beyond the canonical
      integer domain" (a 10^19 consume and batch signed with text amounts and
      verified by the double, text balances and charge read exactly), the
      bytes a within-range consume sends and signs
      (`{"amount":2,"idempotency_key":"i"}`), a balance that is no amount read
      as unavailable; `test_contract_parity.py` (a 10^20 consume body read by
      `ConsumeRequest`, a `ConsumeOutcome` answer read exactly, and the local
      rule equal to `write_amount` at 0, ±(2^53 − 1), ±2^53, ±10^20 and
      2^256 − 1); two `test_gate.py` cases that used digit text as their
      unreadable value use `"100.0"` and `"1e0"`. `test_signing.py` takes no
      case: `AuthoritySigning.sign` canonicalizes the body object it is given,
      which the client builds. Unit (client): `test_request_binding.py` the
      same scenario for an issuance of 10^20 and an adjustment of −10^20, each
      signed and verified and its body read back exactly by
      `issuance_request_model` and `AdjustRequest`, a within-range adjust
      body canonicalizing to `{"delta":-3,"reason":"rollback:s1"}`, and a
      rollback reading either form. That the authority reads them exactly in
      process is section 10's. Against the round's base both new signing cases fail at signing
      (`CanonicalizationError`, the integer beyond the domain), as do the
      gate's 2^256 balance case and the client's rollback refusals.
      `arkhai-api-gate` and `arkhai-api-client` take 0.3.0. The dependents a
      gate or client before them would break against the authority's text
      values take the new floors where this change bumps them: the selling
      library `arkhai-api-client>=0.3.0`, the inference gateway service and
      `arkhai-api-gateway` (0.1.1) `arkhai-api-gate>=0.3.0`; the API-credits
      and inference service roots raise theirs in section 10, which bumps
      them.
- [x] 9.2 Verification point: the suites of 9.1 (unit) and `make -C domains/api test`.
      End-to-end: `e2e_credits_deal` (signed consumes within range, unchanged).

      Done: the gate 140 passed and the client 63 (unit and its integration),
      `arkhai-api-gateway` 50;
      `make -C domains/api test` 127. Composing them, on the rebuilt wheels:
      selling 385, the API-credits storefront 305 and service 158, and `make -C
      domains/inference test` whole (domain 215, service 62, storefront 131,
      buyer 29, gateway 40). End-to-end: `e2e_credits_deal`, as planned; not
      run here.

Notes (section 9): `change-workflow run pre-commit` ended with the host's known
failures only (`validate-local` at `test-bare-metal-iac`, the skills check at the
engineering-guidance-intake Codex link); `check-packaging` and `make
check-repository` passed. The fresh-context check found the client importing the
vocabulary its allowlist does not name (`make check-architecture` refused it
too; the client reads through the contracts' re-export instead), no dependent's
floor raised (raised where this change bumps the dependent, the service roots
left to section 10), the gate's dev floor on the contracts below the amount
types (raised to 0.7.0), the gate's local rule comparing the value rather than
its magnitude (now its magnitude, held to the family's by a parity case), the
writer a public name (now private), a byte assertion over a body the test
built rather than the one sent (now the sent bytes), and notes overstating the
client's case and `test_signing.py`; all fixed. Declined: driving the client's
rollback reading through the public `rollback_issuance` with a transport
double, since the file's other cases bind its private call builders the same
way and the reading is a pure function.

Notes (section 9, the triage of implementation review 38): 38 F3, the
client-to-API contract beyond 2^53 had no application-integration case, the
level `test-levels.md` gives it. Added to the API-credits service's
composed-service harness, `test_signed_authority.py`, rather than the
stand-in harness the review named, whose handlers are stand-ins: "amounts
beyond 2^53 cross the signed boundary exactly" drives the real
`AuthorityClient` and `TokensClient` against the composed service, an
issuance of 10^20, a consume and a batched consume of 10^19 and an adjustment
of -10^19, each admitted and read exactly, the key's balance answered as
text and the quota left exactly. It passes at the round's head too: it is
coverage of a contract sections 8-10 built, not a fix of it.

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
      migration, rebuilds `api_keys`, `credit_grants`, `consumption_events` and
      `grant_terms` in the migration's one transaction, each as a copy with the amount columns
      `TEXT`, filled by `CAST(... AS TEXT)`, the original dropped, the copy
      renamed and its indexes recreated; a fresh chain's schema equals the
      models'. The models map those columns through `ExactInteger`, a `TEXT`
      column holding decimal digits that binds and reads a Python `int` and
      refuses any other value (unit, the authority's new `tests/unit/test_models.py`).
      Library integration: the authority's `test_migrations.py` (the chain's
      order, and a database the chain built to the migration before carrying
      a key at 2^63 − 1, a grant and pinned charge at 2^53 + 1, an
      adjustment's −7, an address and a consumption, every value read back
      unchanged as text, the indexes kept, and a balance of 10^20 + 1 stored
      afterwards); the API-credits service's `test_migrations.py`
      `TestTheExactAmounts`, a database built from the v0.3.0 floor's DDL and
      brought to the migration before (a release database cannot hold a
      pinned charge, whose table a later migration creates), then holding a
      key at 2^63 − 1, a grant and pinned charge at 2^53 + 1, an adjustment's
      −7 and a consumption, each read back unchanged through the models, the
      migration the only one applied, the result equal to a fresh database's
      schema, and a balance of 10^20 + 1 stored afterwards. Both reach the
      migration before by its id.
      Moved with it: the replay-table case migrates a chain without the
      replay table rather than its last migration, the two "the replay table
      is the last id" assertions (both service roots) say it is in the chain,
      the floor-adoption and restart cases read a stored balance as text, and
      the service's schema baseline (`tests/fixtures/baseline/schema.json`)
      was rewritten from a fresh chain: the new id and five columns `TEXT`.
      The test file imports `EXACT_AMOUNTS`, so at section 9's commit it fails
      as it is collected.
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

      Done: issuance and top-up compute the resulting balance before the quota
      is committed, and they and `adjust` refuse one beyond 2^256 − 1 with a
      `ValueError` naming the bound (the issue route answers it 422, adjust
      409, as each answers its other invalid inputs). Consume and verify were
      already Python integers over the exact columns. Every
      `AuthorityRouteService` answer, a refusal's body included, passes
      through `canonical_amounts`, which also writes the untyped key, grant
      and usage lists. Library integration (`test_keys_service.py`, the real
      key service, ledger and migrated SQLite): a balance past 2^63 is
      consumed exactly and answered as text, issuing 10^18 (one token at eighteen decimals),
      consumes 10^16 through the route service to `"990000000000000000"`,
      raises the balance by adjustment to 10^20 and consumes 10^16 to
      `"99990000000000000000"`, the grants and usage reading as text. The
      scenario "An eighteen-decimal purchase is issued and consumed" issues
      10^20, which the quota cannot reserve until section 11: it reserves the
      quantity in the site ledger's `INTEGER` units, which hold at most
      2^63 − 1 (the resource here declares 2 × 10^18), so the scenario is
      handed to section 11, beside its "A purchase beyond 2^63 reserves
      quota" (the handoff under section 11's heading). "A balance
      would leave the uint256 domain": a top-up of 10 onto 2^256 − 6 and an
      adjustment of 6 are refused naming the bound, with the balance, grants
      and quota unchanged, and 2^256 − 1 itself is admitted. Unit
      (`test_route_services.py`, a scripted key service): every route's
      answer writes an amount beyond 2^53 − 1 as text, the issuance read and
      consume answers write one within as an integer, and a refused
      consumption writes its balance beyond as text. At section 9's
      commit (`test-before --at 66450c318`) the two key-service cases fail
      (an assertion and an `OverflowError` storing the balance) and both
      route-service cases fail on their assertions. That the issue route
      answers the guard's `ValueError` 422 is its answer to every invalid
      issuance input (unit `test_an_invalid_issuance_input_is_a_422_with_its_detail`);
      no case sends a top-up past the domain through the route. Application
      integration (the service composed, its typed clients over a transport
      keeping the wire bytes), new `test_released_readers.py`, the wire form
      the two released-reader scenarios exchange: a within-range issuance
      answered with `quantity` and `balance` as JSON integers, which a
      strict-integer reader parses, and a consume sent with a JSON-integer
      `amount`, charged, and answered with `consumed` and `balance` as JSON
      integers. They pass at section 9's commit too, as the authority wrote
      integers there. No released storefront, middleware or buyer runs here,
      so the scenarios are shown at the wire their readers parse, not by
      those readers. The delivered result a released API-credits buyer reads
      is the storefront's materialization, whose quantity section 8 writes by
      the rule (a JSON integer within range, contracts `test_carriers.py`);
      this section changes no storefront answer, and no released buyer runs
      here either. `test_compat_baseline.py`,
      which records routes, the OpenAPI document, route contracts, refusal
      bodies, version and configuration and no successful answer, passes
      unchanged.
- [x] 10.3 Verification point: `make -C domains/api test`, `make -C domains/apicredits
      test` and `make -C domains/inference test` for the two service roots (library
      and application integration). End-to-end: `e2e_credits_deal`,
      `e2e_credits_payment_deal` and `e2e_inference_deal` against the migrated
      authority.

      Done: the authority 294 passed (`make -C domains/api/authority test`),
      `make -C domains/api test` 127; `make -C domains/apicredits test` whole
      (domain 27, service 162, storefront 305, buyer 74, sample app 13) and
      `make -C domains/inference test` whole (domain 215, service 62,
      storefront 131, buyer 29, gateway 40). `arkhai-api-authority` takes
      0.5.0 (`arkhai-api>=0.4.0`, `arkhai-api-contracts>=0.7.0`), the
      API-credits service root 0.11.0 and the inference service root 0.3.0,
      each raising its floors on the authority (0.5.0), contracts (0.7.0),
      vocabulary (0.4.0), gate (0.3.0) and client (0.3.0). End-to-end:
      `e2e_credits_deal`, `e2e_credits_payment_deal` and `e2e_inference_deal`,
      as planned; each starts its service on a fresh database, so the
      migration's rewrite of a release database is proven by the chain tests
      alone; not run here.

Notes (section 10): `change-workflow run pre-commit` ended with the host's known
failures only (`validate-local` at `test-bare-metal-iac`, the skills check at the
engineering-guidance-intake Codex link); `check-packaging` and `make
check-repository` passed. Moved with the chain, outside the plan's files:
`docs/development/DEPLOYMENT_AND_CONFIG.md`'s "Migrations at startup" names the
chain's new end and describes the rebuild (it named `20261109_001_grant_terms`
as the end, stale before this change), and places the replay table in the
API-credit service's chain just before the rebuild. The fresh-context check found the new
helpers reaching the migration by position (now by id), two docstrings
misdescribing the chain or the test (rewritten), that description document
stale, `ExactInteger`'s refusal untested (a unit case), the issued-and-consumed
scenario named by a test that cannot issue 10^20 (renamed, the scenario handed
to section 11), and notes overstating the compatibility record, the issue
route's 422 and the two migration cases (corrected, and the within-range wire
form the released readers parse shown by `test_released_readers.py`). A second
check found the rebuild's docstring citing a requirement that does not hold its
rules (it cites the two rules now), the description document repeating D10's
rationale, which closeout promotes to the api-family architecture companion (cut
to the description), the released-reader claim and the route-service unit claim
overstated, and the scenario's handoff not where section 11 reads it (all
corrected). Declined: merging the authority's and the service's migration cases,
which the plan names both of, the first over the authority's own chain (the
authority ships no floor of its own; each service root holds one) and the second
over the release's floor; moving `ExactInteger`'s round trip out of unit tests,
since its binding is a pure transformation and its refusal its own logic; and
declaring an exception for the one-step rebuild against `persistence.md`'s
"Schema changes", which D10 settled and the design review read: the contract it
argues is the design's, not this section's to reopen.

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

      Done, before any code changed: no released row lacks them. The floor's
      DDL declares `capacity_buckets.capacity JSON NOT NULL`;
      `capacity_reservations.dimensions` is nullable, but every release's
      ledger writes it on every reservation it creates (each
      `CapacityReservation(...)` in `kit/site/src/market_site/ledger.py` at
      `marketplace-v0.2.0` through `marketplace-v0.4.0` sets
      `dimensions=_serialize_dimensions(requested)`, `requested` a non-empty
      mapping), and no released migration nulls it. Released buckets: the
      v0.3.0 ledger refuses a declaration naming no dimension, and its
      storefront's seed (`listing_seed.py`) declared `capacity={"units":
      total_units}`; the 0.2 ledger always wrote its primary dimension into
      `capacity`. The v0.3.0 service composed the ledger with its default
      mirror, `units`, and claimed `{"units": quantity}`, so its rows hold
      credits under `units`, the dimension the authority's routes declare
      today. Library integration (the API-credits service's
      `test_migrations.py`, `TestTheReleasedQuotaRows`): a v0.3.0 floor
      database brought through the chain, holding a bucket and a committed
      and a held reservation written as the release wrote them (its ledger
      composition and claim; the site ledger's writes of those columns
      unchanged since, compared against `marketplace-v0.3.0`), each bucket
      carrying `{"units": 1000}` and each reservation its `dimensions`. Found
      beside it, outside this change and recorded as unowned work in
      `openspec/changes/README.md` under this goal: a 0.2 release's ledger
      translated the `units` claim to `gpu_count`, so an API-credit
      reservation committed then is keyed `gpu_count` and has not been
      charged against its resource since 0.3.0. Renaming the mirror changes
      nothing for such a row, which carries its `dimensions`; and the site
      ledger's `Decimal` arithmetic rounds a dimension past 10^28 (fixed in
      the round's triage, 38 F1; see the note at the section's end).
- [x] 11.2 The authority's quota composition names a mirror dimension it never
      declares, so its buckets carry no `total_units` and its reservations no mirrored
      units; the authority and the Arkhai-payments stage's purchase-time hold claim and
      read credits through `dimensions` and `capacity`; `kit/site`'s schema is
      unchanged (D10; 38 F1's fix later made its arithmetic exact).
      Verify with `domains/api/authority/tests/integration/test_routes.py` and
      `test_keys_service.py` ("A purchase beyond 2^63 reserves quota"), a case over a
      database built as 11.1 built it ("A released authority's quota rows are read"),
      and `domains/api/selling-arkhai-payments/tests/` for the hold.

      Implemented, not checked: the change returned to design from this
      task (the section's notes, "Returned to design"). In the wider scope the owner took (section 11's notes), the
      vocabulary names the credit dimension once, `arkhai_api.purchase.CREDIT_DIMENSION`
      (`units`). `RouteLedger` composes the site ledger with the mirror
      `unmirrored`, which no route declares and no claim names, so both service
      roots' ledgers (they compose `RouteLedger`) mirror no credits; a caller
      passing its own `mirror_dimension` is refused as a duplicate argument.
      `RouteLedger.register_resource`, the method the site's capacity route
      writes through, counts the legacy scalar `total_units` as credits:
      alone it declares that many, which would otherwise declare the
      undeclared mirror, and beside a `capacity` it must agree with the
      credits that names, as the kit refuses a scalar disagreeing with its
      mirror.
      The route registry declares and reads a route's capacity under the
      credit dimension. `KeysService._commit_quota` claims
      `{"dimensions": {units: quantity}}` and matches a hold by the credits its
      `dimensions` hold; the Arkhai-payments stage's hold claims the same way.
      The selling library reads availability from a snapshot row's `available`
      (`capacity.available_credits`, `credit_availability`): the quota guard,
      the listing-source check, `QuotaCapacity.availability(factory)` (which
      both storefront containers now give the derivation), the derivation's
      capacity-event reconciler (from the event's projections, not the kit's
      scalar `availability`) and the failure policy's reopen (from the
      runtime's projections). Outside the notes' list: those last two read the
      kit's `available_units` too. A fourth reader is left: the
      `most_available` placement ranks sites by `available_units`
      (`core_storefront.aggregation`), so an API-family storefront so
      configured ranks every site 0 and keeps configuration order; admission
      is unaffected and the default placement reads no availability. Recorded
      as unowned in `openspec/changes/README.md`. The refusal "no quota resource can cover N
      units" keeps its wording, which the API-credits compatibility record pins.
      Library integration (the authority, real `RouteLedger` and key service
      over migrated SQLite): `test_keys_service.py` composes `RouteLedger` as
      the roots do; "An eighteen-decimal purchase is issued and consumed"
      (section 10's handoff: issue 10^20 against 10^21 credits, consume 10^16,
      `"99990000000000000000"`, 9 × 10^20 left) and "A purchase beyond 2^63
      reserves quota" (the authority's own reservation and a purchase-time hold
      written in the stage's claim shape, each holding `{"units": 10^20}`, the
      resource's `capacity` and `available` exact, `value`/`available_units`
      null, `total_units` NULL and every reservation's `units` 0);
      `test_routes.py` "a route's credits are declared only as its credit
      dimension", and in `TestTheSitesCapacityDeclaration` a legacy-scalar
      declaration declaring `{"units": 10^20}`, one disagreeing with its
      `capacity` refused with nothing written, and a `RouteLedger` given its
      own `mirror_dimension` refused, each through the ledger, not the HTTP
      route. The hold in the key-service case is a copy of
      the stage's claim: the payments package does not depend on the
      authority, so no test runs the stage's own claim against a real ledger,
      and the two are kept in step by the one `CREDIT_DIMENSION` they both
      import. The API-credits service's `test_migrations.py`
      `TestTheReleasedQuotaRows` "an authority reads them from their capacity
      and dimensions" (library integration, the root's `build_capacity_ledger`
      and a key service composed as the root's `init()` composes it, over
      11.1's released database: capacity 1000, 650
      available, each reservation's dimensions unchanged, and the released
      hold committed by an issuance of its 50 credits). Unit: the payments
      stage's `test_stage.py` (a 10^20 hold claimed as the credit dimension,
      over a capacity-runtime double), the selling library's `test_capacity.py`
      (a row's credits read exactly, the availability keyed by site and
      resource), `test_failure_policy.py` (the reopen given the projections'
      credits). At section 11.1's commit (`test-before --at b98c04994`) the two
      key-service cases fail (`OverflowError` writing the mirror), the route
      case and the stage case on their assertions; `test_capacity.py` fails as
      it is collected (the new names). Moved with it, about thirty test files:
      registrations by `total_units` now declare `capacity={"units": n}`,
      claims by `units` now `dimensions`, assertions read `available["units"]`,
      and the authority doubles of the selling library and both storefronts
      report `capacity`/`available` maps and answer `projections()`, as the
      authority does. None answers the kit runtime's scalar `availability()`,
      which reads `available_units` and which no API-family root calls now:
      the storefronts' doubles stand in for the runtime `QuotaCapacity.availability`
      reads projections from, and the selling library's derivation reads its
      availability from the double's projections as `QuotaCapacity` does. `arkhai-api-selling-arkhai-payments` takes 0.1.1
      (`arkhai-api>=0.4.0`); the selling library raises `arkhai-api>=0.4.0`;
      the API-credits storefront raises `arkhai-api-selling>=0.9.0` and
      `arkhai-api-selling-arkhai-payments>=0.1.1`, since an authority that
      mirrors no credits needs both readers.

      Checked as it stands, after design settled the return (the section's
      notes, "Settled by design"): no code changed for it; the suites of
      11.3's note pass again on a rebuilt wheelhouse.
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

      Done: `test_routes.py` `TestTheScalarReadings` (library integration,
      the real `RouteLedger` over the migrated SQLite the fixture composes):
      a route's row in the ledger's `snapshot()`, what the site's snapshot
      route serves, carries `capacity` and `available` as `{"units": 100}`
      and no `available_units`; and a `reserve` whose claim names `units`
      and no `dimensions` answers `None`, writes no reservation, and leaves
      the route's credits available. At 11.1's commit (`test-before --at
      b98c04994`), before the ledger stopped mirroring credits, both fail on
      their assertions (the row carried a scalar; the claim reserved), as do
      three of the four section 11 route cases before them (the legacy-scalar
      declaration, the credit-dimension declaration and the refused
      `mirror_dimension`); the disagreeing-scalar case passes there, the kit
      refusing such a declaration alike.

      Added with it, from the section's fresh-context check:
      `test_keys_service.py` "a hold of other credits conflicts with the
      purchase" (library integration: a hold of 199 credits named for a
      purchase of 200 is refused `fulfillment_conflict`, the hold left
      reserved and 801 credits available), the one case where the credits
      alone differ. It passes at 11.1's commit too, where the scalar mirror
      caught the same mismatch, so it guards the dimension read rather than
      showing a change. The `bool` guards on the credits `_held_credits` and
      `capacity.available_credits` read were removed: the ledger writes and
      reports credits only as integers, so no test could reach them.
- [x] 11.3 Verification point: `make -C domains/api test` and `make -C
      domains/apicredits test`. End-to-end: `e2e_credits_deal` and
      `e2e_credits_payment_deal` (quota reserved and released per purchase).

      Done, after design settled the return, on a wheelhouse rebuilt from
      this branch (`make dist`): the vocabulary 127 passed, the authority
      302 (with 11.4's two cases; 303 once the hold case above was added, the suites below passing again), selling 387, selling-arkhai-payments 10;
      `make -C domains/apicredits test` whole (domain 27, service 164,
      storefront 305, buyer 74, sample app 13) and `make -C
      domains/inference test` whole (domain 215, service 62, storefront 131,
      buyer 29, gateway 40). End-to-end, as below, not run here. The note
      that follows is the run before the return, kept as it was.

      Run, not checked (returned to design): the vocabulary 127 passed; on the rebuilt wheels, the authority
      300, selling 387, selling-arkhai-payments 10; `make -C domains/apicredits
      test` whole (domain 27, service 164, storefront 305, buyer 74, sample
      app 13) and, since both inference roots compose `RouteLedger` and the
      selling library, `make -C domains/inference test` whole (domain 215,
      service 62, storefront 131, buyer 29, gateway 40). End-to-end, not run
      here: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal` exercise the composition, their routes declared
      through route documents under the credit dimension, but assert nothing
      on the quota itself. What they would catch is a listing withdrawn as
      unavailable or a purchase refused at the quota guard; a broken
      purchase-time hold would not fail the payment lane, since the stage
      logs a failed hold and the issuance reserves afresh. The library
      integration cases above are the quota's evidence.

Notes (section 11, after 11.1): 11.1 is proven and committed on its own: the
API-credits service's `test_migrations.py` (`_released_quota`,
`TestTheReleasedQuotaRows`, passing) and two unowned rows under this goal in
`openspec/changes/README.md`. 11.2 is not started. The plan names three files,
and renaming the mirror reaches more. The owner, through the orchestrating
session, took the wider scope below in this section (option A) and recorded the
storefront readers in D10 as a consequence, not a new decision; sections 11–14
continue in a fresh session. Once the authority's ledger names a mirror no route declares, every
reader of `available_units` reads nothing for a credit resource, and three
readers serve the API-family storefronts. They are the selling library's quota
guard (`arkhai_api_selling/negotiation.py`, the snapshot's `available_units`)
and its listing-source check (`quota_listing.py`, the same), and the listing
derivation's availability, which both storefront roots
(`apicredits_storefront/container.py`, `inference_storefront/container.py`) take
from `kit/capacity-publication`'s `CapacityRuntime.availability()`, a kit the
compute storefronts share and that reads `available_units`. Left as they are,
every API-family listing would be withdrawn as unavailable and every purchase
refused at the quota guard. Each snapshot row also carries `available`, the
dimensions, so the work that keeps the kits unchanged is:

- one name for the credit dimension (`units`, what released rows and routes
  hold) in the vocabulary;
- the authority's `RouteLedger` composed with a mirror no route declares;
- `KeysService._commit_quota` claiming `{"dimensions": {"units": quantity}}`
  and matching a hold by its `dimensions`;
- the Arkhai-payments stage claiming the same way;
- `QuotaCapacity` reading `available["units"]` from the runtime's projections
  for the derivation, the two storefront containers taking it, and the guard
  and source check reading `available["units"]`.

Then about sixteen test files across the authority, the API-credits service and
storefront, and the inference service, storefront and gateway service register
quota by `total_units`, which would then declare the mirror, not credits; each
registers `capacity={"units": n}` instead, and assertions on `available_units`
read `available["units"]`. The selling library (0.9.0) and the inference (0.3.0)
and API-credits (0.25.1) storefronts are already bumped in this change, so this
needs no further version bump.

Returned to design (section 11, during 11.2's check): the released API-credits
storefront cannot sell against an authority composed as D10 composes it, which
the design's Context owes it. `proposal.md` ("Compatibility") and `design.md`
(Context) say API credits' released storefront reads the new responses; D10
says "with an undeclared mirror, `available_units` reads nothing for a credit
resource" and moves only this change's readers. The `marketplace-v0.4.0`
API-credits storefront reads only `available_units`: its quota guard (the
module `arkhai_apicredits.negotiation.policies`, the row skipped when it is
absent) refuses every purchase as quota exhausted, its listing-source check
(`apicredits_storefront.listing_source_check`) reports every listing
unavailable, and its purchase-time hold
(`apicredits_storefront.settlement_stages`) claims a bare `{"units": n}`, which the kit
translates to the mirror, `unmirrored`, that no resource declares, so no hold
is placed. The operator handbook's upgrade order, the service before its
storefront, opens exactly that window. Found by the section's second
fresh-context check; read from each module as the `marketplace-v0.4.0` tag holds it.
Nothing in the suites shows it: no test runs a released storefront against
the new authority.

The design makes no decision that resolves it, so this section stops. Two ways
back, for the design session:

- Keep D10's composition and serve the released storefront from `RouteLedger`,
  with `kit/site` unchanged: its `snapshot()` (what the site's snapshot route
  calls) adds each credit row's `available_units` from `available["units"]`,
  a JSON integer within 2^53 − 1 and decimal text beyond (D8/D9), which the
  released readers' `int()` reads; and its `reserve()`/`probe()` translate a
  claim naming `units` and no `dimensions` to `{"dimensions": {"units": n}}`.
  `SnapshotResponse` types rows as free mappings, so the route carries either
  form. D10 then says the snapshot keeps reporting `available_units` for a
  credit resource, as a JSON field and not the `INTEGER` mirror. Recommended:
  it keeps the promise the proposal makes at a small, local cost, and a
  compatibility test can run the released storefront's readers against it.
- Or record that the released storefront is not owed this authority (before
  1.0.0, `docs/guidance/repository/package-versions.md`), amend the proposal's
  "Compatibility" and the design's Context, and say in the operator handbook
  that the service and its storefront upgrade together.

What stands, committed as work in progress with 11.2 and 11.3 unchecked:
everything 11.2's note describes, every suite named in 11.3's note passing on
the rebuilt wheels (authority 300 after the check's fixes; `make -C
domains/apicredits test` and `make -C domains/inference test` whole), and
`change-workflow run pre-commit` failing only where this host always fails
(`validate-local`'s `test-bare-metal-iac`, Linux `/proc` tests on macOS, and the
skills check's missing link for the `engineering-guidance-intake` skill), with
`check-packaging`, `make check-repository`, the strict OpenSpec validation and
every other default check passing. The fresh-context checks' other findings
are fixed: the doubles answer no scalar `availability()`; four module
docstrings were widened; `register_resource` refuses a `total_units`
disagreeing with its `capacity`, its tests moved to `test_routes.py`; 11.2 and
11.3's evidence claims were narrowed to what the tests exercise; and the
`most_available` placement's ranking by `available_units`, with
`core_storefront/aggregation.py`'s comment calling the scalar claim "the shape
apicredits still sends", is recorded as unowned in `openspec/changes/README.md`.
Once the design settles it, the work left is the chosen resolution with its
tests, 11.2 and 11.3 checked, then sections 12–14, none started.

Settled by design (replanned against the reviewed design, 28 F1): D10 stands as
11.2's work in progress builds it. The direction to serve the released storefront
from the authority's ledger (workflow log seq 50) is withdrawn. The
`marketplace-v0.4.0` storefront signs under `arkhai.market-request-signature.v2`,
which every authority refuses at admission (`400 unsupported_protocol`), so no
request of it reaches the ledger. Its reserve would also lack the `placement_key`
that `ReserveRequest` requires. It is owed its persisted state, which 11.1 and the
migration-chain proof carry, and the parsing of the new wire forms (section 10's
compatibility baseline), not its requests.

So the snapshot reports no `available_units` for a credit resource, and a
`units`-only claim stays refused. The resolution adds no code. 11.4 pins that
behaviour, then 11.2 and 11.3 are checked as they stand. The `most_available` row
in `openspec/changes/README.md` stays unowned, as recorded.

Done after the return: 11.4's two cases added, 11.2 and 11.3 checked on the
work in progress as committed, with no change of behaviour. The wheelhouse in this
checkout predated the work in progress's last edits, so `make dist` rebuilt it
before the suites ran.

The section's fresh-context check, declined: that `register_resource` counting
a legacy `total_units` as credits breaks the base ledger's promise of a scalar
mirror is what D10 settles as 11.2 builds it (28 F1's triage), and the refusal
of a disagreeing scalar keeps the kit's own rule; the `mirror_dimension`
refusal stays among the route cases, the ledger's integration tests, where the
composition lives; and `test_stage.py` keeps its hand-written runtime double,
the file's convention and a seam the stage takes. `design.md`'s promotion
record still reads "Filled at closeout", which is closeout's.

Notes (section 11, the triage of implementation review 38): two fixes, each
outside the plan as the section built it, and proven as the note at section
14's end records.
- 38 F1: the site ledger's dimension sums and differences ran in the default
  decimal context, 28 significant digits, so a quota past 10^28 credits was
  rounded when a reservation was subtracted from it, against the requirement
  that credits are carried without rounding. `kit/site` now computes them, and
  the projection digest's normalization, in `market_site.exact`'s 80-digit
  context, which traps `Inexact`, and a declared capacity or claimed amount
  spanning more than 80 digits is refused where it is read;
  `arkhai-kit-site` is 0.15.1, the authority's and both API services' floors
  are raised to it, and its fourteen dependents' locks moved to it. D10 records the decision; the unowned row in
  `openspec/changes/README.md` is retired. Library integration (`kit/site`):
  `test_ledger.py` "a dimension past 28 digits is held and judged exactly"
  and "an amount spanning more than 80 digits is refused";
  unit: `test_projections.py` "canonical digest tells amounts past 28 digits
  apart"; library integration (authority): `test_keys_service.py` "a quota
  past 28 digits is left exactly".
- 38 F2: the purchase-time hold and the issuance built their credit claim
  separately, sharing only `CREDIT_DIMENSION`, and a hold the ledger refused
  is logged, not raised. Both now build it through the vocabulary's
  `arkhai_api.purchase.credit_claim`, and the authority's "a purchase beyond
  2^63 reserves quota" builds its hold through it, so the claim the stage
  makes is the one proven against the real ledger. Unit:
  `domains/api/tests/unit/test_purchase.py` "a purchase claims its credits
  only as the credit dimension"; `test_stage.py` asserts the stage's claim
  equals it. `arkhai-api` is 0.4.0 in this change, so no further bump.

Notes (section 11, the triage of pre-closeout review 44, against `0680e455d`):
one fix, outside the plan as the section built it.
- 44 F1 (blocking): 38 F1's guard counted an amount's coefficient digits, not
  the places they occupy, so `1e-90` (one digit) and a declared `1E+80` were
  admitted; a reserve of `1e-90` against `tokens: 5` committed its hold and
  then raised `Inexact` computing what it left, and every later snapshot of the
  site raised, answered 500. On the owner's decision (alternative (a)):
  `market_site.exact.carried` bounds every amount by the places its digits
  occupy — an integer part of at most 78 digits, at most 18 fractional digits —
  and is the one check `_to_decimal`, `_to_decimal_nonneg`, `_requested_units`
  (legacy single-quantity claims) and `_declared_amount` call, an amount beyond
  it refused (`invalid_amount` for a declaration, a `ValueError` naming the
  bound for a claim; 422 at the routes) with nothing written; the context is
  100 digits; both reserve paths compute what they leave (`_available_after`)
  before writing anything, an `ArithmeticError` refused. `arkhai-kit-site`
  stays 0.15.1, the change's one bump, unreleased, so its floors and its
  dependents' locks are as 38 F1 left them (`check-version-bumps` refused a
  second bump to 0.15.2). D10 records the decision.
  Library integration (`kit/site`, `test_ledger.py`): "a declared capacity
  beyond the bound is refused where it is read" and "a claim beyond the bound
  is refused and the site still reads", each over `2**300`, `1E+79`, `1e-90`
  and `1E-19`; "a legacy quantity beyond the bound is refused"; "amounts at the
  bound are held without rounding" (2^256 − 1 less 10^-18 fits 2^256 − 2 and
  not 2^256 − 1); "a reserve whose sums cannot be carried writes nothing" (the
  bound patched off, a `1e-120` claim refused with nothing held). Unit
  (`test_declarations.py`): a dimension beyond the bound is refused, one within
  it declared. A non-integral amount is stored as a float at rest, as before,
  so the exactness the change states is for integral amounts; a declared
  `Decimal` within the bound whose float is beyond it (only an in-process
  caller can pass one, as JSON and YAML numbers arrive as floats) is refused
  when it is read back, before `register_resource` commits — left as it is.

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

      Done. TypeScript: the client's results, `ConsumeItem`, `TokensApi.consume`,
      the gate's estimate and `GateConfig`'s `amountPerRequest` and
      `lowBalanceThreshold` are `bigint`. The client parses an answer with a
      `JSON.parse` reviver that takes each JSON integer from its source
      digits as a `bigint` and any other number as its source text (Node ≥
      22.6, the package's `engines`, gives the reviver the source; a runtime
      that gives none leaves numbers parsed, and a safe non-negative integer
      is then read, any other refused — no test runs that path, which Node
      never takes), so it reads a JSON integer or 1–78 digit text within
      2^256 − 1 exactly and an absent amount as 0, as the Python gate's
      `_whole` does but for a JSON `-0`, which Python reads as 0, and refuses
      a number written with a fraction, a sign or an exponent and any other
      text: a verify then denies, a
      consume fails closed `insufficient_credits`, and a batched item is
      reported `batch_unavailable`. It sends an amount as a JSON integer
      within 2^53 − 1 and text beyond; `gateConfigFromEnv` reads the two
      amounts as digits into `bigint`. Rust: the same fields are `u128`, read
      from a JSON integer within `u64` (serde_json holds no larger integer
      exactly, and refuses it) or 1–78 digit text that parses into a `u128`,
      with no `f64` path; a value beyond 2^128 − 1, which the Python gate
      carries, is refused as one the port cannot carry, as its README says.
      The estimate subtracts with `saturating_sub`, which decides as the
      signed subtraction did (synchronous at or under any threshold).
      Both ports' flush now requeues an item reported `batch_unavailable`
      unchanged, keeping its idempotency key, and an item the answer leaves
      out (a short or unparsable answer) the same way, as the Python gate
      does; before, the first minted a fresh key, which would debit twice a
      charge the service applied but whose answer was lost, and the second
      was dropped, its charge never billed — defects for a flush left
      unanswered before this change too, fixed here as small and
      understood, outside the plan. `GateConfig::from_lookup` gives the Rust
      configuration an injected environment, which `from_env` delegates to.

      Unit, TypeScript (31 passed, typecheck clean): `test/client.test.ts`
      through the client's injected `fetch` — `"9007199254740993"` and the
      JSON integer 9007199254740993 each read exactly, a text consumed
      balance read, `"amount":2` and `"amount":"10000000000000000"` sent, a
      batch's 2^53 − 1 and 2^53 sent by the rule, a verify refusing `1e3`,
      `5.0`, `-0`, `1.5`, `-1`, `"1.5"`, `"-1"`, `"1e3"`, `" 1"`, `true` and
      2^256 as text, a consume failing closed on `1e3`, a batched item reported
      unavailable, and the environment's amounts; `test/gate.test.ts` "a
      balance beyond 2^53 is estimated exactly" (2^53 + 1 less one charge
      batches above a threshold of 2^53 − 1, where a `number` estimate
      would go synchronous) and "a batched charge left unanswered is resent
      under its own idempotency key" and "a batched charge the answer leaves
      out is requeued". Unit, Rust (16 passed; the adapter's 2;
      clippy clean): `client.rs` tests call the reading and writing
      functions directly (text beyond 2^53 read exactly; an integer, null
      and absent read; a float, a negative, `"1.5"`, `"-1"`, `"1e3"`, `" 1"`,
      `""`, `true` and text beyond `u128` refused; the written forms; a
      result with an unreadable amount is none) — no Rust test drives
      `TokensClient`'s `verify`, `consume` or `consume_batch` mapping or its
      request bodies, which only the conformance session reaches;
      `config.rs` reads the two amounts exactly through `from_lookup`
      (`u128::MAX` among them); `gate.rs` "a balance beyond 2^64 is
      estimated exactly" (a value no `i64` holds), the resend under the same
      idempotency key and the requeue of an item the answer leaves out. `test-before` runs pytest only, so it shows
      neither port's tests failing before; at the round's base they do not
      typecheck or compile (`bigint`, `u128` passed where `number`, `i64`
      are taken), and the resend cases fail there by reasoning, each resend
      then carrying a fresh key.

      The conformance session's `ak_large` answers a verify of
      `"9007199254740993"` and a consume of `"9007199254740992"`, and its step
      expects the request allowed with one verify and one consume. In
      synchronous mode nothing in the step depends on the balance, so it
      shows only that each harness's real client accepts the text form over
      HTTP; a client reading it as 0 or rounding it would pass too. The
      ports' unit tests carry the exactness, as `conformance/README.md` now
      says. The session passes in all three: TypeScript, Rust
      (`tests/conformance.rs`), and the Python gate's `make -C
      domains/api/gate test` (140 passed, its conformance case included).
      The TypeScript package takes 0.2.0 and the Rust crate 0.2.0
      (incompatible public types, before 1.0.0), each lock beside it; `make
      check-version-bumps` reads only `pyproject.toml`, so neither is checked
      by it. Both READMEs say what the amounts are and the Rust one its bound.

      The section's fresh-context checks, declined and recorded as unowned
      rows in `openspec/changes/README.md`: the ports answer an unusable
      authority (unanswered, or an amount they cannot read) as a refusal of
      the key where the Python gate answers 503 `credits_unavailable` —
      their transport failures did so before this change, and adding the
      outcome is a behaviour of the ports' own, wider than exactness; and
      the conformance session, run synchronously with no request body
      recorded, pins neither exact holding nor the amounts' wire forms —
      carrying them needs a batched session and harnesses that record
      bodies in all three languages, a redesign of the trace.
- [x] 12.2 Verification point: `make -C domains/api test-middleware` and `make -C
      domains/api test`. End-to-end: none; no lane runs a port.

      Done: `make -C domains/api test-middleware` (TypeScript 31 passed; Rust
      16 unit, 2 adapter, 1 conformance passed) and `make -C domains/api test`
      (127 passed). End-to-end: none, confirmed; no lane runs either port.

Notes (section 12, handoff): `change-workflow run test-before` runs pytest
alone, so a TypeScript or Rust test cannot be shown failing before through it.
The ports' resend and omitted-item fixes touch the same flush loop as the
Python gate's `_settle_batch`, which stays the reference for them. Node's
`JSON.parse` gives a reviver the source text from Node 22 on, which the
TypeScript client's exact reading rests on; the package's `engines` already
require 22.6. Neither port's version is held by `make check-version-bumps`.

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

      Done. `scaled_base_units` multiplies, and `display_to_base_units` shifts,
      exact rationals read by one helper, `exact_amount`
      (`Fraction(Decimal(str(value)))`: building a `Decimal` from text never
      rounds, and the value leaves it before any arithmetic), so an integer
      quantity of any size scales exactly and a fractional count scales as its
      decimal text says, as `Decimal(str(x))` did within its 28 digits; a
      non-integral or negative product, or a value that is not a finite
      decimal (`True`, `3/2`, NaN), is refused with the same exception types,
      the non-integral messages now naming the inputs rather than printing
      the product; infinity, which escaped as an uncaught `OverflowError`
      before, is now refused as not numeric, like the rest. `display_to_base_units` had the same
      28-digit rounding through `scaleb`, and is in the same file: fixed with
      it, outside the task's letter. The VM buyer's `_exact_price` read prices
      by the same rule in its own copy; it now imports `exact_amount`, which
      the core buyer's public API names, so the core buyer takes 0.12.0 (new
      public API, one minor step from the landing branch's 0.11.0; it was
      0.11.1 in this change) and the VM buyer's lower bound on it rises to
      0.12.0 (the VM buyer is already 0.15.1 in this change). `make lock`
      relocked every project that takes the core buyer. The negotiation
      request's `unit_count` is the caller's value, passed to
      `scaled_base_units` and echoed into the outcome unchanged; a resume
      sets it to None and reads the prior run's totals (read from the code,
      `negotiate_with_seller`'s resume path; no test drives a resume here).

      Unit (`core/buyer/tests/unit/test_uint256_wire_amounts.py`,
      `TestScalingIsExactAtAnyMagnitude`): 10^20 at one base unit scales to
      exactly 10^20; a 30-digit rate times 3 and a 30-digit price at 18
      decimals keep every digit; a VM count of 2.25 at 4 scales to 9; 0.1 at
      18 decimals is 10^17; a count of `True`, `"3/2"`, NaN or infinity and a
      price of `"3/2"` are refused; a negative exponent shifts down exactly.
      No test drives the negotiation request: `negotiate_with_seller` offers
      no transport seam but its private `_authenticated_json`, so that the
      request's opening amount is `scaled_base_units`' result is read from
      the code. At the round's base (`test-before`)
      the two 30-digit cases fail on their assertions (the rounded products)
      and the NaN and infinity counts fail (refused as not whole, or
      overflowing in `int`); the rest pass there too — the 10^20 figure is
      within `Decimal`'s 28 digits, so it pins the scenario rather than shows
      the defect. The existing cases pass unchanged. Library suites on the
      rebuilt wheelhouse: `make -C domains/vms/buyer test` (349 passed) and
      `make -C domains/vms/storefront test` (unit 1170 passed, 1 skipped;
      integration 747 passed), which import the VM buyer's amount codec.
- [x] 13.2 Verification point: `make -C core test`. End-to-end: the VM lane's buyer
      scenarios (`e2e-tests/tests/e2e/roles/scenarios/vms/test_buy_oneshot_buyer_cli.py`),
      which scale per-unit prices and must be unchanged.

      Done: `make -C core test` whole (core 203, core buyer 366, storefront
      265, storefront client 120 passed). End-to-end: the VM lane's buyer
      scenarios, as planned; none ran here. Their deal is one hour, and their
      prices scale through `display_to_base_units` at 18 decimals, which the
      unit cases cover.

Notes (section 13, handoff): the fresh-context check found the first version,
`Fraction(str(value))`, accepting rational text (`3/2`) the old code refused and
diverging from the VM buyer's own exact reader; both now share
`exact_amount`. Callers pass prices as floats or base-unit integers and counts
as floats, ints or None; none passes text.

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

      Done. `buy` gives the negotiation hook `unit_count=int(quantity)`,
      `negotiate` gives a fresh negotiation `int(quantity)` and scales a
      resumed run's per-credit bounds by the quantity with core's
      `scaled_base_units` (exact, inside the command's existing
      `RuntimeError` handling), where it multiplied floats; the Alkahest
      stage gives its settle hook `unit_count=int(run.quantity)`. A resume
      reads the quantity from its recorded provision terms as before, and
      the existing resume case (`test_payment_cli_resume_uses_recorded_selection_without_fresh_admission`)
      passes unchanged. A resumed run's scaled bounds decide the policy's
      answers to the seller's later counters — under `bisection` the
      counter it sends — and no case drives a resume beyond 2^53: under
      the default `listed_price` policy, which the CLI tests run, a resume
      replays its pending action and the bounds decide nothing a test can
      observe, and the tests' fixture does not configure `bisection`
      (`buyer.toml`'s `[negotiation] policy`). `buy`'s `int(quantity)` has
      no case of its own either: its hook is built inside the registered
      command, reachable only by patching the names the module imported.
      The two commands are closures registered on a composed CLI, which
      only a domain's buyer composes, so the negotiation case lives with
      the API-credits buyer's CLI tests rather than in
      `domains/api/buying/tests/unit/`, whose library has no registry,
      listing or seller doubles: application integration,
      `domains/apicredits/buyer/tests/test_negotiate_cli.py` (the buyer's
      command line driven in process, the seller a signed transport
      double, as the file's other cases are) "a quantity beyond 2^53 opens
      at its exact amount" (10^20 + 1 credits at one base unit open at
      `"100000000000000000001"`). Unit,
      `domains/api/buying-alkahest/tests/unit/test_buy_session.py`
      "settlement scales by the quantity as an integer" (the settle hook
      receives the integer 10^20 + 1); it replaces the settle path's
      adapter factories on the module, as the file's settle case does,
      since `settle` builds them with no seam the stage injects. At the
      round's base (`test-before`, the API-credits buyer's with
      `TEST_BEFORE_DIST=dist-domains` so the buying wheels are the base's)
      both fail on their assertions: the opening reads
      `"100000000000000000000"` and the hook `1e+20`. The buying library is
      0.5.0 and its Alkahest package 0.3.0 in this change already; no
      further bump.
- [x] 14.2 The inference lane prices a request beyond 2^53 base units (a request rate
      of `10000000000000000` in `storefront.inference.lane.toml`) and
      `e2e_inference_deal` buys a quantity beyond 2^53, asserting the delivered
      balance and each charge exactly. First confirm the lane's buyer holds enough of
      the lane token (`dev-env`); if it cannot, record why in this task's note and
      prove the purchase at application integration in
      `domains/inference/storefront/tests/integration/test_materialization_delivery.py`
      instead (D17).

      Done, end to end; the fallback was not needed. The lane's buyer
      (Anvil account #1) is funded 1,000 × 10^18 base units of the lane
      token by `dev-env/generate_state.py` (`FUNDING`), and the scenario
      spends about 7 × 10^16 of them. The lane's `stub-instruct` offer
      charges a request `10000000000000000`; the other route's offer keeps
      1, so its steps are unchanged. The stub route's quota in the lane's
      `routes.inference.lane.yaml`, `units: 100000000`, becomes 10^18, beyond
      2^53 and within 2^63 − 1, enough for every purchase; the full stack's
      `routes.inference.yaml` keeps 10^8, and
      `test_domain_stack_configuration.py`, which holds the lane's first route
      equal to the stack's, now sets the quota aside and holds the lane's
      beyond 2^53. `e2e_inference_deal` buys 4 × 10^16 + 1 credits
      (`QUANTITY`), asserts the delivered balance exactly and the option's
      request charge as 10^16, answers four requests and then a 402, and its
      top-up of 3 × 10^16 must report a balance of exactly 3 × 10^16 + 1.
      The charge, 10^16, is exact in a double; what a double cannot hold are
      the odd balances, the bought 4 × 10^16 + 1 and the topped-up
      3 × 10^16 + 1, so those are the scenario's evidence of exactness.
      Not run here: the lane runs under a fixed Compose project name and host ports that other changes in flight
      on this host share. It collects (`--collect-only`). The lane profile
      test (`e2e-tests/tests/unit/test_lane_time_profiles.py`) now holds the
      lane's first offer to the stack's but for that one request rate; it and
      `test_domain_stack_configuration.py` pass (58). `TESTING.md`'s account
      of the scenario says what it asserts.
- [x] 14.3 Verification point: `make -C domains/api test`, `make -C
      domains/inference test`. End-to-end: `e2e_inference_deal` (an 18-decimal-token
      purchase and charges beyond 2^53, settled through Alkahest), `e2e_credits_deal`
      and `e2e_credits_payment_deal`.

      Done, on a wheelhouse rebuilt from this branch: `make -C domains/api
      test` (127), `make -C domains/api/buying test` (77), `make -C
      domains/api/buying-alkahest test` (36), `make -C domains/apicredits/buyer
      test` (76) and `make -C domains/inference test` whole (domain 215,
      service 62, storefront 131, buyer 29, gateway 40), all passing. `make -C
      e2e-tests test-unit` passes but for what this macOS host cannot run:
      `test_vm_guest_isolation.py` fails to collect (a Linux socket
      attribute), and the two lane-hold cases that collect it in a
      subprocess fail with it. End-to-end, as planned, none run here:
      `e2e_inference_deal` as 14.2 reworks it, and `e2e_credits_deal` and
      `e2e_credits_payment_deal`, whose buyers pass the quantity as an
      integer now.

Notes (section 14, handoff): only the lane sells beyond 2^53; the full
stack's routes keep their quota and its storefront a request rate of 1.
The fresh-context check's findings: fixed, the resume claim (corrected in
14.1), the CLI case's level (application integration), the scenario's and
`TESTING.md`'s exactness claims (the odd balances, not the charge), and a
false comment on the full stack's quota (the stack's quota restored, the
stack test setting the quota aside); a `buy` case that patched the
imported `make_negotiate_hook` and `run_buy` was dropped. Declined: moving
the negotiation case into `domains/api/buying/tests/unit/`, which has no
registry, listing or seller doubles to drive the command; and a settle-hook
seam for the Alkahest stage, whose existing settle case patches the same
module names — a seam is a refactor of the stage beyond this section. The inference lane is the
first to sell amounts past 2^53 end to end, so its first run is the first
evidence that the gateway's charges, the authority's balances and the buyer's
records hold them through a deployed stack; validation's local and pipeline
lanes run it.

Notes (the triage of implementation review 38, against `33fe2c128`): the
round's fixes are 38 F1 and F2 (section 11's note), F3 (section 9's note), and
two that concern no section:
- 38 F4: the inference storefront declared `arkhai-api>=0.3.0` and
  `arkhai-api-client>=0.2.0`, and the API-credits storefront
  `arkhai-api-client>=0.2.0`, below the releases whose exact amounts their
  issuance digests and signs; held only through `arkhai-api-selling`'s floors.
  Raised to `arkhai-api>=0.4.0` and `arkhai-api-client>=0.3.0`, the
  API-credits storefront's test-only `arkhai-api` floor left as it is, and
  both relocked. Both storefronts are already bumped in this change.
- 38 F5: the `local` waiver (workflow log seq 31) held "while the change
  touches nothing under domains/bare_metal", but the change bumps the
  bare-metal storefront and buyer, moves their exact pins and relocks four
  bare-metal projects; this triage's relock moves the storefront's and the
  provisioning adapter's locks again, to `arkhai-kit-site` 0.15.1. On the
  owner's word the condition is restated as "touches domains/bare_metal only
  through dependency pins, versions and locks", with the bare-metal
  storefront and buyer suites run at the fix's head and recorded here.

Evidence, each suite through its `make test` against the rebuilt wheelhouse:
`kit/site` 482 passed (library integration and unit); `domains/api` 128 passed
(unit); the authority 304 passed (library integration); the Arkhai-payments
stage 10 passed (unit); the API-credits service 165 passed and storefront 305
passed (application integration); the inference service 62 passed and
storefront 131 passed; the bare-metal storefront 788 passed and buyer 88
passed. `change-workflow run test-before` at `33fe2c128`: `kit/site`'s ledger
and projection cases fail there (the remainder read as
999999999900000000000000000000, and one digest for 10^30 and 10^30 + 7), and so
does the authority's quota case, once `.dist`'s 0.15.1 wheel was set aside for
the run, since the base's floor admitted it; the credit-claim unit case fails
to import there. The API-credits service's signed-boundary case passes there,
as section 9's note says.

The fresh-context check of the fixes' diff against `33fe2c128` found, all
fixed: a declared capacity past 80 digits, which nothing bounded, would raise
`Inexact` in every later snapshot rather than be refused (now refused where it
is read, with a case); `design.md` calling such a result refused where it
raised; D10's new F2 sentence breaking the "So do the readers" sentence after
it (moved after it); "fifteen" dependents' locks where fourteen moved; and an
overlong docstring line. It found the rest compliant: every `kit/site`
dimension sum, difference and normalization goes through the exact context,
fractional compute dimensions compute as before, `credit_claim` equals both
callers' earlier claims, and no package whose contents changed is left
unbumped against the change's base. After its fixes `kit/site` 482 passed, the
authority 304 and the API-credits service 165.

`change-workflow run pre-commit` ended with the host's known failures only:
`validate-local` at `test-bare-metal-iac` (the Linux-only bare-metal
provisioning suites, the `local` waiver's reason) and the skills check at the
engineering-guidance-intake Codex link; `after-functional-change` and
`check-packaging` passed, `openspec validate --strict` found the change valid,
and `make check-repository` passed every check.

Notes (the triage of pre-closeout review 44, against `0680e455d`): the
round's fix is 44 F1 (section 11's note), and two that concern no section:
- 44 F2: `kit/site`'s exactness and its bound were stated by no `site-capacity`
  requirement while D10 said the capability took no delta. A `site-capacity`
  delta modifies "Multidimensional capacity accounting" to state the bound, the
  exactness of integral amounts within it and the refusal with nothing written,
  with two scenarios; the proposal names `site-capacity` among its capabilities,
  its Impact and its knowledge to promote; D10 is corrected; 15.9 gains the
  companion's destination and the delta's merge.
- 44 F3: the `local` waiver's condition as 38 F5 restated it, "touches
  domains/bare_metal only through dependency pins, versions and locks", is
  still recorded only here; it holds at this fix too, which changes nothing
  under domains/bare_metal, the bare-metal storefront and provisioning adapter
  taking the fixed `kit/site` through the 0.15.1 their locks already name. The restated
  waiver is the orchestrating session's to append to the workflow log beside
  seq 31, before this fix's validation.

Evidence, each suite through its `make test` against the rebuilt wheelhouse, at
the fix's final sources (the dependents' suites first ran under a second bump to
0.15.2, which `check-version-bumps` refused; the fast ones ran again under
0.15.1, as the last paragraph records): `kit/site` 499 passed (library integration and unit); the
authority 304 passed (library integration); the API-credits service 165 passed
and the inference service 62 passed (application integration); the VM
storefront 747 passed, the bare-metal storefront 788 passed and buyer 88
passed; `domains/compute/delivery` 147 passed and `kit/fulfillment` 215 passed.
`change-workflow run test-before` at `0680e455d`: `test_ledger.py` 11 failed,
181 passed — the exponent-form declarations and claims and the legacy quantity
are not refused there (six did not raise, one returned no match), the at-bound
and defence cases raise `Inexact`, and the two `2**300` cases are refused under
the old message; `test_declarations.py` 4 failed, 19 passed.

The fresh-context check of the fix's diff against `0680e455d` found, fixed: the
delta stated exactness for every amount within the bound, while a non-integral
one is stored as a float (now stated for integral amounts); a legacy
single-quantity claim never reached the bound (now checked in
`_requested_units`, with a case); D10 named `invalid_amount` for a claim's
refusal, which is a declaration's code; the at-bound case asserted only that
the site read (now that what is left fits 2^256 − 2 and not 2^256 − 1); and an
import out of order. Declined: a declared `Decimal` within the bound whose float
at rest is beyond it is refused when read back rather than where it is read
(section 11's note). It found the rest compliant: `carried` on zero, uint256's
maximum, the bound's edges, exponent forms, trailing zeros, NaN and infinities;
every amount the arithmetic reads goes through it; both reserve paths refuse
before writing, the resize leaving the superseded reservation held; no
dimension arithmetic outside `market_site.exact`; and only `kit/site` changed
and carries the change's one bump.

`change-workflow run pre-commit` first refused a second bump of `kit/site` to
0.15.2 (`check-version-bumps`: one bump per change), so the fix stays in the
unreleased 0.15.1; run again, it ended with the host's known failures only:
`validate-local` at `test-bare-metal-iac` (the Linux-only bare-metal
provisioning suites, the `local` waiver's reason) and the skills check at the
engineering-guidance-intake Codex link; `after-functional-change` and
`check-packaging` passed, `openspec validate --strict` found the change valid,
and `make check-repository` passed every check. After it, the authority 304,
the API-credits service 165, the inference service 62, the bare-metal buyer 88
and `kit/site` 499 passed again against the rebuilt 0.15.1 wheel.

Notes (the triage of pre-closeout review 49, against `d16295e2c`), two fixes that
concern no section:
- 49 F1: `_resource_capacity` applies the bound to every stored capacity it reads,
  so a row a released `kit/site` (0.14.0, 0.15.0) stored beyond it made every
  snapshot and admission at the site raise, and its re-declaration too. On the
  owner's word (relayed): such a resource is offered, scheduled onto, admitted
  against and assigned for settlement by nothing, and logged
  (`_log_capacity_beyond_bound`), as a pool-less row is; the operator's view
  reports its capacity as stored (`_stored_capacity`) with nothing available; a
  re-declaration reads the stored row without the bound, compares it as a change,
  and repairs it, its event releasing the whole new capacity. The fresh-context
  check found the same failure for a hold a released version stored beyond the
  bound (a claim of `1e-200`, which 0.15.0 held, raises `Inexact` against any
  ordinary capacity); `_stored_beyond_bound` excludes a resource for either, and
  releasing the hold repairs it. A deal already held on such a resource waits for
  the repair. D10, the `site-capacity` delta (two scenarios) and the proposal's
  Impact say so.
- 49 F2: the bound refuses declarations and claims 0.15.0 accepted, some of which
  it computed exactly, so `arkhai-kit-site` takes the minor bump, 0.16.0 in place
  of 0.15.1, still the change's one bump; the authority's, the API-credits
  service's and the inference service's floors are `>=0.16.0`, and `make lock`
  relocked the fifteen projects naming it, two bare-metal ones among them, only
  in `arkhai-kit-site`'s version (within the `local` waiver's condition, seq 80).

Evidence, each suite through its `make test` against the rebuilt wheelhouse:
`kit/site` 504 passed (library integration and unit); the authority 304 passed
(library integration); the API-credits service 165 passed and the inference
service 62 passed (application integration); `kit/fulfillment` 215 passed,
`domains/compute/delivery` 147 passed, the VM storefront 747 passed and the
bare-metal storefront 788 passed. `change-workflow run test-before` at
`d16295e2c`: `test_ledger.py` 5 failed, 192 passed — the two stored-capacity
cases and the stored-hold case raise on the snapshot, and the two re-declaration
cases raise reading the stored row.

The fresh-context check of the diff against `d16295e2c` found, fixed: a stored
hold beyond the bound still broke the site's reads (now excluded, with a case);
the operator's view summed an excluded resource's holds before checking (now
skipped); the admission half of the first case passed only while the stored row
happened to sort first, its `updated_at` rewritten by the store (now set
explicitly, and every exclusion's log line asserted); scheduling and settlement
exclusions had no case (now asserted); D10 and the delta did not name
scheduling (now named). It found the rest compliant: every computing read of a
stored capacity excludes such a row first or cannot reach it; the repair's
event is computed from zero, with no arithmetic on a stored value; the stored
shape is the one 0.15.0 wrote; every lock names 0.16.0 and
`check-version-bumps` passes against the landing branch.

`change-workflow run pre-commit` ended with the host's known failures only:
`validate-local` at `test-bare-metal-iac` (the Linux-only bare-metal provisioning
suites, the `local` waiver's reason) and the skills check at the
engineering-guidance-intake Codex link; `after-functional-change` and
`check-packaging` passed, `openspec validate --strict` found the change valid,
and `make check-repository` passed every check.

## 15. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts),
in that guidance's order. Closeout changes documentation only; a part needing a code
edit returns the change to implementation.

- [ ] 15.1 **Comment hygiene.** `change-workflow check change-names
      price-api-family-options-in-shared-envelope`, `change-workflow check
      task-references price-api-family-options-in-shared-envelope`, and `make
      check-comment-hygiene`.
- [ ] 15.2 **Import placement.** Every import sections 1–14 (3a included) and their review rounds
      added is module-level, or its note records why not.
- [ ] 15.3 **Documentation compliance.** Re-check D1–D17 against the placement rules
      and the destinations 15.9 names; the deltas state current behaviour and record
      no decision history.
- [ ] 15.4 **Narrative compression.** Shorten the notes of sections 1–14 (3a included) and their
      review rounds to what a later reader needs.
- [ ] 15.5 **Roadmap currency.** In `docs/development/ROADMAP.md`'s Goal 10, remove
      this change's gap row and absorb its result into the current state (usage rates
      in each option's price, no rate card, quantities and balances exact beyond 2^53),
      and rewrite the paragraph on a monetary `asking_rate` per million tokens to what
      the usage rates now make of it; name the update in the design-promotion record.
- [ ] 15.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, its notes rewritten; the
      unowned row for `rate_card.asset` that it owned is gone; the inference goal's
      graph lines unchanged, since dependents are released at archive cleanup;
      `change-workflow check index`; name the update in the design-promotion record.
- [ ] 15.7 **Packaging.** `make check-packaging`, then `make check-architecture-change
      CHANGE=price-api-family-options-in-shared-envelope`; the change owns no
      architecture row. `make check-agent-skills` only if the change touched
      `.agents/`, `.claude/` or `.codex/`.
- [ ] 15.8 **End-to-end pipeline.** Record the latest passing validation's pipeline
      run, with `e2e_inference_deal`, `e2e_credits_deal` and `e2e_credits_payment_deal`
      as the scenarios that exercise the change, and the VM buyer scenario of 13.2.
- [ ] 15.9 **Promotion.** Write, and complete the design-promotion record in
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
- [ ] 15.10 **Guidance placement.** The plan adds no guidance edit; confirm the
      change made none, or read each against the layer test and adjacency and
      record the reading; then `make check-guidance` and `change-workflow check
      guidance`.
- [ ] 15.11 **Documentation citations.** `make check-doc-citations
      CHANGE=price-api-family-options-in-shared-envelope` and `make check-citations
      CHANGE=price-api-family-options-in-shared-envelope`, every citation resolved;
      then `change-workflow openspec validate
      price-api-family-options-in-shared-envelope --strict`.
- [ ] 15.12 **Archival.** `change-workflow openspec archive
      price-api-family-options-in-shared-envelope -y`, merging the deltas; then read
      each permanent `spec.md` it touched against the shipped code and fix text behind
      it there.
