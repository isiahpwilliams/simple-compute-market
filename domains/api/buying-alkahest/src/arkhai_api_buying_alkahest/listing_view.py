"""An options-only listing as the buyer's Alkahest escrow path reads it.

A listing that publishes Alkahest settlement options and no accepted escrow
keeps each option's escrow, and the release condition it settles under, in the
option's own ``settlement.accepted_escrow``. The escrow path reads only a
listing's ``accepted_escrows`` and ``demands``: the buyer picks an escrow from
the first, authorizes its condition against the second, and records the second
for a resumed run to derive its escrow from. The seller reads the same view of
the listing it published, so both derive one escrow.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from market_alkahest import ALKAHEST_MECHANISM_ID
from market_core.schemas import settlement_option_schema


def _stored_list(value: Any) -> list[Any] | None:
    """A listing field as a list, read from its JSON text where a store keeps one; None when unreadable."""
    if value is None:
        return []
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    return list(value) if isinstance(value, (list, tuple)) else None


def negotiation_listing(listing: Mapping[str, Any]) -> Mapping[str, Any]:
    """The listing the Alkahest escrow path reads.

    For a listing carrying Alkahest options whose ``accepted_escrows`` is absent
    or empty, as a list or its stored text, a copy whose ``accepted_escrows``
    are those options' ``settlement.accepted_escrow`` entries, in option order,
    and whose ``demands`` are those entries' release conditions, each once, in
    order. Any other listing is returned as the same object.
    """
    if _stored_list(listing.get("accepted_escrows")) != []:
        return listing
    entries: list[dict[str, Any]] = []
    for raw in _stored_list(listing.get("settlement_options")) or []:
        option = raw.model_dump(mode="json") if hasattr(raw, "model_dump") else raw
        if not isinstance(option, Mapping) or settlement_option_schema(option) != ALKAHEST_MECHANISM_ID:
            continue
        settlement = option.get("settlement")
        entry = settlement.get("accepted_escrow") if isinstance(settlement, Mapping) else None
        if isinstance(entry, Mapping):
            entries.append(dict(entry))
    if not entries:
        return listing
    demands: list[Any] = []
    for entry in entries:
        demand = entry.get("demand")
        if demand is not None and demand not in demands:
            demands.append(demand)
    return {**listing, "accepted_escrows": entries, "demands": demands}


__all__ = ["negotiation_listing"]
