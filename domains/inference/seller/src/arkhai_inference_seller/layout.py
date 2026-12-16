"""Where each file of a seller's directory is."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from arkhai_inference_seller.document import DOCUMENT_NAME

SECRETS_NAME = "secrets"
OVERLAY_NAME = "storefront.secrets.toml"


@dataclass(frozen=True)
class SellerDirectory:
    """A seller's directory: the document the seller edits, the secrets beside it, and the files rendered from both."""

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
        """The storefront's secret settings: the wallet key, the registry's write token and a node's address that carries a key."""
        return self.secrets / OVERLAY_NAME

    @property
    def authority_profile(self) -> Path:
        return self.root / "config/inference-service/config-production.yml"

    @property
    def route_definitions(self) -> Path:
        return self.root / "config/inference-service/route-definitions.yaml"

    @property
    def meter_profile(self) -> Path:
        return self.root / "config/inference-meter/config-production.yml"

    @property
    def storefront_document(self) -> Path:
        return self.root / "config/inference-storefront/storefront.json"

    @property
    def compose(self) -> Path:
        return self.root / "compose.yml"

    @property
    def environment(self) -> Path:
        """The values the Compose file reads, which Compose loads from here by itself."""
        return self.root / ".env"

    @property
    def rendered(self) -> tuple[Path, ...]:
        """Every file rendered from the document. The seller's own override file is not among them."""
        return (
            self.route_definitions,
            self.authority_profile,
            self.meter_profile,
            self.storefront_document,
            self.compose,
            self.environment,
        )

    @property
    def given(self) -> dict[str, tuple[Path, ...]]:
        """Every file each service's container is given, which its configuration digest covers."""
        return {
            "inference-service": (self.authority_profile, self.route_definitions, self.authority_key),
            "inference-meter": (self.meter_profile, self.meter_key),
            "inference-storefront": (self.storefront_document, self.overlay, self.storefront_environment),
        }

    def named(self, path: Path) -> str:
        """``path`` as a message names it, from the directory the seller is in."""
        return path.relative_to(self.root).as_posix()
