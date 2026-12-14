"""A scripted inference authority behind the storefront's real authority client.

Mocked only at its HTTP boundary, so the recorded request is the one the client
puts on the wire. It commits every issuance and answers an owner's keys from
what it issued; a consumption, a top-up, a moved route and a fault are each a
control a scenario programs. Every key and address is a deterministic
development value.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote

import httpx
from arkhai_api.issuance import issuance_request_model, issuance_result_model
from arkhai_api_client import AuthorityClient
from arkhai_inference.label import INFERENCE_LABEL
from market_core import SettlementEvidence
from market_identity import Ed25519Signer
from market_identity.records import principal_text

BUYER = Ed25519Signer(bytes.fromhex("11" * 32)).identity
ESCROW_UID = "0x" + "ab" * 32

IssuanceRequest = issuance_request_model(INFERENCE_LABEL)
IssuanceResult = issuance_result_model(INFERENCE_LABEL)
# The route's address, as the authority resolves it at issuance.
ROUTE_ADDRESS = "http://inference-gateway.test:8090/v1"

_OWNER_KEYS = re.compile(r"/api/v1/owners/(?P<owner>[^/]+)/keys")


class ScriptedAuthority:
    """Commits every issuance it is sent, recording the request body, and
    answers an owner's keys as the authority's owner read does.

    ``fault`` set to an ``httpx.Response`` answers every owner read with it, and
    to an exception raises it as the transport would.
    """

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.route_address = ROUTE_ADDRESS
        self.owners_read: list[str] = []
        self.fault: httpx.Response | Exception | None = None
        self._keys: dict[str, dict[str, Any]] = {}
        self._usage_at = 1_790_000_100

    def handler(self, request: httpx.Request) -> httpx.Response:
        owner_read = _OWNER_KEYS.fullmatch(request.url.path)
        if request.method == "GET" and owner_read is not None:
            return self._owner_keys(unquote(owner_read["owner"]))
        assert (request.method, request.url.path) == ("POST", "/api/v1/issuance")
        body = json.loads(request.content)
        self.requests.append(body)
        issued = IssuanceRequest.model_validate(body)
        result = IssuanceResult(
            schema=INFERENCE_LABEL.addressed_issuance_result_schema,
            base_url=self.route_address,
            fulfillment_id=issued.fulfillment_id,
            grant_id=issued.fulfillment_id,
            negotiation_id=issued.negotiation_id,
            owner=issued.owner,
            service=issued.service,
            resource_id=issued.resource_id,
            quantity=issued.quantity,
            key_mode=issued.key.mode,
            key_id=issued.key.key_id or "ik_new",
            balance=issued.quantity,
            request_digest=issued.request_digest,
            committed_at_unix=1_790_000_000,
        )
        self._keys[result.key_id] = {
            "owner": principal_text(issued.owner),
            "key_id": result.key_id,
            "status": "active",
            "balance": issued.quantity,
            "scope": {"service": issued.service, "resource_id": issued.resource_id},
            "recent_usage": [],
        }
        return httpx.Response(200, json={**result.model_dump(mode="json"), "secret": "ik_new.s3cret"})

    def consume(self, key_id: str, amount: int) -> None:
        """The gate charged ``key_id`` ``amount`` units."""
        key = self._keys[key_id]
        key["balance"] -= amount
        self._usage_at += 60
        key["recent_usage"].insert(0, {"amount": amount, "occurred_at": _iso(self._usage_at)})

    def top_up(self, key_id: str, amount: int) -> None:
        """A later purchase topped ``key_id`` up by ``amount`` units."""
        self._keys[key_id]["balance"] += amount

    def _owner_keys(self, owner: str) -> httpx.Response:
        self.owners_read.append(owner)
        if isinstance(self.fault, Exception):
            raise self.fault
        if self.fault is not None:
            return self.fault
        keys = [
            {
                **{name: value for name, value in key.items() if name != "owner"},
                "route": {"base_url": self.route_address, "enabled": True},
            }
            for key in self._keys.values()
            if key["owner"] == owner
        ]
        return httpx.Response(200, json={"keys": keys})

    def client(self) -> AuthorityClient:
        return AuthorityClient(
            "http://inference-authority.test",
            label=INFERENCE_LABEL,
            transport=httpx.MockTransport(self.handler),
        )


def _iso(unix: int) -> str:
    return datetime.fromtimestamp(unix, tz=UTC).isoformat()


def evidence(
    accepted_card: dict[str, Any],
    settlement_option: dict[str, Any],
    *,
    negotiation_id: str = "neg-1",
    quantity: int = 40,
) -> SettlementEvidence:
    """Verified Alkahest evidence whose delivery carries ``accepted_card`` and the
    option the Agreement selected."""
    return SettlementEvidence(
        negotiation_id,
        "alkahest.v1",
        ESCROW_UID,
        "verified",
        {
            "kind": "inference.settlement-evidence.v1",
            "schema_version": 1,
            "agreement_digest": "a" * 64,
            "source": {"verified_source": "fixture", "obligation_ref": "accepted-obligation"},
            "delivery": {
                "owner": BUYER.model_dump(mode="json"),
                "listing_resource": accepted_card,
                "quantity": quantity,
                "key_mode": "new",
                "key_id": None,
                "listing_id": "L-1",
                "settlement_option": settlement_option,
            },
        },
    )
