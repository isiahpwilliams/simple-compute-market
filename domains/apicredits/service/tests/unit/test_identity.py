"""The service's refusal of a signing credential configured without any trusted
principal, over each combination of the two halves.

The identity is built directly with the halves a deployment would configure;
keys and principals are deterministic development fixtures, never used on a
public network.
"""

from __future__ import annotations

from base64 import urlsafe_b64encode

import pytest
from market_identity import Ed25519Signer
from market_site.identity import SiteIdentity, SiteIdentityError

from apicredits_service.identity import refuse_credential_without_principals

CREDENTIAL = urlsafe_b64encode(b"credits-authority-seed-32-byte!!").rstrip(b"=")
STOREFRONT = Ed25519Signer(b"credits-storefront-seed-32-byte!").identity.identifier


@pytest.mark.parametrize(
    "principals",
    [None, {}, {"seller": []}],
    ids=["absent", "no-roles", "an-empty-role"],
)
def test_a_credential_without_any_trusted_principal_is_refused_naming_them(principals) -> None:
    identity = SiteIdentity(credential=CREDENTIAL, trusted_principals=principals)

    with pytest.raises(SiteIdentityError, match="trusted_principals"):
        refuse_credential_without_principals(identity)


def test_a_credential_with_trusted_principals_is_accepted_and_enabled() -> None:
    identity = SiteIdentity(credential=CREDENTIAL, trusted_principals={"seller": [STOREFRONT]})

    refuse_credential_without_principals(identity)

    assert identity.enabled


def test_neither_half_is_accepted_and_leaves_signed_authentication_off() -> None:
    identity = SiteIdentity()

    refuse_credential_without_principals(identity)

    assert not identity.enabled
