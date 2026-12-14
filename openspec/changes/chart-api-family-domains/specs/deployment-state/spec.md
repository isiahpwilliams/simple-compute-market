## ADDED Requirements

### Requirement: An api-family domain deploys from the umbrella chart

The umbrella chart MUST deploy an api-family domain's storefront and authority from
one storefront chart and one authority chart for the family, each instantiated per domain
under an alias that names the domain's image, migrate and serve commands, and port, and
each alias MUST be switchable off on its own. The API-credits domain MUST be deployable
this way, its aliases off by default.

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
render an Ingress. A release's published images MUST include the images the API-credits aliases
deploy.

#### Scenario: An operator installs API credits

- **WHEN** a release enables the API-credits registry, authority and storefront aliases
  with their configuration and the Secrets they name
- **THEN** each role runs from its own image after its own migration, the storefront
  reads `storefront.json` and its overlay, the authority reads its profile and signs with
  the mounted credential, and no Ingress renders

#### Scenario: The defaults are rendered

- **WHEN** the umbrella chart is rendered with its default values
- **THEN** nothing of the API-credits authority or storefront renders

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

- **WHEN** the API-credits storefront's rendered `storefront.json` is loaded with the
  storefront's own loader and startup refusal
- **THEN** the storefront accepts it

#### Scenario: The local release completes a deal

- **WHEN** the local release runs API credits with its sample app and the API-credit
  deal scenario runs against it
- **THEN** a buyer discovers the listing, buys a key, consumes it to exhaustion, tops it
  up and consumes again, and the stage needing injected time reports blocked on the
  wall-time release

### Requirement: An api-family authority chart registers routes from its values

The authority chart MUST take its routes as a map from each route's identity to the rest
of the route, with each route's `capacity.units` a decimal digit string, and MUST render
them, `units` written as a bare integer literal, each carrying its key as `route_id`, as the
route-definitions document's `routes` list into its ConfigMap, mount it read-only, and set
`route_definitions_path` to the mounted file; an empty map MUST render no document, mount
or path. A change to the routes MUST change the checksum the Deployment carries, so the
pod is replaced and the authority applies the document at its start. A Helm release
MUST NOT order the storefront's start after the authority's: the storefront starts while
its authority is unreachable and derives its listings once it answers.

#### Scenario: A release registers a route

- **WHEN** a release sets one route under the authority's routes
- **THEN** the document renders with that route and its identity, mounts, and the
  rendered profile names its path

#### Scenario: An overlay withdraws one route

- **WHEN** an overlay sets one route's `enabled` to `false`
- **THEN** the document renders that route disabled and every other route as before

#### Scenario: A release has no routes

- **WHEN** the routes map is empty
- **THEN** no document renders or mounts, and the profile sets no `route_definitions_path`

#### Scenario: A route's capacity exceeds 2^53

- **WHEN** a release states a route's units as a decimal string above 2^53
- **THEN** the document carries it as an unquoted integer with the same digits, and the
  authority's strict route loader reads it as that exact integer

#### Scenario: A route's units is not a decimal string

- **WHEN** a release states a route's units as a number, or as a string holding anything
  but digits
- **THEN** the values schema refuses it before anything renders

#### Scenario: A release edits one route

- **WHEN** a release changes one route under the authority's routes
- **THEN** the checksum the Deployment carries changes, the pod is replaced, and the
  authority applies the document at its start

#### Scenario: An overlay sets a route to null

- **WHEN** an overlay sets one route under the authority's routes to `null`
- **THEN** the document renders without that route, and the authority keeps serving it as
  it was, enabled; only `enabled: false` withdraws it

#### Scenario: The storefront starts before its authority

- **WHEN** the storefront starts while the authority has not yet applied its routes
- **THEN** the storefront starts and answers its health check, and publishes the routes'
  listings once the authority answers, without a restart

## MODIFIED Requirements

### Requirement: A deployment does not wait on a service's dependencies

A chart MUST NOT hold a service back with init containers that wait for or validate its
external dependencies, such as a registry, a chain, or a site, and a service MUST NOT
wait for one, or refuse to start because one is unreachable, in its own startup. The only
init container a chart runs for a service is that service's own migration, which acts on
its own state. The service MUST start while a dependency is unreachable, report the
dependency as degraded in its status while its process health check answers, and recover
without a restart when the dependency answers. A chart whose service starts slowly MUST
give it a startup probe, so that a slow start is not judged by its liveness probe.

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

### Requirement: A storefront chart trusts a deployment-supplied CA bundle

The storefront, bare-metal storefront and api-family storefront charts MUST offer an option that mounts a CA bundle from a deployment-supplied ConfigMap key, or alternatively a Secret key, into the storefront container and derives the agent configuration's `[Settlement.arkhai_payments].ca_bundle_path` from the option's presence, naming the mounted file. The chart MUST refuse a configuration that states a different `ca_bundle_path` while the option is set, MUST refuse the option, naming the section, when the configuration has no `[Settlement.arkhai_payments]` section or an empty one, MUST name no CA itself and supply no default, MUST NOT set `SSL_CERT_FILE`, and MUST render neither the mount nor the setting when the option is unset.

#### Scenario: The option names a ConfigMap key

- **WHEN** a release sets the CA bundle option naming a ConfigMap and key
- **THEN** the storefront container mounts that key, the rendered configuration's `ca_bundle_path` names the mounted file, and no `SSL_CERT_FILE` is set

#### Scenario: The option names a Secret key

- **WHEN** a release sets the CA bundle option naming a Secret and key instead
- **THEN** the storefront container mounts that key and the rendered configuration's `ca_bundle_path` names the mounted file

#### Scenario: The configuration states another bundle path

- **WHEN** a release sets the CA bundle option and its agent configuration states a different `ca_bundle_path`
- **THEN** rendering fails naming both paths

#### Scenario: The option is set without a payments section

- **WHEN** a release sets the CA bundle option and its agent configuration has no `[Settlement.arkhai_payments]` section, or an empty one
- **THEN** rendering fails naming the section, and the chart creates no payments configuration

#### Scenario: The option is unset

- **WHEN** a release leaves the option unset
- **THEN** no bundle is mounted and the chart adds no `ca_bundle_path`

#### Scenario: The api-family storefront chart sets the option

- **WHEN** a release sets the API-credits storefront's CA bundle option and its `config` has a `[Settlement.arkhai_payments]` section
- **THEN** the storefront container mounts the bundle and the rendered `storefront.json`'s `ca_bundle_path` names the mounted file

### Requirement: Api-family stacks register routes by document

Each development stack and end-to-end lane that runs an api-family authority MUST
register its routes through a route-definitions document mounted at the path the
authority's configuration names, and its storefront MUST state its offers in
configuration; a stack MUST NOT register a route or publish a listing through a seller's
request. Each Compose development stack and end-to-end lane MUST order its storefront's
start after its authority reports healthy, which the authority does only after applying
its route-definitions document; a storefront started while its authority is unreachable
still starts, as it does today. A Helm release MUST NOT order the storefront's start
after the authority's, as "An api-family authority chart registers routes from its
values" requires.

#### Scenario: The inference stack is brought up

- **WHEN** a contributor brings up the inference stack with its mounted route-definitions
  document and its storefront's configured offers
- **THEN** the storefront publishes one listing per route a configured offer names, with no
  request made on the seller's behalf

#### Scenario: A route-definitions document cannot be applied

- **WHEN** an api-family authority starts with a route-definitions document it cannot
  apply
- **THEN** the authority stops without reporting healthy, and the stack does not start
  its storefront

#### Scenario: A Helm release runs an api-family authority

- **WHEN** the local Helm release runs the API-credits authority with its mounted route
  document and its storefront
- **THEN** the storefront's start is not ordered after the authority's, and it publishes
  the routes' listings once the authority answers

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
- **WHEN** a stateful service has no Kubernetes chart, such as either inference service, which run only under Compose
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
- **WHEN** the inference storefront or the inference service is deployed
- **THEN** `inference-storefront-migrate` or `inference-service-migrate` runs before its application, which checks its database, issues no DDL, and refuses one its chain did not build
