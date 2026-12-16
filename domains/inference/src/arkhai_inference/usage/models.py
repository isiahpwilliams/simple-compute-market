"""Inference usage records and charge derivation.

A record is what one request consumed; ``derive_charge`` is the domain's
deterministic interpretation of it against the price the grant pins, so
independent gates agree on the integer. ``prompt_tokens`` excludes the cached
prompt tokens counted separately.
"""

from __future__ import annotations

import math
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

UsageOutcome = Literal["completed", "cancelled", "failed"]
USAGE_OUTCOMES: tuple[str, ...] = get_args(UsageOutcome)

_TOKENS_PER_UNIT = 1_000_000
_SAFE_REF_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,254}$"


class InferenceUsageRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str = Field(pattern=_SAFE_REF_PATTERN)
    key_id: str = Field(pattern=_SAFE_REF_PATTERN)
    request_id: str = Field(pattern=_SAFE_REF_PATTERN)
    prompt_tokens: StrictInt = Field(ge=0)
    completion_tokens: StrictInt = Field(ge=0)
    cached_prompt_tokens: StrictInt = Field(default=0, ge=0)
    image_units: StrictInt = Field(default=0, ge=0)
    outcome: UsageOutcome


def derive_charge(record: InferenceUsageRecord, price: SettlementPrice) -> int:
    """Base units one record costs under one price; zero when the upstream failed.

    The sum is exact and rounded up once, to a whole base unit: rounding each
    part up would charge 3 for parts of 0.75, 0.75 and 0.5 that sum to 2, and
    two implementations rounding in different places would disagree.
    """
    if record.outcome == "failed":
        return 0
    rates = usage_rates(price)
    tokens = (
        record.prompt_tokens * rates[PROMPT_RATE]
        + record.cached_prompt_tokens * rates[CACHED_PROMPT_RATE]
        + record.completion_tokens * rates[COMPLETION_RATE]
    )
    charge = math.ceil(
        tokens / _TOKENS_PER_UNIT + record.image_units * rates[IMAGE_RATE] + rates[REQUEST_RATE]
    )
    if charge > MAX_BASE_UNIT_AMOUNT:
        raise ValueError("derived charge exceeds uint256")
    return charge
