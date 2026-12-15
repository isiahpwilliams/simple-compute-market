"""Purchase-time verification hook, run on a listing's attestation envelope before any settlement is proposed.

Each mechanism's stage and its buy session both run it, because they are the two
places the buying library proposes from. No proof format is defined here.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

import typer
from arkhai_api_buying.stages import BuyRequest
from arkhai_api_buying_alkahest.stage import AlkahestBuyerStage, AlkahestBuySession
from arkhai_api_buying_arkhai_payments.stage import PaymentBuyerStage, PaymentBuySession
from arkhai_inference.listings import coerce_resource_dict


class PurchaseVerificationHook(Protocol):
    """Returns why the listing may not be bought, or ``None`` to admit it."""

    def __call__(self, attestation: Mapping[str, Any] | None) -> str | None: ...


def admit_all(attestation: Mapping[str, Any] | None) -> str | None:
    return None


def listing_refusal(listing: Mapping[str, Any], verify: PurchaseVerificationHook) -> str | None:
    attestation = coerce_resource_dict(listing.get("listing_resource")).get("attestation")
    return verify(attestation if isinstance(attestation, Mapping) else None)


class _VerifyingStage:
    """A buyer stage whose selection runs the purchase-time hook first."""

    def __init__(self, *args: Any, verify: PurchaseVerificationHook = admit_all, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.verify = verify

    def prepare_selection(self, selected: Any, *, listing: Any, **kwargs: Any) -> Any:
        refusal = listing_refusal(listing, self.verify)
        if refusal is not None:
            raise ValueError(f"listing {listing.get('listing_id')!r} refused before settlement: {refusal}")
        return super().prepare_selection(selected, listing=listing, **kwargs)


class _VerifyingBuySession:
    """A buy session whose proposal runs its stage's purchase-time hook first."""

    def __init__(self, stage: _VerifyingStage, request: BuyRequest) -> None:
        super().__init__(stage, request)
        self._verify = stage.verify

    def propose(self, listing: Mapping[str, Any], *, expiration_unix: int) -> Any | None:
        refusal = listing_refusal(listing, self._verify)
        if refusal is not None:
            # Skip it like a listing with no compatible settlement; another match may still be bought.
            typer.secho(
                f"listing {listing.get('listing_id')!r} refused before settlement: {refusal}",
                err=True,
                fg=typer.colors.YELLOW,
            )
            return None
        return super().propose(listing, expiration_unix=expiration_unix)


class VerifyingAlkahestStage(_VerifyingStage, AlkahestBuyerStage):
    """The Alkahest buyer stage with the purchase-time hook before each proposal."""

    def open_buy(self, request: BuyRequest) -> AlkahestBuySession:
        return _VerifyingAlkahestSession(self, request)


class _VerifyingAlkahestSession(_VerifyingBuySession, AlkahestBuySession):
    pass


class VerifyingPaymentsStage(_VerifyingStage, PaymentBuyerStage):
    """The Arkhai payments buyer stage with the purchase-time hook before each proposal."""

    def open_buy(self, request: BuyRequest) -> PaymentBuySession:
        return _VerifyingPaymentSession(self, request)


class _VerifyingPaymentSession(_VerifyingBuySession, PaymentBuySession):
    pass
