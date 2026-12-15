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

`config` passes through untyped into the mounted profile, as JSON syntax with null keys
removed, and the meter validates it at startup. The chart mounts the meter's signing
credential from the Secret `identity.credentialSecret` names and derives
`authority.identity_credential_file`. The values schema refuses under `config`, in any
spelling, what the chart derives — `routes` and `authority.identity_credential_file` — and
`time.control_token`, which is a secret. Rendering is refused, naming the value, for an
enabled meter with no credential Secret or no routes. A change to the rendered
configuration changes the checksum the Deployment carries.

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
- An entry stating `route_id` or `upstream_credential_file` is refused. Every other key
  passes through, so a new route setting needs no chart change.
- An overlay changes one route by stating that route alone, and removes one by setting it
  to `null`. The meter then stops serving it; the authority's registration is unchanged.

Its callers are a seller's release values, the local release's, and the values
`package-inference-seller` will generate, which name its model server's Service. Each
states what it needs through this map alone.

Rejected: the meter's list passed through beside separate mounts, since Helm replaces a
list whole, and a path stated beside its mount can disagree with it.

### D6 — The meter's probes

Startup and liveness check that the port accepts a connection; readiness reads `/health`.
Opening the port depends on nothing outside the process, so the meter starts and stays up
while its authority is unreachable, and receives no traffic until its routes are read. A
meter whose routes are refused stays not ready, which a restart would not cure.

A process that accepts connections but no longer answers is not restarted. Evidence of
such a hang would reopen this in favour of a liveness route in the meter.

Rejected: `/health` for every probe, as the family charts have it, which restarts the
meter for its authority's outage; and a new liveness route now, which changes the service
and adds a public path for a failure not seen.

### D7 — The meter's shutdown time

`terminationGracePeriodSeconds` is a chart value, 600 by default, the authority's default
hold. Every request and its settle end within the hold, so a replaced pod finishes what it
was serving and leaves as soon as it has. An operator who changes `metering.hold_seconds`
changes both, as the operator handbook states.

Rejected: Kubernetes' 30 seconds, which cuts long streams and loses their settles; and
deriving the value, since a subchart cannot read another alias's values.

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

- Render tests assert the meter's configuration, probes and shutdown time, the absence of
  any init container or volume claim, every refusal, and each derived path together with
  its mount, both present or both absent. Others assert the aliases, and that the defaults
  render nothing of the domain.
- Each service's own loader reads its rendered configuration: the authority's profile and
  route document, the storefront's `storefront.json` with its startup refusal, and the
  meter's profile. Validation's loader environments gain the three.
- `e2e_inference_deal` joins the scenarios validation runs against release 1.

Rejected: render tests alone, which show neither that a service accepts its configuration
nor that a deal completes.

### D12 — The inference images are release images

`inference-service`, `inference-storefront` and `inference-meter` join
`manifests/release-components.json`, making ten. Each build writes its revision tag and
passes `WHEELHOUSE_DIGEST`, and each final stage carries the digest's label, which the
meter's alone does today. The inference lane runs a release candidate's images as the
other lanes do. The model stub is not a release image.

This takes the inference service's and storefront's part of the unowned index row on
images that record no wheelhouse digest.

Rejected: deferring it, which publishes a chart naming images no release provides.

### D13 — No compatibility path is owed

The latest release tag, `marketplace-v0.4.0`, carries no inference service, no gateway and
no api-family chart, so nothing deployed is migrated. Every addition is off by default, so
an existing release renders as before. The umbrella chart takes a minor version, 0.10.0,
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
   and loader checks, the loader environments, and the release images' declaration and
   builds (D2–D8, D11's render and loader checks, D12, D13).
2. The local release: `helm/local-values.yaml` and release 2's overlay, the model stub's
   chart, the local Secrets, the Helm scenario and its settings, and the documents (D9,
   D10, D11's deal, D14).

Rejected: a round each, which costs another review cycle for a chart the second session
exercises; and one session, which is too much for one context.

## Open Questions

- Whether the maintainers' "authority and inventory" means an inventory deployed apart
  from the authority. It is revisited if they answer that it does. That answer reopens
  `inventory-api-family-routes`' D1, and a separate service would take a chart of its own
  in a change of its own.
