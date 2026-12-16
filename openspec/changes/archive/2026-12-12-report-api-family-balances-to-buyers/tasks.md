# Tasks

Each section bumps every package it changes once for the change, as
`docs/guidance/repository/package-versions.md` and `make check-version-bumps`
hold (D10); a package an earlier section bumped is not bumped again. No
section adds a migration or changes a stored form (D10).

## 1. The authority's owner read

Delivers `GET /api/v1/owners/{owner}/keys` at both api-family authorities and
its typed client call. Implements D3, D4 and D9 (the read answers the
authority's own record), and `api-family`, "The authority answers an owner's
keys".

Touches `domains/api/contracts` (`operations.py`, `routes.py`, `models.py`),
`domains/api/authority` (`keys_service.py`, `route_services.py`),
`domains/api/client` (`client.py`), and the two service roots' key bindings
(`domains/inference/service/src/inference_service/controllers/keys_controller.py`,
`domains/apicredits/service/src/apicredits_service/controllers/keys_controller.py`).

- [x] 1.1 Declare the read in `arkhai_api_contracts`: the operation
      `owner_keys_list` in `operations.py`; its declaration in
      `AUTHORITY_ROUTES` (`routes.py`) as plain data — `GET`,
      `/api/v1/owners/(?P<owner>[^/]+)/keys`, roles `seller`,
      `path_resource: owner`, `exact_retry` rerun (D3); and the wire model
      `OwnerKeysResponse` in `models.py` — each key's `key_id`, `status`,
      `balance`, `scope` (`service`, `resource_id`, or `null`), `route`
      (`base_url`, `enabled`, or `null`) and `recent_usage` (`amount`,
      `occurred_at`), strict and refusing an unknown field, with no
      idempotency key (D4). Unit tests in `domains/api/contracts/tests/unit`:
      the declaration's fields, and the model accepting D4's example and
      refusing a usage entry carrying an idempotency key.
- [x] 1.2 Answer it in `KeysService` (`keys_service.py`): read the owner with
      `principal_identity`, refusing one that is not the canonical principal
      text — an unknown scheme, an identifier its scheme refuses, a
      non-canonical form — as an error the route service answers `400`
      naming the owner (D3); match the stored `owner_scheme` and `owner_id`
      exactly, so a key with no owner never matches; order keys by
      `created_at`, then `key_id`; give each key its first grant's `service`
      and `resource_id` as `scope`, `null` when either is `null`; its route
      as the endpoint record's `base_url` and the declared `enabled` the
      ledger's `list_resources` reads for the scope's resource, `null` when
      the scope is `null`, there is no endpoint record, or no declaration;
      and its twenty newest consumption events, newest first (D4). Read it
      holding `MUTATION_LOCK`, then the ledger's serialization, in a
      registration's order (`RouteLedger.register_resource`), so balance,
      usage and route are one snapshot (D3). Library integration tests in
      `domains/api/authority/tests/integration` against the authority's
      database: two keys of one owner across two routes; a key of another
      scheme with the same identifier not answered; an owner-less key not
      answered; an owner that is not canonical refused; a grant naming no
      resource answered with `scope` and `route` `null`; a withdrawn route
      answered `enabled: false` with its address; a resource with no
      endpoint record answered `route: null`; usage capped at twenty, newest
      first; and a consume and a registration racing the read seen whole or
      not at all.
- [x] 1.3 Add the route service method to `AuthorityRouteService`
      (`route_services.py`), refusing a non-canonical owner `400` through
      `RouteRefusal`, and bind it in both service roots' `keys_controller.py`
      under the declaration; add `list_owner_keys(owner: Identity)` to
      `AuthorityClient` and `SyncAuthorityClient` (`client.py`), writing the
      owner as the profile writes it into the one path segment the
      declaration signs as its resource and parsing `OwnerKeysResponse`.
      Unit tests in `domains/api/client/tests/unit` for the request it signs
      (operation, resource the whole owner, escaped segment); application
      integration through the typed client in each service root's
      `tests/integration` (as `test_signed_authority.py` does): the seller
      reads an owner's keys, the operator reads them, a buyer's or a gated
      service's signature is refused, and a non-canonical owner is refused
      `400` naming it.
- [x] 1.4 Verify the section: `make -C domains/api/contracts test`, `make -C
      domains/api/authority test`, `make -C domains/api/client test`, `make -C
      domains/inference test-service` and `make -C domains/apicredits
      test-service`; `make check-architecture`; `change-workflow run pre-commit
      report-api-family-balances-to-buyers`.
      End-to-end: none exercises the owner read; the lanes are unchanged
      (D9), and balance assertions through it are
      `strengthen-inference-end-to-end`'s. None owed here.

### Section 1 notes

- **1.1.** `owner_keys_list` and its `AUTHORITY_ROUTES` declaration;
  `OwnerKeysResponse` with `OwnerKey`, `KeyScope`, `KeyRoute` and `KeyUsage`,
  each `extra="forbid", strict=True`, `scope`, `route` and `recent_usage`
  required even when null or empty, `occurred_at` ISO 8601 text (strict
  Python-mode validation refuses text for a datetime). Outside the plan: the
  `400`'s code `OWNER_INVALID = "owner_invalid"` in `refusals.py`. The
  contracts' recorded baselines (`routes.json`, `openapi.json`,
  `route_contracts.json`) were re-recorded, additions only. Unit:
  `test_routes.py`, `test_models.py`; 129 passed.
- **1.2.** `KeysService.list_owner_keys` raises `InvalidOwner` (a
  `ValueError`) naming the owner, then reads under `MUTATION_LOCK` and the
  ledger's `serialized()`: `list_resources()` for each declaration's `enabled`,
  the keys by exact `owner_scheme`/`owner_id` ordered by `created_at`,
  `key_id`, each key's creating grant (`_creating_grant`, split out of
  `_first_grant`), its endpoint record, and its `RECENT_USAGE = 20` newest
  events. `ReportingLock` moved into `route_authority.py`. Library integration
  (`domains/api/authority/tests/integration/test_owner_keys.py`, and the
  registration race in `test_route_interleavings.py`) covers every case 1.2
  names, a moved route, and a consume paused before its commit; 298 passed.
- **1.3.** `AuthorityRouteService.list_owner_keys` maps `InvalidOwner` to
  `RouteRefusal(400, owner_invalid)`; both service roots bind
  `GET /owners/{owner}/keys`; `list_owner_keys(owner: Identity)` on both
  clients writes `principal_text(owner)` as the one escaped, signed path
  parameter. Unit: `domains/api/client/tests/unit/test_request_binding.py`
  (64 passed), `domains/api/authority/tests/unit/test_route_services.py`.
  Application integration (`test_owner_keys.py` in both services, 7 passed
  each): seller and operator read; buyer, gated application and gateway
  refused `403`; a non-canonical owner refused `400`, by a raw signed request
  on the rejection path alone (14 F4), the body naming the owner shown at unit
  level.
- **1.4.** Contracts 129, authority 298, client 64, inference service 69,
  API-credits service 165 passed; `make check-architecture` passes; gate 121
  and selling 372 run by hand. `change-workflow run pre-commit` failed only on
  causes outside the change (see 5.1 and 5.8): `make test` stopping at
  `domains/bare_metal/provisioning/iac`'s `/proc` tests on this macOS host,
  and the skills check's missing `.codex/skills/` link. Versions:
  `arkhai-api-contracts` 0.7.0, `arkhai-api-authority` 0.5.0,
  `arkhai-api-client` 0.3.0, `arkhai-inference-service` 0.3.0,
  `arkhai-apicredits-service` 0.11.0. End-to-end: none, as planned.

## 2. The buyer key route on both storefronts

Delivers `GET /api/v1/keys` on the API-credits and inference storefronts,
relaying the owner read for the signer. Implements D1, D2, D5 and D9, and
`api-family`, "A buyer reads its own keys through its storefront".

Touches `domains/api/contracts` (a module declaring the storefront operation
both sides share), `domains/api/selling` (`admission.py`,
`route_services.py`), and each storefront's controllers
(`domains/apicredits/storefront/src/apicredits_storefront/controllers/`,
`domains/inference/storefront/src/inference_storefront/controllers/`, a keys
controller each, registered as their other routers are).

- [x] 2.1 Declare the storefront operation `buyer_keys_list` and its path,
      `GET /api/v1/keys`, once in `arkhai_api_contracts`, in a module of its
      own beside the authority's declarations and not among
      `AUTHORITY_ROUTES`, as `storefront_client.settlement_routes` declares
      the settlement operations both sides share (D5); its response is
      `OwnerKeysResponse` (section 1). Unit test that the declaration is not
      an authority route and names the buyer role.
- [x] 2.2 Add the route's admission to `selling`'s `ROUTES`
      (`arkhai_api_selling.admission`), `Declaration(_BUYER, RERUN)` with no
      target, read from the shared declaration's operation (D5); add the
      route service to `route_services.py`: read the authority's owner read
      for the verified signer's canonical principal through the storefront's
      authority client and return it unchanged, keeping nothing (D1, D2);
      refuse `503 key_authority_unavailable`, with a hint as
      `listing_source_unavailable` carries, on no readable answer — a
      transport error, a `5xx`, an answer that does not parse or cannot be
      authenticated — and `502 key_authority_refused`, naming the
      authority's error, when the authority refuses the call, neither
      carrying a key; `503` while the storefront is not initialized, as its
      other routes answer (D5). Unit tests in
      `domains/api/selling/tests/unit` for each answer over a stubbed
      authority client, and that the route stores nothing.
- [x] 2.3 Bind the route in both storefronts' controllers, as each binds its
      settle routes. Application integration tests in each storefront's
      `tests/integration` over a stubbed authority, through a signed buyer
      request: a buyer reads its keys after a purchase; a second read after
      a charge and after a top-up carries the authority's balance at each
      read; a route whose address changed answers the new address while the
      delivery's record keeps the issued one; another principal is answered
      none of the buyer's keys; the authority unreachable answers `503
      key_authority_unavailable`; the authority refusing answers `502
      key_authority_refused`; and the operator's signature is not admitted
      as the buyer.
- [x] 2.4 Verify the section: `make -C domains/api/contracts test`, `make -C
      domains/api/selling test`, `make -C domains/inference test-storefront`
      and `make -C domains/apicredits test-storefront`; `make
      check-architecture`; `change-workflow run
      pre-commit report-api-family-balances-to-buyers`.
      End-to-end: none exercises the buyer key route; the lanes are
      unchanged, and asserting balances through it is
      `strengthen-inference-end-to-end`'s. None owed here.

### Section 2 notes

- **2.1.** `arkhai_api_contracts.storefront_routes`: `StorefrontRoute`,
  `BUYER_KEYS_LIST`, `STOREFRONT_ROUTES`, and the refusal codes
  `KEY_AUTHORITY_UNAVAILABLE` and `KEY_AUTHORITY_REFUSED`; a module of its own
  because every upper-case name in `operations.py` must be an authority
  operation. Unit: `test_storefront_routes.py`; 132 passed.
- **2.2.** `ROUTES[BUYER_KEYS_LIST.operation] = Declaration(_BUYER, RERUN)`,
  no target. `KeyRoutes` in `route_services.py` returns
  `list_owner_keys(principal)` unchanged; `503 key_authority_unavailable` on
  `AuthorityAuthenticationError`, an `AuthorityError` `>= 500`, an
  `httpx.HTTPError`, a `JSONDecodeError` or a `ValidationError` (only the
  error's type logged for the last two); `502 key_authority_refused` naming
  the reason for any other `AuthorityError`; `503` uninitialized. Unit
  (`domains/api/selling/tests/unit/test_route_services.py`): seven `503`
  causes, three `502` refusals, nothing kept, the admission row's role the
  declaration's; 386 passed. `arkhai-api-selling` 0.9.0.
- **2.3.** `controllers/keys_controller.py` in each storefront, registered
  beside the settle routers; `KEY_ROUTES` reads
  `resolved_settlement_composition.credits_client`. `arkhai-inference-storefront`
  0.3.0, `arkhai-apicredits-storefront` 0.26.0; inference's stale test-only
  `arkhai-api-contracts>=0.5.0` removed. Application integration
  (`tests/integration/test_buyer_keys.py` in each, over an authority scripted
  at its HTTP boundary behind a real `AuthorityClient`) covers every case 2.3
  names; the operator case is a `PartyRoute` row in each
  `test_administrator_reach.py`. Route enumeration tests classify the route;
  the API-credits storefront's baselines were re-recorded, additions only.
  Inference 116, API credits 307 passed.
- **2.4.** Contracts 132, selling 386, selling-alkahest 41,
  selling-arkhai-payments 9, inference storefront 116, API-credits storefront
  307 passed; `make check-architecture` passes; pre-commit as in 1.4.
  End-to-end: none, as planned.

## 3. The buyer command `keys`

Delivers `keys` in every api-family domain's command group. Implements D8,
and `api-family`, "The buying library reports a principal's keys".

Touches `domains/api/buying` (`pyproject.toml`, `commands.py`, a module for
the keys read and its rendering), and the run-log readers it reuses
(`arkhai_api_buying.common.make_run_publisher_principals_refresh`,
`core_buyer.deal_helpers.load_deal_context`), unchanged.

- [x] 3.1 Add `arkhai-api-contracts` to `arkhai-api-buying`'s dependencies,
      with its lower bound, and the buyer's typed call for the storefront
      route built on the shared declaration (section 2), signing as the
      buyer and verifying the answer against a given principal set (D5).
      `make check-architecture` passes the new edge; a unit test that the
      call signs the shared operation and parses `OwnerKeysResponse`.
- [x] 3.2 Choose the storefronts and their principals from the buyer's
      delivery run logs for the domain (D8): each run's agreed attempt's
      `seller_url`, read as `load_deal_context` reads it, so a `market buy`
      run that negotiated with several storefronts gives only the one it
      agreed with; per storefront URL, the principals recorded last by the
      run whose delivery was recorded last, a `publisher_trust_refreshed`
      replacing the agreed ones; no storefront the buyer has no run for;
      `--seller-url` narrowing to one recorded storefront and refusing one
      no run records. Unit tests over run logs for each rule.
- [x] 3.3 Register `keys` in the buying library's command group beside
      `credentials show` (`commands.py`). Read each chosen storefront once;
      on an answer that does not authenticate, refresh its principals once
      through the run's signed listing refresh, recording
      `publisher_trust_refreshed` when they changed, and verify again (D8).
      Print each storefront's keys under the domain's label — balance,
      scope, route and recent usage — or, with `--json`, D4's model per
      storefront. On `503 key_authority_unavailable`, an answer that still
      does not authenticate, or a refresh that fails, print that
      storefront's keys from the buyer's own `credentials_delivered` events
      — key id, delivered address, balance at delivery — marked as the
      buyer's record and not current; report any other refusal by its code;
      exit non-zero unless every storefront asked was read. Print no
      delivered secret. Unit tests in `domains/api/buying/tests/unit`: two
      storefronts listed; a `503` falling back to the buyer's record and
      exiting non-zero; a rotated principal recovered by one refresh and
      recorded; an answer neither principal set verifies falling back;
      `502 key_authority_refused` reported by its code; the group carrying
      `keys` for both domains' plugins; no secret in the output.
- [x] 3.4 Verify the section: `make -C domains/api/buying test`, `make -C
      domains/inference test-buyer` and `make -C domains/apicredits
      test-buyer`; `make check-architecture`; and `change-workflow run pre-commit
      report-api-family-balances-to-buyers`.
      End-to-end: none runs `keys`; it is `strengthen-inference-end-to-end`'s
      to assert balances in the lane. None owed here.

### Section 3 notes

- **3.1.** `arkhai-api-buying` 0.5.0 depends on `arkhai-api-contracts>=0.7.0`,
  `arkhai-core-storefront-client>=0.31.0` and `httpx>=0.27`.
  `read_storefront_keys(seller_url, *, signer, publishers, transport=None)`,
  async, signs `BUYER_KEYS_LIST` as the buyer with no resource through
  `StorefrontClient`'s generic signed request, accepts only `publishers`, and
  parses `OwnerKeysResponse`. Unit: `domains/api/buying/tests/unit/test_keys.py`.
- **3.2.** Correction (14 F1): `keys` reads once per storefront *and buyer
  principal*, not per storefront URL as 3.2's text says; D8 and the delta are
  amended. `run_storefront(events)` mirrors `load_deal_context`'s rules (why it
  does not call it: design, "Implementation choices"); `recorded_storefronts`
  keeps the domain's runs that record `credentials_delivered` or
  `credentials_unsaved`, grouped by URL and `principal_text` of
  `run_started.buyer_principal` (a run with none forms its own group), the run
  with the latest delivery giving the principals; a run whose records do not
  parse is skipped with a warning. Unit tests over event lists for each rule.
- **3.3.** `keys.register` in `command_group` beside `credentials`; seams are
  the factories `delivery_runs`, `run_signer`, `publisher_refresh`,
  `storefront_transport`. One refresh through `load_deal_context`, unchanged,
  on an answer that does not authenticate. Falls back to the buyer's record
  (each key's last delivery, marked not current) on any signed `503`, an
  unreachable storefront, an answer still unauthenticated or not the model, a
  failed refresh, or an unresolvable identity; other refusals by code; exit 1
  unless every storefront was read; Rich markup escaped; no secret shown.
  Text: a panel per storefront titled "as <principal>"; `--json` entries carry
  `buyer_principal`. Unit tests (`test_keys.py`) over factories and real run
  logs in a temporary state directory, 94 passed. Both storefronts'
  `test_buyer_keys.py` now read through `read_storefront_keys` (dev groups
  carry `arkhai-api-buying>=0.5.0`). `arkhai-inference-buyer` 0.2.0,
  `arkhai-apicredits-buyer` 0.12.0.
  Untested, outside the specification: an identity that cannot be resolved,
  the five-usage cap and the changed-principals note in text, an `OSError`
  from the refresh's write, `--seller-url` with two principals at one
  storefront, a run with no principal beside one with a principal, the order
  of entries. Known: a signed answer that is not a JSON object reaches the
  buyer as unauthenticated and is refreshed once before falling back.
- **3.4.** Buying 93 (94 after 14 F1), buying-alkahest 29,
  buying-arkhai-payments 10, inference buyer 23, API-credits buyer 74, both
  storefronts 116 and 307 passed; `make check-architecture` passes; pre-commit
  as in 1.4. The two 14 F1 tests failed at `c530289db` under
  `change-workflow run test-before`. End-to-end: none, as planned.

## 4. A refusal's balance in every gate

Delivers `balance` on the gate's `402 insufficient_credits` when the
authority's refusal carried one, in the Python gate and its TypeScript and
Rust ports, pinned by the shared trace. Implements D6 and D9 (the `402`
states the authority's balance), and `api-family`, "A refusal for exhausted
credit states the authority's balance".

Touches `domains/api/gate` (`client.py`, `gate.py`,
`tests/conformance_runner.py`, `tests/test_gate.py`),
`domains/api/gate-ports/typescript` (`src/client.ts`, `src/gate.ts`,
`test/conformanceRunner.ts`, `test/gate.test.ts`),
`domains/api/gate-ports/rust` (`src/client.rs`, `src/gate.rs`,
`tests/conformance.rs`, `tests/adapter.rs`), and
`domains/api/gate-ports/conformance/session.json`.

- [x] 4.1 Carry a consume refusal's balance as absent when the refusal
      carries none or none that is a whole number, rather than `0`, in each
      client: `_whole` in the Python client, `toInt` in the TypeScript port,
      the `as_i64` read in the Rust port (D6). Unit tests in each language:
      a refusal with a balance, with none, and with a non-integer.
- [x] 4.2 In each gate, put `balance` in the `402 insufficient_credits` body
      when the authority refused that request's charge with a balance, and
      none when it carried none or when the gate refused inside its recheck
      window without calling the authority; the code, status and purchase
      pointer unchanged, and a batched item refused after its request was
      served still producing no body (D6). Unit tests in each gate's own
      suite for the three refusals.
- [x] 4.3 Add `expect.balance` to the trace (`session.json`): a whole number
      the body must carry, or `null` for a body that must carry none, stated
      on the authority's refusal with a balance, on a refusal carrying none,
      and on the window's refusal; every runner (Python, TypeScript, Rust)
      checks it wherever a step states it, so a runner ignoring it fails
      (D6). Proven by each gate replaying the trace, and by a runner unit
      test that a body differing from a stated `expect.balance` fails the
      step.
- [x] 4.4 Verify the section: `make -C domains/api/gate test`, which runs the
      Python gate's suites and its trace replay, and `make -C domains/api
      test-middleware`, which
      runs the TypeScript port's `npm run check` and the Rust port's
      `cargo test`; `change-workflow run pre-commit
      report-api-family-balances-to-buyers`.
      End-to-end: `e2e_inference_deal` and `e2e_credits_deal` exercise the
      changed `402` — each drains a key to `insufficient_credits` through
      the gate — and assert its error, which is unchanged; neither asserts
      the new field, which is `strengthen-inference-end-to-end`'s. None owed
      here.

### Section 4 notes

- **4.1.** A whole number is a non-negative integer, not a boolean; `3.0` is
  whole in every port. Readers: Python `_refusal_balance`, TypeScript
  `refusalBalance`, Rust `refusal_balance` (`as_u64`), for a single consume and
  a batch item. `ConsumeResult.balance` is optional in all three; TypeScript
  and Rust carry none for an answer naming no reason. A Python refusal whose
  balance was not an integer is now a refusal with no balance rather than a
  `503`. Unit: `test_client.py`, `test/client.test.ts` and `tests/client.rs`
  (new), cases 3, 0, 3.0, absent, `null`, `"3"`, 2.5, `true`, −1.
- **4.2.** `TokenGate._deny(…, balance=)`, `deny(…, balance)`,
  `deny_with_balance`; body order error, balance, purchase; an unstated
  balance leaves the estimate. TypeScript and Rust state a balance on their
  pre-existing `402` mapping only for `insufficient_credits`. Unit:
  `test_gate.py`, `gate.test.ts`, `gate.rs`'s tests. Outside the plan's file
  list: the gateway's two unit and one integration assertions of the `402`
  body carry the balance; its code is untouched and takes no bump.
- **4.3.** `session.json`: `ak_live`'s fourth step `balance: 0`, the
  exhausted short-circuit `null`, new keys `ak_silent` (no balance) and
  `ak_garbled` (`"3"`) each `null`; the description states `expect.balance`.
  Runners: `conformance_runner.py`, `conformanceRunner.ts`,
  `tests/conformance.rs` (`replay(&Value)`), each with tests that a restated
  balance fails the step; Python's failed at the base.
- **4.4.** Gate 137 (trace included); TypeScript typecheck and 26 tests; Rust
  19 tests, clippy clean; gateway 50, API-credits service 165, sample app 13,
  inference service 69, inference gateway service 45 passed, the last five by
  hand. `arkhai-api-gate` 0.3.0, `@arkhai/apicredits-middleware` 0.2.0, crate
  `arkhai-apicredits-middleware` 0.2.0 — minor bumps for the optional
  `ConsumeResult.balance`; no dependent raises its bound. Pre-commit as in
  1.4. End-to-end: `e2e_inference_deal` and `e2e_credits_deal` drain a key to
  `insufficient_credits` and assert only `error`; none owed.

## 5. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's
parts in `openspec/README.md#this-repositorys-closeout-parts`, in that
guidance's order. Closeout changes documentation only; a part needing a code
edit returns the change to implementation.

- [x] 5.1 **Comment hygiene.** `change-workflow check change-names
      report-api-family-balances-to-buyers`, `change-workflow check
      task-references report-api-family-balances-to-buyers`, and `make
      check-comment-hygiene`. The change-names check's reports on
      `docs/development/ARCHITECTURE.toml`'s exception rows, which predate
      this change and name their owners by design, are not this change's;
      any other report stops the step.
      Closeout: all three pass at `50f86da9a` — change-names now reports
      nothing at all. The added comments read for history wording: the one
      "now" (`keys.py`, "as they write it now") describes the current writer.
- [x] 5.2 **Import placement.** Every import sections 1–4 and their review
      rounds added is module-level, or its note records why not.
      Closeout: no added Python, TypeScript or Rust import below module level
      (`git diff 2524b0fbd...HEAD`, indented `import`/`from`/`use`, dynamic
      `import(`/`require(`), as review 21 also found.
- [x] 5.3 **Documentation compliance.** Re-check D1–D10 against the
      placement rules and the destinations 5.9 names — D7, D9 and D10 with
      none, as the proposal records; the deltas state current behaviour and
      record no decision history.
      Closeout: D1–D6 and D8 go to the `api-family` delta and companion, D6's
      trace assertion to the conformance README and `contract-conformance.md`;
      D7 (an absent behaviour), D9 (the source D1/D2 already state) and D10
      (compatibility, held by version bumps) have no permanent home. The
      delta names no decision or review; the promoted text is declarative.
- [x] 5.4 **Narrative compression.** Shorten the notes of sections 1–4 and
      their review rounds to final behaviour, evidence, deferrals and
      destinations.
      Closeout: each section's notes cut to behaviour, files, counts,
      versions and untested cases; the fresh-context checks' and reviews'
      fixes are folded into the behaviour they produced, and the declined
      alternatives with their reasons moved to `design.md`, "Implementation
      choices".
- [x] 5.5 **Roadmap currency.** In `docs/development/ROADMAP.md`, Goal 10,
      remove the gap row "A buyer learns its balance only from a refusal"
      and add to the goal's current state that a buyer reads its keys'
      balances, scope, recent usage and current route through its
      storefront, and that a refusal for exhausted credit states the
      authority's balance; name the update in the design-promotion record
      in `design.md`.
      Closeout: done as written; recorded in the design-promotion record.
- [x] 5.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, its notes
      current; Goal 10's graph lines unchanged, since dependents are
      released at archive cleanup; the unowned-gap row for the signed
      pass-through stays; `change-workflow check index`; name the update in
      the design-promotion record in `design.md`.
      Closeout: row `in closeout`, notes rewritten to the validation and the
      promotion destinations; graph, `strengthen-inference-end-to-end`'s
      `Depends on` and both unowned rows unchanged; `change-workflow check
      index` passes.
- [x] 5.7 **Packaging.** `make check-packaging`, then `make
      check-architecture-change CHANGE=report-api-family-balances-to-buyers`;
      the change owns no exception row. `make check-agent-skills` only if
      the change touched `.agents/`, `.claude/` or `.codex/`, which no
      section plans.
      Closeout: `change-workflow run pre-archive` at `50f86da9a` passed, exit
      0: every packaging check OK, and "owns no architecture row".
      `git diff --name-only 2524b0fbd HEAD` touches none of `.agents/`,
      `.claude/`, `.codex/`, so `make check-agent-skills` is not owed.
- [x] 5.8 **End-to-end pipeline.** Record the latest passing validation's
      pipeline run, naming `e2e_inference_deal` and `e2e_credits_deal` as
      the scenarios that exercise the changed `402`, and that no scenario
      exercises the owner read, the buyer key route or `keys`, which
      `strengthen-inference-end-to-end` owns. Record helm by its evidence,
      not as waived (pre-closeout review 21 F1): cite the hand-gathered
      helm attempt at the commit closeout validates (`change-workflow
      gather --kind helm --lapsed`, Foundry on `PATH`), naming its summary
      path. Where no such attempt passed, cite the passing attempt at
      `c530289db` (tree `e398937588ea`, attempt `20261212T213349.849080Z`)
      and say why it covers what followed: `git diff c530289db 814e312ba`
      touches only `domains/api/buying`'s `keys.py` and unit test, the two
      services' `test_owner_keys.py`, the change index and this change's
      documents, none of which a chart renders or deploys. Note that
      validation 20's "helm: waived" rests on the waiver of workflow log
      seq 25, whose helm half seq 26 withdrew; the engine keeps every
      logged waiver, so the record names the withdrawal rather than a
      later log line.
      Closeout, from validation 20 (`reviews/20-validation.md`) and the
      workflow log:
      - **Pipeline:** run 49030556646 at `814e312ba`, success —
        e2e-inference 1 passed, e2e-apicredits 4 passed, e2e-vm 1258
        passed, e2e-bare-metal concluded success (counts not in the kept
        log), native-ansible-gate completed. `e2e_inference_deal` and
        `e2e_credits_deal` passed; they drive a key through the gate to the
        changed `402 insufficient_credits` and assert its unchanged `error`,
        not the new `balance`. No scenario exercises the owner read, the
        buyer key route or `keys`; balance assertions are
        `strengthen-inference-end-to-end`'s.
      - **Helm:** passed, hand-gathered at `50f86da9a` (tree
        `58b3c6bbd263`, attempt `20261212T223519.170427Z`, workflow log seq
        44): `.snapshot/evidence/58b3c6bbd26350a21ac661942699764084d2a651/helm/20261212T223519.170427Z/summary.json`;
        build, render checks, deploy, the served scenarios (14 passed) and
        both storefront checks passed. `e2e_credits_deal` is among the
        scenarios the default charts do not serve.
      - **Local:** waived by the owner (seq 25) while the change touches no
        chart, deployment configuration, `domains/bare_metal` or
        `domains/vms`; validation 20's triage checked that on the diff.
      - Validation 20's "helm: waived" rests on seq 25, whose helm half
        seq 26 withdrew; the engine keeps every logged waiver, so the helm
        evidence above replaces that line.
      - **Code described:** `git diff --name-only 814e312ba 50f86da9a`
        touches only `openspec/`, and closeout changes no code, so the
        pipeline's commit and the helm attempt's both carry the code the
        closeout commit carries. No section owes validation
        (`Owed by validation:` appears nowhere).
- [x] 5.9 **Promotion.** Write and record in a design-promotion record in
      `design.md`:
      - `openspec/specs/api-family/spec.md` — the archive merges the four
        added requirements (D1–D6, D8).
      - `openspec/specs/api-family/architecture.md` — a new section, "A
        buyer's key reads", after "The accepted listing and the issuance
        projection": the storefront's relay of the authority (D1), the keys
        listed by exact owner and the `503` (D2), the owner read, its signed
        owner segment and its snapshot (D3), what each key reports (D4),
        the storefront route and where it is declared (D5), and the `keys`
        command's storefronts and principals (D8); in "Conceptual model",
        the distribution table's `contracts` row naming the buyer's
        key-listing model, and the dependency paragraph's `buying` on the
        vocabulary and `contracts` (D5); in "The gate", a refusal's balance
        (D6); in "Current limits", the relayed account, citing the unowned
        gap for the signed pass-through in `openspec/changes/README.md`
        (D1), and a buyer without a run log having no record during an
        outage (D2); and in "A buyer's key reads", that `OwnerKeysResponse`
        refuses an unknown field at the storefront and at the buyer's
        command, so a field added to it reaches a storefront with or before
        its authority, and a buyer's command older than the field shows its
        own record, marked not current, until it is upgraded (14 F2).
      - `domains/api/gate-ports/conformance/README.md`, "What a step
        asserts", and `docs/guidance/repository/contract-conformance.md`,
        "Cross-language contract conformance" — `expect.balance` (D6).
      - D7, D9, D10: no permanent destination, as the proposal records.
      The capability index and `docs/development/ARCHITECTURE.md` are
      unchanged: no capability is added and no authority moves.
      Closeout: each written as listed; the dependency paragraph also now
      names `selling`'s dependency on `contracts`, which it already had and
      now uses for the shared declaration. `api-family` has no `index.md`,
      so no index entry is owed. Recorded in `design.md`, "Design-promotion
      record".
- [x] 5.10 **Guidance placement.** Read the change to
      `docs/guidance/repository/contract-conformance.md` against the layer
      test and adjacency; `change-workflow check guidance
      report-api-family-balances-to-buyers`.
      Closeout: the one guidance edit extends the existing "Current example"
      paragraph of `contract-conformance.md`, repository guidance spanning
      the gate's three ports, with the step field `expect.balance`; the
      field's definition sits beside the trace, in its README. It holds no
      rule that stands without this repository, so it stays repository
      layer, in place. `change-workflow check guidance` passes.
- [x] 5.11 **Documentation citations.** `make check-doc-citations
      CHANGE=report-api-family-balances-to-buyers`, then `change-workflow
      openspec validate report-api-family-balances-to-buyers --strict`.
      Closeout: both pass after promotion ("every cited path resolves",
      "Change 'report-api-family-balances-to-buyers' is valid"). The
      workflow's citation check is disabled here; `make check-repository`'s
      citations check passed in `change-workflow run pre-commit`, whose only
      failure is the skills check's missing `.codex/skills/` link, outside the
      change and closeout's paths, as at every section.
- [x] 5.12 **Archival.** `change-workflow openspec archive
      report-api-family-balances-to-buyers -y`, merging the `api-family`
      delta; then read `openspec/specs/api-family/spec.md` against the code
      sections 1–4 shipped and fix any text behind it there.
      Closeout: archived to
      `openspec/changes/archive/2026-12-12-report-api-family-balances-to-buyers/`,
      the four added requirements merged once each, exactly as the delta
      stated them, and nothing else in `spec.md` changed. Read against the
      code, three statements were behind it and are fixed in the permanent
      `spec.md`: the owner read's `400` code `owner_invalid` and its key
      order (creation, then key id); and the `keys` command's fallback on any
      `503`, an unreachable storefront or an answer that is not the key read,
      its other refusals reported by code, and each `--json` entry naming its
      buyer principal. The row in `openspec/changes/README.md` links the
      archive.
