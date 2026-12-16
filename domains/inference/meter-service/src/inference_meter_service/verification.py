"""The per-request verification hook, run after a key is verified and before its bound is reserved.

It receives the key's accepted terms and digest as verification returned them,
so a proof format can check what the buyer accepted; no proof format is defined
here, and the meter admits every verified key.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class VerificationRefusal:
    """Why a hook refused a request."""

    status: int
    error: str


class VerificationHook(Protocol):
    """Asynchronous, since a proof format may need to fetch what it verifies against."""

    async def __call__(
        self, accepted_terms: Mapping[str, Any] | None, terms_digest: str | None,
    ) -> VerificationRefusal | None: ...


async def admit_all(
    accepted_terms: Mapping[str, Any] | None, terms_digest: str | None,
) -> VerificationRefusal | None:
    """The default hook: admits every verified key."""
    return None
