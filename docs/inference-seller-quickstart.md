# Inference seller quickstart

Sell access to a model you serve. Buyers find it in a registry, buy credit from your
storefront, and send their requests to your meter, which charges that credit for the
tokens each answer used.

You describe what you sell in one file, `seller.toml`. The `arkhai-inference` command
generates from it a Docker Compose stack of three services:

- **the storefront**, where buyers buy credit;
- **the meter**, an OpenAI-compatible address in front of your model server;
- **the authority**, private to the stack, which issues keys and charges them.

To sell a fixed number of requests rather than tokens, see the
[vLLM API-credits cookbook](./cookbooks/vllm-apicredits-seller.md).

**On Kubernetes**, use the umbrella chart's `inference-authority`, `inference-meter` and
`inference-storefront` instead of this tool, which generates Compose alone. The operator
handbook covers the first two, in [Route definitions](./operator-handbook.md#route-definitions)
and [The inference meter](./operator-handbook.md#the-inference-meter), and
[Configuration and Deployment](./development/DEPLOYMENT_AND_CONFIG.md#storefront-agents-pass-through-configuration)
the storefront's chart.

## What to bring

- **A Linux host on amd64** with Docker and Compose 2.29.4 or later
  (`docker compose version`). An older Compose stops the authority before the meter when a
  change replaces it, and the requests the meter is serving are then never charged.
- **A model server** with an OpenAI-compatible API, such as vLLM. It can run on this
  host, on another machine, or [in the stack](#a-vllm-server-in-the-stack).
- **Two public names with HTTPS**, one for the storefront and one for the meter, and an
  ingress of your own that terminates TLS for both.
- **A wallet of its own for this seller**, and gas for it on the chain you are paid on.
- **An address of a node on that chain**, and the contract address of the ERC-20 token
  you accept.
- **A registry that lists inference models**, and its write token if it needs one.
- **[uv](https://docs.astral.sh/uv/)**, which installs the command.

## 1. Install

From PyPI, for a marketplace release that carries the tool:

```bash
uv tool install arkhai-inference-seller
```

Or from the repository, for any other build:

```bash
git clone https://github.com/arkhai-io/simple-compute-market.git
cd simple-compute-market
make dist
uv tool install --find-links .dist arkhai-inference-seller
```

Then confirm it runs:

```bash
arkhai-inference --version
```

## 2. Create the seller

Name a directory that does not exist, and the registry you will list in:

```bash
arkhai-inference init my-seller --registry https://registry.example.com
cd my-seller
```

Run every later command in this directory. `init` has written:

| File | What it is |
|---|---|
| `seller.toml` | What you sell, for you to fill in |
| `secrets/storefront.secrets.toml` | Your wallet key, registry token and any node address that carries a key, for you to fill in |
| `secrets/`, the other three files | A signing key for each service, generated here |

`init` trusts the registry's answer this once. It prints the registry's name, its
operator and its key, and writes the key into `seller.toml`; from then on, only an answer
signed by that key is accepted. **Compare the printed key with the one the operator
publishes.** `init` also says whether listing there needs a token.

## 3. Fill in the document

`seller.toml` explains each of its keys. Leave `project` and `[registry]` as `init` wrote
them, and fill in the rest. For one model served by vLLM, it looks like this:

```toml
images  = "<image repository>"
release = "<marketplace release>"

[storefront]
public_url = "https://market.example.com"

[meter]
public_url = "https://api.example.com/v1"

[alkahest]
chain    = "base_sepolia"
chain_id = 84532
rpc_url  = "https://rpc.example.com"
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
sales_limit          = "5000"
price = { prompt = "0.10", cached_prompt = "0.05", completion = "0.40" }
```

- **Images.** `images` has no default: name the repository your release's images are
  published in. The stack runs `<images>:inference-service-<release>`, and the meter's
  and storefront's beside it. To run images you build, run `make dist
  build-inference-service build-inference-meter build-inference-storefront` in a
  checkout, then state `images = "arkhai"` and, as `release`, the revision that `git
  rev-parse --short=9 HEAD` prints there.
- **Prices are in whole tokens, per million.** `"0.10"` is ten cents for a token worth a
  dollar. `sales_limit` is in whole tokens too: the credit you put on sale.
- **Cached prompt tokens** cost what `prompt` says unless you state `cached_prompt`. State
  `"0"` to give them away.
- **The node's address** goes into a file every user of this host can read. If yours carries
  an API key, state it in `seller.toml` without the key, and whole in
  `secrets/storefront.secrets.toml`, which the storefront uses instead:

  ```toml
  [chains.base_sepolia]
  rpc_url = "https://rpc.example.com/<your key>"
  ```

- **The model server's address** is the one the meter's container reaches, and buyers
  never see it. For a server on this host, use `http://host.docker.internal:8000/v1`, and
  have it listen on more than `127.0.0.1`, which containers cannot reach. **Keep every
  other host out of that port**: whoever reaches the server directly pays nothing. Have it
  listen on Docker's bridge address alone, which `ip -4 addr show docker0` prints, or close
  the port to other hosts in your firewall; then confirm from another network that it does not answer.
- **`continuous_usage`** is `true` for vLLM. State `false` for a server that does not
  report usage in every chunk of a stream, or that
  [counts several choices together](./operator-handbook.md#the-inference-meter).

Add a `[[models]]` table for each further model.

Then state your wallet's private key, and the registry's token if it needs one, in
`secrets/storefront.secrets.toml`. The tool never makes a wallet, and never prints a
secret.

### A vLLM server in the stack

Compose also reads a `compose.override.yml` beside `seller.toml`, which is yours: the tool
never writes it. This one runs the model above on one NVIDIA GPU, and needs the [NVIDIA
Container
Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)
on the host:

```yaml
services:
  vllm:
    image: vllm/vllm-openai:v0.35.0
    entrypoint: ["vllm", "serve"]
    command:
      - Qwen/Qwen2.5-7B-Instruct
      - --served-model-name=qwen2.5-7b-instruct
      - --max-model-len=32768
      # Reports cached prompt tokens, which are otherwise charged as prompt tokens.
      - --enable-prompt-tokens-details
    ipc: host
    volumes:
      - huggingface:/root/.cache/huggingface
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: 1
              capabilities: [gpu]
    # Healthy once the model is loaded. The first start also downloads it.
    healthcheck:
      test: ["CMD", "python3", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"]
      interval: 10s
      start_period: 30m
    restart: unless-stopped

volumes:
  huggingface:
```

The name after `--served-model-name` must be the model's `served_model_name`. Publish no
port for the server: whoever reaches it directly pays nothing.

## 4. Generate the stack

```bash
arkhai-inference render
```

`render` reads no network. It names every problem it finds at once, and writes nothing
until there is none. When it succeeds, it prints:

- each price and limit in whole tokens and in the token's base units. **Check them**: these
  are the terms your storefront sells on;
- the account your wallet key controls. Fund it with gas before you go on.

It writes `compose.yml`, `.env` and `config/`. Do not edit those: the next `render`
replaces them.

## 5. Start it

Point your ingress at the two addresses the stack listens on, which only this host can
reach:

| Public address | Forward to |
|---|---|
| `[storefront].public_url` | `127.0.0.1:8103` |
| `[meter].public_url` | `127.0.0.1:8105` |

State `listen` under `[storefront]` or `[meter]` to change one. The meter's answers are
streams and can be long, so the ingress must not buffer, time out or repeat its requests:
see [what you put in front of the meter](./operator-handbook.md#install-the-meter-under-helm),
which holds for any ingress.

```bash
docker compose up -d --wait
```

With the vLLM server above in the stack, this returns once the model is loaded.

## 6. Check that it sells

```bash
arkhai-inference check
```

`check` reads the stack through its public addresses, and asks the registry which of your
models it lists. It passes once the storefront is healthy, the registry lists every model
and the meter serves each one. Listings take a moment after the first start, so run it
again after a minute before acting on a listing it misses. It names every problem it
finds, and exits non-zero if there is any: a model you withdrew that is still offered
somewhere, and an edit you have not rendered, are among them. For a stack on a private network, add
`--allow-private-addresses`: a public name that resolves to a private address is otherwise
a problem.

Three things it cannot show:

- **That another network reaches you.** It runs on your own host. Open the address it ends
  with from another network, such as a phone's own: it lists what you have on sale. Some
  routers do not carry a connection from inside back to their own public address. `check`
  then says that address is not confirmed, and names the page to open from another network
  to settle it.
- **That the services run what you last rendered.** It compares your files with each other,
  and not the prices or limits of the running services with them. After `render`, always run
  `docker compose up -d --wait`.
- **That your model server answers.** `check` sends it no request. Ask it for a completion
  yourself before you rely on the stack.

## Apply a change

Edit `seller.toml` or `secrets/storefront.secrets.toml`, then run both commands; `docker
compose up` alone does not see an edited file:

```bash
arkhai-inference render
docker compose up -d --wait
```

Compose replaces only the services the change reaches. Before it replaces the meter, or
the authority behind it, the meter finishes the requests it is serving, so that they are
charged. **That can take up to eleven minutes, and buyers' requests are refused until the
stack is up again.** A change of price alone replaces neither.

## Stop selling a model

Add `enabled = false` to its `[[models]]` table and apply the change. Do not delete the
table: `render` refuses that, since the model would stay on sale.

**Keys already sold on the model stop working** until you enable it again. They keep their
balances.

## Stop the stack

```bash
docker compose stop
```

It also waits for the meter to finish. `docker compose down` is as safe, but `docker compose
down --volumes` deletes your databases, and with them every key you have sold.

**Do not use `docker compose restart`.** It restarts the authority before the meter has
finished, and a request that ends meanwhile may never be charged. To restart the stack, stop
it as above, then start it:

```bash
docker compose up -d --wait
```

**Stop the stack before you reboot or shut down the host, or restart or upgrade Docker**, for
the same reason: Docker then stops every service at once. A stack you stopped stays stopped,
so start it again afterwards.

## Back it up

Three things cannot be made again: `seller.toml`, whose `project` names your databases;
`secrets/`; and the two databases. Back up the databases together, with the stack stopped:

```bash
docker compose stop
mkdir -m 700 ../my-seller-backup
cp -a seller.toml secrets ../my-seller-backup/
docker compose run --rm -T --no-deps inference-service tar -cC /app/data . > ../my-seller-backup/inference-service.tar
docker compose run --rm -T --no-deps inference-storefront tar -cC /app/data . > ../my-seller-backup/inference-storefront.tar
docker compose up -d --wait
```

Copy `compose.override.yml` too if you have one.

**Files in `secrets/` are protected by the directory, not by their own permissions.** Most
of them, your wallet key's among them, can be read by every user of the host once copied
out of it. So copy the directory whole, as above, and keep the copy somewhere as closed.

To restore on a host with no such stack, copy the directory's files back, then:

```bash
arkhai-inference render
docker compose run --rm -T --no-deps inference-service tar -xC /app/data < ../my-seller-backup/inference-service.tar
docker compose run --rm -T --no-deps inference-storefront tar -xC /app/data < ../my-seller-backup/inference-storefront.tar
docker compose up -d --wait
```

You may rename or move the directory. Keep `project` as it is: under another name the
stack would start with empty databases, so `render` refuses to change it.

## Upgrade

Each version of the tool generates for the marketplace release it ships in, and cannot
tell when the two differ. So upgrade both together:

1. [Back up](#back-it-up). An upgraded database cannot be opened by the older release.
2. Upgrade the tool: `uv tool upgrade arkhai-inference-seller`, or, from a checkout of the
   release, `make dist` and then `uv tool install --reinstall --find-links .dist
   arkhai-inference-seller`.
3. State the new `release` in `seller.toml`.
4. [Apply the change](#apply-a-change). `render` prints the tool's version beside the
   release.
