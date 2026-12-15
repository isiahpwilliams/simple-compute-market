"""A storefront's buyer routes as a double, and the parties the buying tests read as.

Every key and address is a deterministic development value, never used on any network.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

import httpx
import injected_time
from market_identity import (
    Ed25519Signer,
    TrustedIdentitySet,
    sign_market_response,
    stated_request_binding,
    verify_market_request,
)

BUYER = Ed25519Signer(bytes.fromhex("21" * 32))
SELLER_A = Ed25519Signer(bytes.fromhex("22" * 32))
SELLER_B = Ed25519Signer(bytes.fromhex("23" * 32))
ROTATED = Ed25519Signer(bytes.fromhex("24" * 32))
STRANGER = Ed25519Signer(bytes.fromhex("25" * 32))
AUTHORITY = Ed25519Signer(bytes.fromhex("26" * 32))
URL_A = "http://storefront-a.test"
URL_B = "http://storefront-b.test"


def trusting(*signers: Ed25519Signer) -> TrustedIdentitySet:
    return TrustedIdentitySet(identities=tuple(signer.identity for signer in signers))


class Storefront:
    """A storefront's buyer routes: signs ``answer`` as ``signer``, recording each verified request."""

    def __init__(self, signer: Ed25519Signer, status: int = 200, body: Any = None) -> None:
        self.signer = signer
        self.status = status
        self.body = body if body is not None else {"keys": []}
        self.requests: list[Any] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, mark, query = request.url.raw_path.decode().partition("?")
        verified = verify_market_request(
            method=request.method, headers=request.headers, body=request.content, query=mark + query
        )
        assert verified.request is not None, verified.code
        self.requests.append((request.method, path, verified.request))
        binding = stated_request_binding(method=request.method, headers=request.headers)
        assert binding is not None
        content = json.dumps(self.body).encode()
        signature = sign_market_response(
            signer=self.signer, status=self.status, body=content, request=binding, created=injected_time.now()
        )
        return httpx.Response(
            self.status,
            content=content,
            headers={"Content-Type": "application/json", **signature.headers},
            request=request,
        )


def transport_to(storefronts: Mapping[str, Callable[[httpx.Request], httpx.Response]]) -> httpx.MockTransport:
    return httpx.MockTransport(
        lambda request: storefronts[f"{request.url.scheme}://{request.url.host}"](request)
    )
