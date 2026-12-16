## Why

Becoming an inference seller means cloning the repository, building images, and writing
the configuration of three services by hand. Those configurations repeat each other: the
authority's public key is stated in three places and each model in three files, with
prices in a token's base units. One mismatch leaves a stack that starts and sells
nothing, and a stack assembled by hand drifts as soon as the versions it pins move.

Supply is the side of a marketplace that has to be solved first, and the people with
spare GPUs are comparing this against running a model server and keeping it. This change
makes the seller path one file to fill in and three commands. It is deliberately thin: a
configuration generator and a Compose file, not a wizard.

## What Changes

- **`arkhai-inference-seller`**, a distribution with the command `arkhai-inference`:
  - `init <directory> --registry <url>` creates a seller's directory: a signing key for
    each service, a commented `seller.toml`, and the registry's pin, read from its signed
    descriptor.
  - `render` writes the stack from `seller.toml`: each service's configuration, the
    route-definitions document, the storefront's offers, a Compose file and its `.env`.
    It validates first, and writes nothing where anything is wrong.
  - `check` reports whether the stack is selling: the public addresses, the storefront's
    status, each model's listing at the registry, and the models the meter serves. It says
    what this host cannot see.
- **The generated stack**: the authority, the metering service and the storefront, from
  release images. The seller brings the model server, the wallet and the ingress.
- **Documentation.** An inference seller quickstart beside the existing ones; the vLLM
  cookbook, which sells API credits, gains a pointer to it.
- **Distribution.** Installed with `uv tool install`, the Compose file inside the wheel.

## Capabilities

### Modified Capabilities

- `deployment-state`: the generated Compose stack is a supported deployment shape with
  its own configuration contract, and the rule that a stack's configuration is committed
  admits a stack the tool generates from committed input.

## Non-Goals

- No GPU, driver, or VRAM detection, no model-length sizing, and no model download.
- No TLS or reverse-proxy automation.
- No price suggestion from registry data.
- No chart work. A Kubernetes seller installs the umbrella chart's inference aliases;
  this tool generates Compose only.
- No Arkhai-hosted registry deployment; the seller names the registry.
- No proof that the stack is reachable from other networks: no host can prove it of
  itself.
- No purchase from a generated stack, which is `qualify-inference-market`'s.
- No change to the authority, the metering service or the storefront.

The first three are deferred until three outside sellers report where they got stuck,
because until then they are guesses.

## Dependencies and Related Changes

- `compose-inference-domain-stack`, `inventory-api-family-routes`,
  `meter-inference-usage` and `chart-inference-domain`, whose services, routes, metering
  and configuration forms it generates for, are archived.
- The maintainers' design review of 2026-11-11 rescoped this change: it keeps the Compose
  generation and drops the gateway, which `meter-inference-usage` removed. A model is
  added by registering a route and stating a configured offer, and no model's address
  goes in the storefront's configuration.
- `qualify-inference-market` depends on this change. It can write a `seller.toml` per
  seller and run `render` unattended.
- `settle-inference-through-arkhai-payments` is not merged here. When the storefront
  composes a second mechanism, its settings are a section of `seller.toml` beside
  `[alkahest]` (D2).
- The public image repository and its tag form are recorded nowhere, so the tool has no
  default for them (D11). That is an unowned row in `openspec/changes/README.md`.

## Impact

- New: the `domains/inference/seller/` distribution and
  `docs/inference-seller-quickstart.md`.
- Touched: `domains/inference/Makefile`, `domains/Makefile`, the root `Makefile`,
  `manifests/release-components.json` and the published-packages table;
  `docs/cookbooks/vllm-apicredits-seller.md` and `README.md` (pointers).
- For the running-stack target: `dev-env/inference-seller/`, a registry profile, the
  overlay `compose.inference-seller.yml`, and a script with its tests under `scripts/`.
- Wire: none. Database: none. Deployment: one new supported shape.
- Compatibility: none owed. The latest release tag, `marketplace-v0.4.0`, carries no
  inference domain.
- Installation: from PyPI once a release publishes the wheel; before that, from a
  checkout's wheelhouse with `--find-links`.

## Permanent documentation impact

- [x] Existing subsystem specification — `deployment-state` and its companion.
- [x] `docs/development/ARCHITECTURE.md` — "Deployment topology": the generated seller
      stack among the deployment shapes.
- [x] `docs/development/DEPLOYMENT_AND_CONFIG.md` — the generated stack's files and
      configuration.
- [x] `docs/development/TESTING.md` and `docs/development/VALIDATION_RUNBOOK.md` — the
      running-stack target, and how to run it.
- [x] `docs/guidance/repository/published-packages.md` — the distribution's row.
- [x] `docs/guidance/repository/compose-stacks.md` — the generated stack's committed
      inputs.
- [x] `docs/development/ROADMAP.md` — the gap this change closes.
- [x] `docs/inference-seller-quickstart.md` — the seller's steps.

### Knowledge to promote

- D1: the tool as a distribution of its own, importing no service —
  `docs/guidance/repository/published-packages.md`;
  `openspec/specs/deployment-state/architecture.md`.
- D2: one document rendered into every service's configuration —
  `openspec/specs/deployment-state/spec.md` and its companion;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`.
- D3: the commands — `docs/development/DEPLOYMENT_AND_CONFIG.md`; the quickstart.
- D4: the stack's services, its stop order and period, its project name, its replacement
  on a changed file and its ports — `openspec/specs/deployment-state/spec.md`;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`; `docs/development/ARCHITECTURE.md`,
  "Deployment topology".
- D5: the seller brings the model server — `openspec/specs/deployment-state/spec.md`; the
  quickstart.
- D6: the files each service reads — `docs/development/DEPLOYMENT_AND_CONFIG.md`.
- D7: a key per service in a closed directory, the storefront its own administrator —
  `openspec/specs/deployment-state/spec.md` and its companion; the quickstart.
- D8: the wallet is the seller's — `openspec/specs/deployment-state/spec.md`; the
  quickstart.
- D9: the registry's pin, trusted on first use —
  `openspec/specs/deployment-state/spec.md`; the quickstart.
- D10: prices in whole tokens, converted exactly, and the cached prompt rate —
  `openspec/specs/deployment-state/spec.md` and its companion; the quickstart.
- D11: the images the seller names, and the tool upgraded with its release —
  `openspec/specs/deployment-state/spec.md`;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`; the quickstart.
- D12: what `check` proves and what it cannot, and the refusal of plain HTTP —
  `openspec/specs/deployment-state/spec.md` and its companion; the quickstart.
- D13: a model is withdrawn, never dropped, and how a change is applied —
  `openspec/specs/deployment-state/spec.md`; the quickstart.
- D14: the pointer to the umbrella chart for Kubernetes sellers —
  `docs/inference-seller-quickstart.md`.
- D15: the running-stack target and its committed inputs —
  `openspec/specs/deployment-state/spec.md`;
  `docs/guidance/repository/compose-stacks.md`; `docs/development/TESTING.md`;
  `docs/development/VALIDATION_RUNBOOK.md`.
- D16: no permanent destination — it names where the other decisions go, and what
  compatibility is owed is change history.
- D17: no permanent destination — the implementation cadence is change history.

## New paths

The paths this change creates:

- `domains/inference/seller/`
- `docs/inference-seller-quickstart.md`
- `dev-env/inference-seller/`
- `dev-env/registry/config-inference-seller.env`
- `compose.inference-seller.yml`

## Status

Implemented, reviewed and validated. Validation 23 passed at `9387cb7f8`, and the
running-stack target's recorded runs are in `tasks.md` 5.4 and after the first
implementation review's fixes. `design.md`, "Design promotion record", says where each
decision is kept.
