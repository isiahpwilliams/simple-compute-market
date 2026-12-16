"""A complete ``seller.toml`` the tests vary one key at a time.

Every address, key and account in it is a fixture: documentation hosts, a key
derived from a public label, and a repeated-digit token address. None is for a
public network.
"""

from __future__ import annotations

from market_identity.fixtures.messages import development_authority

REGISTRY_KEY = development_authority().identity.identifier
TOKEN = "0x" + "11" * 20

MODEL = """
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
"""

SECTIONS = f"""
project = "my-seller-3f9a1c"
images  = "images.example/arkhai"
release = "1.2.3"

[storefront]
public_url = "https://market.seller.example"

[meter]
public_url = "https://api.seller.example/v1"

[registry]
url        = "https://registry.example"
authority  = "example-registry"
principals = [{{ scheme = "ed25519", identifier = "{REGISTRY_KEY}" }}]

[alkahest]
chain    = "base_sepolia"
chain_id = 84532
rpc_url  = "https://rpc.example"
token    = "{TOKEN}"
decimals = 6
"""

DOCUMENT = SECTIONS + MODEL


def replaced(text: str, *changes: tuple[str, str]) -> str:
    """``text`` with each change made exactly once."""
    for old, new in changes:
        assert text.count(old) == 1, f"{old!r} is stated {text.count(old)} times"
        text = text.replace(old, new)
    return text


def named(served_model_name: str, model: str = MODEL) -> str:
    """The sample model under another served name."""
    return replaced(model, ('"qwen2.5-7b-instruct"', f'"{served_model_name}"'))
