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

- **1.1.** `owner_keys_list` in `operations.py`; its declaration in
  `AUTHORITY_ROUTES` after `credits_key_get`, commented with why the owner
  is one segment. `OwnerKeysResponse` with `OwnerKey`, `KeyScope`,
  `KeyRoute` and `KeyUsage`, each `extra="forbid", strict=True`; `scope`,
  `route` and `recent_usage` are required even when null or empty;
  `occurred_at` is ISO 8601 text, since strict Python-mode validation, which
  the client uses, refuses text for a datetime. Outside the plan's text: the
  `400`'s code is declared as `OWNER_INVALID = "owner_invalid"` in
  `refusals.py`. Unit (`domains/api/contracts/tests/unit`): the declaration
  field for field, and that two segments do not match it
  (`test_routes.py`); D4's example read and dumped unchanged, a usage entry
  carrying `idempotency_key` refused, an unknown field, a balance as text or
  a boolean, `enabled` as text, a partial scope refused, and each nullable
  field required (`test_models.py`); `OwnerKeysResponse` is the recorded
  OpenAPI component. The contracts' recorded baselines (`routes.json`,
  `openapi.json`, `route_contracts.json`) were re-recorded from the served
  API-credits service through `test_compat_baseline`'s own capture: additions
  only. `test_routes.py`'s `AUTHORITY_PATHS` gains `/api/v1/owners`. 129
  passed.
- **1.2.** `KeysService.list_owner_keys(owner: str)`: `principal_identity`
  refuses, raised as `InvalidOwner` (a `ValueError`) carrying the owner and a
  message naming it; then `MUTATION_LOCK`, the ledger's `serialized()`,
  `list_resources()` for each resource's stored `enabled`, and one session
  for the keys (exact `owner_scheme`/`owner_id`, by `created_at`, `key_id`),
  each key's creating grant (`_creating_grant`, split out of `_first_grant`
  so the read does not load terms), its endpoint record, and its
  `RECENT_USAGE = 20` newest events by event id, newest first. Library
  integration (`domains/api/authority/tests/integration/test_owner_keys.py`,
  the key service, route registry and real site ledger over a migrated
  file-backed SQLite database): two keys across two routes in creation order
  with another owner's key not answered; a key stored under `ed25519` with
  the `eip191` owner's identifier not answered (written in the database: no
  identifier is valid under both schemes, so no issuance can write it); an
  owner-less key not answered; an `ed25519` owner; six non-canonical owners
  refused naming the owner; a grant with `resource_id` null answering
  `scope` and `route` null (written in the database); a withdrawn route
  `enabled: false` with its address; a moved route at its new address while
  `grant_addresses` keeps the issued one; a declared resource with no
  endpoint record `route: null`; 23 consumptions answering the 20 newest,
  newest first, with their UTC times; and a consumption paused after its
  write and before its commit (a `Session` subclass the test composes),
  the read asking for `MUTATION_LOCK` and not finishing until the commit,
  then answering the balance and usage whole. A registration racing the read
  is in `test_route_interleavings.py`, through its existing `interleave`:
  the read waits on the paused registration and answers the route whole.
  `ReportingLock` moved from that module into `route_authority.py`, naming
  the thread it reports, so both files use it. 298 passed.
- **1.3.** `AuthorityRouteService.list_owner_keys` maps `InvalidOwner` to
  `RouteRefusal(400, {"error": "owner_invalid", "detail": …})`; both service
  roots bind `GET /owners/{owner}/keys` with `response_model=OwnerKeysResponse`.
  `list_owner_keys(owner: Identity)` on both clients writes
  `principal_text(owner)` as the one path parameter `_call` escapes and signs.
  Unit: the client's call for an `eip191` and an `ed25519` owner (operation,
  whole owner as resource, `%3A`-escaped segment, verified as signed), the
  parsed answer through both clients, and a `400` raised as `owner_invalid`
  (`domains/api/client/tests/unit/test_request_binding.py`, 64 passed); the
  route service's `400` body naming the owner and its answer
  (`domains/api/authority/tests/unit/test_route_services.py`). Application
  integration through the typed client
  (`domains/apicredits/service/tests/integration/test_owner_keys.py`,
  `domains/inference/service/tests/integration/test_owner_keys.py`): the
  seller reads the owner's key, with `route` null over API credits' quota
  declared as capacity and the route's address over an inference route; the
  operator reads it; a buyer's signature, as `buyer` or as `seller`, and the
  gated application's or gateway's are refused `403`. A non-canonical owner
  is a raw signed request on a rejection path, which the typed client cannot
  write, asserting `400` (and, at API credits, the answer's signature); that
  the body names the owner is shown at unit level above. The inference test
  imports `document` and `ADDRESS` from that suite's `test_routes.py`.
- **1.4.** `make -C domains/api/contracts test` 129 passed;
  `make -C domains/api/authority test` 298 passed;
  `make -C domains/api/client test` 64 passed;
  `make -C domains/inference test-service` 69 passed;
  `make -C domains/apicredits test-service` 165 passed;
  `make check-architecture` passes. `change-workflow run pre-commit`:
  relocked every project depending on the bumped packages; packaging
  passed; `make test` failed at `domains/bare_metal/provisioning/iac`
  (`test_ledger.py`, `test_cleanup.py`), whose tests read `/proc`, which
  this macOS host has not, in a project the change does not touch, and
  stopped there, so the suites after it did not run under the hook:
  `make -C domains/api/gate test` (121) and `make -C domains/api/selling
  test` (372) were run by hand and pass, and the storefronts' and buyers'
  suites run in sections 2 and 3. The default checks fail only as at
  planning: the skills check (the `engineering-guidance-intake` skill has no
  `.codex` link) and the change-names check on `docs/development/ARCHITECTURE.toml`'s
  exception rows; `make check-repository` passes. Versions:
  `arkhai-api-contracts` 0.7.0, `arkhai-api-authority` 0.5.0,
  `arkhai-api-client` 0.3.0, `arkhai-inference-service` 0.3.0,
  `arkhai-apicredits-service` 0.11.0; each package that uses the new read
  raises its lower bound on what it uses, and the others keep theirs.
  End-to-end: none, as planned.
- **Handoff.** The storefront relays `list_owner_keys(principal)`; the
  typed client writes only a canonical owner, so the authority's `400` can
  reach a storefront only from a corrupt principal, and is a refusal like
  any other (`502 key_authority_refused`).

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

- **2.1.** `arkhai_api_contracts.storefront_routes`: a frozen
  `StorefrontRoute(method, path, operation, role)`, `BUYER_KEYS_LIST =
  ("GET", "/api/v1/keys", "buyer_keys_list", "buyer")`, and
  `STOREFRONT_ROUTES`, beside the route's two refusal codes,
  `KEY_AUTHORITY_UNAVAILABLE` and `KEY_AUTHORITY_REFUSED`, so a buyer
  matches them without importing `selling`. It is a module of its own because every upper-case name
  in `operations.py` must be an authority operation (`test_routes.py`). Unit
  (`domains/api/contracts/tests/unit/test_storefront_routes.py`): the
  declaration field for field; no storefront route's operation is an
  authority declaration's or an `operations.py` name; every one admits the
  buyer alone. The contracts' description and package docstring name the
  module. 132 passed. The contracts were already at 0.7.0 from section 1.
- **2.2.** `ROUTES[BUYER_KEYS_LIST.operation] = Declaration(_BUYER, RERUN)`,
  with no target. `KeyRoutes(authority=…)` in `route_services.py`:
  - `list(principal)` returns `list_owner_keys(principal)` unchanged.
  - With no authority client it answers `503 "storefront is not initialized"`
    (`_required`).
  - These answer `503 {"error": "key_authority_unavailable", "hint": …}` and
    are logged:
    - `AuthorityAuthenticationError`;
    - an `AuthorityError` with status `>= 500`;
    - an `httpx.HTTPError`;
    - a `json.JSONDecodeError` or a pydantic `ValidationError`. For these
      only the error's type is logged, since a validation error quotes the
      answer.
  - Any other `AuthorityError` answers `502 {"error": "key_authority_refused",
    "authority_error": <reason>, "hint": …}`.
  - Neither refusal carries a key.

  Unit (`domains/api/selling/tests/unit/test_route_services.py`, over a
  stubbed client with `list_owner_keys`):
  - the answer is unchanged and was asked for the signer;
  - two reads reflect a changed authority answer, then a fault, and the
    instance holds nothing but its accessor;
  - seven failures answer `503`: unreachable, a timeout, a `500`, a `503`,
    unauthenticated, not JSON, and not the model;
  - three refusals answer `502` naming the authority's reason: `403`, `404`,
    and `400 owner_invalid`;
  - an uninitialized storefront answers `503`;
  - the admission row's roles are the declaration's role, with no target.

  386 passed. `arkhai-api-selling` 0.9.0, raising `arkhai-api-client>=0.3.0`
  and `arkhai-api-contracts>=0.7.0`.
- **2.3.** Each storefront has `controllers/keys_controller.py`: a GET on
  `BUYER_KEYS_LIST.path` with `response_model=OwnerKeysResponse`, admitted by
  `BUYER_KEYS_LIST.operation` and served through `serve`. Its router is
  registered beside the settle routers in `server.py`. Each container's
  `KEY_ROUTES` reads the authority client from
  `resolved_settlement_composition.credits_client`, the client issuance uses.
  Both storefronts now depend directly on `arkhai-api-contracts>=0.7.0` and
  raise `arkhai-api-selling>=0.9.0`. Inference's stale test-only
  `arkhai-api-contracts>=0.5.0` dev entry is removed. `arkhai-inference-storefront` is 0.3.0
  and `arkhai-apicredits-storefront` 0.26.0.

  Application integration (`tests/integration/test_buyer_keys.py` in each
  storefront):
  - The buyer reads through the storefront client's generic signed request,
    built from `BUYER_KEYS_LIST`, since no typed client method reads the
    route until `buying`'s (section 3). That is a raw call the integration
    rule does not admit on a happy path. Section 3 moves these reads onto
    the typed call (see the handoff below).
  - The authority is scripted at its HTTP boundary behind a real
    `AuthorityClient`:
    - inference extends `tests/integration/issuance_authority.py`'s
      `ScriptedAuthority`, behind `running`'s lifespan;
    - API credits has a `KeyAuthority` in the test, set as the payment
      harness's `credits_client`, over an app mounting the settle routers and
      the keys router.
  - It answers the owner read from the keys it issued. A consumption, a
    top-up, a moved route and a fault are controls.
  - Cases:
    - after a purchase, the key with the issued balance, the issued
      request's service and resource as its scope, the route's address, and
      no usage;
    - after a charge and after a top-up, each read carries the authority's
      balance;
    - each read asked for the signer's `principal_text`;
    - a moved route is answered at its new address, while the delivery keeps
      the issued one: inference's settle status, and API credits' repeated
      settle;
    - another principal is answered no keys;
    - unreachable, `500` and not JSON answer `503 key_authority_unavailable`
      with no keys;
    - `403` answers `502 key_authority_refused` naming `http_403`.
  - "The operator's signature is not admitted as the buyer" is a new
    `PartyRoute` row in each `test_administrator_reach.py`. It signs under
    `admin` and is refused `403`. The API-credits harness there now mounts the
    keys router.
  - The route enumeration tests classify the route:
    - `test_route_declarations.py`'s expected table and router list in both
      storefronts;
    - `_NOT_MUTATIONS` in both `test_exact_retries.py`, since the route is a
      read;
    - the API-credits `test_compat_baseline.py` `ROLES`.
  - The API-credits storefront's recorded baselines (`routes.json`,
    `openapi.json`, `authentication.json`) were re-recorded through that
    module's own `Probe` and `capture_all`, rewriting only the records that
    changed. Its `--write` refuses to overwrite. The changes are additions
    only: the route, admitted to `buyer` alone, with no resource.
  - Inference: 116 passed. API credits: 307 passed.
- **2.4.** These passed:

  | Command | Result |
  |---|---|
  | `make -C domains/api/contracts test` | 132 passed |
  | `make -C domains/api/selling test` | 386 passed |
  | `make -C domains/api/selling-alkahest test` | 41 passed |
  | `make -C domains/api/selling-arkhai-payments test` | 9 passed |
  | `make -C domains/inference test-storefront` | 116 passed |
  | `make -C domains/apicredits test-storefront` | 307 passed |
  | `make check-architecture` | passes |

  The relock touched the locks of selling, the two selling stages and both
  storefronts. `change-workflow run pre-commit` failed as in section 1:
  - `make test` stopped at `domains/bare_metal/provisioning/iac`'s `/proc`
    tests, on this macOS host;
  - the default checks failed only on the skills check and the change-names
    check;
  - `make check-repository` passes, the version bumps included.

  End-to-end: none, as planned.
- **Fresh-context check.** It found:
  - the raw happy-path reads, which the corrected note above records;
  - inference's stale dev entry;
  - the scope claim, which overstated what the tests asserted;
  - the moved-route wording.

  Each is fixed. It also suggested these, now done:
  - put the refusal codes in contracts;
  - test that the admission row's role is the declaration's;
  - narrow the parse catch, which had been `ValueError` and would also have
    caught the client's own request-building errors;
  - stop logging the answer.

  Declined:
  - Sharing one scripted authority between the two storefronts' suites.
    They share no test package, and each suite keeps its own doubles.
  - The claim that the doubles re-implement the authority's owner filter.
    Answering an owner's keys is the producer's API, which a double mirrors;
    no decision logic is re-implemented.
  - `AsyncMock` for the selling unit double, which follows that file's own
    hand-written doubles.
- **Handoff.** Section 3's typed call signs `BUYER_KEYS_LIST` as the buyer
  with no resource and parses `OwnerKeysResponse`. Once it exists, both
  storefronts' `test_buyer_keys.py` `read_keys` move onto it. API credits
  already has `arkhai-api-buying` in its dev group; inference gains it. That
  takes the client ↔ route contract to the integration level, and buying's
  unit tests prove only its own logic. A refusal reaches the
  client as `{"detail": {"error": …}}`, since `serve` raises an
  `HTTPException`. The `503` body is `{"error": "key_authority_unavailable",
  "hint": …}`. The `502` body is `{"error": "key_authority_refused",
  "authority_error": …, "hint": …}`.

## 3. The buyer command `keys`

Delivers `keys` in every api-family domain's command group. Implements D8,
and `api-family`, "The buying library reports a principal's keys".

Touches `domains/api/buying` (`pyproject.toml`, `commands.py`, a module for
the keys read and its rendering), and the run-log readers it reuses
(`arkhai_api_buying.common.make_run_publisher_principals_refresh`,
`core_buyer.deal_helpers.load_deal_context`), unchanged.

- [ ] 3.1 Add `arkhai-api-contracts` to `arkhai-api-buying`'s dependencies,
      with its lower bound, and the buyer's typed call for the storefront
      route built on the shared declaration (section 2), signing as the
      buyer and verifying the answer against a given principal set (D5).
      `make check-architecture` passes the new edge; a unit test that the
      call signs the shared operation and parses `OwnerKeysResponse`.
- [ ] 3.2 Choose the storefronts and their principals from the buyer's
      delivery run logs for the domain (D8): each run's agreed attempt's
      `seller_url`, read as `load_deal_context` reads it, so a `market buy`
      run that negotiated with several storefronts gives only the one it
      agreed with; per storefront URL, the principals recorded last by the
      run whose delivery was recorded last, a `publisher_trust_refreshed`
      replacing the agreed ones; no storefront the buyer has no run for;
      `--seller-url` narrowing to one recorded storefront and refusing one
      no run records. Unit tests over run logs for each rule.
- [ ] 3.3 Register `keys` in the buying library's command group beside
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
- [ ] 3.4 Verify the section: `make -C domains/api/buying test`, `make -C
      domains/inference test-buyer` and `make -C domains/apicredits
      test-buyer`; `make check-architecture`; and `change-workflow run pre-commit
      report-api-family-balances-to-buyers`.
      End-to-end: none runs `keys`; it is `strengthen-inference-end-to-end`'s
      to assert balances in the lane. None owed here.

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

- [ ] 4.1 Carry a consume refusal's balance as absent when the refusal
      carries none or none that is a whole number, rather than `0`, in each
      client: `_whole` in the Python client, `toInt` in the TypeScript port,
      the `as_i64` read in the Rust port (D6). Unit tests in each language:
      a refusal with a balance, with none, and with a non-integer.
- [ ] 4.2 In each gate, put `balance` in the `402 insufficient_credits` body
      when the authority refused that request's charge with a balance, and
      none when it carried none or when the gate refused inside its recheck
      window without calling the authority; the code, status and purchase
      pointer unchanged, and a batched item refused after its request was
      served still producing no body (D6). Unit tests in each gate's own
      suite for the three refusals.
- [ ] 4.3 Add `expect.balance` to the trace (`session.json`): a whole number
      the body must carry, or `null` for a body that must carry none, stated
      on the authority's refusal with a balance, on a refusal carrying none,
      and on the window's refusal; every runner (Python, TypeScript, Rust)
      checks it wherever a step states it, so a runner ignoring it fails
      (D6). Proven by each gate replaying the trace, and by a runner unit
      test that a body differing from a stated `expect.balance` fails the
      step.
- [ ] 4.4 Verify the section: `make -C domains/api/gate test`, which runs the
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

## 5. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's
parts in `openspec/README.md#this-repositorys-closeout-parts`, in that
guidance's order. Closeout changes documentation only; a part needing a code
edit returns the change to implementation.

- [ ] 5.1 **Comment hygiene.** `change-workflow check change-names
      report-api-family-balances-to-buyers`, `change-workflow check
      task-references report-api-family-balances-to-buyers`, and `make
      check-comment-hygiene`. The change-names check's reports on
      `docs/development/ARCHITECTURE.toml`'s exception rows, which predate
      this change and name their owners by design, are not this change's;
      any other report stops the step.
- [ ] 5.2 **Import placement.** Every import sections 1–4 and their review
      rounds added is module-level, or its note records why not.
- [ ] 5.3 **Documentation compliance.** Re-check D1–D10 against the
      placement rules and the destinations 5.9 names — D7, D9 and D10 with
      none, as the proposal records; the deltas state current behaviour and
      record no decision history.
- [ ] 5.4 **Narrative compression.** Shorten the notes of sections 1–4 and
      their review rounds to final behaviour, evidence, deferrals and
      destinations.
- [ ] 5.5 **Roadmap currency.** In `docs/development/ROADMAP.md`, Goal 10,
      remove the gap row "A buyer learns its balance only from a refusal"
      and add to the goal's current state that a buyer reads its keys'
      balances, scope, recent usage and current route through its
      storefront, and that a refusal for exhausted credit states the
      authority's balance; name the update in the design-promotion record
      in `design.md`.
- [ ] 5.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, its notes
      current; Goal 10's graph lines unchanged, since dependents are
      released at archive cleanup; the unowned-gap row for the signed
      pass-through stays; `change-workflow check index`; name the update in
      the design-promotion record in `design.md`.
- [ ] 5.7 **Packaging.** `make check-packaging`, then `make
      check-architecture-change CHANGE=report-api-family-balances-to-buyers`;
      the change owns no exception row. `make check-agent-skills` only if
      the change touched `.agents/`, `.claude/` or `.codex/`, which no
      section plans.
- [ ] 5.8 **End-to-end pipeline.** Record the latest passing validation's
      pipeline run, naming `e2e_inference_deal` and `e2e_credits_deal` as
      the scenarios that exercise the changed `402`, and that no scenario
      exercises the owner read, the buyer key route or `keys`, which
      `strengthen-inference-end-to-end` owns.
- [ ] 5.9 **Promotion.** Write and record in a design-promotion record in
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
        outage (D2).
      - `domains/api/gate-ports/conformance/README.md`, "What a step
        asserts", and `docs/guidance/repository/contract-conformance.md`,
        "Cross-language contract conformance" — `expect.balance` (D6).
      - D7, D9, D10: no permanent destination, as the proposal records.
      The capability index and `docs/development/ARCHITECTURE.md` are
      unchanged: no capability is added and no authority moves.
- [ ] 5.10 **Guidance placement.** Read the change to
      `docs/guidance/repository/contract-conformance.md` against the layer
      test and adjacency; `change-workflow check guidance
      report-api-family-balances-to-buyers`.
- [ ] 5.11 **Documentation citations.** `make check-doc-citations
      CHANGE=report-api-family-balances-to-buyers`, then `change-workflow
      openspec validate report-api-family-balances-to-buyers --strict`.
- [ ] 5.12 **Archival.** `change-workflow openspec archive
      report-api-family-balances-to-buyers -y`, merging the `api-family`
      delta; then read `openspec/specs/api-family/spec.md` against the code
      sections 1–4 shipped and fix any text behind it there.
