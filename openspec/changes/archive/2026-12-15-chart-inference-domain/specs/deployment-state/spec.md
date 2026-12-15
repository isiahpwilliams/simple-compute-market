## ADDED Requirements

### Requirement: The inference meter deploys as a stateless service

The umbrella chart MUST deploy the inference metering service from a chart of its own, off
by default and switchable off on its own. The chart MUST render a ClusterIP Service by
default, no init container, no persistent volume and no Ingress, MUST update by rolling
replacement, and MUST set `enableServiceLinks: false`. The service's image MUST be among a
release's published images.

The chart MUST render its `config` into a profile file mounted at `CONFIG_DIRECTORY`, with
hex identifiers kept strings, and the pod's environment MUST carry only `CONFIG_DIRECTORY`
and `ACTIVE_PROFILES`. It MUST mount the signing credential from a deployment-supplied
Secret and set `authority.identity_credential_file` to the mounted file. Its values schema
MUST refuse under `config`, in any spelling, `routes`, `authority.identity_credential_file`
and `time.control_token`, and MUST otherwise leave `config` untyped. The chart MUST write
the derived path into the `authority` section in whatever spelling `config` states it, and
MUST refuse a `config` stating that section in two spellings. Rendering MUST be refused,
naming the missing value, for a release that enables the meter without its credential
Secret or without a route.

The chart MUST take the meter's routes as a map from each route's identity to the rest of
the route and render them as the profile's `routes` list, each carrying its key as
`route_id`. Where an entry names a Secret key holding its model server's credential, the
chart MUST mount it and set the route's `upstream_credential_file` to the mounted file. Its
values schema MUST refuse an entry stating `route_id` or `upstream_credential_file`, in any
spelling, and rendering MUST be refused, naming the route, where its Secret reference lacks
its name or its key. A change to the rendered configuration MUST change the checksum the
Deployment carries.

A stopping pod MUST wait a drain delay, a chart value, before its process is told to stop,
so that it has left the Service when its port closes. Its termination grace period MUST be
a chart value whose default exceeds the inference authority's default usage hold by more
than the drain delay's default, so that a replaced pod finishes the requests it is serving
and, while the authority answers, their settles. The chart MUST accept a replica count of
0, so that an operator can drain the meter before restarting the authority.

The chart's Helm test MUST read the meter's `/health` and, where a release's values name
served models, MUST fail naming each one the meter's `/v1/models` does not list.

#### Scenario: A release configures a route with a credential

- **WHEN** a release states one route with its model server's base URL and the Secret key
  holding its credential
- **THEN** the profile lists that route with its identity, the credential mounts, and the
  route's `upstream_credential_file` names the mounted file

#### Scenario: A route names no credential

- **WHEN** a release states a route with no credential Secret
- **THEN** the profile's route sets no `upstream_credential_file` and nothing mounts for it

#### Scenario: An overlay changes one route

- **WHEN** an overlay states another base URL for one route
- **THEN** that route renders with it, and every other route renders as before

#### Scenario: An overlay removes a route

- **WHEN** an overlay sets one route to `null`
- **THEN** the profile lists every route but that one

#### Scenario: A release states a derived or secret setting

- **WHEN** a release's meter `config` states `routes`, `authority.identity_credential_file`
  or `time.control_token`, or a route states `route_id` or `upstream_credential_file`, each
  in any spelling
- **THEN** rendering is refused naming the key

#### Scenario: A release spells the authority section otherwise

- **WHEN** a release's meter `config` states its authority settings under `Authority`
- **THEN** the derived credential path renders in that section, and no second section
  renders beside it

#### Scenario: A route's Secret reference is incomplete

- **WHEN** a route's credential Secret reference has no name, no key, or an empty one
- **THEN** rendering is refused naming the route

#### Scenario: The meter names no credential or no route

- **WHEN** a release enables the meter without naming its credential Secret, or with no
  route
- **THEN** rendering fails naming the missing value

#### Scenario: The meter's rendered configuration is loaded

- **WHEN** the meter's rendered profile is loaded with the meter's own loader
- **THEN** the loader accepts it and reads the routes the release stated

#### Scenario: A meter is replaced while it serves a stream

- **WHEN** a release update replaces a meter pod that is serving a stream, and the
  authority answers throughout
- **THEN** the pod finishes the stream and settles it at the authority before it stops,
  within its termination grace period

#### Scenario: The meter is drained before its authority restarts

- **WHEN** a release sets the meter's replica count to 0 while a pod is serving a stream
- **THEN** that pod finishes the stream and settles it before it stops, and no meter pod
  replaces it

#### Scenario: A meter's route is not registered

- **WHEN** a release names a served model for the Helm test and the authority registers no
  route of the meter's serving it
- **THEN** the meter is ready and its Helm test fails naming that model

## MODIFIED Requirements

### Requirement: Schema-isolated registry composition

One Helm release MAY compose multiple registry instances by aliasing the same
registry service. Each enabled instance MUST select exactly one filter
specification and MUST have independent authority identity, credential Secret,
descriptor, authentication, Service, persistence, and workload coordinates.
Disabling an optional instance MUST emit no resource for that instance and MUST
preserve the existing compute-registry render. Each instance's Helm smoke test MUST
read that instance, at its own Service and pinned to the identity it signs as.

The compute-family instance MUST select its filter specification by the schema
identity naming the family rather than one domain within it, since that
specification carries bare-metal, virtual-machine, and container listings alike. A
deployment MUST NOT select the retired single-domain identity, and because buyer
commands declare the schema identity they understand, a registry and the buyers
querying it MUST move together.

#### Scenario: Compute and API-credit registries are enabled

- **WHEN** an operator enables compute and API-credit registry instances with
  their respective filter specifications
- **THEN** Helm renders two independently named registry workloads, Services,
  PVCs, signer Secret references, descriptors, and schema paths

#### Scenario: API-credit registry is disabled

- **WHEN** an operator renders the default umbrella values
- **THEN** only the existing compute registry resources are emitted and they
  select the `compute.market` filter specification

#### Scenario: The inference registry is enabled

- **WHEN** an operator enables the umbrella chart's inference registry instance, which is
  off by default
- **THEN** it renders its own workload, Service, PVC and signer Secret reference, selects
  the inference filter specification, and has RFQs off, since the inference schema derives
  none

#### Scenario: Registry identities differ

- **WHEN** two registry aliases configure different authority principals
- **THEN** each registry process uses its own identity and credential Secret
  without requiring either to equal an umbrella-global identity

#### Scenario: A registry's smoke test runs in a release of several

- **WHEN** a release enables several registry instances and an operator runs its Helm
  tests
- **THEN** each instance's smoke test reads that instance's own Service and verifies its
  answers against that instance's own authority, scheme and identifier

### Requirement: Service-owned migration history
Each stateful service — compute provisioning, the VM storefront, the bare-metal storefront, the API-credit storefront, the inference storefront, the API-credit service, the inference service, and the registry — MUST run and record its own ordered migration chain against its owned database through its packaged migration command, before its application starts, and MUST NOT apply migrations in-process. Its application startup MUST check its database without issuing DDL and MUST refuse a database that is absent, behind its chain, ahead of its chain, or below its supported baseline, naming the migration command and the migration IDs that differ. A database is compatible only when its recorded migrations are exactly its chain's. A database is ahead only when it records its chain's baselines and a migration its chain does not list, or, for the registry, when its one recorded revision is neither in its chain nor a revision of its history at or before its floor revision, since only an image newer than this one leaves such a ledger. The migration command MUST receive only its database location and log level and MUST NOT read operational configuration; configuration-driven seeding belongs to runtime initialization, after the startup check passes.

#### Scenario: Database initialization is repeated
- **WHEN** a service's migration command runs against a database whose migrations are already applied
- **THEN** it leaves the schema at the same current version without duplicate schema changes or duplicated rows

#### Scenario: Provisioning deployment has pending migrations
- **WHEN** a provisioning pod is created with an older owned database
- **THEN** its migration init container applies the ordered migration chain before the application container starts

#### Scenario: Provisioning application sees schema drift
- **WHEN** the application process starts against a database missing the latest known migration
- **THEN** startup fails with an actionable schema-drift error and does not mutate the schema

#### Scenario: A service has no separate deployment step for migrations
- **WHEN** a stateful service runs where its deployment gives migrations no step of their own, as under Compose
- **THEN** its migration command still runs before its application, as the command followed by the application in one container, and its application refuses a database behind its chain rather than migrating in-process

#### Scenario: Provisioning migration runs under different configuration
- **WHEN** the provisioning migration runs against the same database under two configurations that differ in playbooks, host defaults, or pool and seed documents
- **THEN** both runs produce the same schema and the same rows

#### Scenario: A deployment has pending migrations
- **WHEN** a service is deployed over an older owned database
- **THEN** its migration phase applies the pending migrations before the application process starts

#### Scenario: Application sees a database behind its chain
- **WHEN** the application process starts against a database missing migrations its chain lists
- **THEN** startup fails without mutating the schema, naming the migration command and each pending migration ID

#### Scenario: Application sees a database ahead of its chain
- **WHEN** the application process starts against a database recording its chain's baselines and a migration its chain does not list, such as after an image rollback over a migrated database, whether or not it also lacks migrations its chain lists
- **THEN** startup fails without mutating the schema, reporting the database ahead and naming each unknown migration ID and each pending one, and recovery is restoring the pre-upgrade backup or rolling forward

#### Scenario: The migration command meets an unknown migration
- **WHEN** a service's migration command runs against a database recording its chain's baselines and a migration its chain does not list
- **THEN** it applies nothing, changes nothing, and exits unsuccessfully reporting the database ahead with its unknown and pending migration IDs

#### Scenario: Application finds no database
- **WHEN** the application process starts and its database file does not exist or records no migrations
- **THEN** startup fails naming the migration command and creates no database file

#### Scenario: Migration runs under different configuration
- **WHEN** a service's migration command runs against the same database under two configurations that differ in anything but the database location and log level
- **THEN** both runs produce the same schema and the same rows

#### Scenario: The API-credit service starts on a fresh database
- **WHEN** the API-credit service starts against a database its migration command has just created
- **THEN** its startup seeds the `default` resource pool after the startup check passes, and its migrations wrote no pool

#### Scenario: An inference service is deployed
- **WHEN** the inference storefront or the inference service is deployed, under Compose or by its chart alias
- **THEN** `inference-storefront-migrate` or `inference-service-migrate` runs before its application, which checks its database, issues no DDL, and refuses one its chain did not build

### Requirement: A deployment does not wait on a service's dependencies

A chart MUST NOT hold a service back with init containers that wait for or validate its
external dependencies, such as a registry, a chain, or a site, and a service MUST NOT
wait for one, or refuse to start because one is unreachable, in its own startup. The only
init container a chart runs for a service is that service's own migration, which acts on
its own state. The service MUST start while a dependency is unreachable, and recover
without a restart when the dependency answers. Until then it MUST report the dependency as
degraded in its status while its process health check answers, or, where it can serve
nothing without the dependency, report itself not ready through its health route, naming
the dependency, while its process stays up. A chart whose service starts slowly MUST
give it a startup probe, so that a slow start is not judged by its liveness probe. A
service whose health route reports a dependency MUST be given startup and liveness probes
that do not read that route, so that the dependency's outage restarts nothing.

#### Scenario: The VM storefront starts before its registry and chain

- **WHEN** the VM storefront starts while its registry, its site, and its chain are
  unreachable
- **THEN** it starts and answers its health check; its status reports the registry check
  unreachable, the storefront degraded, and Alkahest unready with a reachability blocker;
  its publication cycle holds the listings of the site whose projection it has not loaded
  and closes none of them
- **AND** Alkahest becomes ready once the chain answers, and publication reaches the
  registry once it answers, both without a restart

#### Scenario: A storefront starts before its site or service

- **WHEN** the VM storefront starts while its provisioning service is unreachable, or the
  API-credit storefront while its credits service is
- **THEN** it starts and answers its health check, calls to that service fail retryably,
  and they succeed once it answers, without a restart

#### Scenario: A storefront chart renders

- **WHEN** the VM, bare-metal or api-family storefront chart is rendered
- **THEN** its Deployment carries exactly one init container, the storefront's migration
  command from the application's image, none that waits on a dependency, and its
  container carries a startup probe

#### Scenario: The api-family authority chart renders

- **WHEN** the api-family authority chart is rendered
- **THEN** its Deployment carries exactly one init container, the authority's migration
  command from the application's image over the authority's data volume, none that waits
  on a dependency, and its container carries a startup probe and states its own command

#### Scenario: The registry chart renders

- **WHEN** the registry chart is rendered
- **THEN** its Deployment carries exactly one init container, the registry's migration
  command from the application's image over the registry's data volume

#### Scenario: The inference meter chart renders

- **WHEN** the inference meter chart is rendered
- **THEN** its Deployment carries no init container, its startup and liveness probes check
  that its port accepts a connection, and its readiness probe reads `/health`

#### Scenario: The inference meter starts before its authority

- **WHEN** the inference meter's pod starts while its authority is unreachable
- **THEN** it keeps running without a restart and is not ready, its `/health` naming the
  routes it cannot read, and it becomes ready once the authority answers

### Requirement: The local release rehearses a deployment's payments interface

The local Helm release MUST configure payments, for each storefront that composes Arkhai payments, through the same values a deployment supplies — the agent's payments configuration, the runtime secret overlay and the CA bundle option — and MUST NOT use `development_auth`. Its deploy target MUST enable the payments double's and the mediation double's subcharts, which release values never enable, once per namespace, and the local deployment MUST supply the seller token in each such storefront's runtime secret overlay, the VM storefront's dispute credential for the mediation double its registry recommends in that storefront's overlay, with its `ca_bundle_path` naming the file the chart mounts the CA bundle as, and the CA ConfigMap from the committed development fixtures by default, through its out-of-band step for local Secrets rather than through chart values. Each double's subchart MUST take its server certificate and key from a named existing Secret when one is given.

#### Scenario: The local release is deployed

- **WHEN** the local deploy target installs the release
- **THEN** the payments double and the mediation double run, the storefronts that compose Arkhai payments are configured for them through the deployment-facing values, the VM storefront's secret overlay holds its credential for the mediation double with the chart's CA file as its `ca_bundle_path`, the release's Helm tests check Bob's mediation configuration against the mediation double, and no storefront uses development authentication

#### Scenario: A deployment supplies its own TLS

- **WHEN** a release names an existing Secret for a double's server certificate and key
- **THEN** that double serves with that Secret's material rather than the committed files

#### Scenario: The copied dispute credential names the chart's CA file

- **WHEN** the local deployment's out-of-band step copies the VM storefront's dispute credential from its Compose secret overlay
- **THEN** the copy's `ca_bundle_path` is the file the storefront chart mounts the CA bundle as, not the Compose stack's path

#### Scenario: The local release runs a storefront without payments

- **WHEN** the local release runs the inference storefront, which settles through Alkahest
  alone
- **THEN** it is given no payments section, seller token, CA bundle or payments check

### Requirement: A storefront checks its payments access from its own container

The CLI of each storefront that composes Arkhai payments MUST offer `check-payments --account <id>`, which loads the storefront's configuration as the running storefront does, reads the named account's balance through the payments kit with the storefront's own key and configured trust, prints one JSON outcome containing no credential, and exits nonzero naming the failing step: configuration, credential, transport, or the service's refusal code. The storefront charts MUST offer, for such a storefront, a Helm test that runs it directly, not through the storefront's entrypoint, with the storefront's image, configuration and secrets mounts, identity credential, and CA bundle mount, rendered from the same chart definitions as the storefront Deployment, and without the storefront's data volume, health probes, or network-overlay capabilities and device.

#### Scenario: The storefront can reach its payments service

- **WHEN** an operator or a lane runs `check-payments` for the seller's account in a configured storefront container
- **THEN** it prints an `ok` outcome with the service URL and the account's assets and exits zero

#### Scenario: The storefront does not trust the payments origin

- **WHEN** the storefront's configured CA bundle does not cover the payments service's certificate
- **THEN** the check prints a `failed` outcome naming the transport step and exits nonzero

#### Scenario: The storefront's CA bundle cannot be loaded

- **WHEN** the bundle `ca_bundle_path` names is missing, unreadable, or malformed
- **THEN** the check prints a `failed` outcome naming the configuration step, before any request, and exits nonzero

#### Scenario: A deployment reruns the check

- **WHEN** a deployment runs the storefront chart's Helm test
- **THEN** the check runs with the storefront's image, configuration, secret overlay, credential and CA mount, and mounts no storefront data volume, so it does not depend on where the storefront's volume is attached

### Requirement: An api-family domain deploys from the umbrella chart

The umbrella chart MUST deploy an api-family domain's storefront and authority from
one storefront chart and one authority chart for the family, each instantiated per domain
under an alias that names the domain's image, migrate and serve commands, and port, and
each alias MUST be switchable off on its own. The API-credits and inference domains MUST be
deployable this way, their aliases off by default, each differing from the other in values
alone.

The storefront chart MUST render the agent's `config` into `storefront.json` as "A
storefront chart passes service configuration through" requires of a single agent,
adding only the port, its Service URL as `base_url`, `db_path` under its persistence
mount, and `ca_bundle_path` as "A storefront chart trusts a deployment-supplied CA bundle"
derives it; it MUST mount the secret overlay from a deployment-supplied Secret, and the pod's
environment MUST carry only `XDG_CONFIG_HOME` and the signing credential from a Secret.
Its values schema MUST refuse in `config`, in any spelling and as `null`,
`Settlement.arkhai_payments.api_key`, `Settlement.arkhai_payments.api_key_env`, every
`DisputeCredential` entry, `Wallet.private_key` and `credits.admin_key`, and MUST
otherwise leave `config` untyped.

The authority chart MUST render its `config` into a profile file mounted at
`CONFIG_DIRECTORY`, with hex identifiers kept strings, and the pod's environment MUST
carry only `CONFIG_DIRECTORY` and `ACTIVE_PROFILES`. It MUST mount the signing credential
from a deployment-supplied Secret and set `site_signing_key_file` to the mounted file,
and MUST refuse a release that names no such Secret. Its values schema MUST refuse under
`config`, in any spelling, the keys the chart derives, `site_signing_key_file` and
`route_definitions_path`, and `database_url`, `storefront_admin_key` and
`storefront_admin_key_file`. Its application container MUST state its own command, so it
does not migrate again.

Each role MUST deploy with the `Recreate` strategy over its own volume, with
`enableServiceLinks: false`, behind a ClusterIP Service by default, and the charts MUST NOT
render an Ingress. A release's published images MUST include the images the API-credits and
inference aliases deploy.

#### Scenario: An operator installs API credits

- **WHEN** a release enables the API-credits registry, authority and storefront aliases
  with their configuration and the Secrets they name
- **THEN** each role runs from its own image after its own migration, the storefront
  reads `storefront.json` and its overlay, the authority reads its profile and signs with
  the mounted credential, and no Ingress renders

#### Scenario: An operator installs inference

- **WHEN** a release enables the inference registry, authority and storefront aliases and
  the inference meter with their configuration and the Secrets they name
- **THEN** each role runs from its own image, the authority and the storefront after their
  own migrations, the authority registers the release's routes, and no Ingress renders

#### Scenario: The defaults are rendered

- **WHEN** the umbrella chart is rendered with its default values
- **THEN** nothing of the API-credits or inference authority or storefront renders, nor of
  the inference registry or meter

#### Scenario: Public storefront configuration states a secret

- **WHEN** a release's storefront `config` states `Wallet.private_key` or
  `credits.admin_key`, in any spelling or as `null`
- **THEN** the values schema refuses it before anything renders, naming the key

#### Scenario: Authority configuration states a derived key

- **WHEN** a release's authority `config` states `site_signing_key_file`,
  `route_definitions_path` or `database_url`, in any spelling
- **THEN** rendering is refused naming the key

#### Scenario: The authority names no credential

- **WHEN** a release enables the authority without naming its credential Secret
- **THEN** rendering fails naming the missing value

#### Scenario: A storefront's rendered configuration is loaded

- **WHEN** the API-credits or inference storefront's rendered `storefront.json` is loaded
  with that storefront's own loader and startup refusal
- **THEN** the storefront accepts it

#### Scenario: The local release completes a deal

- **WHEN** the local release runs API credits with its sample app and the API-credit
  deal scenario runs against it
- **THEN** a buyer discovers the listing, buys a key, consumes it to exhaustion, tops it
  up and consumes again, and the stage needing injected time reports blocked on the
  wall-time release

#### Scenario: The local release completes an inference deal

- **WHEN** the local release runs inference with its meter in front of a model stub and the
  inference deal scenario runs against it
- **THEN** a buyer discovers the listing, buys a key and calls the model through the meter,
  a request bounded past the key's allowance is refused, the buyer tops the key up and
  calls again, and the stage needing injected time reports blocked on the wall-time release

### Requirement: Committed configuration outside the lanes never injects time

A static check MUST refuse `"injected"` as any party's time source in committed configuration outside the lanes' own: chart defaults, the local Helm release's values, production examples and shipped presets. The local Helm release MUST run on wall time; its validation scenarios MUST run in wall mode.

#### Scenario: A production example sets injected time

- **WHEN** a chart's production example values set a storefront's `[Time] source` to `"injected"`
- **THEN** the static check fails naming the file and the party

#### Scenario: The local release is validated

- **WHEN** pre-review validation runs its scenarios against the local Helm release
- **THEN** the session reads the status of every storefront, provisioning service and registry the release runs and finds each on wall time, and the scenarios set no time
