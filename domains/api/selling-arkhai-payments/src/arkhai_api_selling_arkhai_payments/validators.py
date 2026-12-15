"""The payer and publication-clause checks a credit sale makes on the Arkhai payments surface."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from market_arkhai_payments import ARKHAI_PAYMENTS_MECHANISM
from market_arkhai_payments.models import AccountId
from market_settlement_runtime import SettlementPublicationClause


#: The mechanism inputs only a payment billed by the period states.
_PERIODIC_INPUTS = ("period", "reserve_ahead_seconds", "setup_amount")


def validate_payer_account(value: Any) -> str:
    return AccountId.model_validate(value).root


def refuse_periodic_terms(clause: Mapping[str, Any], *, noun: str) -> None:
    """Refuse a payment clause, as configured or compiled, that bills by the period, naming each term that does.

    An api-family payment is one purchase, held through its dispute window: no
    stage of the family starts, refills or stops a period.
    """
    stated = clause.get("mechanism_input")
    inputs = stated if isinstance(stated, Mapping) else {}
    terms = [
        *(["recurring"] if clause.get("recurring") is not None else []),
        *(f"mechanism_input.{name}" for name in _PERIODIC_INPUTS if inputs.get(name) is not None),
    ]
    if terms:
        raise ValueError(
            f"{noun} payment clause states {', '.join(terms)}: a payment is a once-only purchase, "
            "never billed by the period"
        )


def validate_payment_publication_clause(value: Any, *, noun: str) -> SettlementPublicationClause:
    """Map a once-only clause's supported credit units to the shared integer-base-unit rate surface.

    ``noun`` names what is sold, as the composing storefront's refusals spell it.
    """
    clause = SettlementPublicationClause.model_validate(value)
    refuse_periodic_terms(clause.model_dump(), noun=noun)
    if (
        clause.mechanism != ARKHAI_PAYMENTS_MECHANISM
        or clause.per not in {"credit", "token", "request"}
        or clause.rate is None
        or not clause.rate.isdigit()
    ):
        raise ValueError(f"{noun} payment rate must be integer base units per credit")
    return clause


__all__ = [
    "refuse_periodic_terms",
    "validate_payer_account",
    "validate_payment_publication_clause",
]
