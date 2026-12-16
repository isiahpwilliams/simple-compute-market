# Design — an inference seller's stack is generated from one file

## Context

The inference domain's seller side is three services, each a release image
(`manifests/release-components.json`): the authority (`inference-service`), the metering
service (`inference-meter`) and the storefront (`inference-storefront`). Buyers reach two
of them, the storefront to buy and the meter to send their requests.

Nothing a seller can install configures them. The repository's own stack
(`domains/inference/compose.yml`) cannot be handed to a seller: it adds a registry and a
model stub, waits on a development chain, and sets the authority's trusted principals to
development keys in `INFERENCE_TRUSTED_PRINCIPALS`, which outranks any file a seller
mounts.

What makes the configuration hard to write by hand is that its parts repeat each other:

- The authority's public key is stated three times: in the storefront's
  `[credits.expected_authorities]` and `[capacity.sites.default.expected_authorities]`,
  and in the meter's `authority.principals`. The authority names the other two services'
  keys in turn.
- Each model is stated three times: in the authority's route-definitions document, in the
  meter's `routes`, and in the storefront's `[[offers]]`.
- Usage prices are in the token's base units, so $0.10 per million tokens is `"100000"`
  in a token of six decimals.

One mismatch leaves a stack that starts and sells nothing.

Facts the design rests on:

- The storefront and the meter start while the authority is unreachable, and go on once
  it answers (`deployment-state`, "A deployment does not wait on a service's
  dependencies").
- The authority and the meter each read their key from a file their configuration names,
  without checking its mode, and run as uid 1000. The storefront takes its key from
  `ARKHAI_IDENTITY_CREDENTIAL`, the exception `AGENTS.md` declares.
- The meter finishes the requests it is serving, and their settles, before it stops; one
  killed earlier loses those settles. It gives up a settle after about two seconds of
  refused connections, so a settle that falls due while the authority is down is lost too.
- A storefront keeps a listing open when a registry does not take it, for a later pass to
  repair, and its status's `registry` check only probes that the registry answers. An open
  listing at the storefront is therefore no proof that buyers can find it.
- A usage rate an option does not state is zero, and the meter counts the cached prompt
  tokens a model server reports apart from the rest of the prompt.
- The authority keeps a route its document stops naming. A route withdrawn by
  `enabled: false` closes its listing, and the meter then refuses requests on the keys
  already sold on it (`docs/operator-handbook.md`, "Route definitions" and "The inference
  meter").
- A storefront refuses an inference option whose purchase rate is not exactly one base
  unit per credit (`domains/inference/src/arkhai_inference/listings/pricing.py`). It
  reads the token's decimals from the chain.
- A release's images go to a public registry whose path nothing in the repository
  records. The tag form `<service>-<semver>` is stated only for a deployment's own
  registry. Wheels are built before their release has a number.

The change was split from the work it depends on before those changes were designed; the
maintainers' review of 2026-11-11 keeps its Compose generation and drops the gateway.

The design was settled by the orchestrating session's answer under the owner's standing
delegation (workflow log seq 4), which accepted every decision as recommended. Design
review 03's findings amended D2, D4, D10 to D13 and D15, under the same delegation
(workflow log seq 9). Implementation review 10's amended D4, D6, D12, D13 and D15, under the
same delegation (workflow log seq 26), and pre-closeout review 17's amended D4 and D6
(workflow log seq 33).

## Decisions

### D1 — A light distribution of its own

`arkhai-inference-seller`, at `domains/inference/seller/`, ships one import package and
the command `arkhai-inference`. It depends on the inference domain package, the identity
kit, the registry client and the storefront client. It imports no service and no Alkahest
kit. Its place gives it the specialization layer and the inference scope; it composes
nothing, since it writes configuration that the services read.

Rejected: commands in `inference-storefront`, whose install brings the whole storefront
and its chain dependencies to a host that only writes files, and which would come to own
the meter's and the authority's configuration. Documents and example files alone, which
leave the repeated facts to agree by hand. It would be revisited if the storefront became
a light install.

### D2 — One document, rendered

The seller edits `seller.toml`, and `render` writes everything else from it.

```toml
project = "my-seller-3f9a1c"      # written by init; names the stack's databases, so keep it
images  = "<public image repository>"
release = "<marketplace release>"

[storefront]
public_url = "https://market.seller.example"
listen     = "127.0.0.1:8103"    # optional; this is the default

[meter]
public_url = "https://api.seller.example/v1"
listen     = "127.0.0.1:8105"    # optional; this is the default

[registry]                       # written by init from the registry itself
url        = "https://registry.example"
authority  = "example-registry"
principals = [{ scheme = "ed25519", identifier = "<registry key>" }]

[alkahest]
chain    = "base_sepolia"
chain_id = 84532
rpc_url  = "https://rpc.example"
token    = "<token contract address>"
decimals = 6

[[models]]
served_model_name    = "qwen2.5-7b-instruct"
display_name         = "Qwen2.5 7B Instruct"
artifact_ref         = "hf://Qwen/Qwen2.5-7B-Instruct"
context_length       = 32768
quantization         = "none"
architecture         = { modality = "text->text", instruct_type = "chat" }
supported_parameters = ["max_tokens", "temperature", "stream"]
provenance           = "self-hosted"
upstream_base_url    = "http://vllm:8000/v1"
continuous_usage     = true
sales_limit          = "5000"    # whole tokens' worth of credit on sale
price = { prompt = "0.10", cached_prompt = "0.05", completion = "0.40" }   # whole tokens, per million
```

These keys are optional:

| Key | Where it is absent |
|---|---|
| `[storefront].listen`, `[meter].listen` | `127.0.0.1:8103` and `127.0.0.1:8105`, the ports of the domain's own stack (D4) |
| A model's `price.cached_prompt` | The model's `prompt` price (D10) |
| A model's `enabled` | `true` (D13) |
| `allow_insecure_http`, at the top level | `false` (D12) |

Each model becomes a route of the authority's document, an entry of the meter's `routes`
and an offer of the storefront's, under one route identity derived from its
`served_model_name`. Its `model_id` is derived from `artifact_ref` by the domain
package's own rule (`arkhai_inference/listings/identity.py`). The route's address is
`[meter].public_url`, which ends in `/v1`. The meter's profile also takes the
storefront's public address and the registry's, as `market.storefront_url` and
`market.registry_url`, which tell a buyer refused for credit where to buy more.

`render` validates the whole document first, names every problem it finds, and writes
nothing where there is one. An unknown section or key is a problem, named. So are two
models that would share a served name or a route identity, and a document with no model,
since the meter refuses to start without a route. It is offline, and running it again on
an unchanged document changes nothing.

When `settle-inference-through-arkhai-payments` gives the storefront a second mechanism,
its settings are a section beside `[alkahest]`, and each model also needs a price in that
mechanism's asset. An older tool refuses what it does not know by name, and an older
document renders as before.

Rejected: prompts that write every file, whose answers are lost, so that each later
change needs a command of its own. Both together, which is more to build; prompts can be
added over the document later.

### D3 — Three commands

- `init <directory> --registry <url>` makes the directory, the keys (D7), the secret
  overlay (D8) and a commented `seller.toml` holding the registry's pin (D9). It refuses
  a directory that exists.
- `render` writes the stack from `seller.toml` (D2).
- `check` says whether the stack is selling (D12). It reads and changes nothing.

The seller runs the stack with `docker compose up -d --wait`. `init`'s required directory
is the named target an operational command owes, and `render` writes only files it owns in
the seller's own directory.

Rejected: an `up` command, which would owe a harmless bare run and an apply flag to wrap
one standard command; it is revisited if sellers report getting stuck on Compose. A
`status` with balances and open holds, which would need the authority published on the
host or a new storefront route. `models add`: a model is added by editing the document,
since the operator registers a route and states an offer and the storefront derives the
listing.

### D4 — A fixed Compose file, shipped in the wheel

`render` copies one Compose file from the package, unaltered, as `compose.yml`. It runs
the authority, the meter and the storefront. Every value particular to a seller reaches
it through the generated `.env`: the project name, the three image names, the two listen
addresses and the configuration digests.

- The meter `depends_on` the authority, with `condition: service_started` and
  `restart: true`, and no other service depends on one. Compose then stops the meter
  before the authority on `stop` and `down`, and on an `up` that replaces the authority,
  so requests in flight settle first. It waits for no health and validates nothing: the
  meter still starts, and retries, while the authority is not ready. Triage confirmed each
  order with stand-in containers under Compose 5.5.0. On `up`, the order needs Compose
  2.29.4, which the quickstart states as the minimum: 2.17 first accepts `restart`, and the
  same trial on 2.17.0 and 2.29.3 stopped the authority first, on 2.29.4 the meter. Not
  every operation keeps the order: `docker compose restart` restarts the authority first, and
  Docker stops every container at once when it or the host shuts down, so the quickstart warns
  of both. Rejected: having the meter retry a settle until its hold lapses, which would cover a
  short outage of the authority whatever its cause, but changes a service this change leaves
  alone and is an unowned row of `openspec/changes/README.md`. Rejected too:
  keeping 2.17 and running `docker compose stop` before every `up`, which stops the storefront
  and the meter for changes that need neither.
- The project name comes from the document, as `COMPOSE_PROJECT_NAME`. `init` writes it
  from the directory's name and a random suffix. Compose names the volumes after it, so a
  seller who renames the directory keeps their databases, and two sellers on one host
  never share them. `render` refuses another project than the one in the `.env` it last
  wrote, since the stack would start with empty databases; deleting that file allows it.
- The meter's stop period is 660 seconds, the chart's
  (`helm/charts/inference-meter/values.yaml`), so a stopped meter finishes and settles its
  requests. Compose's default is ten seconds.
- Each service carries, as a label, the digest of every file mounted into it and of the
  storefront's environment file. Compose replaces a container whose label changed, so a
  changed file takes effect at the next `up`, as the charts' checksum annotations do it.
- The storefront's and the meter's ports bind to the document's `listen` addresses, by
  default on `127.0.0.1`, for the seller's own ingress to forward to. The authority
  publishes none.
- The databases are in named volumes.
- The meter resolves `host.docker.internal`, so it can reach a model server on the host.

Rejected: an overlay over the domain's own file, whose environment would override the
seller's trust list. A file rendered from a template, which adds a template engine for
a few values. No `depends_on` at all: Compose then stops the three services together, the
authority exits at once, and the meter drains requests it can no longer charge for. A
fixed project name in the file, which would make two sellers on one host share databases.
Ports changed only in an override file, which needs Compose's `!override` tag, since an
override otherwise adds a binding and keeps the first.

### D5 — The seller brings the model server

A model names an OpenAI-compatible server by URL: on the host, on another machine, or in
a `compose.override.yml`, which Compose loads by itself and `render` never writes. The
quickstart gives a working vLLM override.

Rejected: a generated vLLM service, which brings GPU reservations, image versions and
model-length sizing, all of them non-goals. The sellers this is for already run a model
server.

### D6 — The files are the ones the charts render

| Service | Files |
|---|---|
| Authority | `config-production.yml` and the route-definitions document |
| Meter | `config-production.yml` |
| Storefront | `storefront.json`, and the secret overlay `storefront.secrets.toml` |

The profiles are written in JSON syntax, which is YAML, so a hex address stays a string.
Containers set only the variables that select configuration, and the storefront its
signing credential. No model's address enters the storefront's configuration. No service
changes.

`storefront.json` is readable by every user of the host, so a chain node's address that
carries a key is stated in the secret overlay, which the storefront reads over the public
value, and without the key in `seller.toml`. `render` refuses a user name or password there,
which is always a secret; a key in an address's path or query it cannot recognize. Rejected:
an optional `rpc_url` that `render` takes from the overlay, which adds a rule to the document
for what the overlay already does.

Rejected: a variable per setting, which `service-configuration.md` rules out.

### D7 — One key per service, in a closed directory

`init` generates an Ed25519 key each for the authority, the meter and the storefront with
the identity kit's generator. They sit in `secrets/`, mode `0700`, beside the secret
overlay. The files mounted into containers are readable inside it: another user of the
host cannot enter the directory, and a container sees only the files mounted into it. The
storefront's environment file is `0600`, since Compose reads it as the seller.

The storefront names its own principal as its one administrator, as the development
configuration does, so `check` signs with the storefront's key and no fourth key exists.

The quickstart warns that a file copied out of `secrets/` loses its protection.

Rejected: files at `0600` with containers running as the seller's uid. That is stricter
for each file, but fails under rootless Docker and takes the databases out of named
volumes.

### D8 — The seller brings the wallet

`init` writes `secrets/storefront.secrets.toml` with a blank `private_key` and a commented
place each for the registry's write token and a node's address that carries a key (D6).
`render` refuses a blank or malformed key, and
prints the address of the account to fund. It never prints a secret.

Rejected: generating a wallet, a key that holds money and that the seller may never back
up.

### D9 — The registry is trusted on first use, then pinned

`init` reads the registry's signed descriptor through the registry client's bootstrap,
shows its name, operator and key, and writes the pin into `seller.toml`. It refuses a
registry whose schema is not `inference`, and says when writes need a token. `render`
never reads the registry, so a pin changes only where the seller changes it.

### D10 — Prices are in whole tokens

Prices, and the sales limit, are decimal strings in whole tokens, beside the token's
stated `decimals`. `render` converts them exactly and prints both forms for the seller to
confirm. It refuses a sales limit finer than a base unit, since credits are whole base
units. A usage price may be a fraction of one, as the inference contract allows, and is
written as exact decimal text.

A model with no `cached_prompt` price is rendered with its `prompt` price for cached
prompt tokens, so a model server that reports them does not give them away, and `render`
prints that rate with the others. A seller who wants them free states `"0"`. With the wrong `decimals`, the rendered
purchase rate is not one base unit per credit by the chain's own count, so the storefront
refuses the option: nothing is sold at a wrong price.

Rejected: base units as the services read them, where one zero is a tenfold error.
Reading `decimals` from the chain, which needs the network at `render`. Only warning where
`cached_prompt` is absent, which keeps the free default. A per-request price, which no
seller has asked for and whose absence shows in the price.

### D11 — The seller names the images

`images` and `release` are required and have no default; a service runs
`<images>:<name>-<release>`, its name the one `manifests/release-components.json` gives
it. The same form names a local build, `arkhai:<name>-<revision>`.

No public image path is confirmed, and that the public registry uses this tag form is an
assumption. Both are an unowned row of `openspec/changes/README.md`; settling them adds a
default or changes one line of the tool.

A version of the tool generates for the release it ships in, so upgrading means upgrading
both. A wheel does not know its release's number, so the tool cannot check the pairing:
`render` prints its own version beside the stated release, and the quickstart upgrades the
two together.

Rejected: a default repository, which would be a guess. A minimum release stated by each
tool version, which would catch an older release and miss a newer one, the likelier case.

### D12 — `check` states what it saw, from where it stands

`check` runs on the seller's host and says so. In order, it:

- renders in memory and names each rendered file that differs, so an edit that was never
  rendered is a problem. It does not compare a running service's terms with the files;
- refuses a public name that resolves to a private or loopback address;
- reads the storefront's signed status through the storefront's public URL, which proves
  that the address reaches this storefront, and where the status is degraded names each
  failing check and each settlement mechanism that is not ready;
- reads the pinned registry's open listings under the storefront's principal, and names
  each enabled model they lack. Where the storefront holds no open listing for the model
  it gives the storefront's reason; where it holds one, it says the registry has not
  taken it, and points to the registry's write token and pin;
- confirms that the meter's public `/v1/models` lists each enabled model;
- names each withdrawn model the storefront, the registry or the meter still offers, and
  says that none is offered only where those reads show it;
- ends by asking the seller to open one URL from another network, since no host can prove
  that others reach it.

The registry read is what says a buyer can find the model. `check` compares the id of the
storefront's open listing, so an earlier listing left at the registry does not stand in
for the current one; where the storefront cannot be read, it matches the model card's
`served_model_name`. The registry client verifies each answer against the pinned key, and
sends the secret overlay's token where it holds one.

Many routers do not carry a connection from inside a network back to its own public
address. A public address that does not answer is therefore reported as not confirmed from
this host, with the test from another network, and apart from one that answers as another
storefront. The other reads still run.

It reports every problem rather than the first, and exits non-zero where there is one, an
unconfirmed address included. Before anything is rendered, it says so and exits non-zero.
`--allow-private-addresses` drops the first refusal alone, for a stack on a private
network, the running-stack proof among them (D15).

`render` refuses a public URL that is not `https` unless the document states
`allow_insecure_http = true`, because buyers' keys cross that connection. `init` takes the
same permission as a flag, since it reads the registry before the document exists.

Rejected: the storefront's own listings and status alone, which pass while a registry
holds nothing. A checking service outside the seller's network. That is the only real proof
that others reach it, and it needs something hosted.

### D13 — A model is withdrawn, never dropped

`render` refuses a document that no longer names a model it rendered before, and names
`enabled = false` instead. It knows them from the route document it last wrote, or from
the meter's profile where that document is missing, since each names every model. Where
both are missing and another generated file remains, it warns that it cannot tell
whether a model was dropped. A withdrawn model keeps its route, its meter entry and its
offer, with the route disabled. `render` says, for each model a document withdraws, that
keys already sold on it stop working until it is enabled again.

To apply a change, the seller runs `render`, then `docker compose up -d --wait`. Where the
authority is replaced, Compose stops the meter first (D4), so the requests it is serving
settle. The command can take as long as the meter's stop period, and buyers are refused
meanwhile; the quickstart says both.

Rejected: dropping the model in silence, which would leave it on sale.

### D14 — Compose only

No chart work. A Kubernetes seller installs the umbrella chart's inference aliases; this
tool generates Compose only, and the quickstart links there.

Rejected: generating Helm values too, a second output no seller has asked for.

### D15 — Evidence

Provisional, for planning and review to place:

- **Unit:** the conversion, each refusal, each problem `check` reports, the file modes, and
  that no output carries a secret.
- **Loader checks:** each service's own loader reads its rendered file with the shared
  facts in it, the meter's two market addresses included, and the storefront's startup
  refusal accepts it. The services are test-only dependencies.
- **Static:** `docker compose config` accepts the rendered stack, and its images, ports
  and mount paths agree with `domains/inference/compose.yml`. The meter's dependency on
  the authority, and no other, is asserted.
- **Running stack:** one make target generates a seller on locally built images, beside
  the development registry and chain, and requires `check` to pass with
  `--allow-private-addresses`. The tool runs in a container on that network, so each
  address means the same to it and to the services. What only the development chain needs,
  its Alkahest address book, is the target's own `compose.override.yml` and secret
  overlay, and no key of `seller.toml`. The target then applies a second committed document,
  the first with a higher sales limit, and requires that the authority was replaced and holds
  the new limit. It then stops the stack. At both it requires that the meter exited before the
  authority was stopped.

The target's inputs are committed: its `seller.toml`, the changed one, its
`compose.override.yml`, and its
secret overlay of public development values. It runs `init` into a directory Git ignores,
requires the pin `init` wrote to equal the committed document's, and puts the committed
files in place before `render`. Only the three signing keys are generated, by `init` as a
seller's are. The delta amends "A stack's configuration lives in committed files" to admit
such a stack. A person runs the target by hand, and the session that builds it records its
run; no lane or scheduled run does.

Two things follow from committed inputs. The document's `release` is fixed, so the target
builds its images under one fixed tag rather than a revision's. And the development
registry's descriptor names `localhost`, which the registry client refuses when it reads
the registry by another address, so a committed registry profile of the target's own
states the address its network uses.

Rejected: an exception to the engineering rule in `AGENTS.md`, which would leave this
stack's inputs unruled. Committed signing keys, which would leave `init`'s unproved.

This proves that a generated stack starts, publishes, takes a change, and stops in order. A purchase from
one, and the settle of a request in flight as the stack stops, are
`qualify-inference-market`'s, which depends on this change.

### D16 — Specifications, documents and compatibility

The requirements are `deployment-state`'s alone; nothing the inference domain does
changes. The description is in `docs/development/DEPLOYMENT_AND_CONFIG.md`, and the
seller's steps in a new `docs/inference-seller-quickstart.md`. The vLLM cookbook, which
sells API credits, gains a pointer. The package joins
`manifests/release-components.json` and the table in
`docs/guidance/repository/published-packages.md`.

No compatibility path is owed: the latest release tag, `marketplace-v0.4.0`, carries no
inference domain.

### D17 — Implementation cadence

One round, two sessions, reviewed together:

1. The distribution: the commands, the Compose file, the unit, loader and static tests,
   and the release wiring (D1–D14, D15's first three).
2. The running-stack target, the quickstart and the documents (D15's fourth, D16).

Rejected: one session, which puts the packaging and the running proof in one context.

## What implementation settled

- **A fifth internal dependency.** The tool also declares `arkhai-api-contracts`, since it
  holds addresses and limits to the authority's route models. It imports no service: a test
  walks its imports and, from its lock, every distribution an install reaches.
- **Names a service would not read as written are refused.** The authority refuses its
  whole route document for a served name with surrounding whitespace or a control
  character. The meter's and the storefront's loader acts on a value starting with an `@`
  word (`@none` becomes no value), and its own escape does not hold for every such word.
- **No `[pricing].default_min_price` is written**, though the development document states
  one: the storefront reads it only for an option that advertises no rate.
- **`[registry].url` is held to `https` too**, since the meter gives that address to buyers
  and the write token crosses it.
- **Each service states `platform: linux/amd64`**, the one platform the three images are
  built for. The running-stack target builds them with `DOCKER_DEFAULT_PLATFORM` set to it:
  a build on an arm64 host otherwise records them as arm64, and Compose finds no image.
- **`init` builds the directory beside its place and renames it**, so a creation that fails
  leaves nothing in the way of the next attempt. It prints the registry's own text on one
  line with no control character, since that text could otherwise draw a second key.
- **What `check` adds to D12.** It refuses any address that is not globally reachable, a
  carrier's shared range among them. A paused storefront or listing is a problem, since
  neither sells. The storefront's listings are unsigned, so they are read only after its
  signed status. A signed answer that states no check is not taken for a healthy status. A
  name that does not resolve is reported beside the unconfirmed address it causes, since
  every read runs whatever another found.
- **The rule matching a write token to its registry is a copy** of the configuration kit's,
  held to it by a test: the kit would bring a configuration loader to the seller's host (D1).
- **The stop order is read on Docker's own clock**, which is not the host's where Docker
  runs in a virtual machine.
- **The development document's model is `arkhai/stub-instruct`**, not the stack's
  `dev://arkhai/stub-instruct`: the domain's rule derives a model id from an `hf://` or a
  bare `owner/Name` reference alone (D2).

What it leaves unrecognized:

- Where the rendered route document is missing, a model renamed from `org/model` to
  `org-model` is not told apart, since the meter's profile names a route alone. The
  authority then refuses the route document, naming the route.
- `render` reads an `rpc_url` as an ordinary address where its password begins with digits
  before an unescaped `/`, `?` or `#`, or where the whole address is percent-encoded (D6).

## Open Questions

- **GPU detection, TLS automation and price suggestion** wait for three outside sellers'
  reports of where they got stuck.
- **A model server that requires a key.** The meter can send one
  (`upstream_credential_file`), and `seller.toml` has no key for it. It is revisited when
  a seller's model server needs one.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 | `docs/guidance/repository/published-packages.md#published-packages`; `openspec/specs/deployment-state/architecture.md#generated-inference-seller-stack` |
| D2 | `openspec/specs/deployment-state/spec.md`, "An inference seller's stack is generated from one document" (archive); `openspec/specs/deployment-state/architecture.md#generated-inference-seller-stack`; `docs/development/DEPLOYMENT_AND_CONFIG.md#the-generated-inference-seller-stack`; `docs/inference-seller-quickstart.md#3-fill-in-the-document` |
| D3 | `docs/development/DEPLOYMENT_AND_CONFIG.md#the-generated-inference-seller-stack`; `docs/inference-seller-quickstart.md` |
| D4 | `openspec/specs/deployment-state/spec.md`, "A generated seller stack runs the seller's three inference services" and, for the project's name, "An inference seller's stack is generated from one document" (archive); `openspec/specs/deployment-state/architecture.md#generated-inference-seller-stack`; `docs/development/DEPLOYMENT_AND_CONFIG.md#the-generated-inference-seller-stack`; `docs/development/ARCHITECTURE.md#deployment-topology`; `docs/inference-seller-quickstart.md#stop-the-stack` |
| D5 | `openspec/specs/deployment-state/spec.md`, "A generated seller stack runs the seller's three inference services" (archive); `docs/inference-seller-quickstart.md#a-vllm-server-in-the-stack` |
| D6 | `docs/development/DEPLOYMENT_AND_CONFIG.md#the-generated-inference-seller-stack`; for the node's address, `openspec/specs/deployment-state/spec.md`, "A generated seller holds its own keys" (archive), and `docs/inference-seller-quickstart.md#3-fill-in-the-document` |
| D7 | `openspec/specs/deployment-state/spec.md`, "A generated seller holds its own keys" (archive); `openspec/specs/deployment-state/architecture.md#generated-inference-seller-stack`; `docs/inference-seller-quickstart.md#back-it-up` |
| D8 | `openspec/specs/deployment-state/spec.md`, "A generated seller holds its own keys" (archive); `docs/inference-seller-quickstart.md#3-fill-in-the-document` |
| D9 | `openspec/specs/deployment-state/spec.md`, "A generated seller holds its own keys" (archive); `docs/inference-seller-quickstart.md#2-create-the-seller` |
| D10 | `openspec/specs/deployment-state/spec.md`, "An inference seller's stack is generated from one document" (archive); `openspec/specs/deployment-state/architecture.md#generated-inference-seller-stack`; `docs/inference-seller-quickstart.md#3-fill-in-the-document` |
| D11 | `openspec/specs/deployment-state/spec.md`, "An inference seller's stack is generated from one document" (archive); `docs/development/DEPLOYMENT_AND_CONFIG.md#the-generated-inference-seller-stack`; `docs/inference-seller-quickstart.md#upgrade`; the public image repository and its tag form, an unowned row of `openspec/changes/README.md` |
| D12 | `openspec/specs/deployment-state/spec.md`, "A seller's check states what it observed" and, for plain HTTP, "An inference seller's stack is generated from one document" and "A generated seller holds its own keys" (archive); `openspec/specs/deployment-state/architecture.md#generated-inference-seller-stack`; `docs/inference-seller-quickstart.md#6-check-that-it-sells` |
| D13 | `openspec/specs/deployment-state/spec.md`, "An inference seller's stack is generated from one document" (archive); `docs/inference-seller-quickstart.md#apply-a-change` and `#stop-selling-a-model` |
| D14 | `docs/inference-seller-quickstart.md` |
| D15 | `openspec/specs/deployment-state/spec.md`, "A stack's configuration lives in committed files" (archive) and `#evidence`; `docs/guidance/repository/compose-stacks.md#a-stacks-configuration-lives-in-committed-files`; `docs/development/TESTING.md#3-smoke-tests-deployment-validation`; `docs/development/VALIDATION_RUNBOOK.md#5-optional-environment-dependent-local-tests` |
| D16 | None: it names where the other decisions are recorded, and what compatibility was owed is change history |
| D17 | None: the implementation cadence is change history |
| What implementation settled | `openspec/specs/deployment-state/spec.md`, corrected after the archive: the paused sales, the addresses that are not globally reachable, and `https` for the registry's address; the tool, its packaged Compose file and their tests, which hold the other choices; what it leaves unrecognized, `openspec/specs/deployment-state/architecture.md#generated-inference-seller-stack` and, in the specification, the two rules it limits |

Roadmap: `docs/development/ROADMAP.md#goal-10--sell-metered-inference-as-its-own-market-domain`
loses its gap row on becoming a seller, the result absorbed into the goal's current
state.

Change index: this change's row in Goal 10's campaign, `in closeout`, its notes current
and its link the archived directory; the campaign's dependency graph unchanged, its
dependent `qualify-inference-market` released at archive cleanup. The unowned rows on the
public image repository (D11) and the registry descriptor's patterns, and the meter's
settle retry as this change amended it (D4), stand as written. Two more are this
change's: the quickstart not yet followed as written, and the buyer's steps for
inference. The two proofs D15 leaves to `qualify-inference-market` are in its proposal
and row.
