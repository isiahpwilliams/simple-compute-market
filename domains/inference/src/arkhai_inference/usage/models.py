"""Inference usage records and charge derivation.

A record is what one request consumed; ``derive_charge`` is the domain's
deterministic interpretation of it against the price the grant pins, so
independent gates agree on the integer. ``prompt_tokens`` excludes the cached
prompt tokens counted separately. A request that consumed nothing it could be
charged for — its upstream failed, or its model server reported no usage — is
recorded ``failed`` or ``unmeasured`` and costs nothing.
"""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Literal, get_args

from market_core.schemas import SettlementPrice
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from arkhai_inference.listings.models import MAX_BASE_UNIT_AMOUNT
from arkhai_inference.listings.pricing import (
    CACHED_PROMPT_RATE,
    COMPLETION_RATE,
    IMAGE_RATE,
    PROMPT_RATE,
    REQUEST_RATE,
    usage_rates,
)

UsageOutcome = Literal["completed", "cancelled", "failed", "unmeasured"]
USAGE_OUTCOMES: tuple[str, ...] = get_args(UsageOutcome)

#: The outcomes charged nothing whatever counts their record carries.
UNCHARGED_OUTCOMES = frozenset({"failed", "unmeasured"})

_TOKENS_PER_UNIT = 1_000_000
_SAFE_REF_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,254}$"


class UsageCounts(BaseModel):
    """What a request consumed, or may consume, in each unit a price can charge."""

    model_config = ConfigDict(extra="forbid")

    prompt_tokens: StrictInt = Field(ge=0)
    completion_tokens: StrictInt = Field(ge=0)
    cached_prompt_tokens: StrictInt = Field(default=0, ge=0)
    image_units: StrictInt = Field(default=0, ge=0)


class InferenceUsageRecord(UsageCounts):
    model_id: str = Field(pattern=_SAFE_REF_PATTERN)
    key_id: str = Field(pattern=_SAFE_REF_PATTERN)
    request_id: str = Field(pattern=_SAFE_REF_PATTERN)
    outcome: UsageOutcome


def derive_charge(record: InferenceUsageRecord, price: SettlementPrice) -> int:
    """Base units one record costs under one price; zero when nothing chargeable was measured.

    The sum is exact and rounded up once, to a whole base unit: rounding each
    part up would charge 3 for parts of 0.75, 0.75 and 0.5 that sum to 2, and
    two implementations rounding in different places would disagree.
    """
    if record.outcome in UNCHARGED_OUTCOMES:
        return 0
    rates = usage_rates(price)
    return exact_charge(
        rates,
        prompt_tokens=record.prompt_tokens,
        cached_prompt_tokens=record.cached_prompt_tokens,
        completion_tokens=record.completion_tokens,
        image_units=record.image_units,
    )


def exact_charge(
    rates: dict[str, Fraction],
    *,
    prompt_tokens: int,
    cached_prompt_tokens: int,
    completion_tokens: int,
    image_units: int,
    prompt_rate: Fraction | None = None,
) -> int:
    """The ceiling of the exact sum of the counts under ``rates``, plus the request rate.

    ``prompt_rate`` replaces the prompt rate where given, so a bound can price
    its prompt tokens at a rate of its own; a charge beyond uint256 is refused.
    """
    tokens = (
        prompt_tokens * (rates[PROMPT_RATE] if prompt_rate is None else prompt_rate)
        + cached_prompt_tokens * rates[CACHED_PROMPT_RATE]
        + completion_tokens * rates[COMPLETION_RATE]
    )
    charge = math.ceil(
        tokens / _TOKENS_PER_UNIT + image_units * rates[IMAGE_RATE] + rates[REQUEST_RATE]
    )
    if charge > MAX_BASE_UNIT_AMOUNT:
        raise ValueError("derived charge exceeds uint256")
    return charge
