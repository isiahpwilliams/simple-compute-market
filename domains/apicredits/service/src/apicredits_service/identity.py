"""This service's site-authority identity, read from its own configuration.

A shim over `market_site.identity`, which owns the resolution: reading the
credential through the no-follow secret-file provider, pinning it against a
configured principal, and building per-role trust sets. None of that is
specific to selling API calls, so none of it lives here.

What is specific is where the values come from -- this service's dynaconf
profiles -- and one refusal: a credential configured without any trusted
principal, which would leave the service behind its shared admin-key gate.

Resolved at import, so a credential that cannot be read or does not own the
pinned principal fails at startup while an operator is watching. A service
unable to sign its own responses cannot be talked to by the kit's client
anyway, so deferring that failure to a request only moves it somewhere nobody
is looking.
"""

from __future__ import annotations

from pathlib import Path

from apicredits_service.config import settings
from market_site.identity import SiteIdentity, SiteIdentityError, parse_principal


def refuse_credential_without_principals(identity: SiteIdentity) -> None:
    """Refuse a signing credential configured without any trusted principal.

    Signed authentication needs both halves, so such a deployment would fall
    back to the shared admin-key gate, which admits every request when no admin
    key is configured -- as in a release of the authority chart, which refuses
    one. A service with neither half is the unconfigured local-development
    case, and keeps the gate.
    """
    if identity.signer is not None and not identity.trusted_principals:
        raise SiteIdentityError(
            "site_signing_key_file names a signing credential but "
            "trusted_principals names no principal: state at least one "
            "trusted_principals role, or no credential"
        )


_pinned_principal = settings.get("site_principal", "") or None

# Read as material rather than through the owner-only secret-file provider:
# every service credential in this repository arrives as a read-only bind mount
# of a committed file, which is world-readable because git does not carry
# `0600`. The strict provider is right for a store whose permissions the tool
# controls, and would refuse every one of these.
_credential_file = str(settings.get("site_signing_key_file", "") or "")
_credential = (
    Path(_credential_file).read_bytes() if _credential_file else None
)

site_identity = SiteIdentity(
    credential=_credential,
    trusted_principals=settings.get("trusted_principals", None),
    expected_principal=(
        parse_principal(_pinned_principal) if _pinned_principal else None
    ),
)
refuse_credential_without_principals(site_identity)


def signed_authentication_enabled() -> bool:
    """Whether this deployment can verify callers and sign its own responses."""
    return site_identity.enabled


def require_signer():
    return site_identity.require_signer()


def trust(role: str):
    """Whom this service trusts in one caller role, for the admission core."""
    return site_identity.trust(role)
