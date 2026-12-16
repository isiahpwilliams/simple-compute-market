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
      Done. `test_packaging.py` (unit) holds the rule over `src/` and, from the lock,
      over every distribution an install reaches. `make check-architecture` passes with
      no new row. Differs from the plan: `arkhai-api-contracts` is a fifth internal
      runtime dependency, and `arkhai-core` is in `dev` for the settlement price 1.5's
      test validates (`design.md`, "What implementation settled").
- [x] 1.2 Wire it into the build and the release (D1, D16; `published-packages.md`,
      "Published packages"): `dist-inference-seller` and `test-inference-seller` in
      `domains/Makefile`, the first in `dist-release`; `test-seller` in
      `domains/inference/Makefile`, within its `test`, so `make test` and CI's
      `test-inference` job run it; an entry in `manifests/release-components.json` after
      the packages it depends on; and its row in the published-packages table, which
      `test_publish_matrix.py` holds to the declaration. Verify: `make
      check-release-components` and `make test-release-tooling`.
      Done. `make check-release-components` passes, and `make test-release-tooling`:
      1633 passed, 22 skipped.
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
      Done. `test_document.py` (unit): a case for each problem, one document with six,
      and pairs in one table where one could hide the other, all named. A model's facts
      are validated by `InferenceRouteResource`, HTTP addresses by `RouteEndpoint` and
      the pin by `TrustedIdentitySet`. Beyond the list: served names the authority would
      refuse, the form of `images` and `release`, and `https` for `[registry].url`
      (`design.md`, "What implementation settled").
- [x] 1.4 Derive each model's route identity from its `served_model_name` by one
      deterministic function, whose result the authority's contract admits
      (`RouteDefinition.route_id`, which refuses `/`) (D2). Verify: unit, a served name
      holding `/`, and two names that derive the same identity refused by 1.3.
      Done. `route_identity` replaces `/` with `-`, and the dots of `.` and `..`. Unit:
      each result validates as `arkhai_api_contracts.models.Route`, the contract's
      present name for `RouteDefinition`; `org/model` beside `org-model` is refused.
- [x] 1.5 Convert prices and sales limits from whole tokens to base units exactly, on
      the text's digits and never through a float (D10): a sales limit finer than a base
      unit is a problem; a usage price keeps its fraction as exact decimal text; an
      absent `cached_prompt` is the `prompt` price, and `"0"` is free. Return both forms
      for the commands to print. Verify: unit, the delta's two price scenarios with
      their figures, the cached default, an 18-decimal token, and the domain package's
      own price validation accepting every result.
      Done. `test_amounts.py` and `test_document.py` (unit): the delta's two figures,
      the cached default, `"0"`, an 18-decimal token and a 33-digit amount; the domain
      package's `validate_price` accepts the prices.
- [x] 1.6 Verify the section: the unit suite through `make -C domains/inference/seller
      test` after `make dist`; `make check-packaging`; then `change-workflow run
      pre-commit package-inference-seller`.
      End-to-end: none covers the tool, and none is owed (D15: a person runs the
      running-stack target, section 5).
      Done. Unit suite: 115 passed. `make check-packaging` passes; `change-workflow run
      pre-commit` failed only as the preamble says. End-to-end confirmed: none covers
      the tool, and nothing is owed by validation.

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
      Done. `test_init.py` (unit) drives the command over the client's real bootstrap,
      its transport answering with signed messages. An unreachable registry, an
      unsigned, unreadable or wrongly signed description, one naming another address and
      one of another schema each leave nothing; an existing directory, file or dangling
      link keeps its contents; and a creation that fails part way removes what it wrote.
      Differs from the plan: `httpx` is a runtime dependency from here, and
      `arkhai-injected-time` a test one.
- [x] 2.2 Generate the three Ed25519 keys with the identity kit's secret-file generator
      into `secrets/` at `0700`, then give each file the mode D7 states: the authority's
      and the meter's readable, the storefront's environment file, which states
      `ARKHAI_IDENTITY_CREDENTIAL`, `0600`. Set modes explicitly, so the seller's umask
      changes none. Write `secrets/storefront.secrets.toml` with a blank `private_key`
      and a commented registry write token in the shape the storefront's `[registry]`
      section reads (D8). Verify: unit, each mode under umasks `022` and `077`, three
      distinct identities, and no key or secret in the command's output.
      Done. Unit: the directory `0700`, the two key files and the overlay `0644` and the
      storefront's environment file `0600`, under umasks `022` and `077`; three distinct
      identities; no seed in the output or the document; and the overlay's commented
      token giving `[registry.auth]` once uncommented.
- [x] 2.3 Write the commented `seller.toml` (D2): the registry's section filled from the
      descriptor, `project` from the directory's name and a random suffix in a form
      Compose accepts (D4), and a comment saying what each other key is. Verify: unit,
      1.3's reader finds in it only the values the seller has still to fill; a directory
      name with capitals and spaces gives an accepted project; and two sellers of one
      directory name get two projects.
      Done. Unit: 1.3's reader finds exactly the blanks, accepts the document once each
      is filled, and accepts the project derived from a name with capitals, spaces or no
      Latin letter; two sellers of one directory name get two projects. A registry read
      over plain HTTP leaves a document refused until it states `allow_insecure_http`,
      which it carries commented.
- [x] 2.4 Verify the section: the unit suite, then `change-workflow run pre-commit
      package-inference-seller`.
      End-to-end: none. Section 5's target runs `init` against a real registry.
      Done. Unit suite: 150 passed. `change-workflow run pre-commit` fails only as the
      preamble says. End-to-end confirmed: none, and nothing is owed by validation.
      Outside the plan: the descriptor's name patterns are unanchored in `arkhai-core`,
      an unowned row of `openspec/changes/README.md`.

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
      Done. In `services.py` and `stack.py`. Unit (`tests/unit/test_render.py`): each
      shared fact is read back from every file stating it; the signing seeds, the wallet
      key and a registry token appear in no rendered file or output; and only the
      meter's profile names the model server. Two choices the plan does not state are in
      `design.md`, "What implementation settled".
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
      Done. Held by 3.7's static tests, but for `restart: unless-stopped`, which no test
      holds. Each variable is required, so Compose refuses a directory `render` has not
      written. Each service states `platform: linux/amd64`.
- [x] 3.3 Write `.env` (D4, D11): `COMPOSE_PROJECT_NAME`, the three image names
      `<images>:<name>-<release>`, the two `listen` addresses, and each service's digest
      over every file mounted into it, the storefront's covering its environment file
      too. Verify: unit, `.env` names exactly the variables the packaged file reads, the
      image names are the declaration's, a changed sales limit changes the authority's
      digest and no other, and a changed wallet key changes the storefront's alone.
      Done. Unit: `.env` states exactly the packaged file's variables and the project
      name; the image names are the release declaration's; and a changed sales limit,
      model server, price, wallet key or signing key changes the digests of the services
      given it and no other. The Compose file's mounts are held to the files each digest
      covers.
- [x] 3.4 Write `render`, run in the seller's directory (D2, D3): offline; every problem
      of the document and of the secret overlay reported together, and nothing written
      where there is one; the files mounted into containers readable whatever the umask;
      an unchanged document rewriting nothing; and `compose.override.yml` never touched.
      It prints the tool's version beside the stated release (D11), each price and limit
      in both forms with the cached rate (D10), and the account to fund (D8). Verify:
      unit, the delta's "A document has several problems" leaving every file's bytes and
      modification time as they were, and a second run doing the same.
      Done. Unit, through the command: five problems named together, before a first
      render and after one, with every file's bytes, mode and modification time
      unchanged; a second run the same; the modes under umasks `022` and `077`; and an
      override file left as it was. Files are replaced whole, one at a time; no test
      interrupts a run.
- [x] 3.5 Refuse a blank or malformed `private_key`, naming the file and the setting and
      never the value (D8; scenario "The wallet key is blank"). Refuse a document that
      drops a model rendered before, known from the last route document or, where that is
      missing, the meter's profile; warn where both are missing and another generated
      file remains; and render a withdrawn model's route disabled, its meter entry and
      offer kept, saying that keys already sold on it stop working (D13; scenarios "A
      model is removed from the document" and "A model is withdrawn"). Verify: unit, a
      case for each, the two missing-file cases among them.
      Done. Unit: each malformed key or overlay refused with nothing of the value shown;
      a dropped model refused from the route document and from the meter's profile; a
      model renamed onto its own route told to keep its name; the warning where both
      files are missing, and none on a first render; and a withdrawn model's three
      entries and message.
- [x] 3.6 Load each rendered file with its service's own loader, each in a process of
      its own given the variables the Compose file sets, and read the shared facts back
      (D15; scenario "A seller generates a stack"): the authority's profile and route
      document, the meter's profile with its two market addresses and credential path,
      and the storefront's layered configuration, which `require_startable_storefront`
      accepts. Paths a container would mount are put in place for the test. Verify:
      library integration in `tests/integration/`, a document with an enabled and a
      withdrawn model; break one pin while writing it and confirm it fails.
      Done. Library integration (`tests/integration/test_service_loaders.py`): three
      processes, one for each service's loader; the storefront passes
      `require_startable_storefront` and its mechanism validation, without reading a
      chain. Four pins were broken in turn and each failed its test.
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
      Done. Static configuration, 14 passed with Compose 5.5.0. The dependency's
      `restart` and condition, a container port, a fixed binding, the stop period at 600
      seconds and a fixed digest were broken in turn and each was caught.
- [x] 3.8 Verify the section: the unit and integration suites; `COMPOSE_REQUIRED=1 make
      test-release-tooling` over 3.7's file through `TESTS`, with no skip; then
      `change-workflow run pre-commit package-inference-seller`.
      End-to-end: none. Section 5's target brings the rendered stack up.
      Done. The project's suites: 204 passed, 201 unit and 3 library integration. The
      static file: 14 passed under `COMPOSE_REQUIRED=1`, none skipped. The whole
      scripts' suite: 1647 passed, 22 skipped. `change-workflow run pre-commit` fails
      only as the preamble says. End-to-end confirmed: none, and nothing is owed by
      validation. A rename it cannot tell apart is in `design.md`, "What implementation
      settled".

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
      Done. In `checking.py` and `cli.py`. Unit: each client is built with the
      storefront's own signer and role, the identity or pin it must accept, and the
      overlay's token for that registry; nothing is read where a rendered file is
      missing; and no file changes. The factories' own bodies, the real resolver and the
      HTTP read first ran in 5.4. What it adds to the plan is in `design.md`, "What
      implementation settled".
- [x] 4.2 Match each enabled model to the registry's listings by the id of the
      storefront's open listing, or by the model card's `served_model_name` where the
      storefront cannot be read (D12). Where the storefront holds none, give the reason
      its `publication_derivation` states for that model's route; where it holds one the
      registry lacks, say the registry has not taken it and name the write token and the
      pin.
      Done. Unit: the reason given is the one stated for the model's route, its offer or
      the whole site, and never another model's; where the status states none, the check
      says so and names what the status does not report.
- [x] 4.3 Report an address that does not answer as not confirmed from this host, with
      the test from another network, apart from one that answers as another storefront.
      End by saying the check ran on this host and naming one URL to open from another
      network. Exit non-zero on any problem, an unconfirmed address included (D12).
      Done. Unit, as 4.4's cases. An ingress answering for a stopped service is reported
      with another host. A meter that has not read its routes says so, and its reason is
      given.
- [x] 4.4 Verify: unit, a case for each scenario of the requirement and for a document
      not rendered; an earlier listing left at the registry that does not stand in for
      the current one; a listing on the registry's second page; several problems
      reported together; a withdrawn model never reported; and no secret in any output.
      The doubles answer at the factories, with the clients' own typed models.
      Done. Unit (`tests/unit/test_check.py`), through the command, over doubles that
      answer with the clients' typed models, filtered and paged as the services do. The
      real clients run over a transport for one selling stack, and refuse another
      storefront's, an ingress's and another registry key's answers. Corrected since: a
      withdrawn model still on sale is reported (review 10's F2, below).
- [x] 4.5 Verify the section: the unit suite; `make check-packaging`; then
      `change-workflow run pre-commit package-inference-seller`.
      End-to-end: none. Section 5's target runs `check` against real services.
      Done. The project's suites: 312 passed, 309 unit and 3 library integration. The
      whole scripts' suite: 1647 passed, 22 skipped. `change-workflow run pre-commit`
      fails only as the preamble says. End-to-end confirmed: none, and nothing is owed
      by validation.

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
      Done. Static configuration (`test_committed_stack_values.py`), beyond the plan's
      three: the pin's address, the chain, the token and the model agree with the
      development stack's; the address book the overlay names is where the override
      mounts the committed one; the override joins the market's network; and Git ignores
      the generated directory. Each was broken in turn and failed.
- [x] 5.2 Write the target `test-inference-seller-stack` in the root `Makefile`: it
      builds the wheelhouse, the development chain's, registry's and model stub's images,
      and the three seller images under one fixed `IMAGE_SUFFIX`, then runs the script.
      It carries no configuration value (D15).
      Done. Static configuration, a `make -n` of the target
      (`test_change_build_and_helm_targets.py`): the three suffixed images are the ones
      `seller.toml` names, whatever `IMAGE_SUFFIX` the caller gives. Beyond the plan:
      they are built with `DOCKER_DEFAULT_PLATFORM=linux/amd64`.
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
      Done. `test_inference_seller_stack.py`, 23 passed. Unit: the order in both
      directions and where either event is missing, the pin, and the environment
      commands run with. Integration of the steps over a double of Docker at the process
      boundary: the poll of `check`, which has 300 seconds; the window the events are
      read in; and each step that fails, its name, the kept logs and the removal. The
      logs are in `.inference-seller/logs`.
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
      Done. This section's three test files: 138 passed under `COMPOSE_REQUIRED=1`, none
      skipped. The whole scripts' suite: 1679 passed, 22 skipped. `change-workflow run
      pre-commit` fails only as the preamble says; its secret scan and public-content
      check pass. End-to-end confirmed: none, and nothing is owed by validation.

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
      Done. Run by hand on an arm64 macOS host with Docker Compose 5.5.0, the tool
      installed from the wheelhouse: `init` against the development registry over plain
      HTTP; `render` over the page's own sample, refused with a blank wallet key and
      accepted once filled; `docker compose config` over the page's override; and, on
      section 5's document and locally built images, starting, backing up, restoring
      into emptied volumes, withdrawing and stopping.

      Not shown: `check` as the page writes it, which has passed nowhere, since no
      public names were at hand (5.4's runs gave it `--allow-private-addresses`);
      anything on the Linux amd64 host the page asks for; the install from PyPI, which
      holds no release of the tool; `git clone`, `make dist` and the image build as the
      page's steps; an upgrade between two versions; and the vLLM server, which needs a
      GPU and whose flag and form were read in its source. Beyond the plan: the commands
      that back up and restore the databases.
- [x] 6.2 Point to it from `README.md`, in its list of quickstarts and a "Sell inference"
      entry under "Choose your path", and from
      `docs/cookbooks/vllm-apicredits-seller.md`, "When to use this pattern", which sells
      API credits (D16).
      Done.
- [x] 6.3 `docs/development/DEPLOYMENT_AND_CONFIG.md`, a new "The generated inference
      seller stack" under "Per-domain stack composition": the document and the files
      rendered from it, the services, their order, ports, volumes and digests, the images
      named, and what the stack leaves to the seller (D2, D3, D4, D6, D11).
      Done. Section 5's overlay, registry profile and inputs are also in the overlay
      table and the list of committed sources.
- [x] 6.4 `docs/development/TESTING.md`, "3. Smoke Tests (Deployment Validation)": the
      running-stack target, what it proves and what it does not.
      `docs/development/VALIDATION_RUNBOOK.md`, "5. Optional Environment-Dependent Local
      Tests": running it, and that it shares the development stacks' container name and
      ports, so none of them may be up (D15).
      `docs/guidance/repository/compose-stacks.md`, "A stack's configuration lives in
      committed files": the generated stack's committed inputs, and the signing keys the
      one exception (D15).
      Done. `compose-stacks.md` also says where the generated stack's bindings are.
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
      Done. `make check-doc-citations` and `make check-guidance` pass, and
      `change-workflow run pre-commit` fails only its skills check. Every path this
      section changes is inert, so it ran no suite. End-to-end confirmed: none, and
      nothing is owed by validation.

### Implementation review 10's fixes

Made against `d3ce316ad`, after the triage of sections 1–6.

- **10 F1** (6.1, 6.4, 6.5): Compose 2.29.4 is the stated minimum. On stand-in containers
  `up` stopped the authority first on 2.17.0 and 2.29.3, and the meter on 2.29.4 and 5.5.0.
- **10 F2** (4.2): `check` names each withdrawn model the storefront, the registry or the
  meter still offers.
- **10 F3** (3.4, 4.1): `check` names each rendered file that is not what `render` would
  write now. The running services' terms are not compared.
- **10 F4** (5.1, 5.3): the running-stack target applies `seller.changed.toml` and requires
  the stop order of that `up`, a replaced authority container and the new limit.
- **10 F5** (2.2, 2.3, 6.1): the document, the overlay and the quickstart say where a node
  address that carries a key goes.
- **10 F6** (6.1): the quickstart says to keep other hosts out of a host model server's port.
- **10 F7** (3.5): `render` refuses another `project` than the one last rendered.
- **10 F8** (3.1): the pattern's invisible characters are escapes, the same characters.

Verified:

- The tool's suites: 325 passed, 321 unit and 4 library integration. The new cases fail
  against `d3ce316ad` but for F5's loader test, which passes there since only the
  documents lacked it. The stack's static and script tests: 90 passed under
  `COMPOSE_REQUIRED=1`. The whole scripts' suite: 1686 passed, 22 skipped.
- `make test-inference-seller-stack`, system level, by hand on an arm64 macOS host with Docker
  Compose 5.5.0, on the final code: passed, leaving no container or volume. The authority held
  the new limit, and `check` passed again after the change.

  | Where | The meter exited | The authority was told to stop |
  |---|---|---|
  | `up` replaces the authority | `2026-12-16T02:08:23.763001721Z` | `2026-12-16T02:08:23.882469554Z` |
  | `stop` | `2026-12-16T02:08:39.277881672Z` | `2026-12-16T02:08:39.295249505Z` |

  With the dependency cut as the change was brought up, the run failed at "apply a changed
  sales limit". Cut at `render` instead, `check` refused the edited `compose.yml`.
- `change-workflow run pre-commit` failed only as the preamble says.
- End-to-end: none covers the tool, and none is owed (D15).

### Pre-closeout review 17's fixes

Made against `123a3b138`, after the triage of the whole change.

- **17 F1** (3.2, 6.1, 6.3, 6.5): the stop order is promised for `stop`, `down` and an `up`
  that replaces the authority, and the quickstart warns of `docker compose restart`, a
  reboot and a restart of Docker. On stand-in containers under Compose 5.5.0 `restart` ended
  the authority first; the shutdown was read in Docker's source and not run. The unowned
  index row on the meter's settle retry names both causes.
- **17 F2** (1.3): `rpc_url` is refused where it states a user name or password, or a port
  that is no number, naming the secret overlay and not the value. What it cannot recognize
  is in `design.md`, "What implementation settled".
- **17 F3** (6.5): the companion says the proof's inputs are committed documents.
- **17 F4** (1.2): the help of `test-inference-seller` names its library integration tests.
- The project's suites: 329 passed. The three credential cases failed against `123a3b138`;
  the port's case was not run there. The stack's static and script tests: 90 passed under
  `COMPOSE_REQUIRED=1`. The whole scripts' suite: 1686 passed, 22 skipped. `change-workflow
  run pre-commit` fails only as the preamble says.
- End-to-end: none covers the tool, and none is owed (D15). `make test-inference-seller-stack`
  was not run again: of what it runs, the packaged file changed in its comment alone, and the
  tool in this refusal, which its committed `rpc_url` does not meet.

## 7. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
`openspec/README.md#this-repositorys-closeout-parts`, in that guidance's order. Closeout
changes documentation only; a part needing a code edit returns the change to
implementation.

- [x] 7.1 **Comment hygiene.** `change-workflow check change-names
      package-inference-seller`, `change-workflow check task-references
      package-inference-seller`, and `make check-comment-hygiene`.
      Done. All three checks passed. The comments and docstrings the change added were
      read, its tests' included: they describe the current system, and none names a
      change, a review or a migration, or tells how the code came to be.
- [x] 7.2 **Import placement.** Every import sections 1–6 and their review rounds added
      is module-level, or its note records why not: `make check-local-imports
      CHANGE_BASE=<landing branch>`, the branch `change-workflow find --json
      package-inference-seller` gives as `base`.
      Done. `make check-local-imports CHANGE_BASE=fork/feat/chart-inference-domain`
      passed: the checkout has no local branch of the landing branch's name, so the
      check took its remote-tracking ref. The tool's modules and the target's script
      import nothing inside a function.
- [x] 7.3 **Documentation compliance.** Re-check D1–D17 against the placement rules and
      the destinations 7.9 names; the delta and section 6's documents state current
      behaviour and record no decision history. Bring the proposal's "Status" up to date.
      Done. Each of D1–D17 is placed as `design.md`'s promotion record gives it:
      description in `docs/development/` and the companion, the rule in
      `compose-stacks.md`, the obligations in the specification, the seller's steps in
      the quickstart and a developer's in the runbook. The documents were read against
      the tool's source, its Compose file and the target. The specification says less
      than the tool in seven places, which 7.12 lists and corrects. The proposal's
      "Status" is current.
- [x] 7.4 **Narrative compression.** Shorten the notes of sections 1–6 and their review
      rounds to what a later reader needs, keeping 5.4's recorded run.
      Done. Each note keeps its result, its evidence and what it did not show; 5.4's
      recorded run is whole. What implementation settled, and the two inputs the tool
      does not recognize, moved first to `design.md`, "What implementation settled". The
      accounts of the fresh-context checks and the handoffs, which the code and the
      documents hold, were dropped. 4.4's note is corrected: a withdrawn model still on
      sale is reported since review 10.
- [x] 7.5 **Roadmap currency.** In `docs/development/ROADMAP.md`, the inference goal,
      remove the gap row "Becoming a seller requires a repository checkout, hand-written
      configuration, and manual identity generation" and absorb the result into the
      goal's current state. Name the update in the design-promotion record.
      Done. The gap row is removed, and Goal 10's current state says what the tool
      generates, what the seller brings, what the running-stack target requires, and
      what nothing proves: a purchase, an install from PyPI, and a stack on published
      images.
- [x] 7.6 **Campaign index currency.** This change's row in `openspec/changes/README.md`,
      status `in closeout`, its notes current, and the dependency graph; confirm the
      unowned row on the public image repository and its tag form (D11) still holds as
      written, or correct it. Leave `qualify-inference-market`'s `Depends on` to archive
      cleanup. Run `change-workflow check index`. Name the update in the
      design-promotion record.
      Done. The row is `in closeout` with current notes. The unowned row on the image
      repository holds as written: the release handbook gives `<service>-<semver>` for a
      deployment's registry and names no public repository. The graph and every other
      row are unchanged. `change-workflow check index` passed.
- [x] 7.7 **Packaging.** `make check-packaging`, then `make check-architecture-change
      CHANGE=package-inference-seller`; `make check-agent-skills` only if the change
      touched `.agents/`, `.claude/` or `.codex/`.
      Done. `change-workflow run pre-archive package-inference-seller` ran the first
      two: every packaging check passed, and the change owns no architecture row. The
      change touched none of the three directories, so `make check-agent-skills` did not
      run.
- [x] 7.8 **End-to-end pipeline.** Record the latest passing validation's pipeline run
      and its result. No scenario exercises this change: the inference lane's
      `e2e_inference_deal` shows only that the services the tool configures still work.
      Name 5.4's recorded run as the evidence that a generated stack starts, publishes
      and stops in order, and say what has changed since in the code it ran.
      Done. From validation 23 (`reviews/23-validation.md`), passed at `9387cb7f8`, the
      commit closeout began from; the closeout commit differs from it only in
      `openspec/` and `docs/`. Pipeline run 49706123453 (`e2e.yml`) concluded success,
      with logs of the vm, bare-metal, apicredits and inference lanes. Helm's attempt
      `20261216T032726.421206Z` passed, 14 scenarios passed and 2 skipped; the one
      before it had run an earlier tree's images, which the owner removed. `ci` was not
      required, and the owner waived the local kind while the change runs on macOS (log
      seq 20). No scenario exercises this change, and no section owed validation an
      observation.

      That a generated stack starts, publishes and stops in order rests on `make
      test-inference-seller-stack`, run by hand on an arm64 macOS host: 5.4's two runs,
      and the run recorded under "Implementation review 10's fixes", which also applies
      a change. No run was made at `9387cb7f8`. Since the last one the packaged
      `compose.yml` changed in its comment, the tool in its refusal of an `rpc_url` the
      committed document does not meet, and a Makefile in its help.
- [x] 7.9 **Promotion.** Confirm section 6's documents and the row 1.2 wrote in
      `docs/guidance/repository/published-packages.md`, and write the rest:
      `docs/development/ARCHITECTURE.md`, "Deployment topology", the generated stack
      among the deployment shapes (D4); the delta merged into
      `openspec/specs/deployment-state/spec.md` by the archive (D2, D4, D5, D7–D13,
      D15), whose "Evidence" section, which the delta does not reach, gains the tool's
      suites, the static tests and the running-stack target. No capability is new, so
      `openspec/specs/README.md` needs no row. Complete `design.md`'s "Design promotion
      record" with each of D1–D17 and its location, D16 and D17 having none. `make
      check-spec-index CHANGE=package-inference-seller`.
      Done. Section 6's documents and the published-packages row stand as written.
      `ARCHITECTURE.md`, "Deployment topology", gains the generated stack. The promotion
      record is complete. `make check-spec-index` and `make check-capability-index`
      passed. The delta and the "Evidence" entries are 7.12's.
- [x] 7.10 **Guidance placement.** `make check-guidance`. The guidance this change writes
      is `compose-stacks.md`'s amended rule and the published-packages row; confirm both
      are this repository's, and that the rule needs no exception row in `AGENTS.md`
      (D15).
      Done. `make check-guidance` and `change-workflow check guidance` passed. Both are
      this repository's: the rule is about its own stacks and Makefiles and spans its
      lanes and the tool's target, and the row is its own table's. The rule admits the
      generated signing keys itself, so `AGENTS.md` needs no row.
- [x] 7.11 **Documentation citations.** `make check-doc-citations
      CHANGE=package-inference-seller`, then `change-workflow openspec validate
      package-inference-seller --strict`.
      Done. Both passed. `change-workflow run pre-commit` fails its skills check alone:
      `.codex/skills/` has no link to the `engineering-guidance-intake` skill, an
      unowned row of `openspec/changes/README.md`, and no path closeout may write.
- [x] 7.12 **Archival.** `change-workflow openspec archive package-inference-seller -y`,
      merging the `deployment-state` delta; then read the merged specification against
      the shipped tool, stack and target.
      Done. Archived on 2026-12-15 as
      `openspec/changes/archive/2026-12-15-package-inference-seller/`. The merge added
      the four requirements and replaced "A stack's configuration lives in committed
      files", each once and as the delta states it, and changed nothing else. Corrected
      in the permanent specification, where the delta says less than what shipped: two
      models sharing a served name or a route identity are refused; the registry's
      address is held to `https` as the public ones are; creating a seller reads a
      registry over plain HTTP only where the seller allows it; the oldest Compose
      supported is 2.29.4; a changed file replaces its service's container once `render`
      has run again, and that holds for the storefront's environment file, which is not
      mounted; `check` reports a paused storefront or listing; and it refuses any
      address that is not globally reachable. The "Evidence" section gains the tool's
      suites, the static tests and the running-stack target. The index links to the
      archived directory.

### Closeout review 25's fixes

Made against `e4f1e869d`, in documents alone, so no suite ran.

- **25 F1** (7.5, 7.6): `qualify-inference-market`'s proposal, its index row and its roadmap
  gap name the two proofs D15 leaves to it: a purchase from a generated stack, and the
  charge of a request in flight as the stack stops.
- **25 F2** (7.4–7.6): two unowned index rows: the quickstart not yet followed as written,
  from 6.1, and the buyer's steps for inference, a handoff of 6.6 that 7.4 had dropped. The
  roadmap names the Linux host among what nothing proves.
- **25 F3** (7.9, 7.12): the specification limits two refusals to what `render` recognizes,
  and the companion states both limits.
