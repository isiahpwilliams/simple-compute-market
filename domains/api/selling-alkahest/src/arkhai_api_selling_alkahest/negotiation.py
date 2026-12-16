"""The Alkahest escrow in negotiation: the opening's proposal step and the escrow path of an acceptance."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from market_alkahest import ALKAHEST_MECHANISM_ID
from market_alkahest.proposals import (
    ReleaseConditionError,
    SettlementPlanMaterializationError,
    accepted_escrow_artifacts_from_proposal,
    authorized_escrow_proposal_at_amount,
)
from market_alkahest.schemas import (
    EscrowProposal,
    normalize_proposal_against_accepted_escrows,
)
from market_core.schemas import SettlementOption, SettlementSelection, derive_settlement_option_id
from market_identity import Identity
from market_negotiation_runtime import OfferUnfulfillableError

from arkhai_api_selling_alkahest.listing_view import (
    EscrowOptionError,
    negotiation_listing,
    option_for_escrow,
    publishes_options_only,
)

ChainConfigPaths = Callable[[], Mapping[str, str | None]]


def accepted_escrow_proposal(
    proposal: Mapping[str, Any], accepted_escrows: list[Any] | None
) -> dict[str, Any]:
    """The buyer's escrow proposal canonicalized against the listing's accepted escrows."""
    return normalize_proposal_against_accepted_escrows(
        proposal=EscrowProposal.model_validate(proposal),
        accepted_escrows=accepted_escrows,
    ).model_dump()


def accepted_escrow_artifacts(
    *,
    buyer_principal: Identity,
    seller_principal: Identity,
    proposal: Any,
    listing: Mapping[str, Any],
    agreed_amount: int,
    chain_config_paths: Mapping[str, str | None],
    uses_scalar_amount: bool = True,
    duration_seconds: int = 0,
    listing_record: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The durationless accepted settlement artifacts of an escrow deal.

    The escrow settles under the release condition ``listing`` authorizes on
    its chain, which a condition the proposal selects must be; the kit refuses
    any other, and a listing authorizing none, with ``ReleaseConditionError``,
    and an escrow whose plan cannot be materialized with
    ``SettlementPlanMaterializationError``.

    ``listing_record`` is the stored listing ``listing`` was read from. When it
    publishes Alkahest options only, the Agreement's settlement is the option
    whose accepted escrow the authorized proposal is, so the delivery carries
    that option's price; a proposal that is the escrow of no option, or of two,
    raises ``EscrowOptionError``. Otherwise the settlement is an option built
    from the proposal, priced in its token with no rates.
    """
    artifacts = accepted_escrow_artifacts_from_proposal(
        proposal=proposal,
        listing=listing,
        agreed_amount=agreed_amount,
        duration_seconds=duration_seconds,
        uses_scalar_amount=uses_scalar_amount,
        chain_config_paths=dict(chain_config_paths),
        heartbeat_interval_seconds=None,
    )
    plan = artifacts.get("settlement_plan")
    if isinstance(plan, dict):
        buyer_wire = buyer_principal.model_dump(mode="json")
        seller_wire = seller_principal.model_dump(mode="json")
        plan["buyer_principal"] = buyer_wire
        plan["seller_principal"] = seller_wire
        for obligation in plan.get("obligations") or []:
            if isinstance(obligation, dict):
                obligation["payer_principal"] = buyer_wire
                obligation["claimant_principal"] = seller_wire
    accepted = artifacts.get("accepted_escrow_proposal")
    if isinstance(accepted, Mapping):
        if listing_record is not None and publishes_options_only(listing_record):
            option = SettlementOption.model_validate(option_for_escrow(listing_record, accepted))
        else:
            params = {"accepted_escrow": dict(accepted)}
            asset = str((accepted.get("fields") or {}).get("token") or "")
            price = {"asset": asset, "rates": []}
            settlement = {"schema": ALKAHEST_MECHANISM_ID, **params}
            option = SettlementOption(
                option_id=derive_settlement_option_id(price=price, settlement=settlement),
                price=price, settlement=settlement,
            )
        artifacts["_agreement_settlement_option"] = option.model_dump(mode="json")
        artifacts["settlement_selection"] = SettlementSelection(
            option_id=option.option_id,
            settlement={"schema": option.settlement_schema},
            expiration_unix=accepted.get("expiration_unix"),
        ).model_dump(mode="json", exclude_none=True)
    return artifacts


class AlkahestEscrowAcceptance:
    """The escrow path of an acceptance, under the release condition the listing authorizes.

    A listing publishing Alkahest options only is negotiated, authorized and
    planned against its view (``listing_view.negotiation_listing``), which
    lists its options' escrows and release conditions as its own; the stored
    record stays what the Agreement hashes.
    """

    def __init__(self, chain_config_paths: ChainConfigPaths) -> None:
        self._chain_config_paths = chain_config_paths

    def negotiation_listing(self, record: Mapping[str, Any]) -> Mapping[str, Any]:
        return negotiation_listing(record)

    def offer(self, acceptance: Any) -> dict[str, Any]:
        try:
            return authorized_escrow_proposal_at_amount(
                proposal=acceptance.pinned_proposal,
                listing=negotiation_listing(acceptance.listing_record),
                agreed_amount=acceptance.negotiated_scalar,
                uses_scalar_amount=acceptance.uses_scalar_amount,
            )
        except ReleaseConditionError as exc:
            raise OfferUnfulfillableError(str(exc)) from exc

    def accept(self, acceptance: Any) -> dict[str, Any]:
        try:
            return accepted_escrow_artifacts(
                buyer_principal=acceptance.buyer_principal,
                seller_principal=acceptance.seller_principal,
                proposal=acceptance.pinned_proposal,
                agreed_amount=acceptance.negotiated_scalar,
                uses_scalar_amount=acceptance.uses_scalar_amount,
                listing=negotiation_listing(acceptance.listing_record),
                listing_record=acceptance.listing_record,
                chain_config_paths=self._chain_config_paths(),
            )
        except (
            ReleaseConditionError,
            SettlementPlanMaterializationError,
            EscrowOptionError,
        ) as exc:
            raise OfferUnfulfillableError(str(exc)) from exc


__all__ = [
    "AlkahestEscrowAcceptance",
    "accepted_escrow_artifacts",
    "accepted_escrow_proposal",
]
