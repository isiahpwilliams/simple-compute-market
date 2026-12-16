---
tags: [repository, configuration, deployment]
---

# Compose stacks

How this repository's Compose stacks — each end-to-end lane's, the full local
stack, and the generated inference seller's — are configured, as instances of
[`configuration.md`](../engineering/configuration.md). Which stacks there are, which
overlay binds what, and how the provisioning mode is chosen is
[`DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack composition"](../../development/DEPLOYMENT_AND_CONFIG.md#per-domain-stack-composition).

## A stack's configuration lives in committed files

**A stack's configuration lives in committed files**
([`configuration.md`](../engineering/configuration.md#a-stacks-configuration-lives-in-committed-files)):
each end-to-end lane, the full local stack, and the stack the inference seller's tool
generates for its proof. In the first two the Makefiles choose the Compose
files, a profile, and the provisioning mode, and the committed files are the overlays,
profiles, and secret overlays `DEPLOYMENT_AND_CONFIG.md` lists.

The stack `make test-inference-seller-stack` runs is generated, by the tool an inference
seller installs, and only its inputs are committed: the document, the changed document
applied over it, the Compose override and the secret overlay in
`dev-env/inference-seller/`, and, beside them, the configuration of the buyer that buys
from it. Every value it reads is in one of them or rendered by the tool from one. The
signing keys the tool creates for each run are the one exception, since creating them is
part of what the run proves.

Each base file — the domain files and `compose.bare-metal.yml` — composes topology
only: images, ports, volumes, health checks, the database paths, `REDIS_URL`, a
callback URL naming a service, and the container paths of definition documents.
It binds no identity, configuration file or secret and gives none a fallback, so a
service brought up without an overlay refuses to start for want of its
credential or document, rather than Compose refusing at parse time. Every
development binding lives in a root-level overlay layered with `-f`, stated
literally and relative to the repository root, the project directory of every
`-f` file. The generated seller stack is layered with no `-f`: the tool renders its bindings,
and what only the development chain needs is in its committed Compose override. Compose
loads both from the generated directory, so their paths are relative to that directory.

## A lane target names only its files, its project, and its mode

Each end-to-end lane's target in `e2e-tests/Makefile` (`test-e2e-vm`,
`test-e2e-bare-metal`, `test-e2e-apicredits`, `test-e2e-inference`) names only its compose project and
Compose files, the run's provisioning mode and, in release-image mode, a release
candidate's image suffix
([`TESTING.md`, "Release-image mode"](../../development/TESTING.md#release-image-mode)):
every value its stack reads is in a committed overlay, registry or site profile, or
secret overlay, and the runner takes the lane's committed profiles
(`RUNNER_PROFILES`). Its `-down` and `-logs` targets name the same.

## No fallback

Stack files carry public URLs, canonical principals, explicit Resource Pool
offering modes, and exact selected-site bindings. Signer, API-admin,
provisioning SSH, payment account, and buyer credentials are independent
service-scoped file references with no committed fallback. Missing identity,
inventory, pool declaration, site authority, or credential blocks startup or
scenario preflight; it never selects a test signer, default site, payload-
guessed domain, direct executor, or provider simulator.
