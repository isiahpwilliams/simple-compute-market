"""A new seller's directory: its keys, its secret overlay and the document to fill in.

Everything the tool can know is written; each value only the seller knows is left
blank, which the document's reader names until it is filled.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
from dataclasses import dataclass
from typing import Any

from market_identity import Identity

from arkhai_inference_seller.document import DEFAULT_METER_LISTEN, DEFAULT_STOREFRONT_LISTEN
from arkhai_inference_seller.keys import MOUNTED_MODE, create_secrets_directory, generate_signing_keys
from arkhai_inference_seller.layout import SellerDirectory

_OUTSIDE_PROJECT = re.compile(r"[^a-z0-9_-]+")


@dataclass(frozen=True)
class RegistryPin:
    """The registry a seller lists in, and the keys its answers are held to from then on."""

    url: str
    authority: str
    principals: tuple[Identity, ...]

    def table(self) -> dict[str, Any]:
        """The document's ``[registry]`` section."""
        return {
            "url": self.url,
            "authority": self.authority,
            "principals": [principal.model_dump(mode="json") for principal in self.principals],
        }


def create_seller(directory: SellerDirectory, pin: RegistryPin) -> None:
    """Create the directory, which must not exist, and everything in it a seller starts from.

    It is built beside its place and moved there whole, so a creation that
    fails leaves neither keys nor a directory the next attempt would refuse.
    """
    root = directory.root.absolute()
    root.parent.mkdir(parents=True, exist_ok=True)
    staged = SellerDirectory(root.with_name(f".{root.name}.{secrets.token_hex(4)}"))
    staged.root.mkdir()
    try:
        create_secrets_directory(staged)
        generate_signing_keys(staged)
        staged.overlay.write_text(_overlay(pin), encoding="utf-8")
        staged.overlay.chmod(MOUNTED_MODE)
        staged.document.write_text(_document(project_name(root.name), pin), encoding="utf-8")
        staged.root.rename(root)
    except BaseException:
        shutil.rmtree(staged.root, ignore_errors=True)
        raise


def project_name(directory_name: str) -> str:
    """A Compose project name from the directory's, with a suffix that keeps two sellers' databases apart."""
    readable = _OUTSIDE_PROJECT.sub("-", directory_name.lower()).strip("-_")
    return f"{readable or 'seller'}-{secrets.token_hex(3)}"


def _quoted(value: str) -> str:
    # A JSON string is a TOML basic string but for DEL, which TOML has escaped.
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def _overlay(pin: RegistryPin) -> str:
    return f"""\
# The storefront's secrets. Keep this directory closed: a file copied out of it
# loses its protection.

[wallet]
# The private key of the account that sells, as 0x and 64 hex digits. Use an
# account of its own and fund it for gas: `arkhai-inference render` prints its
# address.
private_key = ""

# The registry's write token, where its operator gives one to those who list in
# it. Remove the two leading marks and state it.
# [registry.auth]
# {_quoted(pin.url)} = ""

# Your chain node's address, where it carries a key. It is used in place of
# `rpc_url` in seller.toml. Remove the two leading marks, and name the chain as
# [alkahest] does there.
# [chains.base_sepolia]
# rpc_url = ""
"""


def _document(project: str, pin: RegistryPin) -> str:
    principals = ", ".join(
        f"{{ scheme = {_quoted(principal.scheme.value)}, identifier = {_quoted(principal.identifier)} }}"
        for principal in pin.principals
    )
    return f"""\
# What you sell, and where. Fill each blank, then run `arkhai-inference render`
# here: it writes the stack from this document and refuses it, naming every
# problem, until it is complete.

# Names the stack's containers and the volumes its databases are in. Keep it:
# under another name the stack would start with empty databases, so `render`
# refuses to change it.
project = {_quoted(project)}

# The repository the marketplace's images are published in, and the marketplace
# release to run. Upgrade this tool and the release together.
images = ""
release = ""

# Addresses must be https: buyers' keys and your registry token cross them. For a
# private test alone, allow plain http.
# allow_insecure_http = true

[storefront]
# Where buyers reach your storefront, such as "https://market.example.com".
public_url = ""
# The host address the storefront answers on, for your own ingress to forward to.
# listen = "{DEFAULT_STOREFRONT_LISTEN}"

[meter]
# Where buyers send their requests, ending in /v1, such as
# "https://api.example.com/v1".
public_url = ""
# The host address the meter answers on, for your own ingress to forward to.
# listen = "{DEFAULT_METER_LISTEN}"

# The registry your models are listed in, as it described itself when this
# directory was created. Only an answer signed by one of these keys is accepted.
[registry]
url = {_quoted(pin.url)}
authority = {_quoted(pin.authority)}
principals = [{principals}]

# How you are paid: an ERC-20 token, held in escrow on its chain.
[alkahest]
# The chain's name, such as "base_sepolia", and its numeric id, such as 84532.
chain = ""
chain_id = ""
# A node of that chain. This address is written into the storefront's public
# configuration, which every user of this host can read. Where it carries a key,
# state it here without the key, and whole in secrets/storefront.secrets.toml.
rpc_url = ""
# The token's contract address, and the number of decimals it declares.
token = ""
decimals = ""

# One table for each model you sell. To stop selling one, add `enabled = false`
# to it rather than removing it.
[[models]]
# The name your model server answers under, and the name buyers see.
served_model_name = ""
display_name = ""
# The weights, such as "hf://owner/Name".
artifact_ref = ""
# The context window in tokens, such as 32768.
context_length = ""
# "none", "fp16", "bf16", "fp8", "int8", "int4", "awq" or "gptq".
quantization = ""
# Such as {{ modality = "text->text", instruct_type = "chat" }}.
architecture = ""
# Such as ["max_tokens", "temperature", "stream"].
supported_parameters = ""
# "self-hosted", or "resold" where another provider serves it.
provenance = ""
# Your OpenAI-compatible model server as the meter's container reaches it, such
# as "http://host.docker.internal:8000/v1". Buyers never see it.
upstream_base_url = ""
# Whether the server reports usage in every chunk of a stream when asked to, as
# vLLM does: true or false.
continuous_usage = ""
# How much credit to put on sale, in whole tokens, such as "5000".
sales_limit = ""
# The price in whole tokens per million, such as "0.10". Add `cached_prompt` to
# price cached prompt tokens apart; without it they cost what `prompt` says.
price = {{ prompt = "", completion = "" }}
"""
