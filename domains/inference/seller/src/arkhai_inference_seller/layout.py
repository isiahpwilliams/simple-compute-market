"""Where each file of a seller's directory is."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from arkhai_inference_seller.document import DOCUMENT_NAME

SECRETS_NAME = "secrets"
OVERLAY_NAME = "storefront.secrets.toml"


@dataclass(frozen=True)
class SellerDirectory:
    """A seller's directory: the document the seller edits, and the secrets beside it."""

    root: Path

    @property
    def document(self) -> Path:
        return self.root / DOCUMENT_NAME

    @property
    def secrets(self) -> Path:
        """Closed to every other user, so the files in it that containers read may be readable."""
        return self.root / SECRETS_NAME

    @property
    def authority_key(self) -> Path:
        return self.secrets / "inference-service.ed25519"

    @property
    def meter_key(self) -> Path:
        return self.secrets / "inference-meter.ed25519"

    @property
    def storefront_environment(self) -> Path:
        """The storefront's signing key, as the one variable its container takes."""
        return self.secrets / "inference-storefront.env"

    @property
    def overlay(self) -> Path:
        """The storefront's secret settings: the wallet key and the registry's write token."""
        return self.secrets / OVERLAY_NAME
