# Design — the inference domain deploys from the umbrella chart

## Context

The umbrella chart (`helm/Chart.yaml`) deploys the API-credits domain from one
storefront chart and one authority chart for the api family
(`helm/charts/api-family-storefront`, `helm/charts/api-family-authority`), each
instantiated per domain under an alias. The inference domain runs only under Compose
(`domains/inference/compose.yml`), and none of its images is a release component
(`manifests/release-components.json` declares seven images).

Two of its three services fit the family charts:

- The inference authority reads its profile from `CONFIG_DIRECTORY` and
  `ACTIVE_PROFILES`, its credential from the file `site_signing_key_file` names, and its
  routes from the document `route_definitions_path` names
  (`domains/inference/service/src/inference_service/settings.toml`), the keys the
  authority chart derives. It refuses to start without a credential and a trusted
  principal. It migrates with `inference-service-migrate`.
- The inference storefront reads `storefront.json` and its secret overlay as the
  API-credit storefront does, and migrates with `inference-storefront-migrate`. It
  settles through Alkahest alone, so it composes no payments client and its CLI has no
  `check-payments`.

Both family charts render with the inference images, commands, ports and a route given
as values, with no template changed.

The metering service (`domains/inference/meter-service`) fits neither chart:

- It keeps no state: no database and no migration. Each request's reserve and settle is
  made at the authority, so several replicas are safe.
- It reads profile files as the authorities do, and refuses any unknown key. Its
  `routes` are a list, each entry naming the route, its model server, and optionally a
  file holding that model server's credential (`inference_meter_service/config.py`).
- Its port opens at once, but `/health` answers `503` until it has read its routes from
  the authority, which it retries every five seconds. A configuration its routes refuse
  is not retried, and it never becomes ready (`inference_meter_service/main.py`).
- At shutdown it finishes the requests it is serving and their settles. A meter killed
  before that loses those settles, and their holds lapse uncharged. It ends each request
  early enough that the request's settle falls within the authority's hold,
  `metering.hold_seconds`, 600 by default (`inference_meter_service/meter.py`).

The deal scenario, `e2e_inference_deal`, reads the inference lane's configuration: two
routes, of which the meter serves the first, and the lane's rates and offers
(`domains/inference/routes.inference.lane.yaml`). It also reads the compute and
API-credits registries, which release 1 already runs. It takes the meter's address from a
setting, so no Service needs a fixed name.

The maintainers require a chart before launch; SCM takes no position on ingress and names
no gateway product.

The design was settled by the orchestrating session's answer under the owner's standing
delegation, which accepted every decision as recommended.

## Decisions

### D1 — The inventory stays in the authority

One authority deployment holds the domain's routes, which are its inventory, as
`inventory-api-family-routes`' D1 settled. No inventory service or chart is added.

The maintainers' chart list names "the inference storefront, authority and inventory, and
the metering service". This design reads the inventory as part of the authority. Whether
they meant a separate deployment is unanswered, and is recorded under "Open Questions".

Rejected: a separate inventory chart, since no such service exists to deploy; and waiting
for the maintainers' answer, which would hold the chart the launch requires on a question
an earlier decision already answers for this repository.

### D2 — The storefront and authority are aliases of the family charts

`inference-storefront` and `inference-authority` alias the family charts, set by values
alone and off by default. Their templates do not change. The storefront alias leaves
`commands.checkPayments` unset, so no payments-check pod renders.

Rejected: inference-specific charts, which would duplicate the family templates.

### D3 — An inference registry alias

`inference-registry` aliases the registry chart, off by default, as
`api-credits-registry` does. It selects the image's inference filter specification and
sets `config.rfqsEnabled: false`: the chart's default is on, and the registry refuses to
start with RFQs enabled over a schema that cannot derive them, as inference's cannot.

The registry chart's smoke test reads a profile of its own, over the release's: the
instance's Service and the identity it signs as. The release's shared profile names the
compute registry alone, so without it an alias's test would check that one.

A seller publishing to another party's registry leaves it off. It deploys no hosted
registry, so that non-goal stands.

Rejected: declaring it only for the local release, since an alias is declared in the
umbrella's `Chart.yaml`; and reusing the compute registry, which serves another schema.

### D4 — The meter has its own chart

`inference-meter` is a subchart of its own: a Deployment, a ClusterIP Service, a ConfigMap
and a Helm test of the Service's `/health`. It has no init container, no volume claim, and
the default rolling update, with `replicaCount` 1 by default. The pod sets
`enableServiceLinks: false`, since the meter's loader reads an `INFERENCE_METER_` override
layer.

The Helm test reads more where `tests.servedModels` names served models: it then reads
`/v1/models` too and fails naming one the meter does not list. The meter skips a
configured route the authority does not register, so `/health` alone passes on a mistyped
route identity. The test is opt-in because an operator adds the meter's entry before
enabling the route; the local release names its one model, and validation runs the test
against it.

`config` passes through untyped into the mounted profile, as JSON syntax with null keys
removed, and the meter validates it at startup. The chart mounts the meter's signing
credential from the Secret `identity.credentialSecret` names and derives
`authority.identity_credential_file`. The values schema refuses under `config`, in any
spelling, what the chart derives — `routes` and `authority.identity_credential_file` — and
`time.control_token`, which is a secret. The derived path is written into the `authority`
section under whatever spelling `config` gives it, since the meter lower-cases its keys,
and a `config` stating that section in two spellings is refused. Rendering is refused,
naming the value, for an enabled meter with no credential Secret or no routes. A change to
the rendered configuration changes the checksum the Deployment carries.

Rejected: switches in the family authority chart for its migration, database and
`Recreate` strategy, all of which the meter lacks; and a family-wide meter chart, since
inference alone has a meter. A second domain with a meter would reopen the latter.

### D5 — The meter's routes are a map

`routes` maps each route's identity to the rest of its entry. An entry may name a Secret
key holding its model server's credential:

```yaml
inference-meter:
  enabled: true
  identity:
    credentialSecret: {name: inference-meter-identity, key: credential}
  config:
    authority:
      service_url: http://seller-inference-authority:8086
      principals:
        - {scheme: ed25519, identifier: "<the authority's public key>"}
  routes:
    stub-instruct-quota:
      upstream_base_url: http://model-server:8000/v1
      continuous_usage: true
      credentialSecret: {name: model-server-key, key: api-key}
```

It renders the list the meter reads:

```json
{
  "routes": [
    {
      "route_id": "stub-instruct-quota",
      "upstream_base_url": "http://model-server:8000/v1",
      "continuous_usage": true,
      "upstream_credential_file": "/run/secrets/arkhai/inference-meter/upstream/<hash>"
    }
  ]
}
```

- The chart mounts each named credential and derives its path. The file is named by a hash
  of the route's identity, which need not be a valid file name.
- An entry stating `route_id` or `upstream_credential_file`, in any spelling, is refused.
  Every other key passes through, so a new route setting needs no chart change.
- A `credentialSecret` missing its `name` or `key`, or stating either empty, is refused
  naming the route. Read as naming none, it would send the model server unauthenticated
  requests, which nothing reports before a buyer's request fails.
- An overlay changes one route by stating that route alone, and removes one by setting it
  to `null`. The meter then stops serving it; the authority's registration is unchanged.

Its callers are a seller's release values and the local release's. Each states what it
needs through this map alone.

Rejected: the meter's list passed through beside separate mounts, since Helm replaces a
list whole, and a path stated beside its mount can disagree with it.

### D6 — The meter's probes

Startup and liveness check that the port accepts a connection; readiness reads `/health`.
Opening the port depends on nothing outside the process, so the meter starts and stays up
while its authority is unreachable, and receives no traffic until its routes are read. A
meter whose routes are refused stays not ready, which a restart would not cure.

`deployment-state`'s requirement on dependencies asks every service to report an
unreachable one as degraded while its health check answers, which the meter's one health
route does not do. The delta admits the meter's form beside it: a service that can serve
nothing without the dependency reports itself not ready while its process stays up.

A process that accepts connections but no longer answers is not restarted. Evidence of
such a hang would reopen this in favour of a liveness route in the meter.

`deployment.md`, "A deployment does not wait on a service's dependencies", has a service
that can do no meaningful work without a dependency exit when it is unreachable. The meter
stays up instead, as the `inference` specification requires, and is declared an exception,
of kind `overrides`, in `openspec/specs/inference/exceptions.md`. Staying up keeps the
cause readable at `/health`; the meter is ready within seconds of the authority answering,
where restart back-off can add minutes; and until its routes are read, readiness keeps
buyers' requests from it. The exception records specified behaviour and changes none. The orchestrating session
settled it under the owner's standing delegation, as it did the rest of the design.

Rejected: a meter that exits, which changes the service and contradicts both the
`inference` specification and `deployment-state`'s rule that no service refuses to start
because a dependency is unreachable; and proposing an amendment to the shared rule, which
is decided where that guidance is shared and would leave the exception owed meanwhile.

Rejected: `/health` for every probe, as the family charts have it, which restarts the
meter for its authority's outage; and a new liveness route now, which changes the service
and adds a public path for a failure not seen.

### D7 — The meter's shutdown

Two chart values give a stopping pod time to finish:

- `drainSeconds`, 10 by default, is how long a `preStop` hook waits before the meter is
  told to stop. The meter's server closes its port as soon as it is told, while Kubernetes
  takes the pod out of the Service in parallel, so without the wait a rollout refuses some
  buyers' connections.
- `terminationGracePeriodSeconds` is 660 by default: the authority's default hold of 600,
  the drain, and 50 seconds for what precedes the hold, reading the request's body and
  verifying its key. A body still uploading after that can be cut off, before anything is
  held for it.

Every reserved request and its settle end within the hold, so a replaced pod finishes what
it was serving, and it leaves as soon as it has. An operator who raises
`metering.hold_seconds` raises the grace period by as much, as the operator handbook
states.

**The settle is promised only while the authority answers.** The meter gives up a settle
whose connection is refused after about two seconds (three attempts, a second apart), and
the authority restarts with `Recreate`, so each settle falling in its restart is lost and
the hold lapses uncharged. A release upgrade restarts it, and so does editing a route in
its values. `replicaCount` therefore accepts 0, so an operator can drain the meter first:
set it to 0 in a release that changes nothing else, wait for the meter's pods to finish,
then make the change that restarts the authority and restore the count. The operator
handbook gives the procedure for any authority restart, with its cost: buyers are refused
while the meter is drained, for up to its grace period, against a few requests served
uncharged. The meter's short settle retry is recorded as an unowned row in
`openspec/changes/README.md`.

Rejected: Kubernetes' 30 seconds, which cuts long streams and loses their settles; the
hold alone, which leaves no margin; deriving the value, since a subchart cannot read
another alias's values; longer settle retries in the release's values, which shorten the
longest generation and still promise nothing where an image pull outlasts them; and a
meter that retries until the hold lapses, which changes the service and needs a change of
its own.

### D8 — Exposure is the operator's

Every inference Service is ClusterIP by default, and no chart renders an Ingress. Buyers
reach the storefront and the meter through whatever the operator supplies, and a route's
`endpoint.base_url` states the meter's public address. The authority stays internal. The
operator handbook states what an ingress owes the meter, such as not buffering a stream,
and names no product.

Rejected: an optional Ingress template, which takes the position SCM declines to take.

### D9 — Release 1 runs the domain, release 2 does not

The local release runs the inference registry, authority, storefront, meter and model stub
beside the API-credits domain. Release 2's values switch each of them off. It differs from
the API-credits domain in four ways:

- **Payments.** There is no payments rehearsal, since the storefront settles through
  Alkahest alone. The specification's two requirements on payments are scoped to
  storefronts that compose Arkhai payments.
- **Routes and offers.** They are the lane's, with the meter serving the first route only.
  A render test holds them equal to the lane's files but for addresses.
- **The seller's account.** It is development account 7, not the Compose stack's account
  0: in the Helm release, account 0 signs for provisioning, and the Alkahest scenarios
  send transactions from it, so sharing it would race on nonces.
- **Time.** The release runs on wall time, so the scenario's one stage needing injected
  time is a blocked skip there. The Compose lane proves it. `lane_time` names the inference
  storefront and registry as wall-time parties.

The release gains five pods. `helm/validation-capacity.toml` records no figure yet, so
validation's capacity preflight warns rather than judges.

Rejected: a third release for inference, which needs its own tooling and secrets.

### D10 — A local-only model stub chart

`inference-model-stub` runs `e2e-tests/model-stub` behind its own Service, off by default
and enabled only by the local release. Its image is never published.

The stub reads its two settings only from its environment, so the chart supplies them
through `envFrom`, as `api-credits-sample-app` does. That does not meet "Configuration
travels through mounted files"
(`docs/guidance/repository/helm-charts.md`). It is deferred work, recorded there beside the
sample app's shortfall and as an unowned row in `openspec/changes/README.md`.

Rejected: teaching the stub to read a file first, work on a test tool
`strengthen-inference-end-to-end` will change; and a real model server, a non-goal.

### D11 — Render tests, loader checks and the deal

- Render tests assert the meter's configuration, probes, drain and grace period, the
  absence of any init container or volume claim, every refusal, in another spelling too,
  and each derived path together with its mount, both present or both absent. The grace
  period's is held above the hold the authority's `settings.toml` states by more than the
  drain, so a change to either default fails it. Others assert the aliases, and that the defaults
  render nothing of the domain.
- Each service's own loader reads its rendered configuration: the authority's profile and
  route document, the storefront's `storefront.json` with its startup refusal, and the
  meter's profile. Validation's loader environments gain the three.
- An integration test in the meter's suite proves that a stopped meter finishes and
  settles. It runs the meter under `uvicorn`, as its image does, against the in-process
  authority, stops it as `SIGTERM` does while a stream is in flight, then releases the rest
  of the stream: the client receives all of it, the server stops only after the settle,
  and the key's balance shows the charge. A second case stops the meter while it reads a
  departed client's stream to its end, which only the meter's own wait for its work
  covers. It adds tests, and no change, to the service.
  The render tests prove only that the pod is given the time.
- `e2e_inference_deal` joins the scenarios validation runs against release 1, and each
  registry's smoke test and the meter's Helm test join the check pods it runs after them.

Rejected: render tests alone, which show neither that a service accepts its configuration
nor that a deal completes; and deleting the meter's pod during a stream in Helm
validation, a timed step whose service half the integration test proves.

### D12 — The inference images are release images

`inference-service`, `inference-storefront` and `inference-meter` join
`manifests/release-components.json`, making ten. Each build writes its revision tag and
passes `WHEELHOUSE_DIGEST`, and each final stage carries the digest's label, which the
meter's alone does today. The inference lane runs a release candidate's images as the
other lanes do. The model stub is not a release image.

This takes the inference service's and storefront's part of the unowned index row on
images that record no wheelhouse digest. The row keeps the images that are not release
images, the model stub's among them, since no release candidate's load reads their label.

Rejected: deferring it, which publishes a chart naming images no release provides.

### D13 — No compatibility path is owed

The latest release tag, `marketplace-v0.4.0`, carries no inference service, no gateway and
no api-family chart, so nothing deployed is migrated. Every component added is off by default,
so an existing release renders as before but for its registry's smoke test, which gains a
profile of its own. The umbrella chart takes a minor version, 0.10.0,
and each new subchart starts at 0.1.0.

Rejected: an upgrade from the gateway, which no release carried.

### D14 — Specifications and documents

`deployment-state` changes as the delta gives it, and `proposal.md` names each decision's
permanent destination. The release-image count, the charts and the local release are
described where the API-credits domain's are.

Rejected: changing the specification alone, which would leave documents stating that
inference runs only under Compose.

### D15 — Implementation cadence

One round, two sessions, reviewed together:

1. The charts: the three aliases, the meter's chart with its values, schema, render tests
   and loader checks, the loader environments, the meter's shutdown test, and the release
   images' declaration and builds (D2–D8, D11's render and loader checks and shutdown test,
   D12, D13).
2. The local release: `helm/local-values.yaml` and release 2's overlay, the model stub's
   chart, the local Secrets, the Helm scenario and its settings, and the documents (D9,
   D10, D11's deal, D14).

Rejected: a round each, which costs another review cycle for a chart the second session
exercises; and one session, which is too much for one context.

## What implementation settled

- **One credentials volume.** The meter's signing credential and each route's share one
  projected volume at `/run/secrets/arkhai/inference-meter`. With two, one would mount
  inside the other's read-only Secret volume, where the container runtime cannot make the
  directory.
- **Joined keys are refused.** The meter's loader reads `time.control_token` or
  `time__control_token`, stated as one key, as the nested setting, so the schema refuses
  the two nested settings in that form too.
- **The meter's Helm test runs in the meter's image**, whose Python reads the listing.
  The umbrella names no default credential Secret for the meter, so a release naming none
  is refused rather than left waiting on a Secret nobody made.
- **The count is restored in a release of its own**, once the authority is ready.
  Restored in the release that changes the authority, a new meter could read its routes
  from the authority about to stop, and serve through its restart.
- **The inference Compose file names its release images with `IMAGE_SUFFIX`**, which
  release-image mode requires of a declared image.
- **The registry aliases' smoke tests** read the shared profile's registry, the compute
  one, before each instance had a profile of its own; the API-credits alias had this
  since before this change. An unset scheme reads as `eip191`, as the end-to-end README
  documents.

## Open Questions

- Whether the maintainers' "authority and inventory" means an inventory deployed apart
  from the authority. It is revisited if they answer that it does. That answer reopens
  `inventory-api-family-routes`' D1, and a separate service would take a chart of its own
  in a change of its own.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 | `openspec/specs/deployment-state/architecture.md#independently-operated-topology` |
| D2 | `openspec/specs/deployment-state/spec.md`, "An api-family domain deploys from the umbrella chart" and "Service-owned migration history" (archive); `docs/development/ARCHITECTURE.md#deployment-topology`; `docs/development/DEPLOYMENT_AND_CONFIG.md#kubernetes-configmap-and-secret-mounting` and `#storefront-agents-pass-through-configuration`; `docs/guidance/repository/migrations-at-startup.md`, its table of commands; `docs/operator-handbook.md#route-definitions`; `openspec/specs/marketplace-identity/configuration.md#signed-request-admission-settings`; `openspec/specs/storefront-publication/configuration.md#the-settlement-servicing-interval` |
| D3 | `openspec/specs/deployment-state/spec.md`, "Schema-isolated registry composition" (archive); `docs/development/DEPLOYMENT_AND_CONFIG.md#kubernetes-configmap-and-secret-mounting`; `openspec/specs/registry-discovery/configuration.md`, its paragraph on the umbrella's registry aliases; `openspec/specs/buyer-compute-rfqs/configuration.md` |
| D4 | `openspec/specs/deployment-state/spec.md`, "The inference meter deploys as a stateless service" (archive); `openspec/specs/deployment-state/architecture.md#independently-operated-topology`; `docs/development/ARCHITECTURE.md#deployment-topology`; `docs/development/DEPLOYMENT_AND_CONFIG.md#kubernetes-configmap-and-secret-mounting` |
| D5 | `openspec/specs/deployment-state/spec.md`, "The inference meter deploys as a stateless service" (archive); `docs/development/DEPLOYMENT_AND_CONFIG.md#kubernetes-configmap-and-secret-mounting`; `docs/operator-handbook.md#install-the-meter-under-helm` |
| D6 | `openspec/specs/deployment-state/spec.md`, "A deployment does not wait on a service's dependencies" (archive); `docs/guidance/repository/helm-charts.md#a-deployment-does-not-wait-on-a-services-dependencies`; `openspec/specs/inference/exceptions.md#exceptions-to-shared-guidance` |
| D7 | `openspec/specs/deployment-state/spec.md`, "The inference meter deploys as a stateless service" (archive); `openspec/specs/deployment-state/architecture.md#independently-operated-topology`; `docs/operator-handbook.md#stopping-and-draining-the-meter`; the short settle retry, an unowned row of `openspec/changes/README.md` |
| D8 | `openspec/specs/deployment-state/spec.md`, "The inference meter deploys as a stateless service" and "An api-family domain deploys from the umbrella chart" (archive); `docs/operator-handbook.md#install-the-meter-under-helm` |
| D9 | `openspec/specs/deployment-state/spec.md`, "The local release rehearses a deployment's payments interface", "A storefront checks its payments access from its own container", "Committed configuration outside the lanes never injects time" and the scenario "The local release completes an inference deal" (archive); `docs/development/DEPLOYMENT_AND_CONFIG.md#release-topology`; `docs/guidance/repository/local-clusters.md` |
| D10 | `docs/development/DEPLOYMENT_AND_CONFIG.md#release-topology` and `#current-limits`; `docs/guidance/repository/helm-charts.md#configuration-travels-through-mounted-files`; an unowned row of `openspec/changes/README.md` |
| D11 | `docs/guidance/repository/chart-render-tests.md#where-they-live-and-how-they-run`; `docs/development/TESTING.md#4-system-integration-tests-end-to-end`; `docs/development/VALIDATION_RUNBOOK.md#5-optional-environment-dependent-local-tests` and `#20-kubernetes-app-bootstrap-in-mock-mode`; `openspec/specs/deployment-state/spec.md#evidence` |
| D12 | `openspec/specs/deployment-state/spec.md`, the published-image clauses of the requirements D2 and D4 name (archive); `docs/guidance/repository/published-packages.md#what-a-release-comprises`; `docs/release-handbook.md#running-the-lanes-on-a-release-candidates-images` |
| D13 | None: what compatibility this change owed is change history |
| D14 | None: it names where the other decisions are recorded |
| D15 | None: the implementation cadence is change history |
| What implementation settled | `openspec/specs/deployment-state/spec.md`, the joined keys refused and the registry smoke test's own profile, corrected after the archive; the charts, their schemas and their tests, which hold the other choices; the operator handbook's draining procedure, which restores the count in a release of its own |

Roadmap: `docs/development/ROADMAP.md#goal-10--sell-metered-inference-as-its-own-market-domain`
loses its gap row for the inference domain's Helm deployment, the result absorbed into
the goal's current state, and its note on a hosted inference registry names the alias.

Change index: this change's row in Goal 10's campaign, `in closeout`, its notes current
and its link the archived directory; the campaign's dependency graph unchanged, its
dependent `package-inference-seller` released at archive cleanup; one unowned row added,
the model stub's settings (D10).
