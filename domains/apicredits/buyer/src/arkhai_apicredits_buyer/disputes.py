"""How this buyer files a case: the mediation interface's adapter, under its credential for the authority."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from market_arkhai_mediation.adapter import MediationAdapter
from market_arkhai_mediation.client import MediationClient, MediationCredential
from market_deal_lifecycle.adapters import DisputeBinding
from market_deal_lifecycle.configuration import DisputeCredential


@asynccontextmanager
async def open_mediation(
    binding: DisputeBinding,
    agreement: dict[str, Any],
    credential: DisputeCredential,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> AsyncIterator[MediationAdapter]:
    """The Agreement's mediation adapter; its client closes with the context."""
    async with MediationClient(
        binding.authority,
        MediationCredential(binding.authority.identity, token=credential.resolve()),
        transport=transport,
        ca_bundle=credential.ca_bundle_path,
    ) as client:
        yield MediationAdapter(binding, agreement, client)
