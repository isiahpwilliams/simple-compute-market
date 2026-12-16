"""The domain's pricing of metered inference: a priced bound, a priced usage, a signed report.

Each reads the accepted terms a key's first grant pins. A bound and a usage
are plain JSON to the family's authority and gate, which know no inference
unit, so they are validated here, where their shape is known.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from market_core.schemas import SettlementPrice
from market_identity import Signer

from arkhai_inference.listings.pricing import CACHED_PROMPT_RATE, PROMPT_RATE, usage_rates, validate_price
from arkhai_inference.usage.evidence import (
    InferenceUsageEvidenceBodyV1,
    canonical_signed_usage_evidence,
    sign_inference_usage_evidence,
)
from arkhai_inference.usage.models import (
    InferenceUsageRecord,
    UsageCounts,
    UsageOutcome,
    derive_charge,
    exact_charge,
)


class UsageBound(UsageCounts):
    """The most a request can consume, priced before it is served."""


class MeasuredUsage(UsageCounts):
    """What a request consumed, as its model server reported it, and how it ended."""

    outcome: UsageOutcome


def pinned_price(accepted_terms: Mapping[str, Any]) -> SettlementPrice:
    """The price a grant's accepted terms pin, held to an inference option's shape.

    Terms pinning no price are refused naming that reason, since there is
    nothing to price a bound or a usage against.
    """
    price = accepted_terms.get("price")
    if price is None:
        raise ValueError("the key's accepted terms pin no price to meter against")
    pinned = SettlementPrice.model_validate(price)
    validate_price(pinned)
    return pinned


def price_bound(bound: Mapping[str, Any], accepted_terms: Mapping[str, Any]) -> int:
    """Base units the authority holds for ``bound`` under the pinned price.

    A bound's prompt tokens are counted without knowing which the model server
    will read from its cache, so they are priced at the higher of the prompt
    and cached-prompt rates, and the amount covers either.
    """
    counts = UsageBound.model_validate(bound)
    rates = usage_rates(pinned_price(accepted_terms))
    return exact_charge(
        rates,
        prompt_tokens=counts.prompt_tokens,
        cached_prompt_tokens=counts.cached_prompt_tokens,
        completion_tokens=counts.completion_tokens,
        image_units=counts.image_units,
        prompt_rate=max(rates[PROMPT_RATE], rates[CACHED_PROMPT_RATE]),
    )


def usage_record(
    usage: Mapping[str, Any], *, model_id: str, key_id: str, request_id: str
) -> InferenceUsageRecord:
    """The record of one settled request, refused where ``usage`` is not a measured usage."""
    measured = MeasuredUsage.model_validate(usage)
    return InferenceUsageRecord(
        model_id=model_id,
        key_id=key_id,
        request_id=request_id,
        **measured.model_dump(),
    )


def price_usage(
    usage: Mapping[str, Any],
    accepted_terms: Mapping[str, Any],
    *,
    model_id: str,
    key_id: str,
    request_id: str,
) -> int:
    """Base units ``usage`` costs under the pinned price, by the domain's charge derivation."""
    record = usage_record(usage, model_id=model_id, key_id=key_id, request_id=request_id)
    return derive_charge(record, pinned_price(accepted_terms))


def signed_usage_report(
    usage: Mapping[str, Any],
    accepted_terms: Mapping[str, Any],
    *,
    model_id: str,
    key_id: str,
    request_id: str,
    debited: int,
    grant_id: str,
    fulfillment_id: str,
    recorded_at_unix: int,
    signer: Signer,
) -> str:
    """The canonical signed evidence of one settled request, stating its charge and what was debited.

    The charge is derived here again, from the record and the pinned price, so
    the evidence's own validation holds it to the derivation a reader repeats.
    """
    record = usage_record(usage, model_id=model_id, key_id=key_id, request_id=request_id)
    price = pinned_price(accepted_terms)
    body = InferenceUsageEvidenceBodyV1(
        record=record,
        price=price,
        charge=derive_charge(record, price),
        debited=debited,
        grant_id=grant_id,
        fulfillment_id=fulfillment_id,
        issuer=signer.identity,
        recorded_at_unix=recorded_at_unix,
    )
    return canonical_signed_usage_evidence(sign_inference_usage_evidence(body, signer))
