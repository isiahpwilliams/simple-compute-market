# Tasks

The design's decisions are `design.md`'s D1–D17; the requirements are the delta in
`specs/deployment-state/spec.md`, cited below by title. Three decisions need no task of
their own beyond a document: D5 and D14 are what the tool leaves out, which 6.1 says to
the seller; D16 names the documents section 6 and closeout write. D17 orders these
sections.

Paths under `domains/inference/seller/` are written from that directory. "The unit
suite" is its `tests/unit/`; the static tests of the Compose file are in
`scripts/tests/`.

Two failures of `change-workflow run pre-commit package-inference-seller` are known and
are not this change's to fix in sections 1–5: the skills check, an unowned row of
`openspec/changes/README.md`; and, until 6.1 writes it, `make check-doc-citations` on
the quickstart the proposal and design name. On a macOS host `make validate-local` also
stops at the suites that need Linux. Any other failure is a defect.

## 1. The distribution and its document

Delivers the package, its place in the build and the release, and the reading of
`seller.toml`: D1, D2's document, D10's conversion, D11's and D12's refusals that need
the document alone. Implements, of "An inference seller's stack is generated from one
document", the validation, the units and the refusals; scenarios "A price is converted",
"A price is finer than a base unit", "A model states no price for cached prompt tokens",
"A document names no model" and "A public address is plain HTTP", as results the later
sections print.

Touches `domains/inference/seller/` (`pyproject.toml`, `uv.lock`, `Makefile`,
`src/arkhai_inference_seller/`, `tests/unit/`), `domains/inference/Makefile`,
`domains/Makefile`, `manifests/release-components.json`,
`docs/guidance/repository/published-packages.md`, and the tests under `scripts/tests/`
that enumerate distributions.

- [x] 1.1 Create the distribution `arkhai-inference-seller`, version `0.1.0`, with the
      one import package `arkhai_inference_seller` and the console script
      `arkhai-inference` (D1; `project-layout.md`). Its runtime dependencies are
      `arkhai-inference-domain`, `arkhai-kit-identity`, `arkhai-core-registry-client`,
      `arkhai-core-storefront-client` and the third-party distributions it imports;
      `arkhai-inference-service`, `arkhai-inference-storefront` and
      `arkhai-inference-meter-service` are in its `dev` group alone, with the
      storefront project's `[tool.uv] environments`. Its `Makefile` has `reinit` and
      `test`, as `domains/inference/buyer/Makefile` does. A unit test holds that no
      module of the package imports a service, a storefront package or
      `market_alkahest`. Verify: `make check-architecture` passes with no new row in
      `docs/development/ARCHITECTURE.toml`.
      Done. `test_packaging.py` (unit) walks every import form in `src/` and, from the
      lock, every distribution an install reaches, and refuses the two services, any
      storefront or selling package but the storefront client, and anything named for
      Alkahest. `make check-architecture` passes with no new row; it warns that the
      registry and storefront clients are declared and not yet imported, which sections 2
      and 4 settle. Differs from the plan: `arkhai-api-contracts` is a fifth internal
      runtime dependency, since the reader holds addresses and limits to the authority's
      route models and must declare what it imports, and `arkhai-core` is in `dev` for the
      settlement price 1.5's test validates. The console script answers `--version` alone
      until section 2 adds its first command.
- [x] 1.2 Wire it into the build and the release (D1, D16; `published-packages.md`,
      "Published packages"): `dist-inference-seller` and `test-inference-seller` in
      `domains/Makefile`, the first in `dist-release`; `test-seller` in
      `domains/inference/Makefile`, within its `test`, so `make test` and CI's
      `test-inference` job run it; an entry in `manifests/release-components.json` after
      the packages it depends on; and its row in the published-packages table, which
      `test_publish_matrix.py` holds to the declaration. Verify: `make
      check-release-components` and `make test-release-tooling`.
      Done. `make check-release-components` passes; `make test-release-tooling` passes, 1633
      passed and 22 skipped for tools this host's run does not require (static
      configuration and script unit tests). The tests there that name inference
      projects by hand list buyer contributions, environments `make init` prepares and
      images, none of which this is, so none needed an entry.
- [x] 1.3 Read `seller.toml` into a typed document holding exactly D2's keys, its
      optional ones defaulted as D2's table gives them. Collect every problem before
      reporting any, each naming its key: an unknown section or key; a missing or blank
      required key, `images` and `release` among them (D11); a `project` Compose would
      refuse as a name; a `listen` that is not an address and a port; a public URL that
      is not `https` without `allow_insecure_http` (D12), or a meter URL not ending in
      `/v1`; no model; two models sharing a served name or a route identity; and an
      `artifact_ref` from which `model_id_from_artifact_ref` derives no `model_id`.
      Where the inference domain package already validates a field of a route or a
      listing, use its model rather than a second rule. Verify: unit, a case for each
      problem and one document with several, all named.
      Done. `test_document.py` (unit) has a case for each problem, one document with six,
      and pairs in one table, where a problem in one key could hide another's, all named.
      A model's served facts are validated by `InferenceRouteResource`, strictly as the
      authority reads them; every HTTP address by `RouteEndpoint`, the chain's RPC address
      by a rule of its own, since it may be a WebSocket; and the registry's pin by
      `TrustedIdentitySet`.
      Beyond the list: a served name with surrounding whitespace or a control character is
      refused, because the authority refuses its whole route document for one and would not
      start; `images` is an image repository with no tag and `release` the characters of one,
      since both go into `.env`, where Compose expands a `$`; and `[registry].url` needs
      `https` or `allow_insecure_http` as the two public URLs do, since the meter gives that
      address to buyers and the write token crosses it. A blank string is named
      as blank for a key of any type, which is how 2.3's document can leave numbers to
      fill.
- [x] 1.4 Derive each model's route identity from its `served_model_name` by one
      deterministic function, whose result the authority's contract admits
      (`RouteDefinition.route_id`, which refuses `/`) (D2). Verify: unit, a served name
      holding `/`, and two names that derive the same identity refused by 1.3.
      Done. `route_identity` replaces `/` with `-`, and the dots of `.` and `..`. Unit: the
      results validate as `arkhai_api_contracts.models.Route`, the contract's present name
      for `RouteDefinition`, for a name holding `/`, the two dot names, a non-ASCII name and
      one of 255 characters; `org/model` beside `org-model` is refused.
- [x] 1.5 Convert prices and sales limits from whole tokens to base units exactly, on
      the text's digits and never through a float (D10): a sales limit finer than a base
      unit is a problem; a usage price keeps its fraction as exact decimal text; an
      absent `cached_prompt` is the `prompt` price, and `"0"` is free. Return both forms
      for the commands to print. Verify: unit, the delta's two price scenarios with
      their figures, the cached default, an 18-decimal token, and the domain package's
      own price validation accepting every result.
      Done. `test_amounts.py` and `test_document.py` (unit): `0.10` at six decimals is
      `100000`, `0.075` at two is `7.5`, the cached default, `"0"`, an 18-decimal token and
      a 33-digit amount; `arkhai_inference`'s `validate_price` accepts the prices of four
      documents, the delta's two among them.
- [x] 1.6 Verify the section: the unit suite through `make -C domains/inference/seller
      test` after `make dist`; `make check-packaging`; then `change-workflow run
      pre-commit package-inference-seller`.
      End-to-end: none covers the tool, and none is owed (D15: a person runs the
      running-stack target, section 5).
      Done. Unit suite: 115 passed through `make -C domains/inference/seller test`, run also
      as `make -C domains test-inference-seller`. `make check-packaging` passes, inside
      `change-workflow run pre-commit`, which failed only as the preamble says: `make
      validate-local` stops on macOS at the bare-metal IaC suite, then the skills check and
      the quickstart's citation. `make test` therefore never reached the inference suites
      there; this section changes none of their code.
      End-to-end confirmed: none covers the tool, and nothing is owed by validation.
      Fresh-context check: it found that a problem in one key hid another's in the same
      table, a quoted or boolean `context_length` accepted, and `images` values that form no
      reference; all fixed, each with a case. Declined: `arkhai-kit-identity==0.8.0` stays an
      exact pin, as every sibling has it and the domain package requires it; the two client
      dependencies stay declared ahead of their imports, as 1.1 asks; and `one_base_unit` and
      `Reading.served_model_names` stay ahead of their first use in section 3.
      Handoff: `arkhai_inference_seller/__init__.py` silences pydantic's warning that the api
      family's wire models shadow `schema`, which would otherwise open every command's
      output. `read_document` never raises; a caller reads `Reading.problems`, and
      `served_model_names` is there even where the document is refused, for D13's check.

## 2. Creating a seller

Delivers `init`: D3's first command, D7, D8's overlay and D9. Implements "A generated
seller holds its own keys" but for the wallet's refusal (3.5); scenarios "A seller is
created", "The directory exists" and "The registry lists another schema".

Touches `src/arkhai_inference_seller/` (the command module and the seller directory's
layout) and `tests/unit/`.

- [x] 2.1 Write `init <directory> --registry <url>`, with `--allow-insecure-http` for a
      registry read over plain HTTP, which permits that read and nothing in the document
      (D12). Read the descriptor through
      `SyncRegistryClient.bootstrap_registry_descriptor`, refuse a schema other than
      `inference` naming both, and show the registry's name, operator and key, and
      whether its writes need a token (D9). An existing directory, an unreadable or
      unverified descriptor and another schema each create nothing. The command module's
      factories are its one seam (`test-placement.md`, "Unit tests"). Verify: unit, with
      a descriptor the test signs, each refusal leaving no directory.
      Done. `test_init.py` (unit) drives the command over the client's real bootstrap, its
      transport answering with messages the identity kit's fixtures sign. An unreachable
      registry, an unsigned, unreadable or wrongly signed description, one naming another
      address, one of another schema and one whose authority name no document can state
      each leave nothing; an existing directory, file or dangling link keeps its contents;
      and a creation that fails part way removes what it wrote, since the directory is
      built beside its place and renamed. The one factory is `registry_bootstrap`. The
      registry's own text is printed on one line with no control character, its schema id
      among it, since it could otherwise draw a second key under the first. Differs from the
      plan: `httpx`, whose errors the command reports, is a runtime dependency from here, and
      `arkhai-injected-time` a test one, for the clock the double signs by.
- [x] 2.2 Generate the three Ed25519 keys with the identity kit's secret-file generator
      into `secrets/` at `0700`, then give each file the mode D7 states: the authority's
      and the meter's readable, the storefront's environment file, which states
      `ARKHAI_IDENTITY_CREDENTIAL`, `0600`. Set modes explicitly, so the seller's umask
      changes none. Write `secrets/storefront.secrets.toml` with a blank `private_key`
      and a commented registry write token in the shape the storefront's `[registry]`
      section reads (D8). Verify: unit, each mode under umasks `022` and `077`, three
      distinct identities, and no key or secret in the command's output.
      Done. Unit: the directory is `0700`, the two key files and the overlay `0644`, and the
      storefront's environment file `0600`, under umasks `022` and `077`; the three seeds
      give three identities; none of them is in the output or the document; and the overlay
      parses with a blank `private_key`, its commented token giving `[registry.auth]` once
      uncommented.
- [x] 2.3 Write the commented `seller.toml` (D2): the registry's section filled from the
      descriptor, `project` from the directory's name and a random suffix in a form
      Compose accepts (D4), and a comment saying what each other key is. Verify: unit,
      1.3's reader finds in it only the values the seller has still to fill; a directory
      name with capitals and spaces gives an accepted project; and two sellers of one
      directory name get two projects.
      Done. Unit: 1.3's reader finds exactly the blanks in the document, accepts it once
      each is filled in place, and accepts the project derived from a name with capitals,
      spaces or no Latin letter. Compose itself first reads one in 3.7. Two sellers of one directory name get two
      projects. A registry read with `--allow-insecure-http` leaves a document whose
      `[registry].url` is refused until it states `allow_insecure_http`, which the document
      carries commented.
- [x] 2.4 Verify the section: the unit suite, then `change-workflow run pre-commit
      package-inference-seller`.
      End-to-end: none. Section 5's target runs `init` against a real registry.
      Done. Unit suite: 150 passed. `change-workflow run pre-commit` fails only as the
      preamble says; its `make check-packaging` passes.
      End-to-end confirmed: none, and nothing is owed by validation; `init` first runs
      against a real registry in section 5's target.
      Fresh-context check: fixed a schema id printed unescaped, a traceback on an address
      naming no host, a partly created directory left to block the next attempt, a DEL in a
      name written unescaped, wording that claimed one key where two are pinned, the missing
      `allow_insecure_http` comment, the storefront's environment file written through a
      credential provider's `store`, which is for account keys, and four assertions weaker
      than these notes. Nothing was declined.
      Outside the plan: the descriptor's name patterns are unanchored in `arkhai-core`, which
      every package's lock names, so it is an unowned row of `openspec/changes/README.md`
      rather than fixed here.
      Handoff: `SellerDirectory` (`layout.py`) names every path, and `keys.py` holds the
      modes; a file a container reads needs `MOUNTED_MODE` by `chmod`, since a umask narrows
      what `open` and `mkdir` are given. Tests answer for a registry through
      `registry_double.py`, which signs with the kit's fixtures.

## 3. Rendering the stack

Delivers `render` and the stack: D2, D4, D6, D8's refusal, D10's and D11's reports, D13,
and D15's loader and static checks. Implements the rest of "An inference seller's stack
is generated from one document" and of "A generated seller holds its own keys", and "A
generated seller stack runs the seller's three inference services" but for what only a
running stack shows (section 5).

The largest section: its tasks prove one command's output and cannot be verified apart.

Touches `src/arkhai_inference_seller/` (the renderer, the command and the packaged
`compose.yml`), `tests/unit/`, `tests/integration/`, and a new
`test_inference_seller_compose.py` in `scripts/tests/`.

- [x] 3.1 Render the authority's `config-production.yml` and route-definitions document,
      the meter's `config-production.yml` and the storefront's `storefront.json`, the
      profiles in JSON syntax (D6), from one set of shared facts: the authority's
      principal in all three places that pin it; the storefront's and the meter's
      principals in the authority's trust; the storefront as its own one administrator
      (D7); the registry's pin; each model's route, meter entry and offer under one
      route identity, the route's address `[meter].public_url`; and the meter's two
      market addresses (D2). No model server's address is in the storefront's file, and
      no secret is in any file outside `secrets/`. Verify: unit, over the shared facts
      and with a recognizable secret in each secret file appearing in no rendered file
      or output.
      Done in `services.py` and `stack.py`. Unit (`tests/unit/test_render.py`): each shared
      fact is read back from every file stating it, names outside ASCII survive the YAML
      reader the authority and the meter use, the three signing seeds, the wallet key and a
      registry token appear in no rendered file or output, and only the meter's profile names
      the model server. Two things the plan does not say: no `[pricing].default_min_price` is
      written, though the development document states one, since the storefront reads it only
      for an option that advertises no rate; and a display or served name starting with an
      `@` word is refused, since the meter's and the storefront's loader acts on one (`@none`
      becomes no value at all) and its own escape does not hold for every such word.
- [x] 3.2 Write the packaged `compose.yml` (D4): services `inference-service`,
      `inference-meter` and `inference-storefront`, named as
      `domains/inference/compose.yml` names them, and nothing else; each value
      particular to a seller a variable, with no fallback; the meter's `depends_on` the
      authority with `condition: service_started` and `restart: true`, and no other
      `depends_on`; the meter's stop period 660 seconds and its `host.docker.internal`;
      a configuration-digest label on each service; the storefront's and the meter's
      ports from the `listen` variables and none for the authority; named volumes for
      the two databases; each container's environment only the variables selecting its
      configuration, with the storefront's `env_file`; and only its own secrets mounted
      into each.
      Done. Static, by 3.7, but for `restart: unless-stopped`, which no test holds. Each
      variable is required (`${NAME:?…}`), so Compose refuses a directory `render` has not
      written, naming it. Each service states `platform: linux/amd64`, the one platform the
      three Dockerfiles build.
- [x] 3.3 Write `.env` (D4, D11): `COMPOSE_PROJECT_NAME`, the three image names
      `<images>:<name>-<release>`, the two `listen` addresses, and each service's digest
      over every file mounted into it, the storefront's covering its environment file
      too. Verify: unit, `.env` names exactly the variables the packaged file reads, the
      image names are the declaration's, a changed sales limit changes the authority's
      digest and no other, and a changed wallet key changes the storefront's alone.
      Done. Unit: `.env` states exactly the packaged file's variables and the project name;
      each service's image is its own, by the names `manifests/release-components.json`
      declares; a changed sales limit changes the authority's digest alone, a changed model
      server the meter's, a changed price or wallet key the storefront's, and a replaced
      signing key that of every service told of it. Each digest is over
      `SellerDirectory.given`, and the Compose file's mounts are held to it.
- [x] 3.4 Write `render`, run in the seller's directory (D2, D3): offline; every problem
      of the document and of the secret overlay reported together, and nothing written
      where there is one; the files mounted into containers readable whatever the umask;
      an unchanged document rewriting nothing; and `compose.override.yml` never touched.
      It prints the tool's version beside the stated release (D11), each price and limit
      in both forms with the cached rate (D10), and the account to fund (D8). Verify:
      unit, the delta's "A document has several problems" leaving every file's bytes and
      modification time as they were, and a second run doing the same.
      Done. Unit, through the command in the seller's directory: five problems of the
      document and its secrets named together, before a first render and after one, with
      every file's bytes, mode and modification time unchanged; a second run the same, with
      the same output; the modes under umasks `022` and `077`, with an overlay an editor left
      `0600`; and an override file left as it was. Files are replaced whole, one at a time;
      no test interrupts a run. `render` also closes `secrets/` again, since it is what makes
      the files in it readable.
- [x] 3.5 Refuse a blank or malformed `private_key`, naming the file and the setting and
      never the value (D8; scenario "The wallet key is blank"). Refuse a document that
      drops a model rendered before, known from the last route document or, where that is
      missing, the meter's profile; warn where both are missing and another generated
      file remains; and render a withdrawn model's route disabled, its meter entry and
      offer kept, saying that keys already sold on it stop working (D13; scenarios "A
      model is removed from the document" and "A model is withdrawn"). Verify: unit, a
      case for each, the two missing-file cases among them.
      Done. Unit: the wallet key blank, short, naming no account and padded, and an overlay
      that is not TOML, each refused with nothing of the value shown; a dropped model refused
      from the route document and from the meter's profile, which names it by its route; a
      model renamed onto its own route told to keep its name; the warning where both are
      missing, and none on a first render; and a withdrawn model's three entries and message.
- [x] 3.6 Load each rendered file with its service's own loader, each in a process of
      its own given the variables the Compose file sets, and read the shared facts back
      (D15; scenario "A seller generates a stack"): the authority's profile and route
      document, the meter's profile with its two market addresses and credential path,
      and the storefront's layered configuration, which `require_startable_storefront`
      accepts. Paths a container would mount are put in place for the test. Verify:
      library integration in `tests/integration/`, a document with an enabled and a
      withdrawn model; break one pin while writing it and confirm it fails.
      Done. Library integration (`tests/integration/test_service_loaders.py`): three
      processes, one for each service's loader, over a document with an enabled and a
      withdrawn model. The authority resolves its own signer and trust; the meter its
      credential; and the storefront passes `require_startable_storefront` and its mechanism
      validation, reads the overlay's token and account, and compiles each offer's clause,
      without reading a chain. Broken in turn and each failing its test: the meter's and the
      storefront's pin of the authority, the authority's trust of the meter, and its own
      principal.
- [x] 3.7 Write `test_inference_seller_compose.py` in `scripts/tests/`: static
      configuration tests (`static-configuration-tests.md`) rendering the packaged file
      with `docker compose config` beside a stand-in `.env`, skipping without Compose
      but failing under `COMPOSE_REQUIRED=1` (D15). Hold: images, container ports and
      the mount paths the two files share agree with `domains/inference/compose.yml`;
      the meter's one dependency and its two conditions, and no other service's; the
      stop period above the default hold in
      `domains/inference/service/src/inference_service/settings.toml`; the default ports
      on `127.0.0.1` and the authority's none; a stated `listen` binding to it alone;
      the environments of 3.2; a changed digest changing that service's `docker compose
      config --hash` and no other's, which is what makes Compose replace a container;
      and the volumes' names unchanged from a renamed directory and distinct for two
      projects. These prove scenarios "A route changes" up to Compose's decision, "The
      seller's directory is renamed", "The seller states a listen address" and "The host
      is reached from another machine". Break the dependency and a port while writing
      them and confirm each fails.
      Done. Static configuration, 14 passed with Compose 5.5.0. Broken in turn and each
      caught: the dependency's `restart`, its condition, a container port, a binding fixed to
      a port, the stop period at 600 seconds, and a fixed digest. The domain's side is its
      file with its development overlay, which is where the files its services read are
      bound.
- [x] 3.8 Verify the section: the unit and integration suites; `COMPOSE_REQUIRED=1 make
      test-release-tooling` over 3.7's file through `TESTS`, with no skip; then
      `change-workflow run pre-commit package-inference-seller`.
      End-to-end: none. Section 5's target brings the rendered stack up.
      Done. The project's suites: 204 passed, 201 unit and 3 library integration. The static
      file: 14 passed under `COMPOSE_REQUIRED=1`, none skipped. `change-workflow run
      pre-commit` fails only as the preamble says; its `make check-packaging` passes. The
      whole scripts' suite, which it does not reach on this host, passes: 1647 passed, 22
      skipped.
      End-to-end confirmed: none, and nothing is owed by validation; section 5's target first
      brings a rendered stack up.
      Fresh-context check: fixed three undeclared test libraries; names a configuration
      loader would act on; a replaced storefront key read from the wrong one of two lines; a
      TOML error that could quote a wallet key; advice a seller renaming a model onto its own
      route could not follow; the wording of a refused wallet key; the facts and the Compose
      values no test held; digests and mounts held only to a list in a test; and notes that
      overstated them. Declined: where the route document is missing, a model renamed from
      `org/model` to `org-model` is not told apart, since the meter's profile names a route
      alone; the authority then refuses its route document, naming the route.
      Handoff: `render_stack` (`stack.py`) does the command's work and raises `Unrenderable`
      with every problem; `read_secrets` (`keys.py`) gives the three principals and the
      account, and shows nothing it read. `SellerDirectory.rendered` is every file `render`
      owns and `.given` each service's. `pytest` takes the shared helpers from `tests/`
      through its `conftest.py`: `documents.py` states documents, and `sellers.py` makes a
      directory with keys and a filled overlay, its registry token a canary.

## 4. Checking a seller

Delivers `check`: D12 and D15's unit cases for it. Implements "A seller's check states
what it observed", every scenario.

Touches `src/arkhai_inference_seller/` (the check and its command) and `tests/unit/`.

- [x] 4.1 Write `check`, with `--allow-private-addresses`, run in the seller's directory
      and changing nothing (D3, D12). Before anything is rendered it says so and fails.
      Otherwise every read runs whatever another found: each public name's resolution; the
      storefront's signed status through its public URL, verified against the
      storefront's own identity, with each failing check and each mechanism that is not
      ready; the pinned registry's open listings under the storefront's principal,
      every page of them, sent the overlay's token where it holds one; and the meter's
      `/v1/models`. The clients, the resolver and the HTTP read come from the command
      module's factories.
      Done in `checking.py`, over clients it is given, and `cli.py`, whose factories
      `storefront_client`, `registry_client`, `resolver` and `http_get` supply them. Unit:
      each client is built with the storefront's own signer and role, the identity or pin it
      must accept, and the token the overlay states for that registry, found wherever the
      storefront's own lookup finds it over the spellings tried; nothing is read, and the
      missing files are named, where any rendered file is missing; and no file's bytes, mode
      or modification time change. The factories' own bodies, the real resolver and the HTTP
      read, are run by no test here; section 5's target first runs them. Four things the plan
      does not say. An address no other network reaches is refused whatever kind it is, a
      carrier's shared range among them, not the private and loopback ranges alone. A
      storefront or a listing its administrator paused is a problem, since neither sells, and
      a paused listing the registry lacks would otherwise be blamed on the write token. The
      storefront's listings are read only after its signed status, since they are unsigned.
      And a signed answer stating no check is not taken for a healthy status, which the
      client's defaults would make it.
- [x] 4.2 Match each enabled model to the registry's listings by the id of the
      storefront's open listing, or by the model card's `served_model_name` where the
      storefront cannot be read (D12). Where the storefront holds none, give the reason
      its `publication_derivation` states for that model's route; where it holds one the
      registry lacks, say the registry has not taken it and name the write token and the
      pin.
      Done. Unit: the reason is taken for the model's route, told apart from its served name,
      its offer, or a hold or an unreadable offer that names no model, and never another's;
      where the status states none the check says so and names what the status does not
      report: a sold-out limit, a listing closed by hand, a route not read yet, and a
      document not rendered since it changed.
- [x] 4.3 Report an address that does not answer as not confirmed from this host, with
      the test from another network, apart from one that answers as another storefront.
      End by saying the check ran on this host and naming one URL to open from another
      network. Exit non-zero on any problem, an unconfirmed address included (D12).
      Done. Unit, as 4.4's cases. An ingress answering for a stopped service is reported with
      another host, since neither signs as this storefront, and at the meter, which signs
      nothing, since neither lists models. A meter that is up and has not read its routes
      says so itself, and its reason is given.
- [x] 4.4 Verify: unit, a case for each scenario of the requirement and for a document
      not rendered; an earlier listing left at the registry that does not stand in for
      the current one; a listing on the registry's second page; several problems
      reported together; a withdrawn model never reported; and no secret in any output.
      The doubles answer at the factories, with the clients' own typed models.
      Done. Unit (`tests/unit/test_check.py`), through the command, its doubles
      (`stack_double.py`) taking the clients' constructor arguments and answering with their
      typed models, filtered and paged as the services do; the model card is the storefront's
      own `route_model_card`, and a mechanism's readiness the settlement kit's. The real
      clients run over a transport for one selling stack, and for an answer another
      storefront, an ingress, or another registry key gives, so their own verification passes
      the one and refuses the others.
- [x] 4.5 Verify the section: the unit suite; `make check-packaging`; then
      `change-workflow run pre-commit package-inference-seller`.
      End-to-end: none. Section 5's target runs `check` against real services.
      Done. The project's suites: 312 passed, 309 unit and 3 library integration.
      `change-workflow run pre-commit` fails only as the preamble says; its `make
      check-packaging` passes. The whole scripts' suite, which it does not reach on this
      host, passes: 1647 passed, 22 skipped.
      End-to-end confirmed: none, and nothing is owed by validation; section 5's target first
      runs `check` against real services.
      Fresh-context check, run twice: fixed a meter that has not read its routes reported as
      another host; a token stated for no URL, and a listings page that is not one, each
      ending in a traceback; a status the registry client invents shown as the registry's; a
      wrong clock reported as another host; a reason the storefront stated dropped; a
      registry address no request can carry blamed on the token alone; advice that left out
      rendering; the doubles taking any argument and the parsing of a good answer resting on
      them alone; and notes that overstated the cases. Declined: a name that does not resolve
      is also reported as not confirmed, since every read runs whatever another found; a
      certificate that does not verify gets the advice about routers beside its own error,
      since a router answering for its public address is one cause of it; and the empty and
      `unknown:` check values are kept, though no stage states one today, since the
      storefront's own health rule counts each as failing. The rule matching a token to its
      registry is a copy of the configuration kit's, held to it by a test, since the kit
      would bring a configuration loader to the seller's host (D1).
      Handoff: `check_stack` (`checking.py`) does the reads over the `Reads` it is given.
      `check` judges the stack by `seller.toml` as it stands, and reports rendered files that
      are not what it now renders to (10 F3, below). In section 5's
      target, `--allow-private-addresses` drops the one refusal a private network causes;
      just after `up`, expect `check` to fail until the meter has read its routes, the
      storefront has derived its listings and the registry has taken them, so the target
      waits on those before it requires a pass.

## 5. A generated stack runs

Delivers D15's running-stack target. Implements "A stack's configuration lives in
committed files", scenario "A generated seller stack is brought up", and "A generated
seller stack runs the seller's three inference services", scenarios "A generated stack
publishes its models" and, for the order of the stop, "A stack is stopped while it serves
a request". The settle of a request in flight is `qualify-inference-market`'s (D15).

Touches the root `Makefile`, a new `inference_seller_stack.py` in `scripts/` and its
tests in `scripts/tests/`, a new `dev-env/inference-seller/` holding the committed
`seller.toml`, `compose.override.yml` and secret overlay, a new overlay
`compose.inference-seller.yml` and registry profile
`dev-env/registry/config-inference-seller.env`, `dev-env/identities/README.md`,
`.gitignore`, and `test_committed_stack_values.py` in `scripts/tests/`.

- [x] 5.1 Commit the inputs (D15), each labelled a public development value, never for a
      public network, and holding no key, account or address the repository does not
      already hold:
      - `seller.toml`, with a fixed `project`, the development registry's pin, the chain
        `anvil`, its token and the model stub's model, its addresses the services' names
        on the Compose network, `allow_insecure_http = true`, and a `release` naming the
        fixed tag 5.2 builds;
      - the secret overlay, with a development account's key and the address book's path;
      - `compose.override.yml`, joining the services to the network of the registry and
        chain and mounting the address book;
      - `compose.inference-seller.yml` and the registry profile it layers, stating the
        registry's descriptor address as its name on that network, since the development
        profile's is `localhost` and the registry client refuses a descriptor naming
        another address than the one it was read from.
      Add the stack to `dev-env/identities/README.md`, "What each stack binds".
      Verify: static, in `test_committed_stack_values.py` beside the other stacks: the
      overlay joins its tables, every bind names a committed file, and `seller.toml`'s
      pin is the identity of the credential the registry mounts.
      Done. Static configuration (`test_committed_stack_values.py`), beyond the plan's three:
      the pin's address is the one the registry's profiles describe it by; the chain, the
      token and the model are the inference stack's; the address book the overlay names is
      where the override mounts the committed one; the override joins the network the market
      names; and Git ignores the generated directory. Each was broken in turn and failed.
      The override's path is relative to the generated directory, `.inference-seller/seller`.
      Of the model's served facts only `artifact_ref` differs from the development stack's
      route: it is `arkhai/stub-instruct` and not `dev://arkhai/stub-instruct`, since the
      domain's rule derives a model id from an `hf://` or a bare `owner/Name` reference
      alone, and the tool uses that rule (D2).
- [x] 5.2 Write the target `test-inference-seller-stack` in the root `Makefile`: it
      builds the wheelhouse, the development chain's, registry's and model stub's images,
      and the three seller images under one fixed `IMAGE_SUFFIX`, then runs the script.
      It carries no configuration value (D15).
      Done. The chain's, registry's and stub's images keep their bare tags, which
      `compose.inference.yml` names. Static configuration, a `make -n` of the target
      (`test_change_build_and_helm_targets.py`): the three suffixed images are the ones
      `seller.toml`'s `images` and `release` name, whatever `IMAGE_SUFFIX` the caller gives.
      Beyond the plan: the three are built with `DOCKER_DEFAULT_PLATFORM=linux/amd64`. A
      build on an arm64 host otherwise records them as arm64, although every stage is amd64,
      and Compose then finds no image for the platform the rendered stack asks for.
- [x] 5.3 Write `inference_seller_stack.py` (D15). It brings up the chain, the registry
      and the model stub alone; installs the tool from the wheelhouse as a seller would,
      with `uv tool install --find-links`, in a container on their network running as the
      calling user; runs `init` into a directory `.gitignore` names, removed first; requires the
      pin `init` wrote to equal the committed document's; puts the three committed files
      in place; runs `render`; brings the stack up from the host with `docker compose up
      -d --wait`; and repeats `check --allow-private-addresses` until it passes or a
      stated deadline ends, since a listing is published after the services are healthy.
      It then stops the stack with `docker compose stop` and requires, from Docker's own
      events, that the meter exited before the authority was told to stop. It removes
      both projects' containers and volumes however it ends, keeps the services' logs
      when it fails, and names the failing step. Verify: unit, the event order judged
      from recorded events in both orders, and the pin comparison.
      Done (`test_inference_seller_stack.py`), 23 passed. Unit: the order in both directions
      and where either event is missing, the pin, and the environment commands run with.
      Integration of the script's steps, over a double of Docker at its one process
      boundary: the poll of `check`, on a clock only the script's waits move; the window the
      events are read in, on Docker's own clock, which is not the host's where Docker runs
      in a virtual machine; a run that starts nothing over leftovers it cannot remove; and
      for each later step that fails its name, the kept logs and the removal, which an
      interruption and a removal that itself fails do not skip. `check` has 300
      seconds. The logs are in `.inference-seller/logs`, which the next run replaces.
- [x] 5.4 Run the target and record here its result, the Compose version, the tool's
      printed `check`, and the two events' times (D15: the session that builds it records
      its run). Run it twice, the second finding nothing left by the first. Then break it
      once, with the meter's dependency removed from the rendered file, and confirm the
      stop order fails.
      Done, system level, by hand on an arm64 macOS host with Docker Compose 5.5.0: the full
      target twice in a row, both passing, with no container, volume or network of either
      project before, between or after. `check --allow-private-addresses` printed, in both:

          Listed at http://inference-registry:8080 and served by the meter: stub-instruct

          This check ran on this host, which cannot show that another network reaches the
          stack. Open http://inference-storefront:8000/api/v1/listings?status=open from
          another network, such as a phone's own: it lists what is on sale.

      | Run | The meter exited | The authority was told to stop |
      |---|---|---|
      | 1 | `2026-12-16T00:46:54.586827930Z` | `2026-12-16T00:46:54.605076138Z` |
      | 2 | `2026-12-16T00:48:04.075420378Z` | `2026-12-16T00:48:04.095267253Z` |

      With the dependency cut from the rendered `compose.yml` the run failed at "stop the
      stack in order": the authority was told at `2026-12-16T00:45:36.993180130Z`, before the
      meter exited at `2026-12-16T00:45:37.634621797Z`. The meter was idle in each run, so
      these show the order and not a settle (D15). They are also the first runs of `init`,
      the real resolver and `check`'s HTTP reads against real services.
- [x] 5.5 Verify the section: `make test-release-tooling` over this section's files with
      `COMPOSE_REQUIRED=1`; `make check-public-content` and the secret scan through
      `change-workflow run pre-commit package-inference-seller`.
      End-to-end: none in the pipeline or under Helm, whose lanes run no generated
      stack, and none is owed (D15). 5.4's recorded run is this section's evidence that
      a generated stack runs.
      Done. This section's three test files pass under `COMPOSE_REQUIRED=1`, 138 passed, none
      skipped. `change-workflow run pre-commit` fails only as the preamble says; its secret
      scan and public-content check pass. The whole scripts' suite, which it does not reach
      on this host, passes: 1679 passed, 22 skipped.
      End-to-end confirmed: none, and nothing is owed by validation.
      Fresh-context check: fixed a claim that the document differs from the development
      stack in one value; a first step no test made fail; whole-run tests called unit; a
      double that answered Docker's clock with nothing, so no test held the events' window;
      the list of files pinning the registry's key; and two comments the new files made
      untrue. Nothing was declined.
      Handoff: the target needs Foundry's `anvil` on `PATH`, as every build of the chain's
      image does, and it stops at that build without it. A failed run leaves
      `.inference-seller/seller` and `.inference-seller/logs` to read. The generated
      override is not at the repository's root, and its path is not relative to it, which
      `compose-stacks.md` says of every development binding: 6.4 amends that sentence too,
      and 6.3 the overlay table and the list of committed sources in
      `DEPLOYMENT_AND_CONFIG.md`.

## 6. The quickstart and the documents

Delivers D16's documents, D5's and D14's guidance to the seller, and the descriptive
destinations of D1–D15, beside the behaviour sections 1–5 proved.

Touches the files each task names.

- [x] 6.1 Write `docs/inference-seller-quickstart.md`, the seller's steps alone: what to
      bring — a host, a model server, a funded wallet, two public names with an ingress,
      a registry — and Compose 2.29.4 or later (D4, D5, D8); installing the tool, from PyPI
      once a release carries it and from a checkout's wheelhouse before (proposal,
      "Impact"); `init`, what it trusts and what it shows (D9); filling `seller.toml` and
      the secret overlay, whole-token prices and the cached rate among them (D2, D10),
      and that the image repository has no default (D11); `render`; `docker compose up -d
      --wait`; `check`, what it cannot prove, and the test from another network (D12); a
      working vLLM `compose.override.yml` (D5); applying a change, how long it can take
      and that buyers are refused meanwhile (D13); withdrawing a model and what it does
      to keys already sold (D13); upgrading the tool and the release together (D11);
      keeping `project` and backing up the volumes and `secrets/`, whose files lose their
      protection when copied out (D4, D7); and the umbrella chart for a Kubernetes seller
      (D14). Verify: every command and the sample document run as written against the
      tool, `render` accepting the sample once its blanks are filled, and `docker compose
      config` accepting the override.
      Done. Run by hand on an arm64 macOS host with Docker Compose 5.5.0, the tool installed
      on the host from the wheelhouse. `init` ran against the development registry, over
      plain HTTP. The document's sample and override were then taken from the page itself:
      `render` refused the blank wallet key and accepted the sample once its three blanks and
      the key were filled, beside the `project` and `[registry]` that `init` wrote and the
      `allow_insecure_http = true` a plain HTTP registry needs; and `docker compose config`
      accepted the override. The commands
      for starting, backing up, restoring into emptied volumes, withdrawing and stopping ran
      on section 5's committed document and locally built images: the restored stack came up
      with the listing it had, and the withdrawn model left the storefront's open listings
      and the meter's. `check` as the page writes it has not passed anywhere, since no public
      names were at hand: here it failed on names the host does not resolve, and 5.4's
      passing runs gave it `--allow-private-addresses`. Not run: anything on the Linux amd64
      host the page asks for, where the closed `secrets/`, the mounted keys and
      `host.docker.internal` meet no virtual machine between; the install from PyPI, which
      holds no release of the tool; `git clone`; `make dist`, whose wheels were those 5.4's
      runs built; the image build, of which only the tags were
      read, from a `make -n`; an upgrade between two versions, the commands alone having run;
      and the vLLM server, which needs a GPU: its flag and its `vllm serve` form were read in
      vLLM's source at the image's tag.
      Beyond the plan: the commands that back up and restore the databases, since a copy of
      a volume has to be made with the stack stopped and restored as the containers' user.
- [x] 6.2 Point to it from `README.md`, in its list of quickstarts and a "Sell inference"
      entry under "Choose your path", and from
      `docs/cookbooks/vllm-apicredits-seller.md`, "When to use this pattern", which sells
      API credits (D16).
      Done.
- [x] 6.3 `docs/development/DEPLOYMENT_AND_CONFIG.md`, a new "The generated inference
      seller stack" under "Per-domain stack composition": the document and the files
      rendered from it, the services, their order, ports, volumes and digests, the images
      named, and what the stack leaves to the seller (D2, D3, D4, D6, D11).
      Done, with section 5's overlay, registry profile and inputs added to that section's
      overlay table and list of committed sources.
- [x] 6.4 `docs/development/TESTING.md`, "3. Smoke Tests (Deployment Validation)": the
      running-stack target, what it proves and what it does not.
      `docs/development/VALIDATION_RUNBOOK.md`, "5. Optional Environment-Dependent Local
      Tests": running it, and that it shares the development stacks' container name and
      ports, so none of them may be up (D15).
      `docs/guidance/repository/compose-stacks.md`, "A stack's configuration lives in
      committed files": the generated stack's committed inputs, and the signing keys the
      one exception (D15).
      Done. `compose-stacks.md` also says where the generated stack's bindings are, since it
      put every development binding in an overlay at the repository's root.
- [x] 6.5 `openspec/specs/deployment-state/architecture.md`, a new "Generated inference
      seller stack" after "Bare-metal seller artifact": why one document, why the tool
      imports no service, why the meter depends on the authority and waits for nothing,
      why the keys' directory is closed rather than its files, why prices are whole
      tokens, and what a check from the seller's host can and cannot show (D1, D2, D4,
      D7, D10, D12).
      Done.
- [x] 6.6 Verify: `make check-doc-citations CHANGE=package-inference-seller`, which
      passes once 6.1 exists, and `make check-guidance`; then `change-workflow run
      pre-commit package-inference-seller`, which fails only its skills check.
      End-to-end: none; this section changes documentation only.
      Done. Both checks pass, and `change-workflow run pre-commit` fails only its skills
      check. Every path this section changes is inert, so it ran no suite and needed none.
      End-to-end confirmed: none, and nothing is owed by validation.
      Fresh-context check, run twice: fixed statements the code contradicts — what `check` asks the
      registry, which page settles an unconfirmed address, that a signature shows whose the
      meter is, where the generated stack's bindings are, what makes `up` replace a service,
      which files in `secrets/` a copy exposes, what `render` writes from, that an edited
      overlay too needs `render`, and that the running-stack target asks the meter nothing;
      links that did not lead to the
      storefront's chart or an inference buyer's steps; the sentences in `compose-stacks.md`
      and the companion that left the generated stack out of those the repository runs; a
      teardown step that named one stack's command for all; the running-stack target placed
      among the smoke checks with no word that it is a system test; and 6.1's note, which
      claimed more of `check` and left out `make dist`. Nothing was declined.
      Handoff: `docs/buyer-quickstart.md` says nothing of buying inference, so the seller's
      page links to no buyer's steps. The quickstart's `images` waits on the unowned row on
      the public image repository; when that is settled, its "Images" item and the sample
      change with the tool's default.

### Implementation review 10's fixes

Made against `d3ce316ad`, after the triage of sections 1–6.

- **10 F1** (6.1, 6.4, 6.5): the quickstart, the runbook and D4 state Compose 2.29.4 as the
  minimum, and the companion says why. The official releases were run on stand-in
  containers, an authority whose label changed and a meter that takes four seconds to stop:
  on 2.17.0 and 2.29.3 `up` stopped the authority first, on 2.29.4 and 5.5.0 the meter.
- **10 F2** (4.2): `check` names each withdrawn model the storefront, the registry or the
  meter still offers, and says that none is listed or served only where its reads show it.
- **10 F3** (3.4, 4.1): `render_stack` computes the files apart from writing them, and `check`
  names each rendered file that is not what `render` would write now (`unrendered_changes`),
  beside the rest of what it finds. The running services' terms are not compared, which the
  quickstart says.
- **10 F4** (5.1, 5.3): the running-stack target applies `seller.changed.toml`, a committed
  document that differs in its sales limit alone, and requires the stop order of that `up`, a
  replaced authority container and the new limit, read from the authority through the
  storefront's own signed client. It already printed the Compose version.
- **10 F5** (2.2, 2.3, 6.1): `seller.toml`, the overlay and the quickstart say where a node
  address that carries a key goes. A loader test holds that the storefront uses the overlay's
  address and that no rendered file holds it; that was so before, and only undocumented.
- **10 F6** (6.1): the quickstart says to keep other hosts out of a host model server's port.
- **10 F7** (3.5): `render` refuses another `project` than the one in the `.env` last rendered.
- **10 F8** (3.1): the pattern's invisible characters are escapes, the same characters.

Verified:

- The tool's suites: 325 passed, 321 unit and 4 library integration. Against `d3ce316ad`, with
  `run test-before`, the new cases of `test_check.py`, `test_render.py`, `test_init.py` and
  `test_inference_seller_stack.py` fail. F5's loader test passes there, as said above, and
  `test_committed_stack_values.py` cannot be imported there, where no changed document is.
- The static configuration and script tests of the stack, under `COMPOSE_REQUIRED=1`: 90
  passed, none skipped.
- `make test-inference-seller-stack`, system level, by hand on an arm64 macOS host with Docker
  Compose 5.5.0, on the final code: passed, leaving no container or volume. The authority held
  the new limit, and `check` passed again after the change.

  | Where | The meter exited | The authority was told to stop |
  |---|---|---|
  | `up` replaces the authority | `2026-12-16T02:08:23.763001721Z` | `2026-12-16T02:08:23.882469554Z` |
  | `stop` | `2026-12-16T02:08:39.277881672Z` | `2026-12-16T02:08:39.295249505Z` |

  With the dependency cut as the change was brought up, the run failed at "apply a changed
  sales limit": the authority was replaced and the meter never stopped. Cut at `render`
  instead, `check` refused the edited `compose.yml`.
- Fresh-context check: fixed a traceback of `check` on a rendered file it cannot read; a
  withdrawn model the registry lists too, named at the storefront alone; no test that
  `seller.toml` names the overlay for a keyed address; D12's order; the registry key's list in
  `dev-env/identities/README.md`; and descriptions of the overlay and of `check` the fixes had
  made incomplete. Nothing was declined.
- `change-workflow run pre-commit package-inference-seller`: `after-functional-change`
  passed. `pre-commit-functional` failed as the preamble says, `make validate-local`
  stopping at the bare-metal IaC suite on macOS after `make check-packaging` passed.
  `pre-commit` failed its skills check alone, the unowned row's. The scripts' suite, which it
  does not reach on this host, passes: 1686 passed, 22 skipped.
- End-to-end: none covers the tool, and none is owed (D15).

### Pre-closeout review 17's fixes

Made against `123a3b138`, after the triage of the whole change.

- **17 F1** (3.2, 6.1, 6.3, 6.5): the delta, D4, the companion, `DEPLOYMENT_AND_CONFIG.md` and
  the packaged `compose.yml`'s comment promise the stop order for `stop`, `down` and an `up`
  that replaces the authority. The quickstart warns of `docker compose restart`, and of a
  reboot or a restart of Docker. The triage ran `restart` and `stop` on stand-in containers
  under Compose 5.5.0: `restart` ended the authority before the meter was told to stop. The
  shutdown was read in Docker's source and not run. The unowned index row on the meter's
  settle retry names both causes.
- **17 F2** (1.3): `seller.toml`'s `rpc_url` is refused where it states a user name or
  password, naming the secret overlay and not the value, and where its port is no number.
- **17 F3** (6.5): the companion says the proof's inputs are committed documents.
- **17 F4** (1.2): the help of `test-inference-seller` names its library integration tests.
- The project's suites: 329 passed, unit and library integration. The three credential cases
  failed against `123a3b138`; the case of a port that is no number was not run there. The
  stack's static Compose, script and committed-value tests: 90 passed under
  `COMPOSE_REQUIRED=1`, none skipped. `change-workflow run pre-commit` fails only as the
  preamble says: `make validate-local` stops on macOS at the bare-metal IaC suite, its `make
  check-packaging` passing, and the skills check. The whole scripts' suite, which it does not
  reach on this host, passes: 1686 passed, 22 skipped.
- Fresh-context check: fixed a password holding an unescaped `/`, `?` or `#` still accepted,
  two statements that only three operations keep the order, and a warning that left out a
  restart of Docker. Nothing was declined. An address whose password begins with digits before
  such a character, or that is percent-encoded whole, still reads as an ordinary one.
- End-to-end: none covers the tool, and none is owed (D15). `make test-inference-seller-stack`
  was not run again: of what it runs, the packaged file changed in its comment alone, and the
  tool in this refusal, which its committed `rpc_url` does not meet.

## 7. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
`openspec/README.md#this-repositorys-closeout-parts`, in that guidance's order. Closeout
changes documentation only; a part needing a code edit returns the change to
implementation.

- [ ] 7.1 **Comment hygiene.** `change-workflow check change-names
      package-inference-seller`, `change-workflow check task-references
      package-inference-seller`, and `make check-comment-hygiene`.
- [ ] 7.2 **Import placement.** Every import sections 1–6 and their review rounds added
      is module-level, or its note records why not: `make check-local-imports
      CHANGE_BASE=<landing branch>`, the branch `change-workflow find --json
      package-inference-seller` gives as `base`.
- [ ] 7.3 **Documentation compliance.** Re-check D1–D17 against the placement rules and
      the destinations 7.9 names; the delta and section 6's documents state current
      behaviour and record no decision history. Bring the proposal's "Status" up to date.
- [ ] 7.4 **Narrative compression.** Shorten the notes of sections 1–6 and their review
      rounds to what a later reader needs, keeping 5.4's recorded run.
- [ ] 7.5 **Roadmap currency.** In `docs/development/ROADMAP.md`, the inference goal,
      remove the gap row "Becoming a seller requires a repository checkout, hand-written
      configuration, and manual identity generation" and absorb the result into the
      goal's current state. Name the update in the design-promotion record.
- [ ] 7.6 **Campaign index currency.** This change's row in `openspec/changes/README.md`,
      status `in closeout`, its notes current, and the dependency graph; confirm the
      unowned row on the public image repository and its tag form (D11) still holds as
      written, or correct it. Leave `qualify-inference-market`'s `Depends on` to archive
      cleanup. Run `change-workflow check index`. Name the update in the
      design-promotion record.
- [ ] 7.7 **Packaging.** `make check-packaging`, then `make check-architecture-change
      CHANGE=package-inference-seller`; `make check-agent-skills` only if the change
      touched `.agents/`, `.claude/` or `.codex/`.
- [ ] 7.8 **End-to-end pipeline.** Record the latest passing validation's pipeline run
      and its result. No scenario exercises this change: the inference lane's
      `e2e_inference_deal` shows only that the services the tool configures still work.
      Name 5.4's recorded run as the evidence that a generated stack starts, publishes
      and stops in order, and say what has changed since in the code it ran.
- [ ] 7.9 **Promotion.** Confirm section 6's documents and the row 1.2 wrote in
      `docs/guidance/repository/published-packages.md`, and write the rest:
      `docs/development/ARCHITECTURE.md`, "Deployment topology", the generated stack
      among the deployment shapes (D4); the delta merged into
      `openspec/specs/deployment-state/spec.md` by the archive (D2, D4, D5, D7–D13,
      D15), whose "Evidence" section, which the delta does not reach, gains the tool's
      suites, the static tests and the running-stack target. No capability is new, so
      `openspec/specs/README.md` needs no row. Complete `design.md`'s "Design promotion
      record" with each of D1–D17 and its location, D16 and D17 having none. `make
      check-spec-index CHANGE=package-inference-seller`.
- [ ] 7.10 **Guidance placement.** `make check-guidance`. The guidance this change writes
      is `compose-stacks.md`'s amended rule and the published-packages row; confirm both
      are this repository's, and that the rule needs no exception row in `AGENTS.md`
      (D15).
- [ ] 7.11 **Documentation citations.** `make check-doc-citations
      CHANGE=package-inference-seller`, then `change-workflow openspec validate
      package-inference-seller --strict`.
- [ ] 7.12 **Archival.** `change-workflow openspec archive package-inference-seller -y`,
      merging the `deployment-state` delta; then read the merged specification against
      the shipped tool, stack and target.
