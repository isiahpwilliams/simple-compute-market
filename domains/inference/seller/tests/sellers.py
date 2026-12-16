"""A seller's directory as `init` leaves it and its seller fills it in."""

from __future__ import annotations

from pathlib import Path

from arkhai_inference_seller.creation import RegistryPin, create_seller
from arkhai_inference_seller.layout import SellerDirectory
from documents import DOCUMENT
from market_identity import Identity, create_signer
from market_identity.fixtures.messages import development_authority

#: A wallet key of one repeated byte, so it is recognizable wherever it appears. For no public network.
WALLET_KEY = "0x" + "ab" * 32
ACCOUNT = create_signer("eip191", WALLET_KEY).identity.identifier
REGISTRY_TOKEN = "registry-write-token-canary"
PIN = RegistryPin("https://registry.example", "example-registry", (development_authority().identity,))


def seller(root: Path, document: str = DOCUMENT) -> SellerDirectory:
    """A directory with generated keys, ``document``, and an overlay holding the wallet key and a write token."""
    directory = SellerDirectory(root)
    create_seller(directory, PIN)
    directory.document.write_text(document, encoding="utf-8")
    state_overlay(directory, WALLET_KEY)
    return directory


def state_overlay(directory: SellerDirectory, private_key: str) -> None:
    directory.overlay.write_text(
        f'[wallet]\nprivate_key = "{private_key}"\n\n[registry.auth]\n"{PIN.url}" = "{REGISTRY_TOKEN}"\n',
        encoding="utf-8",
    )


def signers(directory: SellerDirectory) -> tuple[Identity, Identity, Identity]:
    """Who the authority, the meter and the storefront sign as, from their generated keys."""
    return tuple(create_signer("ed25519", seed).identity for seed in seeds(directory))


def seeds(directory: SellerDirectory) -> tuple[str, str, str]:
    _, _, storefront = directory.storefront_environment.read_text().rstrip("\n").partition("=")
    return directory.authority_key.read_text(), directory.meter_key.read_text(), storefront
