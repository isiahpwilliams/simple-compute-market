"""The api family's bearer gate (Python).

A seller-side component that gates a downstream HTTP app on prepaid
credits: it extracts the bearer key, verifies it against the family
authority (short-TTL cache), meters each request by consuming credits
(synchronously near exhaustion, optionally batched above a low-balance
threshold), and maps a drained key to a 402 whose body points at the
listing to buy more (the re-purchase loop). A composition metering its
requests' usage instead reserves a bound before serving a request and
settles what it used, or releases a request it did not serve. The
authority alone verifies keys and keeps the accounts.

The behavioral contract — status codes and machine-readable bodies —
is shared with the TypeScript and Rust gates and pinned by the
conformance fixtures under ``domains/api/gate-ports/conformance``; the
metered operations, which only this gate offers, by its metered trace.
"""

from .asgi import TokenGateMiddleware
from .client import ConsumeResult, ReserveResult, SettleResult, TokensClient, VerifyResult
from .config import GateConfig, PurchasePointer
from .gate import (
    GATE_CLOSED,
    INVALID_API_KEY,
    MISSING_API_KEY,
    GateDecision,
    Reservation,
    TokenGate,
    UnsettledCharges,
    VerifiedKey,
    key_id_from_secret,
    parse_bearer,
)

__all__ = [
    "GATE_CLOSED",
    "ConsumeResult",
    "GateConfig",
    "GateDecision",
    "INVALID_API_KEY",
    "MISSING_API_KEY",
    "PurchasePointer",
    "Reservation",
    "ReserveResult",
    "SettleResult",
    "TokenGate",
    "TokenGateMiddleware",
    "TokensClient",
    "UnsettledCharges",
    "VerifiedKey",
    "VerifyResult",
    "key_id_from_secret",
    "parse_bearer",
]
