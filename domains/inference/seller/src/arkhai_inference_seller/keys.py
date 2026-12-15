"""The three services' signing keys, one each, and how each service is given its own.

The authority and the meter read theirs from a mounted file. The storefront takes
its own from its environment, which Compose reads from a file as the seller.
"""

from __future__ import annotations

import os
from pathlib import Path

from market_identity import (
    CredentialProviderKind,
    CredentialReference,
    IdentityScheme,
    SecretFileCredentialProvider,
)

from arkhai_inference_seller.layout import SellerDirectory

CREDENTIAL_VARIABLE = "ARKHAI_IDENTITY_CREDENTIAL"
CLOSED_DIRECTORY_MODE = 0o700
#: A file only the seller reads.
PRIVATE_MODE = 0o600
#: A file a container reads as a user of its own, whose uid is not the seller's.
MOUNTED_MODE = 0o644


def create_secrets_directory(directory: SellerDirectory) -> None:
    directory.secrets.mkdir(mode=CLOSED_DIRECTORY_MODE)
    # mkdir's mode is narrowed by the umask; chmod's is not.
    directory.secrets.chmod(CLOSED_DIRECTORY_MODE)


def generate_signing_keys(directory: SellerDirectory) -> None:
    """Generate the three keys into the closed directory, each with the mode its reader needs."""
    provider = SecretFileCredentialProvider()
    for path in (directory.authority_key, directory.meter_key):
        provider.generate(_reference(path), scheme=IdentityScheme.ED25519)
        path.chmod(MOUNTED_MODE)
    generated = _reference(directory.secrets / "inference-storefront.ed25519")
    provider.generate(generated, scheme=IdentityScheme.ED25519)
    _write_private(
        directory.storefront_environment, f"{CREDENTIAL_VARIABLE}=".encode() + provider.load(generated) + b"\n"
    )
    provider.delete(generated)


def _write_private(path: Path, content: bytes) -> None:
    """Write a new file that is never readable by another user, whatever the umask."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, PRIVATE_MODE)
    with os.fdopen(descriptor, "wb") as file:
        os.fchmod(descriptor, PRIVATE_MODE)
        file.write(content)


def _reference(path: Path) -> CredentialReference:
    return CredentialReference(provider=CredentialProviderKind.SECRET_FILE, locator=str(path.resolve()))
