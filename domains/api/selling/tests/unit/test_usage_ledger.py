"""What a usage ledger refuses before it reads anything."""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock

import pytest
from arkhai_api_client import AuthorityClient
from market_identity import TrustedIdentitySet
from market_storefront_kit import LifecycleRouteError

from arkhai_api_selling.contributions import UsageReporting
from arkhai_api_selling.usage_ledger import UsageLedger
from tests.bundles import EXAMPLE, ISSUER

METERED = replace(EXAMPLE, usage_reporting=UsageReporting(read=MagicMock(), verify=MagicMock()))


@pytest.mark.parametrize("absent", ["database_path", "authority", "trusted_issuers"])
async def test_a_step_before_the_storefront_is_composed_is_refused(absent):
    authority = AsyncMock(spec=AuthorityClient)
    collaborators = {
        "database_path": lambda: "storefront.db",
        "authority": lambda: authority,
        "trusted_issuers": lambda: TrustedIdentitySet(identities=(ISSUER.identity,)),
        absent: lambda: None,
    }

    with pytest.raises(LifecycleRouteError) as refused:
        await UsageLedger(METERED, **collaborators).step()

    assert refused.value.status_code == 503
    authority.list_usage_reports.assert_not_awaited()


def test_a_bundle_without_usage_reporting_has_no_ledger():
    with pytest.raises(ValueError, match="usage reporting"):
        UsageLedger(
            EXAMPLE, database_path=lambda: None, authority=lambda: None, trusted_issuers=lambda: None
        )
