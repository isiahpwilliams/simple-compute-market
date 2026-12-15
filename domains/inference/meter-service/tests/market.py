"""The routes, terms and settings the meter's tests share. Every address and seed is a deterministic development value."""

from __future__ import annotations

from base64 import urlsafe_b64encode
from pathlib import Path
from typing import Any

from arkhai_api_contracts.models import RouteDocument
from market_identity import Ed25519Signer

from inference_meter_service.config import MeterSettings

AUTHORITY_URL = "http://inference-service"
STOREFRONT_URL = "http://storefront.test"
REGISTRY_URL = "http://registry.test"
# Deterministic development seeds for these tests only; never used on any network.
AUTHORITY_SEED = b"inference-authority-seed-32byte!"
METER_SEED = b"inference-meter-seed-32-bytes-!!"
AUTHORITY = Ed25519Signer(AUTHORITY_SEED)
METER_SIGNER = Ed25519Signer(METER_SEED)

STUB_MODEL = "stub-instruct"
STUB_ROUTE = "stub-instruct-quota"
STUB_UPSTREAM = "http://stub-model.test/v1"
OTHER_MODEL = "other-instruct"
OTHER_ROUTE = "other-instruct-quota"
OTHER_UPSTREAM = "http://other-model.test/v1"
CONTEXT_LENGTH = 8192

# An inference option's price as a grant pins it: 500 and 1,500 base units per
# million prompt and completion tokens and one per request, paid in credits.
PRICE = {
    "asset": "0x" + "01" * 20,
    "usage": [
        {"per": "million_prompt_tokens", "value": "500"},
        {"per": "million_completion_tokens", "value": "1500"},
        {"per": "request", "value": "1"},
    ],
    "rates": [{"field": "amount", "per": "credit", "value": "1"}],
}
TERMS = {"attestation": None, "price": PRICE}


def route_document(model: str, *, enabled: bool = True, **resource: Any) -> RouteDocument:
    """A route serving ``model``, its address the meter's, as a provider registers it."""
    return RouteDocument(
        pool_id="default",
        capacity={"units": 10_000_000},
        enabled=enabled,
        endpoint={"base_url": "http://meter.test/v1"},
        resource={
            "kind": "inference.route.v1",
            "model_id": f"arkhai/{model}",
            "served_model_name": model,
            "artifact_ref": f"dev://arkhai/{model}",
            "api_style": "openai.v1",
            "context_length": CONTEXT_LENGTH,
            "quantization": "none",
            "architecture": {"modality": "text->text"},
            "supported_parameters": ["max_tokens", "stream"],
            "provenance": "self-hosted",
            **resource,
        },
    )


def credential_file(directory: Path, seed: bytes = METER_SEED) -> Path:
    """A mounted signing credential: the seed, unpadded base64url, as a secret holds it."""
    path = directory / "meter.ed25519"
    path.write_bytes(urlsafe_b64encode(seed).rstrip(b"=") + b"\n")
    return path


def meter_settings(directory: Path, *, routes: list[dict[str, Any]] | None = None, **sections: Any) -> MeterSettings:
    """The meter's settings for the stub and other routes, signing with ``METER_SEED`` and trusting ``AUTHORITY``."""
    return MeterSettings.model_validate({
        "routes": routes if routes is not None else [
            {"route_id": STUB_ROUTE, "upstream_base_url": STUB_UPSTREAM},
            {"route_id": OTHER_ROUTE, "upstream_base_url": OTHER_UPSTREAM},
        ],
        "authority": {
            "service_url": AUTHORITY_URL,
            "identity_credential_file": str(credential_file(directory)),
            "principals": [AUTHORITY.identity.model_dump(mode="json")],
            **sections.pop("authority", {}),
        },
        "market": {"storefront_url": STOREFRONT_URL, "registry_url": REGISTRY_URL},
        **sections,
    })
