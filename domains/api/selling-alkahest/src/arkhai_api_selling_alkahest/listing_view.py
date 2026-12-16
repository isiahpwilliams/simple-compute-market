"""An options-only listing as the Alkahest escrow path reads it, and the options one proposal cannot tell apart.

A listing that publishes Alkahest settlement options and no accepted escrow
keeps each option's escrow, and the release condition it settles under, in the
option's own ``settlement.accepted_escrow``. The Alkahest escrow path reads
only a listing's ``accepted_escrows`` and ``demands``, so the seller negotiates
against a view listing those entries and their conditions as the listing's own.
The view is never stored, hashed or published: the record is.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from market_alkahest import ALKAHEST_MECHANISM_ID
from market_alkahest.release_authorization import (
    EscrowNotAcceptedError,
    ReleaseConditionError,
    authorized_release_condition,
    require_accepted_escrow,
)
from market_core.schemas import settlement_option_schema


class EscrowOptionError(ValueError):
    """An accepted escrow proposal is the escrow of none of the listing's options, or of more than one."""


def _stored_list(value: Any) -> list[Any] | None:
    """A listing field as a list, read from its stored JSON text where the store keeps one; None when unreadable."""
    if value is None:
        return []
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if isinstance(value, (list, tuple)):
        return list(value)
    return None


def _wire(value: Any) -> Any:
    return value.model_dump(mode="json") if hasattr(value, "model_dump") else value


def alkahest_options(listing: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The listing's ``alkahest.v1`` options that carry an accepted escrow, in option order."""
    options: list[dict[str, Any]] = []
    for raw in _stored_list(listing.get("settlement_options")) or []:
        option = _wire(raw)
        if not isinstance(option, Mapping) or settlement_option_schema(option) != ALKAHEST_MECHANISM_ID:
            continue
        settlement = option.get("settlement")
        entry = settlement.get("accepted_escrow") if isinstance(settlement, Mapping) else None
        if isinstance(entry, Mapping):
            options.append(dict(option))
    return options


def publishes_options_only(listing: Mapping[str, Any]) -> bool:
    """Whether ``listing`` carries Alkahest options and no accepted escrow, absent or empty, as a list or its stored text."""
    return _stored_list(listing.get("accepted_escrows")) == [] and bool(alkahest_options(listing))


def negotiation_listing(listing: Mapping[str, Any]) -> Mapping[str, Any]:
    """The listing the Alkahest escrow path negotiates against.

    For a listing publishing Alkahest options only, a copy whose
    ``accepted_escrows`` are those options' ``settlement.accepted_escrow``
    entries, in option order, and whose ``demands`` are those entries'
    release conditions, each once, in order. Any other listing is returned as
    the same object.
    """
    if not publishes_options_only(listing):
        return listing
    entries = [dict(option["settlement"]["accepted_escrow"]) for option in alkahest_options(listing)]
    demands: list[Any] = []
    for entry in entries:
        demand = entry.get("demand")
        if demand is not None and demand not in demands:
            demands.append(demand)
    return {**listing, "accepted_escrows": entries, "demands": demands}


def _escrow_is(entry: Mapping[str, Any], proposal: Mapping[str, Any]) -> bool:
    """Whether ``proposal``, authorized, is the escrow ``entry`` offers: its chain, escrow contract, literal fields and release condition.

    Compared as the kit's authorization compares them, through its own checks:
    the contract and literal fields as ``require_accepted_escrow`` holds a
    proposal to an accepted entry, and the condition as
    ``authorized_release_condition`` matches a selected one.
    """
    try:
        require_accepted_escrow(proposal, listing={"accepted_escrows": [entry]})
        authorized_release_condition(
            {"demands": [entry.get("demand")]},
            chain_name=str(proposal.get("chain_name") or ""),
            selected=proposal.get("demand"),
        )
    except ReleaseConditionError:
        return False
    return True


def option_for_escrow(listing: Mapping[str, Any], proposal: Mapping[str, Any]) -> dict[str, Any]:
    """The listing's Alkahest option whose accepted escrow the authorized ``proposal`` is.

    Raises ``EscrowOptionError`` naming ``escrow_not_in_accepted_set`` when none
    is: the view lists every option's escrow and every option's release
    condition, so an escrow of one option under a condition another option
    advertises on the chain passes authorization and is no option's. Raises it
    naming ``escrow_option_ambiguous`` when more than one is.
    """
    matches = [
        option
        for option in alkahest_options(listing)
        if _escrow_is(option["settlement"]["accepted_escrow"], proposal)
    ]
    if not matches:
        raise EscrowOptionError(
            "escrow_not_in_accepted_set: no option of the listing offers the "
            f"escrow on chain {proposal.get('chain_name')!r} at "
            f"{proposal.get('escrow_address')!r} under the selected release condition"
        )
    if len(matches) > 1:
        raise EscrowOptionError(
            "escrow_option_ambiguous: the accepted escrow is the escrow of options "
            + ", ".join(repr(option.get("option_id")) for option in matches)
        )
    return matches[0]


@dataclass(frozen=True)
class UnbuyablePair:
    """Two Alkahest options of one listing that one escrow proposal cannot both buy, and why."""

    first: str
    second: str
    reason: str


def _literal_fields_equal(first: Mapping[str, Any], second: Mapping[str, Any]) -> bool:
    # Each entry's literal fields must hold for a proposal for the other, as the
    # seller's shape guard holds a proposal to the first entry on its chain and
    # escrow contract.
    try:
        require_accepted_escrow(first, listing={"accepted_escrows": [second]})
        require_accepted_escrow(second, listing={"accepted_escrows": [first]})
    except EscrowNotAcceptedError:
        return False
    return True


def unbuyable_option_pairs(options: Sequence[Mapping[str, Any]]) -> list[UnbuyablePair]:
    """Each pair of ``options``' Alkahest options that cannot both be bought, in option order.

    Two options on one chain and escrow contract whose literal fields differ:
    the seller matches a proposal to the first accepted entry on its chain and
    escrow contract and holds it to that entry's literal fields, so the second
    is refused. Two options equal in chain, escrow contract, literal fields and
    release condition: a proposal for either is the escrow of both. Options that
    differ only in release condition are bought apart, and options on different
    chains or escrow contracts never meet.
    """
    entries = [
        (str(option.get("option_id")), option["settlement"]["accepted_escrow"])
        for option in alkahest_options({"settlement_options": list(options)})
    ]
    pairs: list[UnbuyablePair] = []
    for index, (first_id, first) in enumerate(entries):
        for second_id, second in entries[index + 1:]:
            same_contract = first.get("chain_name") == second.get("chain_name") and str(
                first.get("escrow_address") or ""
            ).lower() == str(second.get("escrow_address") or "").lower()
            if not same_contract:
                continue
            if not _literal_fields_equal(first, second):
                pairs.append(UnbuyablePair(first_id, second_id, "escrow_contract_shared"))
            elif _escrow_is(first, second):
                pairs.append(UnbuyablePair(first_id, second_id, "escrow_indistinguishable"))
    return pairs


__all__ = [
    "EscrowOptionError",
    "UnbuyablePair",
    "alkahest_options",
    "negotiation_listing",
    "option_for_escrow",
    "publishes_options_only",
    "unbuyable_option_pairs",
]
