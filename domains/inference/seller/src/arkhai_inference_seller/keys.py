"""The seller's secrets: the three services' signing keys, one each, and the wallet's overlay.

The authority and the meter read theirs from a mounted file. The storefront takes
its own from its environment, which Compose reads from a file as the seller.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from market_identity import (
    CredentialProviderKind,
    CredentialReference,
    Identity,
    IdentityScheme,
    SecretFileCredentialProvider,
    Signer,
    create_signer,
)

from arkhai_inference_seller.document import Problem
from arkhai_inference_seller.layout import SellerDirectory

CREDENTIAL_VARIABLE = "ARKHAI_IDENTITY_CREDENTIAL"
CLOSED_DIRECTORY_MODE = 0o700
#: A file only the seller reads.
PRIVATE_MODE = 0o600
#: A file a container reads as a user of its own, whose uid is not the seller's.
MOUNTED_MODE = 0o644


@dataclass(frozen=True)
class Principals:
    """Who each service signs as, which the other two are told."""

    authority: Identity
    meter: Identity
    storefront: Identity


@dataclass(frozen=True)
class Secrets:
    """What the rendered files and the seller are told of the secrets, none of which is one."""

    principals: Principals
    account: str


@dataclass(frozen=True)
class StorefrontCredentials:
    """What lets the seller read as their own storefront: its signer, and the token the registry gave it, if any."""

    signer: Signer = field(repr=False)
    registry_token: str | None = field(repr=False)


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


def read_secrets(directory: SellerDirectory, problems: list[Problem]) -> Secrets | None:
    """Who signs with each secret, or None beside a problem for each file that holds none.

    A problem names the file and the setting, and never shows what they hold.
    """
    authority = _signs_as(directory, directory.authority_key, str.strip, problems)
    meter = _signs_as(directory, directory.meter_key, str.strip, problems)
    storefront = _signs_as(directory, directory.storefront_environment, _credential, problems)
    account = _account(directory, problems)
    if authority is None or meter is None or storefront is None or account is None:
        return None
    return Secrets(Principals(authority, meter, storefront), account)


def read_storefront_credentials(
    directory: SellerDirectory, registry_url: str, problems: list[Problem]
) -> StorefrontCredentials | None:
    """The storefront's signer and its token for ``registry_url``, or None beside a problem for each file that holds none."""
    signer = _signer(directory, directory.storefront_environment, _credential, problems)
    overlay = _overlay(directory, problems)
    if signer is None or overlay is None:
        return None
    try:
        return StorefrontCredentials(signer, _registry_token(overlay, registry_url))
    except ValueError:
        problems.append(
            Problem(f"{directory.named(directory.overlay)} [registry.auth]", "states a registry by something that is no URL")
        )
        return None


def open_to_containers(directory: SellerDirectory) -> None:
    """Make the mounted secrets readable to the containers, whose user is not the seller, and to no one else.

    An editor that replaces the overlay gives it the mode of the seller's umask.
    """
    for path, mode in (
        (directory.secrets, CLOSED_DIRECTORY_MODE),
        (directory.authority_key, MOUNTED_MODE),
        (directory.meter_key, MOUNTED_MODE),
        (directory.overlay, MOUNTED_MODE),
    ):
        path.chmod(mode)


def _signs_as(
    directory: SellerDirectory, path: Path, credential: Callable[[str], str], problems: list[Problem]
) -> Identity | None:
    signer = _signer(directory, path, credential, problems)
    return None if signer is None else signer.identity


def _signer(
    directory: SellerDirectory, path: Path, credential: Callable[[str], str], problems: list[Problem]
) -> Signer | None:
    text = _read(directory, path, problems)
    if text is None:
        return None
    try:
        return create_signer(IdentityScheme.ED25519, credential(text))
    except ValueError:
        problems.append(
            Problem(directory.named(path), "holds no Ed25519 signing key; restore the file `init` wrote")
        )
        return None


def _credential(environment: str) -> str:
    """The storefront's credential as Compose gives it to the container: of two lines stating it, the last."""
    stated = dict(line.partition("=")[::2] for line in environment.splitlines())
    return stated.get(CREDENTIAL_VARIABLE, "")


def _overlay(directory: SellerDirectory, problems: list[Problem]) -> Mapping[str, Any] | None:
    text = _read(directory, directory.overlay, problems)
    if text is None:
        return None
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        # The position alone: the parser's text can quote a name it read.
        position = str(exc).rpartition("(")[2].rstrip(")")
        problems.append(Problem(directory.named(directory.overlay), f"is not a TOML document, {position}"))
        return None


def _registry_token(overlay: Mapping[str, Any], url: str) -> str | None:
    """The token the overlay states for the registry at ``url``, matched as the storefront matches it."""
    registry = overlay.get("registry")
    stated = registry.get("auth") if isinstance(registry, Mapping) else None
    if not isinstance(stated, Mapping):
        return None
    token = {_same_address(address): token for address, token in stated.items()}.get(_same_address(url))
    return str(token) if token else None


def _same_address(url: str) -> str:
    """One form for each address the storefront takes as the same: in any case, with or without a bare final slash."""
    parts = urlsplit(url.strip())
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), "" if parts.path == "/" else parts.path, parts.query, parts.fragment)
    )


def _account(directory: SellerDirectory, problems: list[Problem]) -> str | None:
    """The account the wallet key controls."""
    overlay = _overlay(directory, problems)
    if overlay is None:
        return None
    name = directory.named(directory.overlay)
    wallet = overlay.get("wallet")
    key = wallet.get("private_key") if isinstance(wallet, Mapping) else None
    if key is None or key == "":
        problems.append(
            Problem(f"{name} [wallet].private_key", "must not be blank; state the key of the account that sells")
        )
        return None
    try:
        return create_signer(IdentityScheme.EIP191, key).identity.identifier
    except (TypeError, ValueError):
        problems.append(Problem(f"{name} [wallet].private_key", "must be a private key of 64 hex digits"))
        return None


def _read(directory: SellerDirectory, path: Path, problems: list[Problem]) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        reason = "is not UTF-8 text"
    except OSError as exc:
        reason = f"could not be read: {exc.strerror}"
    problems.append(Problem(directory.named(path), reason))
    return None
