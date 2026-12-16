# Deployment and State Specification

## Purpose

Define service topology, persistence ownership, migration execution, packaging, and rollout compatibility.

## Requirements

### Requirement: Marketplace deployment never owns payment-provider state

Marketplace profiles MAY configure payment-service origin, receipt identity, fee/dispute policy, public account inputs, buyer profile path, and credential references. They MUST NOT configure or persist Stripe secrets or provider IDs, bank/card data, webhooks, payment-service database/migrations, ledger reconciliation, or cash-provider recovery.

#### Scenario: Marketplace configuration contains a provider secret

- **WHEN** a profile supplies a Stripe key, webhook secret, or provider account identifier
- **THEN** validation rejects it rather than deploying it to a marketplace workload

### Requirement: Role-separated deployment
Production topology MUST support independently operated registries, seller storefront/provisioning stacks, and ephemeral or long-running buyers; the local Anvil environment MUST remain a development-only fixture.

#### Scenario: Provider joins an existing market
- **WHEN** a provider deploys its node
- **THEN** it can point at an externally operated registry instead of requiring a private registry instance

### Requirement: Schema-isolated registry composition

One Helm release MAY compose multiple registry instances by aliasing the same
registry service. Each enabled instance MUST select exactly one filter
specification and MUST have independent authority identity, credential Secret,
descriptor, authentication, Service, persistence, and workload coordinates.
Disabling an optional instance MUST emit no resource for that instance and MUST
preserve the existing compute-registry render. Each instance's Helm smoke test MUST
read that instance, at its own Service and pinned to the identity it signs as, and
rendering MUST be refused where a release names another test profile that would take the
place of the one stating them.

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

#### Scenario: A release names a smoke test profile the chart's own would displace

- **WHEN** a release's smoke test profiles or its test credential's profile are named
  `registry`, as the profile the registry chart renders for its smoke test is
- **THEN** rendering is refused, naming the values that may state one

### Requirement: Explicit persistence ownership
Each service MUST own its database and migration history; cross-service identifiers MUST cross APIs/events rather than relational foreign keys between service databases.

#### Scenario: A deal crosses a service boundary
- **WHEN** storefront settlement invokes provisioning
- **THEN** correlation identifiers cross the API while provisioning retains ownership of its allocation records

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

### Requirement: Shared Dynaconf bootstrap preserves consumer policy

Compute provisioning and e2e MUST use the shared `arkhai-kit-config` bootstrap for profile parsing, base-then-profile include resolution, and Dynaconf construction. The shared bootstrap MUST receive configuration-directory and active-profile values explicitly from each composition root and MUST preserve consumer-owned settings-file, dotenv, secret-file, environment-prefix, nested-key, merge, and missing-include policy rather than imposing one common policy on those consumers.

#### Scenario: Compute provisioning loads optional profiles

- **WHEN** compute provisioning supplies no `CONFIG_DIRECTORY` override and selects one or more `ACTIVE_PROFILES`
- **THEN** the shared bootstrap resolves the service-local config directory, orders `config.yml` before selected profile files, filters missing include files, and constructs Dynaconf with the provisioning settings file, `PROVISIONING` environment prefix, supported normal `.env` discovery, disabled Dynaconf environments, and merge enabled; it does not add `.env.local` loading

#### Scenario: E2E loads profile and secret layers

- **WHEN** e2e supplies a config-directory override and selects one or more active profiles
- **THEN** the shared bootstrap orders `config.yml` before every requested profile path without filtering missing includes and constructs Dynaconf with project `settings.toml` followed by `.secrets.toml`, the project `.env` path, the `ARKHAI` environment prefix, disabled Dynaconf environments, and merge enabled; dotenv-sourced `ARKHAI_*` values participate at environment precedence without overwriting already-set process values

### Requirement: Installable package boundaries
Published wheels MUST resolve internal runtime dependencies by distribution version or a supplied wheel directory and MUST NOT encode parent-directory monorepo paths in customer-facing lock metadata.

#### Scenario: Wheel is installed outside the monorepo
- **WHEN** its dependencies are available from PyPI or `--find-links`
- **THEN** installation succeeds without the repository's relative directory layout

### Requirement: Independently deployable bare-metal seller role
The bare-metal storefront MUST be buildable as a wheel from the repository `.dist` artifact set and as a dedicated image containing its declared domain and shared-role dependencies. It MUST own a writable database distinct from every other storefront, with separate immutable agreement-artifact, fulfillment-lifecycle, and reservation-to-site routing tables. It MUST read its configuration as every storefront does, from `storefront.toml`, `storefront.json`, and the Secret overlay `storefront.secrets.toml`, under the keys the other compute storefront uses for the same concepts. Operator configuration MUST bind every stable site identifier to one exact authority URL and to exactly one service peer, whose durable active principals that site's responses and callbacks are both verified against, while the signer credential remains Secret-injected and diagnostics carry no credential. A site's URL is public configuration, refused at startup if it carries credentials, so it may appear in a diagnostic's error text, although a report of the site bindings never names it.

#### Scenario: Bare-metal storefront package is installed
- **WHEN** the distribution is installed from staged wheels outside the source checkout
- **THEN** the `bare-metal-storefront` entry point and `market.storefront_contributions` hook load without editable sibling packages

#### Scenario: Operator enables only bare-metal
- **WHEN** the bare-metal storefront service is enabled and VM storefront is disabled
- **THEN** the service starts with its own persistence and trusted-site configuration without waiting for or referencing a VM storefront

#### Scenario: Operator enables both compute storefronts
- **WHEN** an operator runs both the VM and the bare-metal storefront services
- **THEN** they are separate processes with separate writable storefront databases and explicit public service URLs or gateway paths, each beside a provisioning service of its own, and the umbrella chart refuses to render a release that binds the bare-metal storefront to the provisioning service its VM storefront uses

#### Scenario: Site configuration is diagnosed
- **WHEN** health or operator status reports configured bare-metal site bindings
- **THEN** it reports stable site IDs and canonical authority principals but no authority URL, signer credential, provider configuration, or private inventory

#### Scenario: A site has no service peer
- **WHEN** the bare-metal storefront starts with a configured site that no service peer is bound to, or that two are
- **THEN** it refuses to start, naming the site

#### Scenario: Helm deploys the one-domain role
- **WHEN** an operator supplies the storefront's public configuration, an existing signer credential Secret, an optional existing Secret overlay, one persistent volume, and a pinned dedicated image to `helm/charts/bare-metal-storefront`
- **THEN** the chart renders the configuration unchanged into `storefront.json`, mounts it and the overlay as files, injects only the credential and the configuration directory through the environment, and renders one unprivileged storefront process with startup, liveness, and readiness probes and no wait or import dependency on the VM storefront

### Requirement: Installable compute provisioner

The extracted compute-provisioning distribution MUST install outside the repository layout with all declared runtime dependencies and MUST expose supported commands for its API and worker roles.

#### Scenario: Wheel is installed from built artifacts

- **WHEN** an operator installs the compute provisioner and selected adapter extras from built wheels without editable parent-directory sources
- **THEN** API and worker commands resolve their dependencies and start using the supplied configuration

### Requirement: Extracted service image

The repository MUST provide one destination compute-provisioning image whose startup, routes, background lifecycle, persistence, and shutdown behavior match the migrated service.

#### Scenario: Destination image starts

- **WHEN** the image starts with VM and bare-metal adapters and an existing compatible database
- **THEN** migrations initialize once, readiness becomes healthy, configured background tasks run, and graceful shutdown cancels them without corrupting job or lease state

### Requirement: Coordinated deployment cutover

Deployment manifests and operator configuration MUST reference the destination package, commands, and image, and MUST NOT retain the old VM-owned generic service after cutover.

#### Scenario: Repository deployment references are checked

- **WHEN** package, image, command, and manifest references are scanned after migration
- **THEN** all active deployments use the compute-owned service and no runtime path depends on the repository's parent-directory layout

### Requirement: Payment credentials stay with their owning process

The Arkhai payments API key MUST reach only its owning buyer or seller process. Outside loopback the payments service origin MUST use HTTPS. Public renderings MUST omit resolved credentials and contain no payment authority, provider, database or worker deployment. The payments and mediation lane doubles are development fixtures, not payment or dispute authorities: only the end-to-end lanes and the local release, whose own values enable their subcharts, run them, and release values never enable them.

#### Scenario: A non-loopback origin is plain HTTP

- **WHEN** a buyer or seller process's `[Settlement.arkhai_payments]` names an `http://` service origin on a non-loopback host
- **THEN** its configuration is refused, naming the HTTPS requirement

#### Scenario: A release is rendered from release values

- **WHEN** the umbrella chart is rendered without the local release's values
- **THEN** it renders no payments double, no mediation double and no other payment or dispute authority

### Requirement: Marketplace deployment config contains consumer data only

Arkhai payment consumers MUST use `[Settlement.arkhai_payments]` for trusted service origin, Ed25519 receipt identity, fee policy, and the owner's API key — a storefront's as `api_key` in its secret overlay, a buyer's as the environment-variable name `api_key_env` its provider reads — and `[[Dispute]]` and `[[DisputeCredential]]` entries for the dispute authorities they offer or accept; registry descriptors may recommend authorities.

#### Scenario: Payments consumer is rendered

- **WHEN** an operator enables Arkhai payments
- **THEN** only consumer policy and credential references enter marketplace public configuration, a storefront's key reaching it in its secret overlay, while the independently operated payments service owns its ledger and provider roles

### Requirement: Packaging preserves provider separation

Marketplace builds MUST install `arkhai-kit-arkhai-payments` from the staged wheelhouse and consume its generated public JSON Schema models. Marketplace packages MUST NOT import payment-service implementation source or include Stripe SDKs or provider credentials. Internal dependency updates MUST rebuild `.dist` and explicitly reinstall changed wheels at reinit.

#### Scenario: Payments kit changes

- **WHEN** a consumer is reinitialized after a payments-kit update
- **THEN** it installs the rebuilt wheel rather than an editable sibling source or stale installed distribution

### Requirement: Identity configuration separates public and secret material

Private identity credentials MUST arrive through service-scoped Secret references and MUST NOT enter committed values, ConfigMaps, manifests, run logs, public principal fields, public URLs, or generated evidence. Payment consumer profiles MUST keep provider credentials and bank/card data out of marketplace roles. Owner-scoped API credentials are separate from marketplace signing credentials. Runtime MUST derive the public principal from the credential and compare it with configured public identity before readiness.

#### Scenario: Public identity configuration contains a private credential

- **WHEN** a values file, ConfigMap, release artifact, readiness response, log, or conformance fixture contains private identity material
- **THEN** validation fails and the value is not deployed or published

#### Scenario: Payment credential enters public values

- **WHEN** a public ConfigMap contains the resolved payments API key
- **THEN** validation fails before deployment

#### Scenario: Payments-only storefront is rendered

- **WHEN** a profile enables only Ed25519 marketplace identity and Arkhai payment settlement
- **THEN** Helm/Compose rendering requires the identity Secret reference but no wallet, chain, RPC, deployed-address, or gas configuration

#### Scenario: Identity secret is missing

- **WHEN** a role has a public principal but cannot load matching private credential material
- **THEN** startup fails before serving authenticated routes, publishing, negotiating, or submitting settlement operations

#### Scenario: A service-peer profile is rendered

- **WHEN** a storefront and provisioning authority are configured to trust one another
- **THEN** ordinary configuration contains each exact scheme-tagged public principal and site trust binding, while each service's matching signer credential is supplied only through its own Secret boundary

### Requirement: Deployment uses one settlement hierarchy

Storefront and buyer TOML, committed defaults, environment overlays, Helm values/schema/templates, Compose, examples, and generated configuration MUST use the same typed `[Settlement]` root and mechanism subsection names. Marketplace deployment MUST keep public identity, wallet/chains, and mechanism trust/policy separate from Secret-injected credentials, and MUST reject payment-provider/admin/webhook secrets or payment-service-owned state.

#### Scenario: Payment-only role starts

- **WHEN** marketplace identity, trusted Arkhai payments consumer policy, and owner-scoped credentials are supplied with Alkahest disabled
- **THEN** the role does not construct a wallet, chain, or RPC client

#### Scenario: Legacy environment variable remains

- **WHEN** startup receives a removed settlement configuration path after cutover
- **THEN** readiness fails with the corresponding new path and migration command rather than applying hidden precedence

### Requirement: Configuration cutover is atomic and coordinated

Migration tooling MUST be deployable before runtime rejection, and production cutover MUST preview, back up, migrate, and validate every storefront and buyer configuration file, Secret mapping, Helm value, Compose environment, and automation caller before enabling the clean-cutover release. Old and new names MUST NOT be accepted concurrently by runtime. Rollback before activation MUST restore the matching config and prior artifacts together.

#### Scenario: Helm values and image contract differ

- **WHEN** a new image receives old settlement values or an old image receives new settlement values
- **THEN** schema validation or startup readiness fails before publication or settlement mutation

### Requirement: A storefront chart passes service configuration through

A storefront chart MUST render an agent's service configuration from its values
without enumerating the service's keys, so a setting or settlement mechanism the
storefront gains deploys through values alone with no template or hand-written schema
change. The chart MUST NOT supply a default for a service setting and MUST NOT
implement a service's semantic validation of its own configuration.

The chart MAY add a value only the release knows: the agent's port, which MUST equal
the port its container, probes, and Service use; the agent's Service URL as its public
URL; the internal registry's and provisioning service's URLs; a `default` capacity
site bound to the effective provisioning URL; and the database path under the
persistence mount. Except for the port, it MUST add each only where the agent's
configuration does not state it.

A value whose position depends on a name only the release creates — trust for the
internal registry, keyed by that registry's derived URL — MUST be stated by the
operator as a chart-level agent value and written by the chart under the derived key.
Trust MUST be stated by the operator and checked by the chart; the chart MUST NOT add
a principal to a trust list.

The chart MAY refuse a release whose parts disagree with each other: internal-registry
trust whose authority or principals do not include the release's registry identity;
provisioning trust, or a provisioning service peer for a site bound to the internal
provisioning service, that does not include the release's provisioning principal; or a
stated port that differs from the agent's. The chart MUST match every key it reads or
writes as the storefront's loader matches it, without regard to case, and MUST refuse a
configuration that states one key in two spellings at any depth.

A chart that runs several agents MUST key them by agent name, never list them. A
`null` assigned to a mapping key in a values file MUST remove that key — whether it
names an agent, a value of an agent, or a key at any depth of an agent's
configuration, including mapping keys inside list elements — whether or not the
Helm release's merge removed it. A removed key MUST reach no agent-reading template,
and the agent MUST render as it would had the key never been stated. The chart MUST
NOT render `null` as a mapping value. List elements MUST retain their item schema's
meaning; a `null` list element MUST NOT be removed by mapping-key normalization.

An agent map that names no agent once its null-valued entries are removed MUST be
refused at render, as an empty agent map is refused by the values schema, and so
MUST an agent that states no port or no identity once its null-valued keys are
removed, naming the agent and the missing value. A key the values schema refuses
MUST stay refused when its value is `null`.

A values file using a retired values shape MUST be refused at render, naming the
retired key, rather than passed through as keys the storefront ignores.

#### Scenario: A storefront gains a settlement mechanism

- **WHEN** an operator adds a mechanism's section and its priority entry to an agent's
  configuration values
- **THEN** the rendered storefront configuration carries the section exactly as
  written
- **AND** no chart template or hand-written values schema changed

#### Scenario: Numbers and strings keep their type

- **WHEN** an agent's configuration carries integers, including ones above a million,
  fractional numbers, and an EVM address
- **THEN** the storefront reads each integer as an integer, each fractional number as
  a number, and the address as a string

#### Scenario: An operator omits a mechanism setting

- **WHEN** an agent's configuration omits a setting the storefront defaults
- **THEN** the rendered configuration omits it and the storefront applies its own
  default

#### Scenario: A setting fails the storefront's semantic validation

- **WHEN** an agent's configuration passes the values schema but carries a value the
  storefront's typed configuration refuses
- **THEN** the chart renders it unchanged and the storefront refuses it at startup

#### Scenario: The release knows a value the agent omits

- **WHEN** an agent's configuration names no registry, no provisioning URL, no
  capacity sites, and no database path
- **THEN** the rendered configuration carries the internal registry's URL with the
  agent's internal-registry trust under it, the provisioning service's URL, a
  `default` site bound to that URL, and a database path under the persistence mount
- **AND** a value the agent states is rendered as stated

#### Scenario: Release parts disagree

- **WHEN** an agent's internal-registry trust or provisioning trust omits the
  release's principal, or its stated port differs from the agent's port
- **THEN** rendering fails with a message naming the disagreement

#### Scenario: A key is stated in two spellings

- **WHEN** an agent's configuration states both `Settlement` and `settlement`, or
  one nested key in two spellings
- **THEN** rendering fails naming both

#### Scenario: A release-owned key is spelled differently

- **WHEN** an agent's configuration states `Port` with a value other than the agent's
  port
- **THEN** rendering fails naming the disagreement

#### Scenario: A values file uses the retired shape

- **WHEN** an agent's values use a retired key such as `seller` or `storefrontDomains`
- **THEN** rendering fails naming the key

#### Scenario: An overlay removes an agent

- **WHEN** a values file sets to `null` an agent an earlier values file defines
- **THEN** no workload, Service, ConfigMap, Secret, or volume is rendered for that agent
- **AND** the release's other agents render as they would without it

#### Scenario: An overlay removes the only agent

- **WHEN** a values file sets to `null` the only agent an earlier values file defines,
  through the umbrella chart or the storefront chart alone
- **THEN** rendering fails naming the empty agent map

#### Scenario: An overlay removes a defaulted setting

- **WHEN** a values file sets to `null`, at any depth, a key of an agent's
  configuration that the storefront defaults and the chart does not add
- **THEN** the rendered configuration omits the key and the storefront applies its own
  default

#### Scenario: An overlay removes a value the release knows

- **WHEN** a values file sets to `null` a key of an agent's configuration that the
  chart adds when it is absent, such as `db_path`, `registry.urls`, or `port`
- **THEN** the rendered configuration carries the release's value, as when the agent's
  configuration omits the key

#### Scenario: An overlay removes a required setting

- **WHEN** a values file sets to `null` a setting the storefront requires and the chart
  does not add
- **THEN** the chart renders the configuration without it and the storefront refuses
  it at startup

#### Scenario: An overlay removes a chart-level agent value

- **WHEN** a values file sets to `null` an agent's `component`, `configMapName`,
  runtime `secret`, or Alkahest address book, or a key under either of the last two
- **THEN** the agent renders as it would had the value never been stated: its name as
  the component, the generated ConfigMap name, no runtime overlay or address book, and
  for a key under them its default, or none mounted where the key names the Secret or
  ConfigMap to mount

#### Scenario: An overlay removes an agent's port or identity

- **WHEN** a values file sets an agent's `port` or `identity` to `null`
- **THEN** rendering fails naming the agent and the missing value

#### Scenario: An overlay removes internal-registry trust

- **WHEN** a values file sets an agent's `internalRegistryTrust` to `null` while the
  agent uses the internal registry
- **THEN** rendering fails naming the missing internal-registry trust, not the `null`

#### Scenario: A refused key stays refused as null

- **WHEN** a values file sets a key the values schema refuses, such as a wallet's
  private key, to `null` in an agent's configuration
- **THEN** rendering fails naming the key

### Requirement: A storefront reads chart-rendered configuration between its file and its overlay

A storefront MUST read its public configuration from `storefront.toml`, then
`storefront.json`, then its Secret overlay `storefront.secrets.toml`, under its
configuration directory, with a later file winning on a conflicting key. The rendered
layer is JSON so that every string, including a 160-bit EVM address, is read back as a
string. Its
configuration-reporting commands MUST report the configuration the server loads,
merged by the same rules, including when only the rendered files are present, and
MUST NOT print the Secret overlay verbatim.

#### Scenario: A chart-deployed storefront starts

- **WHEN** the configuration directory holds a rendered `storefront.json` and a
  `storefront.secrets.toml`, and no `storefront.toml`
- **THEN** the storefront loads both, with the overlay's values winning
- **AND** `market-storefront config show` reports the merged configuration

#### Scenario: Two layers spell a section differently

- **WHEN** one layer states `[Chains.anvil]` and a later layer states `[chains.anvil]`
- **THEN** `market-storefront config show` reports one merged `chains` section, as the
  server loads it

#### Scenario: The raw layers are shown

- **WHEN** an operator runs `market-storefront config show --raw`
- **THEN** each public layer present is printed verbatim under its path, in load
  order, and the Secret overlay is not printed

### Requirement: Buyer profile deployments separate XDG state and provider secrets

Buyer public configuration, mutable profile metadata, run logs, and credential material MUST occupy separate deployment mounts. `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, and `XDG_STATE_HOME` MUST be explicit for one-shot and long-running buyer roles. Profile-store directories/files MUST deny group/other writes; strict credential files MUST be regular non-symlink files owned by the buyer process with no group/other permission bits.

Compose and Helm buyer jobs MUST persist the profile metadata directory across restart and mount the exact provider secret only into the buyer process. Generated TOML, ConfigMaps, arguments, evidence, and release artifacts MUST omit secret values and removed buyer `[Identity]` fields.

#### Scenario: A headless buyer pod restarts

- **WHEN** the pod is recreated with the same profile PVC and strict credential Secret
- **THEN** it selects the same stable profile and resumes version-3 runs without reconstructing identity from a wallet or public config

### Requirement: Legacy buyer identity migration activates atomically

An operator MUST preview and explicitly import legacy buyer identity into one exact profile before removed fields are deleted. Profile-store and all run-log candidates MUST validate before activation; an incomplete durable migration manifest blocks buyer work and supports complete restoration before profile-based effects occur.

#### Scenario: Migration is interrupted

- **WHEN** replacement fails after one candidate was written
- **THEN** startup refuses mixed state and recovery restores every recorded original before retry

### Requirement: Multi-domain storefront configuration is explicit

A compute-family storefront deployment MUST configure a non-empty public list of domain registrations, each naming one contribution, offering mode, exact domain identity, and supported contract version. The image MUST contain the shared shell and every enabled contribution as staged immutable wheels. Helm and Compose MUST run one process against one single-writer SQLite volume, render trusted sites independently, and keep signer credentials, provider settings, SSH material, and private results in Secret-only channels.

Packaged storefront settings MUST NOT select a default registration. The
operator-supplied list is the complete selection after configuration layering,
not an extension of an image-owned domain choice.

#### Scenario: Combined storefront is rendered

- **WHEN** VM and bare-metal registrations are configured with complete trusted sites
- **THEN** the rendered workload starts one common storefront command and database with both public registrations and no private credential in ConfigMaps, arguments, or image layers

#### Scenario: Registration package is absent

- **WHEN** preflight cannot find a configured contribution or its complete exact contract
- **THEN** activation remains quiesced and reports the missing contribution/mode/domain/version without serving new work

#### Scenario: Operator config selects several domains

- **WHEN** an operator overlay selects VM and bare-metal registrations
- **THEN** the effective configuration contains exactly those two registrations, with no packaged registration appended by configuration merging

### Requirement: Deployable stack per market domain

Every market domain intended for deployment MUST have a stack definition that
stands its services up through the repository's ordinary images and public
process contracts. Domain stack definitions MUST follow the same topology
conventions, select an exact domain contribution and version, persist each
authority's state independently, and carry credentials only through explicit
service-scoped Secret references. A domain without such a stack MUST NOT be
described as deployable.

#### Scenario: A domain is stood up

- **WHEN** an operator stands up a market domain's services
- **THEN** its stack definition composes the exact registry, storefront, domain authorities, and optional buyer role without source sharing, provider shortcuts, or committed secret values

#### Scenario: A domain's deployment topology changes

- **WHEN** a domain contribution moves between a standalone storefront and a shared multi-domain storefront process
- **THEN** only the stack's contribution/config binding changes while public domain identity, selected-site routing, and scenario endpoints remain exact

### Requirement: Payment, dispute and site authority state keep their owners

The payments service owns transaction, ledger, hold-release, hold-extension and fee state, and the agreement's dispute authority owns case and outcome state. VM and bare metal MUST keep selected-site authority bindings independent of payment trust. API credits MUST keep its registry, credits authority, gated application, storefront and buyer roles separate.

#### Scenario: A payments deal is accepted on a bare-metal site

- **WHEN** a bare-metal storefront accepts an Arkhai payments deal on a selected site
- **THEN** the deal's site binding rests on that site's own authority trust, not on the payments receipt identity, and the storefront keeps no ledger of the payment

### Requirement: Domain payment persistence is role-owned

Storefront databases MUST persist exact Agreement bytes and opaque settlement data in `negotiation_threads`; domain receipt and fulfillment or grant progress MUST stay under that storefront's ordered migrations.

#### Scenario: Seller restarts after payment approval

- **WHEN** the storefront reloads an accepted payment negotiation
- **THEN** it retrieves the same mandate and transaction ID from its negotiation state and resumes domain progress without migrating a Stripe profile, credential, or operation ID

### Requirement: Externally produced dependencies resolve from a declared index

A distribution this repository depends on but does not build MUST be declared as
an ordinary dependency and resolved from a declared package index. It MUST NOT
be obtained by copying a prebuilt artifact into the build output directory, and
no build target may special-case its acquisition.

The build output directory MUST contain only artifacts this repository builds.
An externally produced distribution arriving there is indistinguishable from a
locally built one, which is what allows a build to report success while
producing nothing.

Resolution MUST succeed from a clean checkout with no credential and no access
to the repository that produced the distribution, including from a fork.

#### Scenario: A consuming project is built

- **WHEN** any project depending on an externally produced distribution is
  initialized or tested
- **THEN** the distribution resolves from the declared index, and no target
  stages, copies, or verifies a release to make that possible

#### Scenario: The wheelhouse is built

- **WHEN** the repository builds its distributions
- **THEN** the build output directory contains every distribution built here and
  no distribution produced elsewhere

#### Scenario: A fork builds the repository

- **WHEN** a pull request from a fork builds and tests the repository
- **THEN** it succeeds, because every dependency is publicly resolvable and none
  requires a credential a fork is not given

### Requirement: Deployment documentation states how a dependency is obtained

Deployment and release documentation MUST state, for every distribution this
repository depends on and does not build, which index serves it and how a
developer or a build obtains it.

An undocumented acquisition path survives as folklore and is reconstructed
incorrectly by the next reader, which is how a staging step with no documented
owner came to be a prerequisite of running unit tests.

#### Scenario: A contributor obtains an external dependency

- **WHEN** a contributor needs to know where an externally produced distribution
  comes from
- **THEN** deployment documentation names the index and the resolution path
  without requiring them to read the build system to infer it

### Requirement: Internal distributions are consumed as wheels from the repository wheelhouse

Internal Python distributions MUST be built into the repository wheelhouse (`.dist`)
and consumed from it. A project MUST NOT resolve another repository distribution
through a relative or editable source path, and MUST NOT declare the wheelhouse's
location itself; the tool that syncs or locks the project supplies it. A Docker stage
that resolves internal packages MUST copy the wheelhouse from the build context, so a
wheel change invalidates that stage.

#### Scenario: A consumer resolves a sibling distribution

- **WHEN** a project that depends on another repository distribution is locked
- **THEN** its lock records that distribution from the repository wheelhouse, not from
  a source path or a package index

#### Scenario: A repository distribution resolves from an index

- **WHEN** any lock resolves a distribution that a repository project declares from a
  package index, or from a local registry other than the repository wheelhouse
- **THEN** the packaging check fails and names the lock and the distribution

#### Scenario: A project declares a sibling source

- **WHEN** a project's `pyproject.toml` names a repository distribution through a
  relative source path, or declares a `find-links` location
- **THEN** the packaging check fails and names the project

### Requirement: Each distribution is one flat import package under src

Each repository Python distribution MUST build its wheel from exactly one top-level
import package located at `src/<package>` in its project, and its project environment
MUST install it editable. A project MUST NOT map a directory onto a different import
path, disable editable installation, or declare rebuild cache keys to compensate for
either.

#### Scenario: A module is edited

- **WHEN** a developer edits a module of the project under test
- **THEN** the next test run imports the edited module without a sync

#### Scenario: A project maps its directory onto a nested import path

- **WHEN** a wheel target includes files from outside `src/<package>` or places them
  under another import path
- **THEN** the packaging check fails and names the project

### Requirement: A project environment refreshes exactly the internal packages its lock installs

A rebuilt wheel keeps its version, so a sync keeps both an environment's installed copy
and the lock's recorded dependencies for it unless told otherwise. A project's `reinit`
MUST upgrade and reinstall every package its `uv.lock` resolves from the repository
wheelhouse, and MUST derive that set from the lock when it runs rather than list it.
Upgrading re-reads a same-version wheel's metadata and MAY rewrite the lock's recorded
dependencies; reinstalling replaces its installed code. Packages resolved from an index
or from source are not refreshed. If the set cannot be derived, the sync MUST NOT run.

Every project with tests whose lock resolves a package from the repository wheelhouse MUST
have a `reinit` target, and that target MUST delegate to the shared derivation without
naming packages.

#### Scenario: A rebuilt wheel gains a dependency without a version change

- **GIVEN** an internal wheel rebuilt at the same version with new code and a new
  dependency
- **WHEN** a consumer's `reinit` runs
- **THEN** the consumer environment has the new code and the new dependency, and its
  lock records the dependency

#### Scenario: A new internal dependency is refreshed without editing any list

- **WHEN** a project's lock gains a package resolved from `.dist` and its `reinit` runs
- **THEN** that package is upgraded and reinstalled with no edit to the project's
  Makefile

#### Scenario: The lock cannot be read

- **WHEN** `reinit` runs and the project's lock is missing or unparseable
- **THEN** it fails before syncing rather than syncing with no package refreshed

#### Scenario: A hand-written list is refused

- **WHEN** a `reinit` recipe, or a recipe it depends on in the same Makefile, names a
  package in an upgrade, reinstall, or refresh flag, or syncs without the shared
  derivation
- **THEN** the packaging check fails and names the project

### Requirement: An image installs the committed lock

An image that installs a project's dependencies MUST install them from that project's
committed lock, used unmodified, and MUST NOT relock: the build MUST fail rather than
resolve when the lock does not match the project. It MUST derive the internal packages
the same way the project's `reinit` does and MUST reinstall each, so a persistent
package cache cannot supply a previous build of a same-version wheel. An image that
installs the project's own distribution MUST install it from the wheelhouse alone, at
the version the project declares, without a version literal in the image definition;
every other repository distribution it contains MUST come from the lock. An image
definition MUST NOT list internal packages or rewrite a lock.

#### Scenario: A wheel is rebuilt without a version change

- **GIVEN** a wheel in `.dist` rebuilt with new code at the same version, and an image
  builder whose persistent cache holds the previous build
- **WHEN** the image is built
- **THEN** it contains the new code

#### Scenario: The committed lock does not match its project

- **WHEN** an image is built from a lock that no longer satisfies the project's
  `pyproject.toml`
- **THEN** the build fails rather than relocking

#### Scenario: The project's own wheel is missing from the wheelhouse

- **WHEN** an image installs its own distribution and `.dist` holds no wheel of the
  declared version
- **THEN** the build fails rather than installing from a package index

#### Scenario: A project's version is bumped

- **WHEN** a project's declared version changes and its image is rebuilt
- **THEN** the image installs that version with no edit to the image definition

#### Scenario: An image definition names packages

- **WHEN** a Dockerfile that copies `.dist` names a package in a refresh, upgrade, or
  reinstall flag, spells a repository distribution's version, rewrites a lock, or
  installs from the wheelhouse other than through the shared derivation
- **THEN** the packaging check fails and names the Dockerfile

### Requirement: Locks are refreshed without installing

The repository MUST provide one command that relocks projects against the current
wheelhouse, upgrading every internal package each lock resolves from it, without
creating or modifying any environment. Because `uv lock --check` alone cannot observe a
same-version wheel's changed dependencies, the command MUST relock every project it is
given rather than skipping those a check reports current.

#### Scenario: A dependency is added to a torch-bearing project

- **WHEN** a developer edits the project's dependencies and runs the lock command
- **THEN** its lock is rewritten from package metadata and no dependency is downloaded
  or installed

#### Scenario: Locks are current

- **WHEN** the lock command runs and nothing has changed
- **THEN** no lock changes

### Requirement: One Python version is declared for the repository

The repository MUST declare one Python version for project environments and images in
a single root declaration. Project environments MUST be created with it, and image
definitions MUST default to it. No other declaration of a Python version for syncing or
building MAY disagree with it.

#### Scenario: A project environment is created on a host with a newer Python

- **WHEN** `reinit` runs on a host whose default Python is newer than the declared one
- **THEN** the environment uses the declared version

#### Scenario: A target creates the environment without reinit

- **WHEN** a project's test or service target runs uv and no project environment exists
- **THEN** the environment it creates uses the declared version

#### Scenario: A CI job checks out conditionally

- **WHEN** a CI job's checkout runs only under a condition
- **THEN** the step that reads the Python declaration runs under the same condition, and
  the packaging check fails if it does not

#### Scenario: An image default disagrees

- **WHEN** a Dockerfile's Python version default, a Makefile's `--python` value, or a
  project-level version file differs from the root declaration
- **THEN** the packaging check fails and names the file

### Requirement: Packaging conventions are checked mechanically

One repository target MUST build the repository wheelhouse and then run every
packaging check — environment setup, lock currency, Python version, project layout, and
package architecture — failing if any fails. Each check MUST also be runnable alone. The
checks MUST read only the committed tree and the built wheelhouse, and MUST NOT resolve
dependencies, relock, or contact a package index; building the wheelhouse retains
whatever its isolated builds need.

Lock currency MUST fail on a lock that no longer satisfies its project; on a lock that
pins an internal package at a version the tree does not build; and on a lock whose
record of an internal package disagrees with that package's wheel in the wheelhouse —
a requirement added or removed, unconditionally or under an extra in use, or
a locked dependency version the wheel's requirement no longer admits.

#### Scenario: A lock pins a superseded internal version

- **WHEN** an internal distribution's declared version is bumped and a consumer's lock
  still pins the previous one
- **THEN** the packaging check fails and names the consumer and the package

#### Scenario: An empty extra a consumer requests gains a requirement

- **GIVEN** a consumer that requests an extra of an internal wheel while that extra has no
  requirements, and the wheel rebuilt at the same version with a requirement under it
- **WHEN** the packaging check runs
- **THEN** it fails and names the consumer, the package and extra, and the requirement

#### Scenario: A same-version wheel gains a requirement

- **GIVEN** an internal wheel rebuilt at the same version with a new requirement, and a
  consumer lock not refreshed since
- **WHEN** the packaging check runs
- **THEN** it fails and names the consumer, the package, and the requirement

#### Scenario: A package breaks an architecture rule

- **WHEN** a project's source imports an internal distribution its `pyproject.toml` does
  not declare, or depends on a package its layer or scope does not permit, and no
  exception row excuses it
- **THEN** the packaging check fails and names the project, the file and line, and the
  rule

#### Scenario: Every convention holds

- **GIVEN** a tree that follows every convention and a built wheelhouse
- **WHEN** the packaging checks run with no network access
- **THEN** they succeed

#### Scenario: An index the locks resolve from is unreachable

- **WHEN** the packaging target runs where the PyTorch index cannot be reached
- **THEN** its result is the same as where it can

### Requirement: Aggregate kit tests cover every kit

The aggregate kit test target MUST build prerequisite kit wheels and invoke every kit
subproject's default test suite. Standalone targets MAY remain for focused development,
but the aggregate MUST NOT silently omit a kit.

#### Scenario: A kit is added

- **WHEN** a kit subproject with a default test suite exists
- **THEN** the aggregate kit test target runs that suite

### Requirement: A storefront's configuration reaches it through its configuration system

Every configuration value of a storefront MUST be supplied through its configuration system:
its configuration files, its secret overlay, and its loader's documented override layer. A
secret MUST reach it as a setting in its secret overlay, never as an environment variable its
configuration names. A value MAY be supplied outside that system only when it controls which
configuration is loaded — the configuration directory and the profiles to layer — or when it
must be kept from the loader, as the signing credential is. A storefront's chart MUST know a
configuration value only where the deployment itself needs it for a stated reason, such as the
port its container, probes, and Service share, or the CA bundle path it mounts, and MUST supply
outside the configuration system only values of those two kinds. Conformance is a compliance
check of the source and charts, not a runtime refusal: a storefront MUST NOT refuse to start
because a value reached it through its environment, and the loader's override layer remains
available to an operator.

#### Scenario: An operator overrides a setting on a development cluster

- **WHEN** an operator injects a setting through the loader's environment override layer into a
  running deployment and restarts it
- **THEN** the storefront starts and applies the override

#### Scenario: The chart renders a storefront's environment

- **WHEN** the bare-metal chart is rendered, with or without its CA bundle option
- **THEN** its pod environment carries only the configuration directory and the signing
  credential, and every other value, the payments key and CA bundle path included, is in a
  mounted configuration or secret overlay file

### Requirement: The provisioning chart mounts operator files it gives no meaning
The provisioning chart MUST render each entry of `configFiles` verbatim into its ConfigMap and mount it read-only in the application container at `/app/config/<name>`, beside the rendered profile. The chart MUST NOT derive a setting from an operator file: a setting under `config` names it by that path. The values schema MUST refuse a name that is not a single file name, a name the chart mounts itself, and `config.yml` or `config-*.yml` and their `.yaml` forms, which the service would load as configuration profiles. A file's content and name MUST reach the container exactly as given.

#### Scenario: An operator supplies a fresh site's seed
- **WHEN** a release sets `configFiles` with a `pool-seed.yaml` entry and `config.pool_seed_path` to `/app/config/pool-seed.yaml`
- **THEN** the file renders and mounts at that path, and the rendered profile carries the setting as stated

#### Scenario: An operator file takes a reserved name
- **WHEN** a release names an operator file `pool-definitions.yaml`, `config.yml`, `config-production.yml`, `..`, or a path rather than a file name
- **THEN** rendering fails naming the refused name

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

### Requirement: Helm test pods carry no workload selector labels

A Helm test pod MUST NOT carry every selector label of any workload its release deploys,
so that selecting a workload's pods by label never returns a test pod. A test pod MUST
carry the release's instance label and `app.kubernetes.io/component: test`, and MUST NOT
carry `app.kubernetes.io/name`.

#### Scenario: A registry's pods are selected

- **WHEN** an operator selects the registry Deployment's pods by its selector labels after
  `helm test` has run
- **THEN** only the registry's own pods are returned

#### Scenario: Both topology releases are rendered

- **WHEN** both local topology releases are rendered
- **THEN** no Pod annotated `helm.sh/hook: test` carries all of any rendered Deployment's
  `matchLabels` or any rendered Service's selector

### Requirement: Evolution preserves retained accepted representations

A change evolving retained signed or content-addressed state MUST preserve the
original accepted representation and identity. Proof verification MUST use the
owning protocol's canonicalization and framing over that representation before
conversion to an application view. A migration MUST NOT replace accepted content
with a current-model dump. Derived unsigned state MAY migrate separately.

#### Scenario: A decoded view gains a defaulted field

- **WHEN** an upgrade adds a defaulted field to the application view of retained
  bare-metal lease-ready evidence
- **THEN** original evidence bytes, digest, signature input, and supported v1
  decoding remain unchanged

#### Scenario: A derived field is renamed

- **WHEN** a migration renames derived state beside retained accepted content
- **THEN** the original accepted representation and identity are not rewritten

### Requirement: Preservation respects explicit support and retention boundaries

Representation preservation MUST NOT extend authorized retention, reverse deletion
or tombstoning, or reenable explicitly unsupported wire versions. A reader-removal
change MUST identify supported reference and read obligations and establish that
none still needs the reader. Zero nonterminal records alone MUST NOT establish
that retained terminal evidence or supported recovery is unused.

#### Scenario: Contact retention deletes an accepted payload

- **WHEN** the contact capability deletes payloads under its authorized policy
- **THEN** existing tombstone and refusal behavior remain authoritative, and the
  deleted payload is not presented as replacement content under its old proof

#### Scenario: A previous-wire payment mandate is loaded

- **WHEN** settlement data carries a mandate the settlement contract explicitly refuses
- **THEN** it remains refused and unchanged rather than converted or reenabled

#### Scenario: Terminal evidence still has supported readers

- **WHEN** no nonterminal contract needs a decoder but retained terminal evidence
  still has a supported read obligation
- **THEN** a removal change cannot declare that decoder unused from the
  nonterminal count alone

### Requirement: The provisioning chart renders a host definitions document

The provisioning chart MUST render a non-empty `definitions.hosts` value verbatim into its ConfigMap, mount it read-only at `/app/config/host-definitions.yaml`, and set `host_definitions_path` to that path in the rendered profile; an empty value MUST render no document, mount, or path. The values schema MUST refuse `host_definitions_path`, `inventory_path`, and `inventory_ini` under `config`, and `host-definitions.yaml` as a `configFiles` name. It MUST refuse `relay_definitions_path` under `config` as it refuses the pool and capacity paths, since the chart derives every definition document's path from its `definitions` value. The chart's values MUST NOT state `inventory_path`. A change to the document MUST change the ConfigMap checksum the deployment carries, so a release that edits it rolls the pod.

#### Scenario: A release supplies host definitions

- **WHEN** a release sets `definitions.hosts` to a host definitions document
- **THEN** the document renders into the ConfigMap, mounts at `/app/config/host-definitions.yaml`, and the rendered profile sets `host_definitions_path` to that path

#### Scenario: A release supplies no host definitions

- **WHEN** `definitions.hosts` is empty
- **THEN** no host document renders or mounts, and the rendered profile sets no `host_definitions_path`

#### Scenario: A release states the path or a retired inventory setting

- **WHEN** a release sets `config.host_definitions_path`, `config.inventory_path`, or `config.inventory_ini`
- **THEN** rendering fails naming the refused key

#### Scenario: A release states the relay definitions path

- **WHEN** a release sets `config.relay_definitions_path`
- **THEN** rendering fails naming the refused key

#### Scenario: A release edits its host definitions

- **WHEN** a release changes `definitions.hosts`
- **THEN** the deployment's ConfigMap checksum changes, and the pod is replaced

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

### Requirement: A storefront's secrets reach it through its secret overlay

A storefront's payments key, dispute credentials and wallet key MUST reach it as settings in its secret overlay (`storefront.secrets.toml`), which a deployment supplies from a Secret, never as an environment variable its configuration names and never in a chart's public `config`. The storefront charts MUST offer no option that exposes a payments key as an environment variable, and their values schema MUST refuse in `config`, in any spelling and as null, the payments key `[Settlement.arkhai_payments].api_key`, the variable reference `[Settlement.arkhai_payments].api_key_env`, and every `[[DisputeCredential]]` entry.

#### Scenario: A storefront is configured for payments

- **WHEN** a release configures a storefront for Arkhai payments
- **THEN** its payments key is `[Settlement.arkhai_payments].api_key` in the runtime Secret's overlay, and its pod environment carries no payments variable

#### Scenario: The public configuration states a payments key

- **WHEN** a release's agent `config` states `[Settlement.arkhai_payments].api_key`
- **THEN** the values schema refuses it before anything renders

#### Scenario: The public configuration names a payments key's variable

- **WHEN** a release's agent `config` states `[Settlement.arkhai_payments].api_key_env`
- **THEN** the values schema refuses it before anything renders, and the rest of the payments section is accepted

#### Scenario: The public configuration states a dispute credential

- **WHEN** a release's agent `config` states a `[[DisputeCredential]]` entry, whether with its `api_key`, with an `api_key_env`, or with neither
- **THEN** the values schema refuses it before anything renders: the whole entry, its token included, belongs in the secret overlay

#### Scenario: A storefront offers only payments

- **WHEN** a release configures a storefront with payments and with Wallet, Chains and Alkahest removed and RPC off
- **THEN** the chart renders it with the payments configuration and the CA bundle, and nothing for the removed settings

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

### Requirement: A stack's configuration lives in committed files

Every Compose stack the repository runs — each end-to-end lane and the full local stack — MUST take its configuration from committed overlay, profile and secret-overlay files. A stack the repository runs to prove the inference seller's tool MUST be generated by that tool from committed documents, a committed Compose override and a committed secret overlay, and only the signing keys the tool creates MAY be uncommitted. A Makefile MAY choose which configuration loads, such as the provisioning mode, the runner's profiles, or a release candidate's image suffix, and MUST NOT generate or carry configuration values. A base or domain Compose file MUST carry only values its topology fixes; a deployment's own binds and values MUST be in its overlay, and a base file MUST NOT give a credential or definition document a committed fallback.

#### Scenario: A lane stack is brought up

- **WHEN** a lane target brings its stack up
- **THEN** it names only the lane's Compose files, the run's provisioning mode and, in release-image mode, the candidate's image suffix, and every value the stack reads is in a committed file

#### Scenario: A base stack runs without its overlay

- **WHEN** an operator brings up a base stack file without an overlay binding its credentials
- **THEN** the services that need them refuse to start, and no committed development value is used

#### Scenario: A generated seller stack is brought up

- **WHEN** the target that proves the inference seller's tool brings its stack up
- **THEN** every value the stack reads is in a committed file or rendered by the tool from one, except the signing keys the tool created for that run

### Requirement: The registry reads profile-shaped env files

The registry MUST load, after its default dotenv files, `config-<profile>.env` from `CONFIG_DIRECTORY` for each entry of `ACTIVE_PROFILES` in order, a later file overriding an earlier one and the process environment overriding every file. Its filter specification path MUST be a setting those files can carry, and the filter specification loader MUST resolve its default path from that setting, the packaged specification when it is unset. The registry chart MUST render its settings from its values into a ConfigMap profile mounted under `CONFIG_DIRECTORY`, MUST take secret settings as a profile from a named existing Secret (`secretProfile`), MUST refuse the retired `auth.bootstrapKeySecret` and `auth.adminKeySecret` naming `secretProfile`, and MUST set as container environment only the two resolver variables.

#### Scenario: A lane registry layers a lane profile

- **WHEN** a registry runs with `ACTIVE_PROFILES` naming its own profile and then a lane profile
- **THEN** it takes its identity and descriptor from the first file and the lane's recommended dispute authorities from the second

#### Scenario: A profile selects the filter specification

- **WHEN** a registry's profile names a filter specification path and no `REGISTRY_FILTER_SPEC_PATH` process variable is set
- **THEN** the registry loads and serves that specification, not the packaged default

#### Scenario: The registry chart renders a release

- **WHEN** the registry chart renders a release with a `secretProfile`
- **THEN** the Deployment's environment holds only `CONFIG_DIRECTORY` and `ACTIVE_PROFILES`, the rendered and secret profiles are mounted under the configuration directory, and both are named in `ACTIVE_PROFILES`

#### Scenario: A values file uses a retired key Secret

- **WHEN** a release's registry values set `auth.adminKeySecret` or `auth.bootstrapKeySecret`
- **THEN** rendering fails naming `secretProfile`

### Requirement: Identity cutover is coordinated and fails closed

Versioned buyer run logs MUST have an explicit migration path. Authorities MUST reject old schema, old signature versions, drift, ambiguous principals, or partially migrated state; production cutover MUST quiesce authenticated mutations until all required authorities and clients report the new identity capability.

#### Scenario: One authority remains on the old signature contract

- **WHEN** deployment readiness detects a registry, storefront, service peer that lacks the pinned identity version
- **THEN** the affected workflow remains unavailable rather than downgrading or submitting a legacy proof

### Requirement: One migration mechanism serves every stateful service

Every stateful service MUST expose a packaged migration command named for its service command with a `-migrate` suffix, such as `market-storefront-migrate`, that applies its chain, and a `--check` mode that reports the startup check's result and the pending or unknown migration IDs, changes nothing, and exits successfully only for a compatible database. A deployment MUST run the command before the application: a chart as an init container from the application's image with the application's configuration and data volume, and Compose as the command followed by the application in one container. The in-house services MUST apply their chains through one shared migration engine; the registry MUST keep Alembic behind the same command, check result, and refusal message.

#### Scenario: An operator previews an upgrade

- **WHEN** an operator runs a service's migration command with `--check` against a database behind the new image's chain
- **THEN** it lists the pending migration IDs, changes nothing, and exits unsuccessfully

#### Scenario: A storefront under Compose has pending migrations

- **WHEN** a storefront container starts under Compose over a database behind its chain
- **THEN** its migration command applies the pending migrations and the storefront starts only after it succeeds

#### Scenario: The registry refuses a database behind its head

- **WHEN** the registry starts against a database whose Alembic revision is not its script head
- **THEN** startup fails without mutating the schema, naming the registry's migration command and both revisions, in the same form as every other service's refusal

### Requirement: A chain begins at its supported baseline

Each in-house chain MUST begin with baseline migrations, one for each package whose tables its database's startup builds, whose bodies are fixed DDL. The baselines of compute provisioning, the VM storefront, the bare-metal storefront, the API-credit storefront, and the API-credit service MUST reproduce the schema the marketplace v0.3.0 release builds at startup, the API-credit service's but for one index the site ledger's baseline names, which that release left out and a migration after the baseline creates on an adopted database; the registry's chain MUST begin with one Alembic baseline revision reproducing its v0.3.0 schema. Every service's migration command MUST adopt a database its floor release ran on — one that records every migration the floor release's chain recorded and none of the chain's baselines, or, for the registry, one at its floor revision — whatever else it records: in one transaction, without running the baselines, it MUST remove every recorded ID its chain does not list and record the baselines, then apply the migrations after the baseline. A database recording some but not all of its floor's migrations and none of the chain's baselines, or, for the registry, at a revision of its history before its floor, MUST be refused as unsupported, naming the floor release and the migrations it lacks, saying the command cannot tell an older database of the service's own from another service's sharing its history, and directing the operator, once the database is confirmed as the service's, to upgrade it through the floor release first, never to a fresh database. A non-empty database the chain did not build that records none of its floor's migrations MUST be refused as unsupported, as not the service's database. A defect in data or schema a supported database carries MUST be repaired by an ordinary migration after the baseline, so that an adopted database is one the release can serve; a table an earlier release created that the release no longer reads MUST be dropped by such a migration where present. The tables and indexes the v0.3.0 release created outside its chain — when a store opened, or after the chain in the storefront's constructor — MUST be created by one such migration, which alone among migrations tolerates objects that already exist, since a v0.3.0 database may or may not hold them.

#### Scenario: A fresh database is migrated

- **WHEN** a service's migration command runs against an empty database
- **THEN** the baselines and every later migration run, producing the baseline schema followed by the later migrations

#### Scenario: A v0.3.0 database is adopted

- **WHEN** a service's migration command runs against a database that recorded every migration of the v0.3.0 chain, or, for the registry, one at its floor revision
- **THEN** it records the baselines as applied without running them, removes the v0.3.0 records, and applies the migrations after the baseline

#### Scenario: A database that reached v0.3.0 by upgrading is adopted

- **WHEN** the VM storefront's migration command runs against a database an earlier release built and v0.3.0 then ran on, which records every migration of the v0.3.0 chain and migrations v0.3.0 no longer lists
- **THEN** it adopts the database, removing the v0.3.0 records and every other record the chain does not list, records the baselines without running them, applies the migrations after the baseline, keeps the database's rows, and leaves the same recorded migrations as a fresh database and the same schema, apart from the position of columns the floor release appended to a table an earlier release created

#### Scenario: A v0.3.0 storefront database never opened a store's tables

- **WHEN** a VM storefront database that recorded every migration of the v0.3.0 chain lacks the deal-servicing tables because no deal was ever delivered, and its migration command runs
- **THEN** it adopts the database, and the migration after the baseline creates the missing tables and indexes, leaving those that exist unchanged

#### Scenario: A database older than v0.3.0 is refused

- **WHEN** the migration command runs against a database that records some of the migrations the v0.3.0 chain recorded but not all, and none of its chain's baselines
- **THEN** it changes nothing and refuses the database as unsupported, naming marketplace 0.3.0 and the missing migrations, saying it cannot tell an older database of its own from another service's, and directing the operator, once the database is confirmed as the service's, to upgrade it through marketplace 0.3.0 first, then to this release

#### Scenario: Another storefront's database is refused

- **WHEN** the VM storefront's migration command runs against a database the v0.3.0 bare-metal storefront built, which records migrations the two storefronts share and lacks others of the VM storefront's floor
- **THEN** it changes nothing, does not adopt the database, and refuses it as unsupported with the same conditional direction, naming the VM storefront's floor migrations the database lacks

#### Scenario: A ledger recording none of the floor's migrations is refused

- **WHEN** a service's migration command runs against a database that records migrations, none of them its chain's baselines or its floor's
- **THEN** it changes nothing and refuses the database as unsupported, saying the command did not build it, and directs the operator neither to a fresh database nor to an upgrade

#### Scenario: A v0.3.0 API-credit database is adopted

- **WHEN** the API-credit storefront's or service's migration command runs against a database the v0.3.0 release's API-credit storefront or service built
- **THEN** it records the baselines as applied without running them, removes the v0.3.0 records, and applies the migrations after the baseline, keeping the database's rows

#### Scenario: The API-credit pair upgrades in order

- **WHEN** a Compose deployment holding a v0.3.0 API-credit storefront database and service database is upgraded to this release
- **THEN** the service's migration command runs first, the storefront's runs only once the service has migrated and is healthy, and a failed service migration leaves the storefront's database unchanged and the storefront not started

#### Scenario: An API-credit database is refused

- **WHEN** the API-credit storefront's or service's migration command runs against a database that records some of the migrations its v0.3.0 floor recorded but not all, and none of its chain's baselines
- **THEN** it refuses the database as unsupported, changes nothing, and directs the operator, once the database is confirmed as the service's, to upgrade it through marketplace 0.3.0 first

#### Scenario: A database the chain did not build is refused

- **WHEN** a service's migration command runs against a database holding tables but recording no migrations
- **THEN** it changes nothing and refuses the database as unsupported, saying the command did not build it, and directs the operator neither to a fresh database nor to an upgrade

#### Scenario: A table an earlier release created is dropped

- **WHEN** a bare-metal storefront database an earlier release built and v0.3.0 then ran on holds `bare_metal_hosted_lifecycle`, and its migration command runs
- **THEN** it adopts the database, and a migration after the baseline drops the table and its rows

### Requirement: A migration and its record commit together

The shared migration engine MUST apply each migration and record its ID in one transaction, so that a failed migration leaves the migrations before it recorded and itself neither applied nor recorded.

#### Scenario: A migration fails partway through a chain

- **WHEN** a migration raises after earlier migrations in the same run succeeded
- **THEN** the earlier migrations stay recorded, the failed one leaves no schema change and no record, the command exits unsuccessfully naming it, and application startup reports the database behind with that migration pending

### Requirement: Opening a store changes no schema

A service MUST NOT issue DDL outside its migration chain. Constructing a database client, opening a store, or starting the application MUST leave the database's schema unchanged.

#### Scenario: A storefront opens its stores on a migrated database

- **WHEN** a storefront starts and opens its database client and every store it composes against a database its migration command has migrated
- **THEN** the database's tables, columns, indexes, and triggers are the same before and after

### Requirement: Composition-owned migration ordering

A concrete storefront composition MUST declare its chain from the shared core storefront's migrations, the migrations of each kit it composes that owns tables, and its domain's migrations, in a deterministic declared order, and MUST expose one compatibility result to its application startup.

#### Scenario: Domain migration fails

- **WHEN** shared migrations succeed but a composition-specific migration fails
- **THEN** application startup does not begin and the failure identifies the unsuccessful migration without claiming a compatible chain

### Requirement: A storefront checks its mediation configuration from its own container

The VM storefront CLI MUST offer `check-mediation --origin <authority>`, which loads the storefront's configuration as the running storefront does, selects the dispute credential for the named authority, makes one authenticated read through the mediation kit with that credential's token and configured trust, prints one JSON outcome containing no credential, and exits nonzero naming the failing step: configuration, credential, transport, or the authority's refusal code. It MUST assert nothing about the read's answer and MUST change no state at the authority. The storefront chart MUST offer a Helm test that runs it directly, not through the storefront's entrypoint, for an agent with a dispute credential and a named authority to check, with the storefront's image, configuration and secrets mounts, identity credential and CA bundle mount, rendered from the same chart definitions as the storefront Deployment, and without the storefront's data volume, health probes, or network-overlay capabilities and device. Helm validation MUST run each such test and count it passed only on its pod's own exit status of 0.

#### Scenario: The storefront can reach its dispute authority

- **WHEN** an operator or Helm validation runs `check-mediation` for the authority a configured storefront's dispute credential names
- **THEN** it prints an `ok` outcome naming the authority's origin and exits zero, whatever the read returned

#### Scenario: The copied credential names a CA file the pod lacks

- **WHEN** the dispute credential's `ca_bundle_path` names a file that is missing, unreadable or malformed
- **THEN** the check prints a `failed` outcome naming the configuration step, before any request, and exits nonzero

#### Scenario: The storefront does not trust the authority's certificate

- **WHEN** the credential's CA bundle does not cover the certificate the authority's origin serves, or the origin does not resolve
- **THEN** the check prints a `failed` outcome naming the transport step and exits nonzero

#### Scenario: The credential's token cannot be resolved

- **WHEN** the dispute credential names its token by a variable the storefront's environment does not set
- **THEN** the check prints a `failed` outcome naming the credential step, before any request, and exits nonzero

#### Scenario: The authority refuses the storefront's token

- **WHEN** the authority refuses the read, as for a token it does not accept
- **THEN** the check prints a `failed` outcome naming the refusal step with the authority's error code and exits nonzero

#### Scenario: The storefront names no credential for the authority

- **WHEN** no dispute credential in the storefront's configuration names the given origin
- **THEN** the check prints a `failed` outcome naming the configuration step and exits nonzero

### Requirement: Continuous integration publishes nothing

A workflow MUST NOT upload an artifact to a public channel, a package or image registry,
or a release page, and MUST NOT hold a credential that could. Continuous integration
builds and tests, including building the wheelhouse and resolving every declared
distribution against it. The packaging check MUST refuse a workflow that declares no
top-level `permissions:`; that grants `id-token: write`, `packages: write`,
`attestations: write` or `contents: write`; that references a secret other than
`GITHUB_TOKEN`; or that contains a named publishing step. No workflow is excepted.

#### Scenario: A change is merged

- **WHEN** a change merges to the default branch
- **THEN** no workflow publishes anything

#### Scenario: A release tag is pushed

- **WHEN** a `marketplace-v*` tag is pushed
- **THEN** no workflow builds or publishes an artifact for it

#### Scenario: A workflow gains an upload step

- **WHEN** a workflow contains a step that publishes to PyPI, npm, an image registry or a
  GitHub release
- **THEN** the packaging check fails and names the workflow and the step

#### Scenario: A workflow gains a publishing credential

- **WHEN** a workflow grants `id-token: write` or `contents: write`, or references a
  secret other than `GITHUB_TOKEN`
- **THEN** the packaging check fails and names the workflow and the credential

### Requirement: A release candidate is stored under its revision

A release candidate is a default-branch commit loaded by the publish targets; a
marketplace release is a release candidate the deployment promoted, named by its semver.
Loading MUST store every release component under the commit's nine-character revision:
each declared image as `arkhai:<name>-<rev9>`, and the declared wheels, the chart package
and the `market` binary as revision-versioned packages in the candidate store. Loading
MUST also push each declared development image as `arkhai:<name>-<rev9>`; a development
image is not a release component. One load operation MUST build the wheelhouse once,
check its versions, build every declared image and development image and the binary
from it, each image that installs wheels from it labelled with the wheelhouse's digest,
and MUST upload nothing unless the wheelhouse still has that digest and every such image
carries it. Once every component is built and checked, reloading a revision MUST remove
its stored wheels, chart package and binary before uploading any, and MUST NOT keep a
file an earlier load stored.

#### Scenario: A candidate is loaded

- **WHEN** a default-branch commit is loaded
- **THEN** every declared image, development image, wheel, chart package and binary is
  stored under that commit's nine-character revision, and the store holds exactly the
  declared wheels, one chart package and one binary for it

#### Scenario: An image was built from another wheelhouse

- **WHEN** the wheelhouse changes after the load built its images, or an image's
  wheelhouse label differs from the wheelhouse being loaded
- **THEN** the load uploads nothing and names the image or the wheelhouse

#### Scenario: A revision is reloaded after a version changed

- **WHEN** a revision is loaded again with a wheel at a different version
- **THEN** the store holds only the new load's wheels, chart package and binary for that
  revision

#### Scenario: A reload fails after removing the stored files

- **WHEN** a reload fails after removing the revision's stored files and before
  uploading all of them
- **THEN** the revision holds no file from the earlier load beside the new load's, and
  lacks the files not yet uploaded

### Requirement: One declaration of release components

The distributions, service images, chart and binary a marketplace release comprises, and
the development images a release candidate's validation runs, MUST have exactly one
declaration, `manifests/release-components.json`. Its release components MUST be only
what a release ships; development images are listed apart and are not release
components. A package whose candidate bytes cannot be stored under the revision MUST NOT
be a release component. Every category MUST be present except the npm package's, which
is absent until the package is declared and MUST NOT be present and empty; a reader MUST
refuse a missing or unknown category and a duplicated entry. Each image MUST be declared
by its published name and its local build name. The publish targets, the lanes' release-image check and image pull, and the
binary build MUST read it, and the packaging check MUST refuse a second list of
components or development images in a workflow, publish target or lane target.

#### Scenario: A component is added

- **WHEN** a service image or distribution joins the release
- **THEN** one declaration is edited beside the component's own build, every publish
  target loads it without a second edit, and the packaging tests fail while the
  candidate build does not build it

#### Scenario: A publish target names its own list

- **WHEN** a publish target or workflow lists distributions, images, the chart or the
  binary itself
- **THEN** the packaging check fails and names it

### Requirement: Every declared image's build writes its revision tag

A build with no image suffix MUST tag each declared image as `arkhai:<local>-<rev9>`
beside its bare tag, where `<rev9>` is the nine-character revision of HEAD. Every
Makefile that computes a revision MUST compute it with `git rev-parse --short=9`, and the
packaging check MUST refuse a `git rev-parse --short` without `=9` in any Makefile.

#### Scenario: A declared image is built

- **WHEN** any declared image is built with no image suffix
- **THEN** its local revision tag exists and names the built image

#### Scenario: A Makefile abbreviates the revision by Git's default

- **WHEN** a Makefile computes a revision with `git rev-parse --short` and no length
- **THEN** the packaging check fails and names the Makefile

### Requirement: The chart names no release

The deployment chart's version MUST follow the chart's own semver and change only when
the chart's packaged files change. Its default values MUST NOT name a release version, a
revision-suffixed tag or a digest, and a chart MUST NOT declare an `appVersion`. Each of
the deployment chart's dependency entries MUST name its subchart's own version.

#### Scenario: A subchart's version changes

- **WHEN** a subchart's `Chart.yaml` version differs from the version the deployment
  chart's dependency entry names for it
- **THEN** the chart's tests fail and name the subchart

#### Scenario: Two releases share an unchanged chart

- **WHEN** two marketplace releases are cut and the chart did not change between them
- **THEN** both bills of materials name the same chart version and content digest

#### Scenario: The chart's defaults are rendered

- **WHEN** the chart is rendered with its default values
- **THEN** no image reference carries a semver-shaped tag, a revision suffix or a digest

### Requirement: Wheels build with a pinned backend

The wheel build backend MUST be pinned exactly in one root declaration beside
`.python-version`, which every build target applies. The packaging check MUST refuse a
project with any `[build-system]` requirement that declaration does not pin.

#### Scenario: A project declares an unconstrained build requirement

- **WHEN** a project's `[build-system]` requires a backend or plugin the root declaration
  does not pin
- **THEN** the packaging check fails and names the project and the requirement

#### Scenario: The pin moves

- **WHEN** the pinned backend version changes
- **THEN** every declared wheel's bytes change, and the version check refuses each
  distribution whose version was not bumped

### Requirement: A version changes when its contents change

`make check-release-versions` MUST read the bill of materials at every `marketplace-v*`
tag carrying one, except the tag being checked, and refuse a layout it does not know. It
MUST refuse a wheel whose distribution and version an earlier record names with a
different SHA-256, or a chart whose version an earlier record names with a different
content digest. When a candidate is loaded, its subject is the wheelhouse the load built
and the chart packaged with the pinned Helm, whose content digest is computed over the
packaged files; a package storing a path more than once, or a file Git ignores under
the chart's directory, MUST be refused rather than digested. At the cut, its subject is
the release's own bill of materials, and it MUST NOT need a build. With no other bill of
materials it MUST pass and say so. It
compares the release tags the checkout holds, and its result MUST name every tag it
compared. It guards the versions recorded releases name and reads no package registry;
it is not a guard against versions a registry received by other means.

#### Scenario: A wheel changed without a version bump

- **WHEN** a built wheel has the previous release's version and different bytes
- **THEN** the check fails and names the wheel

#### Scenario: An older version is reused with different bytes

- **WHEN** a built wheel has a version released two releases earlier, absent from the
  previous release, with different bytes
- **THEN** the check fails and names the wheel and the release that recorded it

#### Scenario: The chart changed without a version bump

- **WHEN** the packaged chart has the previous release's version and a different content
  digest
- **THEN** the check fails and names the chart

#### Scenario: The check runs at the cut

- **WHEN** the release's tag exists locally and the check runs against it
- **THEN** it compares the tag's own bill of materials with every other release's,
  without building, and never with itself

#### Scenario: No earlier release carries a record

- **WHEN** no `marketplace-v*` tag carries a bill of materials
- **THEN** the check passes and says that no earlier record exists

### Requirement: A marketplace release is recorded by a tagged commit on its release branch

A marketplace release MUST be recorded as a `releases/<semver>` branch at a
default-branch commit, one commit on it adding only `manifests/release-bom.cdx.json`, and
a `marketplace-v<semver>` tag on that commit. `make check-release-record` MUST refuse a
record of any other shape, one whose source revision is not the branch point or whose
version is not the tag's, one whose components are not exactly the release components
the declaration at the branch point declares, each once, or one the version check
refuses with the record as its subject.

#### Scenario: A well-formed record is checked

- **WHEN** the tag's commit adds only the bill of materials on a release branch cut at a
  default-branch commit, and the document names every declared component
- **THEN** the record check passes

#### Scenario: The release commit changes another file

- **WHEN** the tag's commit changes any path besides the bill of materials
- **THEN** the record check fails and names the path

#### Scenario: The release branch has grown past its record

- **WHEN** a `releases/<semver>` branch, locally or as any remote-tracking branch, is at a
  commit other than the tag's
- **THEN** the record check fails and names the branch and its commit

#### Scenario: The record names an undeclared or duplicated component

- **WHEN** the bill of materials names a component the declaration does not declare, a
  development image, or one component twice
- **THEN** the record check fails and names each such component

### Requirement: The release bill of materials holds content identities only

The bill of materials MUST be CycloneDX 1.6 in layout 1. Its subject carries the release
semver, the layout and the full source revision. Each wheel carries its version and
SHA-256, each image its manifest digest, the chart its version and the content digest of
its packaged files, the binary its SHA-256, and a declared npm package its version and
the SHA-512 of its tarball. It MUST NOT
name a registry host, project or path; the record check refuses any field or URL layout 1
does not admit.

#### Scenario: A bill of materials names a registry

- **WHEN** the release commit's bill of materials carries a purl with a `repository_url`
  or any URL but the repository's public vcs link
- **THEN** the record check fails and names the component

#### Scenario: A product version is assigned

- **WHEN** a release candidate is promoted under a semver
- **THEN** the bill of materials carries the semver on its subject, and every wheel and
  the chart keep the versions they were built with

### Requirement: A local lane can run a release candidate's images

With `RELEASE_IMAGES=1`, a local end-to-end lane MUST build no declared release image,
MUST fail naming each declared release image it runs that is missing locally as
`arkhai:<local><IMAGE_SUFFIX>`, MUST fail naming each declared release image its Compose
files run without the suffix, and MUST refuse an empty suffix. After its stack starts it
MUST record each release image it runs by published name and manifest digest, failing an
image without exactly one repo digest from a registry, a release image its Compose files
run that no running container runs, and a lane running none of the candidate's release
images. A repo digest in the local `arkhai` repository names no registry and MUST NOT be
counted. `pull-release-images`, given a registry and a
suffix, MUST pull each declared release image by its published name and the suffix, and
tag it `arkhai:<local><IMAGE_SUFFIX>`.

#### Scenario: A candidate's images are pulled for a lane

- **WHEN** `pull-release-images` runs with a registry and a candidate's suffix
- **THEN** each declared release image is present locally as
  `arkhai:<local><IMAGE_SUFFIX>`, carrying the repo digest it was pulled by

#### Scenario: A lane runs a candidate's pulled images

- **WHEN** a lane runs with `RELEASE_IMAGES=1` and the candidate's suffix, its release
  images present locally
- **THEN** it builds none of them, and its record names each by published name with the
  manifest digest its container runs

#### Scenario: A release image is missing

- **WHEN** a lane runs with `RELEASE_IMAGES=1` and one of its release images is absent
- **THEN** the lane fails before starting its stack and names the image

#### Scenario: A lane's Compose files name a release image without the suffix

- **WHEN** a lane runs with `RELEASE_IMAGES=1` and its Compose files name a declared release
  image by its bare tag
- **THEN** the lane fails before starting its stack and names the image

#### Scenario: A release image the lane runs has no running container

- **WHEN** a lane's stack is up with `RELEASE_IMAGES=1` and a release image its Compose files
  run has no running container
- **THEN** no record is written, and the lane fails naming the image

#### Scenario: A release image has only a local repo digest

- **WHEN** a release image the lane runs has repo digests only in the local `arkhai`
  repository
- **THEN** no record is written, and the lane fails naming the image

### Requirement: The release binary is the buyer CLI with every declared buyer domain

The release's `market` binary MUST freeze the same entry point as the published buyer
CLI, and MUST bundle exactly the buyer CLI and every declared distribution that
registers a `market.buyer_domains` entry point. It MUST be built in a build image pinned
by digest, from a committed lock installed as every image installs one, with every
repository distribution from the wheelhouse. The packaging check MUST refuse a binary
project whose dependencies differ from that set, naming each missing and each extra
distribution. A published distribution MUST NOT depend on the freezing tool at run time.

#### Scenario: The binary is built

- **WHEN** the release binary is built
- **THEN** `market plugins` in the build image lists every declared buyer domain

#### Scenario: A declared buyer domain is missing from the binary

- **WHEN** a declared distribution registers a `market.buyer_domains` entry point and
  the binary's project does not depend on it
- **THEN** the packaging check fails and names it

#### Scenario: The binary bundles an undeclared distribution

- **WHEN** the binary's project depends on a distribution that is neither the buyer CLI
  nor a declared buyer domain
- **THEN** the packaging check fails and names it

### Requirement: Committed configuration outside the lanes never injects time

A static check MUST refuse `"injected"` as any party's time source in committed configuration outside the lanes' own: chart defaults, the local Helm release's values, production examples and shipped presets. The local Helm release MUST run on wall time; its validation scenarios MUST run in wall mode.

#### Scenario: A production example sets injected time

- **WHEN** a chart's production example values set a storefront's `[Time] source` to `"injected"`
- **THEN** the static check fails naming the file and the party

#### Scenario: The local release is validated

- **WHEN** pre-review validation runs its scenarios against the local Helm release
- **THEN** the session reads the status of every party the run's profile names, as `test-compatibility`'s "A run uses one time source throughout" lists them, and finds each on wall time, and the scenarios set no time

### Requirement: The VM storefront chart ships a production example offering on-demand and spot

The VM storefront chart MUST ship a production example values file whose agent settles
in `arkhai.payments.v1` in live mode, declares rate servicing for `charged` and
`returned` with no setup charge, states a finite default listing horizon, and publishes
an on-demand and a spot recurring clause whose payments clause sets
`delivery_deadline_seconds` and a dispute window covering that deadline plus the
authority's minimum filing window. The example MUST render, its
rendered storefront configuration MUST pass the storefront's startup check, and it MUST
set no injected time.

#### Scenario: The production example is rendered

- **WHEN** the chart render tests render the VM storefront chart with its production
  example
- **THEN** the render succeeds and the storefront's startup check accepts the rendered
  configuration

#### Scenario: The production example publishes both recurring options

- **WHEN** the rendered example's configuration is loaded and its recurring clauses are
  derived against a representative dispute authority advertisement under the example's
  own default listing horizon
- **THEN** an on-demand and a spot option are published, each with the clause's delivery
  deadline, a dispute window covering it plus the authority's minimum filing window, and
  the `charged` and `returned` treatments, and no clause is refused

#### Scenario: The production example withdraws rate servicing

- **WHEN** an operator removes the example's `rate_servicing` table
- **THEN** the storefront publishes no recurring option and continues servicing the rate
  deals it already holds

### Requirement: Local inference stack composition

The development stack MUST be able to stand up the inference market beside the
compute and API-credits markets: a registry instance selecting the packaged
`inference` filter specification by path, with its own authority identity, the inference authority,
the metering service in front of a model server, and the inference storefront. Each
signing role MUST have its own development credential supplied through an
explicit, role-scoped reference, and a signing role's credential MUST NOT be
committed in a stack definition. A lane overlay MAY state a public development
control token, labelled as one. The stack MUST run without a GPU and without
fetching a model from an external host.

#### Scenario: The full stack is brought up

- **WHEN** a contributor brings up the root development stack with the
  development identities
- **THEN** three registry instances serve three schema identities, and the
  inference authority, meter, model server, and storefront report healthy

#### Scenario: The inference stack is brought up alone

- **WHEN** a contributor brings up the inference wrapper
- **THEN** the development chain and the inference services start with no VM or
  API-credits service

#### Scenario: A development credential is missing

- **WHEN** a required inference credential reference is unset
- **THEN** the stack refuses to start naming the missing reference

#### Scenario: A real model server is wanted locally

- **WHEN** a contributor selects the stack's model-server profile
- **THEN** the meter forwards to that model server and no other service's
  configuration changes

### Requirement: Every migration chain declares its floor

Every in-house migration chain MUST declare a floor: the release it is supported from, by name, and the migration IDs that release's chain recorded. Chains MAY declare different floors. A chain with no earlier history MUST declare the floor `0.0.0`, recording no migration, and adopts no database. The shared migration engine MUST refuse to construct a chain that declares no floor. Each refusal of a database older than the floor MUST name the floor release, the registry's included. The migration command's `--check` mode MUST list, for a database awaiting adoption, the baselines it would record, the floor release whose records it replaces, by name, every recorded migration adoption would remove beyond the floor's, and the pending migrations.

#### Scenario: A chain without a floor cannot be built

- **WHEN** a service's composition declares its migration chain without a floor
- **THEN** constructing the chain fails, so the service's migration command and its startup check cannot run

#### Scenario: A chain whose floor is 0.0.0 meets a database it did not build

- **WHEN** a chain whose floor is `0.0.0` checks a non-empty database recording none of its baselines
- **THEN** it reports the database unsupported, as not built by its migrations, and adopts nothing

#### Scenario: An operator previews adopting an upgraded database

- **WHEN** an operator runs the VM storefront's migration command with `--check` against a database an earlier release built and v0.3.0 then ran on
- **THEN** it lists the baselines to be adopted, names marketplace 0.3.0 as the floor release whose records adoption replaces, lists each recorded migration adoption would remove beyond the floor's, and the pending migrations, changes nothing, and exits unsuccessfully

### Requirement: Typed configuration metadata generates templates, validation and references

Typed configuration metadata MUST generate role-appropriate init templates, dotted-path
editing validation, environment schema fragments, and reference tables. Generated
outputs MUST be checked for drift in CI and MUST omit secret values and fields not
applicable to the role.

#### Scenario: Mechanism field changes

- **WHEN** a mechanism's typed configuration adds or removes an operator field
- **THEN** drift validation requires the applicable templates, environment schema
  fragments and reference output to change together

### Requirement: A migration that frees space is followed by compaction

A migration MAY declare that it frees space. When a migration so declared is applied to
a SQLite database, the service's migration command MUST compact the database with
`VACUUM` after applying the chain, outside any transaction, before the application
starts; the check mode MUST NOT compact. The release that introduces the version 3
request profile MUST drop the version 2 replay tables — the storefronts'
`auth_replay_reservations`, the provisioning service's
`provisioning_replay_reservations`, and the registry's `publisher_replay_reservations` —
by such a migration, or for the registry by an Alembic revision.

#### Scenario: A storefront upgrades from marketplace 0.4.0

- **WHEN** a storefront's migration command applies the migration dropping `auth_replay_reservations` to a database holding it
- **THEN** the table is gone, the database file is compacted to its remaining data, and the application starts afterwards

#### Scenario: An operator previews the upgrade

- **WHEN** the migration command runs with `--check` against that database
- **THEN** it lists the pending migration and neither drops nor compacts anything

### Requirement: The deal-lifecycle transport rows are deleted on upgrade

The deal-lifecycle routes MUST NOT keep a reservation of their own beside the admission
core's. A migration in deal-servicing's chain MUST delete the `_lifecycle_transport`
rows earlier releases wrote into `servicing_operations`, declared as freeing space, and
MUST leave every other row and every lifecycle evidence item in place.

#### Scenario: A storefront upgrades with lifecycle transport rows

- **WHEN** a storefront database holding `_lifecycle_transport` rows from marketplace 0.4.0 is migrated
- **THEN** those rows are gone, the deal's operation rows and lifecycle evidence remain, and the SQLite file is compacted after the chain applies

### Requirement: The authenticated-request replay table belongs to its kit

The authenticated-request replay table MUST be created by migrations the
authenticated-requests kit exports, composed into each authority's chain in its fixed
order, and mirrored in the registry by an Alembic revision. Each authority MUST hold the
table in its own database.

#### Scenario: A fresh provisioning database is migrated

- **WHEN** the provisioning service's migration command runs against an empty database
- **THEN** the replay table is created by the kit's migration in the chain's order, and no table is created when a store opens

### Requirement: Api-family stacks register routes by document

Each development stack and end-to-end lane that runs an api-family authority MUST
register its routes through a route-definitions document mounted at the path the
authority's configuration names, and its storefront MUST state its offers in
configuration; a stack MUST NOT register a route or publish a listing through a seller's
request. Each Compose development stack and end-to-end lane MUST order its storefront's
start after its authority reports healthy, which the authority does only after applying
its route-definitions document; a storefront started while its authority is unreachable
still starts. A Helm release MUST NOT order the storefront's start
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

- **WHEN** the local Helm release runs an api-family domain's authority, API credits' or
  inference's, with its mounted route document and its storefront
- **THEN** the storefront's start is not ordered after the authority's, and it publishes
  the routes' listings once the authority answers

### Requirement: A deployed API-credit pair is upgraded to routes

An upgrade of a Compose deployment holding an API-credit storefront and service that a
release without routes ran MUST keep the service's keys, grants, balances, and quota
declarations and the storefront's listings and bindings. The service's route-definitions
document MUST be able to name an existing quota resource as a route, whatever identity the
earlier release admitted for it, which adopts its declaration and adds its address. A
storefront of the earlier release that requests an issuance from the upgraded service MUST
be answered as the earlier service answered it.

#### Scenario: The operator names existing quota resources as routes

- **WHEN** the upgraded credits service starts with a route-definitions document naming
  each quota resource the earlier release declared
- **THEN** each becomes a route with its address, and every key, grant, and balance is as
  it was

#### Scenario: The route document names another service than the grants record

- **WHEN** the upgraded credits service starts with a route-definitions document naming,
  for an existing quota resource, a service none of its grants records
- **THEN** the service stops naming the services recorded, and every key, grant, and
  balance is as it was

#### Scenario: The earlier storefront meets the upgraded service

- **WHEN** a storefront of the earlier release requests an issuance from the upgraded
  credits service before it is itself upgraded
- **THEN** the key is issued and the answer is one that storefront accepts

#### Scenario: A purchase granted before the upgrade is repeated after it

- **WHEN** the upgraded storefront repeats an issuance the earlier service granted, whose
  answer was lost
- **THEN** the purchase is delivered with its route's address

#### Scenario: The storefront is upgraded after the service

- **WHEN** the upgraded storefront starts with offers for the services those routes
  register
- **THEN** each listing the earlier release published closes with its row kept, and a
  listing derived from each route is published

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

- **WHEN** the local release runs inference with its meter in front of a model stub, which
  serves its controls behind the token of a Secret the release names, and the inference deal
  scenario runs against it
- **THEN** a buyer discovers the listing, buys a key and calls the model through the meter,
  a request bounded past the key's allowance is refused, the buyer tops the key up and
  calls again, reads a stream the stub held, and the stage needing injected time reports
  blocked on the wall-time release
- **AND** a request the stub fails is charged nothing, and a settle sent twice is debited once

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
and `time.control_token`, the last two also as one joined key, which the meter's loader reads
as the nested setting. It MUST require a stated `authority` to be a mapping or `null`, since
the chart writes into it, and MUST otherwise leave `config` untyped. The chart MUST write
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

### Requirement: An inference seller's stack is generated from one document

The repository MUST publish a tool that generates an inference seller's Compose stack
from one document the seller edits, with no repository checkout. From that document it
MUST write the authority's profile and route-definitions document, the metering service's
profile, the storefront's public configuration, the Compose file and the values that file
reads, each in a form the service it is for already reads. A fact two services state MUST
be written to both from the one document: each service's public identity wherever another
trusts it, each model's route identity, served name and public address, and the
storefront's and the registry's addresses the metering service gives a buyer refused for
credit.

Generation MUST validate the whole document before it writes, MUST name every problem it
finds, an unknown section or key, a document naming no model, and two models that share a
served name or a route identity among them, and MUST write nothing where there is one.
It MUST read no network and MUST print no secret. Repeating it on an unchanged document
MUST change no file.

The seller MUST state the image repository and the release whose images the stack runs,
and generation MUST refuse a document without either rather than assume one. Generation
MUST report the tool's own version beside the stated release.

Prices and sales limits MUST be stated in whole units of the settlement token beside the
token's decimals. Generation MUST convert them to base units exactly, MUST refuse a sales
limit finer than a base unit, MUST keep a usage price's fraction of one, and MUST report
both forms. Where a model states no price for cached prompt tokens, generation MUST write
its prompt price for them.

Generation MUST refuse a public address, or the registry's, that is not `https` unless the
document states that plain HTTP is allowed. It MUST refuse a document that no longer names
a model it generated before, naming withdrawal as the way to stop selling it. Where the
generated route-definitions document is missing, generation knows those models by the
route identities in the metering service's profile alone, and it MUST warn where that
profile is missing too and another generated file remains. It MUST refuse a document that
names the stack another project than the one it was last generated under, naming both and
what is lost. A withdrawn model MUST keep its route, disabled, and generation MUST report
that keys already sold on it stop being served.

#### Scenario: A seller generates a stack

- **WHEN** a seller generates from a complete document naming one model
- **THEN** each service's own loader accepts its generated configuration, the storefront
  and the meter trust the authority's generated identity, and the model has one route, one
  meter entry and one offer naming the same service

#### Scenario: A document has several problems

- **WHEN** a document has an unknown section, a blank image release and a sales limit
  finer than a base unit
- **THEN** generation names all three and changes no file

#### Scenario: A price is converted

- **WHEN** a model's prompt price is `0.10` per million tokens in a token of six decimals
- **THEN** its offer states `100000` base units per million prompt tokens, and generation
  reports both forms

#### Scenario: A price is finer than a base unit

- **WHEN** a model's prompt price is `0.075` per million tokens in a token of two decimals
- **THEN** its offer states `7.5` base units per million prompt tokens

#### Scenario: A model states no price for cached prompt tokens

- **WHEN** a model states a prompt price and a completion price alone
- **THEN** its offer prices cached prompt tokens at the prompt price, and generation
  reports that rate

#### Scenario: A document names no model

- **WHEN** a document has no model
- **THEN** generation refuses, saying so, and writes nothing

#### Scenario: A model is removed from the document

- **WHEN** a seller deletes a model generated before and generates again
- **THEN** generation refuses, naming the model and how to withdraw it, and changes no
  file

#### Scenario: A model is withdrawn

- **WHEN** a seller marks a generated model as not enabled and generates again
- **THEN** the route-definitions document holds its route disabled, and generation reports
  that keys already sold on the model stop being served

#### Scenario: The project is renamed

- **WHEN** a seller changes the document's project after generating and generates again
- **THEN** generation refuses, naming both projects and that keys sold on the stack would
  stop working, and changes no file

#### Scenario: A public address is plain HTTP

- **WHEN** the meter's public address is `http` and the document does not allow it
- **THEN** generation refuses, naming the address

### Requirement: A generated seller stack runs the seller's three inference services

The generated stack MUST run the inference authority, the metering service and the
inference storefront from release images, and no registry, chain or model server. A model
server MUST be one the seller names by address, and the stack MUST NOT publish that
address to buyers.

The oldest Docker Compose the stack supports is 2.29.4, and the seller's instructions MUST
state it. A service in it MUST NOT wait for another to be ready. Where `docker compose
stop` or `docker compose down` stops the whole stack, and where a `docker compose up`
replaces the authority, the metering service MUST be stopped first and MUST have exited.
Containers MUST take from their environment only the variables that select configuration,
and the storefront its signing credential. The metering service's stop period MUST exceed
the authority's default usage hold, so that a stopped meter finishes the requests it is
serving and, while the authority answers, their settles. A change to a file a service is
given MUST replace that service's container when the stack is next brought up after
generation has run again. The services' databases MUST survive a container's replacement
and a change of the seller's directory's name or place on its host, and two sellers
created on one host MUST NOT share them.

The storefront's and the metering service's ports MUST bind to the host's loopback
address unless the document states another address, and the authority MUST publish no
port.

#### Scenario: A generated stack publishes its models

- **WHEN** a generated stack is brought up beside a registry and a chain it can reach
- **THEN** its three services report healthy, the registry holds an open listing for each
  enabled model, and the metering service lists each one

#### Scenario: A route changes

- **WHEN** a seller changes one model's sales limit, generates again and brings the stack
  up
- **THEN** the authority's container is replaced and the authority holds the changed route

#### Scenario: A stack is stopped while it serves a request

- **WHEN** a seller stops the whole stack with `docker compose stop` while the metering
  service is serving a request
- **THEN** the authority is stopped only after the metering service has finished the
  request, reported its usage and exited

#### Scenario: The seller's directory is renamed

- **WHEN** a seller renames the directory of a stack that has sold keys and brings it up
  again
- **THEN** the authority and the storefront open the databases they had

#### Scenario: The seller states a listen address

- **WHEN** a document states a listen address for the storefront
- **THEN** the storefront's port binds to that address alone

#### Scenario: The host is reached from another machine

- **WHEN** a generated stack runs with its default ports and no ingress
- **THEN** none of its services answers on the host's external addresses

### Requirement: A generated seller holds its own keys

Creating a seller MUST generate a separate signing key for the authority, the metering
service and the storefront, in a directory only the seller's own user can enter, and MUST
refuse a directory that exists. A generated public configuration file MUST hold no secret,
and each service MUST be given only its own secrets. A chain node's address that
carries a key MUST have a place in the storefront's secret overlay, and the document a
created seller holds MUST name that place. Generation MUST refuse a document whose node
address, read as a URL, states a user name or a password, and MUST NOT print them.

The wallet key MUST be the seller's own: the tool MUST NOT generate one, and generation
MUST refuse while it is blank or malformed and MUST report the address of the account it
controls.

Creating a seller MUST read the named registry's signed descriptor, over plain HTTP only
where the seller allows it for that run, MUST verify it, MUST show the operator and key it
names, and MUST record them as the registry's pin. It MUST refuse a registry of another
schema. The pin MUST change only where the seller changes it.

#### Scenario: A seller is created

- **WHEN** a seller creates a directory against an inference registry
- **THEN** it holds three signing keys in a directory closed to other users, and a document
  pinning the registry's authority and key

#### Scenario: The directory exists

- **WHEN** a seller creates a directory that already exists
- **THEN** the command refuses and changes nothing in it

#### Scenario: The wallet key is blank

- **WHEN** a seller generates before supplying the wallet key
- **THEN** generation refuses, naming the file and the setting, and writes nothing

#### Scenario: The node's address carries a key

- **WHEN** a seller states the node's address without its key in the document and whole in
  the storefront's secret overlay, and generates
- **THEN** the storefront uses the overlay's address, and no generated file holds the key

#### Scenario: The registry lists another schema

- **WHEN** a seller names a registry whose descriptor states a compute schema
- **THEN** the command refuses, naming both schemas, and creates nothing

### Requirement: A seller's check states what it observed

The tool MUST offer a check of a running generated stack that changes nothing. Through the
public addresses the document states, it MUST verify the storefront's signed status
against the seller's own storefront identity, MUST report what a degraded status names,
and MUST report each enabled model the metering service does not list. It MUST read the
pinned registry's open listings under the storefront's identity and MUST report each
enabled model they lack, with the storefront's reason where the storefront holds no open
listing for it and reports one, and as not taken by the registry where it holds one. It
MUST report each withdrawn model that the storefront, the registry or the metering service
still offers, and MUST NOT say that nothing is on sale on the document's word alone. It
MUST report a paused storefront, and an enabled model whose listing is paused. It MUST
report generated files that are not what generation would now write, naming them. It MUST
report a public name resolving to an address that is not globally reachable, a private or
loopback one among them, as a problem unless the seller allows it for that run.

The check MUST report a public address that does not answer as not confirmed from this
host, apart from one that answers with another identity. It MUST report every problem it
finds and MUST fail where there is one, an unconfirmed address included. Before anything
is generated it MUST fail, saying so. It MUST state that it ran from the seller's own
host, and MUST NOT report the stack as reachable from other networks.

#### Scenario: A stack is selling

- **WHEN** a seller checks a stack whose storefront is healthy, and whose enabled models
  the registry lists open and the metering service serves
- **THEN** the check passes, and asks the seller to open a named address from another
  network

#### Scenario: A public name reaches another host

- **WHEN** the storefront's public address is answered by a storefront with another
  identity
- **THEN** the check fails, naming the address

#### Scenario: A model is not listed

- **WHEN** the storefront derives no listing for an enabled model
- **THEN** the check fails, naming the model and the reason the storefront reports

#### Scenario: The registry did not take a listing

- **WHEN** the storefront holds an open listing for an enabled model and the registry
  holds none
- **THEN** the check fails, naming the model and the registry

#### Scenario: A withdrawn model is still on sale

- **WHEN** the document withdraws a model and the storefront still holds its listing open, or
  the registry still lists it, or the metering service still serves it
- **THEN** the check fails, naming the model and where it is still offered

#### Scenario: A change was not generated

- **WHEN** a seller changes a price in the document and checks without generating again
- **THEN** the check fails, naming the generated files that would change and how to apply the
  change

#### Scenario: The storefront is degraded

- **WHEN** the storefront's status reports a settlement mechanism that is not ready
- **THEN** the check fails, naming the mechanism

#### Scenario: A public address does not answer from the seller's host

- **WHEN** a connection from the seller's host to the storefront's public address fails
- **THEN** the check fails, says the address is not confirmed from this host and how to
  test it from another network, and still reports what the registry lists

#### Scenario: A public name resolves to a private address

- **WHEN** the meter's public name resolves to a private address
- **THEN** the check fails, naming the name and the address, unless that run allows private
  addresses

## Evidence

- Configurable registry endpoints and independently composed service stacks: core buyer registry configuration plus domain Compose and Helm manifests.
- Service-owned persistence, each service's migration command and `--check`, and its startup check refusing absent, behind, ahead and unsupported databases: `provisioning/compute/service/tests/integration/test_database.py`; the family authority library's `domains/api/authority/tests/integration/test_migrations.py`, with `tests/integration/test_migrations.py` under `domains/apicredits/service` and `domains/inference/service` for each root's command; `test_migrate_command.py` and `test_store_open.py` under each storefront's `tests/integration/`; the registry's `core/registry/tests/integration/test_migrations.py` and `core/registry/tests/unit/test_migration_states.py`.
- The shared engine — classification, refusal messages, atomic recording under every transaction control, adoption, the read-only check, and `schema_snapshot`: `kit/schema-migrations/tests/unit/` and `kit/schema-migrations/tests/integration/`.
- Each chain reproducing its v0.3.0 floor fixture, adoption keeping rows, and the migrations after the baseline: `test_migration_chain.py` under `provisioning/compute/service/tests/integration/` and the VM, bare-metal and API-credit storefronts' `tests/integration/`, beside each of those services' `tests/fixtures/v0_3_0_floor/`; the family storefront chain the inference storefront composes: `domains/api/selling/tests/integration/test_migrations.py`; the shared storefront baselines against the bare-metal floor: `domains/bare_metal/storefront/tests/integration/test_shared_baselines.py`; deal servicing's store-open schema: `kit/deal-servicing/tests/integration/test_servicing_schema.py`.
- The migration init containers: `helm/charts/provisioning/tests/test_render.py`, `helm/charts/storefront/tests/test_render.py`, `helm/charts/bare-metal-storefront/tests/test_render.py`, `helm/charts/registry/tests/test_render.py`, and, for each api-family domain's storefront and authority, `helm/charts/api-family-storefront/tests/test_render.py` and `helm/charts/api-family-authority/tests/test_render.py`.
- The api-family domains' charts and aliases: the two family charts' `test_render.py`, each reading its rendered configuration with both domains' own loaders; `helm/tests/test_api_credit_aliases.py` and `helm/tests/test_inference_aliases.py`; and both local releases in `helm/tests/test_release_topology.py`, which also holds each registry's smoke test to its own instance.
- The inference meter's chart — its profile, routes, credentials, probes, drain and grace period, refusals and Helm test, and its profile read with the meter's own loader: `helm/charts/inference-meter/tests/test_render.py`.
- The inference seller's generated stack — the document, its refusals and conversions, the keys and their modes, the rendered files, and the check over its clients' own models: `domains/inference/seller/tests/unit/`; each rendered file read by its service's own loader: `domains/inference/seller/tests/integration/test_service_loaders.py`; the packaged Compose file's order, stop period, ports, environments, replacement and volumes: `scripts/tests/test_inference_seller_compose.py`.
- A generated seller stack running on committed inputs: `make test-inference-seller-stack`, run by hand, which starts one, requires its check to pass, applies a changed sales limit, sells a key to a buyer and requires the charge of its request, stops the stack while its meter serves a stream and requires that stream whole and charged, and requires the order of both stops; its script's own tests, `scripts/tests/test_inference_seller_stack.py`; and its inputs held to the development stack's, `scripts/tests/test_committed_stack_values.py`.
- A stopped meter finishing the stream it serves and settling it, and a meter starting unready and recovering while its authority is away: `domains/inference/meter-service/tests/integration/test_shutdown.py` and `test_readiness.py`.
- Migration reading no operational configuration, the same database migrated under two configurations to equal schema and rows: `provisioning/compute/service/tests/integration/test_migration_reads_no_configuration.py`, `domains/apicredits/service/tests/integration/test_migrations.py`, each storefront's `test_migrate_command.py`, and `core/registry/tests/integration/test_migrations.py`.
- The provisioning chart's `configFiles` rendered, mounted, and named in the profile, exact content and names, and refused names: `helm/charts/provisioning/tests/test_render.py`.
- Wheel-directory dependency resolution without parent-path UV sources: package `pyproject.toml` files and package Makefiles using `--find-links`.
- Package architecture in the packaging check: `make check-architecture`, `scripts/check_architecture_*.py`, and `scripts/tests/test_check_architecture.py`.
- Derived internal-package refresh for environments, images, and locks: `scripts/uv_project.py`, `scripts/tests/test_uv_project.py`, every `reinit` target, and every Dockerfile that copies `.dist`.
- Packaging checks: `scripts/check_uv_setup.py`, `scripts/check_locks.py`, `scripts/check_python_version.py` and their tests under `scripts/tests/`; `make check-packaging`.
- One project layout: `scripts/check_project_layout.py` and its tests; every project's `[tool.hatch.build.targets.wheel]`.
- One Python version: the root `.python-version`, the `UV_PYTHON` export in each Makefile that runs uv, and the CI step that sets it.
- Extracted compute API/worker packaging and image lifecycle: `provisioning/compute/service/pyproject.toml`, `provisioning/compute/service/Dockerfile`, and its composition, worker, and image smoke tests.
- Explicit contribution configuration and secret-free render surfaces: `domains/vms/storefront/tests/unit/test_config_loader.py`, `test_cli.py`, `helm/charts/storefront/templates/tests/storefront-environment-test.yaml`, and Helm schema fixtures.
- Bare-metal staged-wheel/image boundary and installed contribution: `domains/bare_metal/storefront/pyproject.toml`, `domains/bare_metal/storefront/Dockerfile`, `domains/bare_metal/storefront/tests/test_package.py`, `test_import_boundaries.py`, and `test_app_composition.py`.

The registry's PostgreSQL cutover and its rollout remain proposed.
