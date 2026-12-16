"""A registry that signs its answers as the real one does, in this process.

It answers at the registry client's transport, so the client's own verification
runs, and every message is framed and signed by the identity kit's fixtures.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Callable
from typing import Any

import httpx
import injected_time
from market_identity import RequestBinding, Signer
from market_identity.fixtures.messages import build_signed_response, development_authority
from registry_client import RegistryDescriptor, SyncRegistryClient

REGISTRY_URL = "https://registry.example"


def descriptor(**changes: Any) -> dict[str, Any]:
    """A registry's description on the wire, each top-level field replaceable."""
    identity = development_authority().identity
    wire = {
        "access": {"posture": "public"},
        "authority": {
            "name": "example-registry",
            "principals": [{"scheme": identity.scheme.value, "identifier": identity.identifier}],
        },
        "baseUrl": REGISTRY_URL,
        "displayName": "Example Registry",
        "operatorIdentity": "Example Operator",
        "schema": {"id": "inference", "version": "1"},
        "accountIssuers": [],
        "writeAdmission": {"gated": False},
        "rfqs": {"offered": False},
        **changes,
    }
    return RegistryDescriptor.model_validate(wire).to_wire()


def signed_answer(request: httpx.Request, body: Any, *, signer: Signer, status: int = 200) -> httpx.Response:
    """``body`` as ``signer`` answers ``request`` with it."""
    binding = RequestBinding(
        method=request.method,
        operation=request.headers["Market-Operation"],
        resource=request.headers.get("Market-Resource"),
        request_id=request.headers["Market-Request-ID"],
    )
    signed = build_signed_response(
        signer=signer,
        request=binding,
        status=status,
        body=json.dumps(body).encode(),
        created=injected_time.now(),
    )
    return httpx.Response(signed.status, headers=signed.headers, content=signed.body)


def bootstrap(
    answer: Callable[[httpx.Request], httpx.Response] | dict[str, Any], *, signer: Signer | None = None
) -> Callable[..., RegistryDescriptor]:
    """The client's bootstrap read, answered by ``answer`` or by a description ``signer`` signs."""

    def describe(request: httpx.Request) -> httpx.Response:
        return signed_answer(request, answer, signer=signer or development_authority())

    transport = httpx.MockTransport(describe if isinstance(answer, dict) else answer)
    return functools.partial(SyncRegistryClient.bootstrap_registry_descriptor, transport=transport)
