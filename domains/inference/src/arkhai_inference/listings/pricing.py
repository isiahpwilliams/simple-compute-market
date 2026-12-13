"""The rates an inference listing may advertise.

One credit is one base unit of the settlement option's asset, so every option
advertises exactly one amount rate of one per credit and a purchase of a
quantity settles for that quantity. Consumption is priced by the option's
usage rates, in base units of the same asset: each option is self-contained,
and options on one listing may name different assets.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from fractions import Fraction
from typing import Any

from market_core.schemas import SettlementOption, SettlementPrice

from arkhai_inference.listings.models import MAX_BASE_UNIT_AMOUNT

UNIT_RATE = 1

PROMPT_RATE = "million_prompt_tokens"
COMPLETION_RATE = "million_completion_tokens"
CACHED_PROMPT_RATE = "million_cached_prompt_tokens"
IMAGE_RATE = "image"
REQUEST_RATE = "request"

#: The units an inference option's usage rates may price, each at most once.
USAGE_RATES = (PROMPT_RATE, CACHED_PROMPT_RATE, COMPLETION_RATE, IMAGE_RATE, REQUEST_RATE)

#: The usage rates every inference option states; any other it omits is zero.
REQUIRED_USAGE_RATES = (PROMPT_RATE, COMPLETION_RATE)

#: The usage rates that price metered consumption rather than a request.
METERED_USAGE_RATES = (PROMPT_RATE, CACHED_PROMPT_RATE, COMPLETION_RATE, IMAGE_RATE)


def usage_rates(price: SettlementPrice) -> dict[str, Fraction]:
    """Every inference usage rate of ``price`` as an exact fraction, an omitted one zero.

    A rate is decimal text that may carry a fraction of a base unit, so it is
    read as a ``Fraction``: a float would round it, and a ``Decimal`` context
    rounds a product to its precision, so two readers could disagree on a
    charge. A unit outside the inference vocabulary is refused, since no
    charge would read it and the seller would publish a price it never charges.
    """
    rates = dict.fromkeys(USAGE_RATES, Fraction(0))
    for entry in price.usage:
        if entry.per not in rates:
            raise ValueError(f"an inference usage rate prices no unit {entry.per!r}")
        rates[entry.per] = Fraction(entry.value)
    return rates


def non_request_priced_rate(price: SettlementPrice) -> str | None:
    """The usage rate that keeps ``price`` from a fixed per-request charge, or ``None``.

    Metered rates must be zero, since nothing meters consumption. The request
    rate is the charge itself, so it is a whole number of base units of at
    least one (``consume`` refuses less, and a balance holds no fraction) and
    within the uint256 domain a settlement amount takes.
    """
    rates = usage_rates(price)
    for per in METERED_USAGE_RATES:
        if rates[per]:
            return per
    request = rates[REQUEST_RATE]
    if request.denominator != 1 or not 1 <= request <= MAX_BASE_UNIT_AMOUNT:
        return REQUEST_RATE
    return None


def request_charge(price: SettlementPrice) -> int:
    """The whole base units ``price`` charges per request, refused unless request-priced.

    This is the amount a grant pins and the gate consumes per admitted request,
    so a price :func:`non_request_priced_rate` names a rate of is refused here.
    """
    per = non_request_priced_rate(price)
    if per is not None:
        raise ValueError(f"the price is not request-priced: its {per} usage rate")
    return int(usage_rates(price)[REQUEST_RATE])


def checked_credit_total(unit_rate: Any, quantity: Any) -> int:
    """Multiply exact integer base units and reject fractions or overflow."""
    if isinstance(unit_rate, bool) or isinstance(quantity, bool):
        raise ValueError("inference rate and quantity must be integers")
    try:
        rate = int(unit_rate)
        count = int(quantity)
    except (TypeError, ValueError) as exc:
        raise ValueError("inference rate and quantity must be integers") from exc
    if rate != unit_rate or count != quantity:
        raise ValueError("inference pricing does not admit fractional base units")
    if rate < 0 or count < 1:
        raise ValueError("inference rate must be non-negative and quantity positive")
    total = rate * count
    if total > MAX_BASE_UNIT_AMOUNT:
        raise ValueError("inference quantity-scaled amount exceeds uint256")
    return total


def validate_price(price: SettlementPrice | None) -> None:
    """Refuse a price other than one amount rate of one per credit beside the inference usage rates.

    The amount rate is the price's only rate, so a quantity of credits settles
    for exactly that quantity and no other obligation field is filled beside it.
    Every other part of the price is then a fixed name, a vocabulary unit or
    decimal text, so a record pinning it carries no free text but its asset.
    """
    rates = [] if price is None else price.rates
    if price is None or len(rates) != 1 or rates[0].field != "amount":
        raise ValueError("an inference settlement option advertises exactly one amount rate")
    if rates[0].per != "credit":
        raise ValueError("inference settlement rate must be per credit")
    if checked_credit_total(rates[0].value, 1) != UNIT_RATE:
        raise ValueError("inference settlement rate must be exactly one base unit per credit")
    usage_rates(price)
    stated = {entry.per for entry in price.usage}
    for per in REQUIRED_USAGE_RATES:
        if per not in stated:
            raise ValueError(f"an inference settlement option states its {per} usage rate")


def validate_option(option: SettlementOption) -> None:
    """Refuse an option a buyer could not select at one base unit per credit, priced in usage rates."""
    validate_price(option.price)


def validate_listing_rates(
    settlement_options: Iterable[SettlementOption],
    accepted_escrows: Sequence[dict[str, Any]],
) -> None:
    """Refuse a listing a buyer could not select at one base unit per credit, priced in usage rates.

    An accepted escrow carries no price envelope to state usage rates in, so an
    inference listing prices only through settlement options and carries none.
    Each option is read in its own asset alone, so a rate bound never reads a
    price in an asset the option does not settle in.
    """
    if accepted_escrows:
        raise ValueError("an inference listing prices only through settlement options, not an accepted escrow")
    for option in settlement_options:
        validate_option(option)
