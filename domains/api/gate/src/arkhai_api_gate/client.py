"""Async client for the authority's gate-facing surface.

Thin wrapper over ``verify`` / ``consume`` / ``consume-batch`` and a
metered request's ``reserve`` / ``settle``. All
verification and accounting authority lives in the authority; this only
shapes requests and classifies responses into the small result vocab
the gate dispatches on. ``httpx`` is injectable so tests drive it with
a ``MockTransport`` instead of a live authority.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

import httpx

from .signing import (
    GATED_APP_ROLE,
    AuthoritySigning,
    ResponseAuthenticationError,
    SignedCall,
)


# The authority's consume refusal reasons.
KEY_NOT_FOUND = "key_not_found"
KEY_REVOKED = "key_revoked"
INSUFFICIENT_CREDITS = "insufficient_credits"
KEY_OUT_OF_SCOPE = "key_out_of_scope"
#: The family authority's refusals of a key or of its credit.
REFUSALS = frozenset({KEY_NOT_FOUND, KEY_REVOKED, INSUFFICIENT_CREDITS, KEY_OUT_OF_SCOPE})

#: A reserve or settle repeated under a request identity the key already holds
#: or has settled, with another bound, usage or scope: nothing was written.
REQUEST_MISMATCH = "request_mismatch"
#: A reserve under a request identity the key has already settled, or a settle
#: whose report the authority's retention has pruned.
REQUEST_SETTLED = "request_settled"

#: Denial reported when the authority answered but could not be established
#: as the authority. Distinct from `insufficient_credits`: the key may be
#: perfectly good and something on the path is answering for the authority.
UNAUTHENTICATED_SERVICE = "unauthenticated_service"

#: Reported for every item of a batch the authority did not answer; whether
#: it settled them is unknown.
BATCH_UNAVAILABLE = "batch_unavailable"

#: Reported for a consume, reserve or settle the authority did not answer with
#: a result or a refusal — a ``4xx`` naming its reason; whether it was applied
#: is unknown.
CREDITS_UNAVAILABLE = "credits_unavailable"

#: Reported for a reserve or settle the authority refused, a ``4xx``, without
#: naming a reason: a bound or usage it cannot read, or an authority metering
#: nothing. The call was not applied.
CALL_REFUSED = "call_refused"

# The 4xx statuses that answer nothing of a metered call: a request timeout
# and a rate limit, which something on the path may answer for the authority.
_NOT_ANSWERED = frozenset({408, 429})

# The admission core's codes for an exact retry of a signed request whose
# first attempt still holds its lease, or ended with no recorded outcome:
# neither answers the call, so whether it was applied is unknown. A later
# repeat may pass a lease the first attempt has released; an outcome left
# unknown stays so, and a settle ends `CREDITS_UNAVAILABLE` once its
# attempts are spent. `tests/test_contract_parity.py` holds them equal to
# the core's.
_NOT_ANSWERED_CODES = frozenset({"request_in_progress", "exact_retry_outcome_unknown"})

#: The path and signed operation of each route this client calls, spelled
#: locally so the gate depends on httpx alone. The authority signs over its
#: own declarations, so any drift fails verification;
#: `tests/test_contract_parity.py` holds them equal. The batch route names no
#: single key, so its operation has no target and its request states no
#: resource.
VERIFY_PATH = "/api/v1/keys/{key_id}/verify"
CONSUME_PATH = "/api/v1/keys/{key_id}/consume"
CONSUME_BATCH_PATH = "/api/v1/keys/consume-batch"
RESERVE_PATH = "/api/v1/keys/{key_id}/reserve"
SETTLE_PATH = "/api/v1/keys/{key_id}/settle"
VERIFY_OPERATION = "credits_key_verify"
CONSUME_OPERATION = "credits_key_consume"
CONSUME_BATCH_OPERATION = "credits_key_consume_batch"
RESERVE_OPERATION = "credits_key_reserve"
SETTLE_OPERATION = "credits_key_settle"
BATCH_RESOURCE = None

#: Re-exported beside the operation table it pairs with: the role is what
#: decides whether a verified signature is also permitted on the route.
__all_roles__ = (GATED_APP_ROLE,)


@dataclass(frozen=True)
class VerifyResult:
    """A key's verification; a pinned key's accepted terms, digest, and charge, ``None`` when unpinned."""

    valid: bool
    status: str | None
    balance: int
    accepted_terms: dict[str, Any] | None = None
    terms_digest: str | None = None
    request_charge: int | None = None


@dataclass(frozen=True)
class VerifyUnavailable(VerifyResult):
    """No readable answer from the authority, so nothing is known about the key."""


_UNAVAILABLE = VerifyUnavailable(valid=False, status=None, balance=0)


def _flag(data: dict[str, Any], name: str, *, required: bool = False) -> bool:
    value = data[name] if required else data.get(name, False)
    if not isinstance(value, bool):
        raise ValueError(f"{name} is not a boolean")
    return value


#: The api family's rule for an amount -- a balance, a consumed amount, a
#: request charge -- spelled locally, as the routes are, and held equal to the
#: family's by `tests/test_contract_parity.py`: a JSON integer while
#: it lies within RFC 8785's integer domain and decimal-digit text beyond it,
#: so a canonical body signs at any magnitude and no reader parsing numbers as
#: floats loses digits. Either form is read; nothing else is coerced.
_CANONICAL_INTEGER_MAX = 2**53 - 1
_UINT256_MAX = 2**256 - 1
_DIGITS = re.compile(r"[0-9]{1,78}")


def wire_amount(value: int) -> int | str:
    """``value`` as the authority reads it: an integer at magnitude within 2^53 - 1, text beyond."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("an amount is an integer")
    return value if abs(value) <= _CANONICAL_INTEGER_MAX else str(value)


def _whole(data: dict[str, Any], name: str) -> int:
    value = data.get(name)
    if value is None:
        return 0
    if isinstance(value, str) and _DIGITS.fullmatch(value):
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= _UINT256_MAX:
        raise ValueError(f"{name} is not an amount")
    return value


def _refusal_balance(data: dict[str, Any]) -> int | None:
    """The balance a refusal states, or ``None`` where it states no amount."""
    return _stated(data, "balance")


def _stated(data: dict[str, Any], name: str) -> int | None:
    """The amount ``name`` a refusal states, or ``None`` where it states none.

    An omitted or unreadable amount states nothing, so it is carried as absent
    rather than read as ``0``, which would state an amount the authority never
    gave; the refusal itself still stands, settled by its reason.
    """
    if data.get(name) is None:
        return None
    try:
        return _whole(data, name)
    except ValueError:
        return None


def _stated_whole(data: dict[str, Any], name: str) -> int:
    """An amount an admitted answer must state; a missing one is unreadable, not ``0``."""
    if data.get(name) is None:
        raise ValueError(f"{name} is missing")
    return _whole(data, name)


def _count(data: dict[str, Any], name: str, *, least: int) -> int:
    """A non-amount integer of an answer -- a duration, a position -- at least ``least``."""
    value = data.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or value < least:
        raise ValueError(f"{name} is not an integer of at least {least}")
    return value


def _text(data: dict[str, Any], name: str) -> str | None:
    value = data.get(name)
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{name} is not a string")
    return value


def scope_fields(service: str | None, resource_id: str | None) -> dict[str, str]:
    """The expected key scope a request or batch item carries; nothing when unset."""
    scope = {}
    if service is not None:
        scope["service"] = service
    if resource_id is not None:
        scope["resource_id"] = resource_id
    return scope


@dataclass(frozen=True)
class ConsumeResult:
    """A consumption's result, or its refusal; ``balance`` is ``None`` when a
    refusal stated no amount, or when there was no readable answer."""

    ok: bool
    balance: int | None
    consumed: int = 0
    duplicate: bool = False
    reason: str | None = None  # set when ok is False


@dataclass(frozen=True)
class ReserveResult:
    """A hold the authority placed for one metered request, or its refusal.

    ``available`` is the key's balance less every live hold, after this one
    when it was placed; a refusal for credit states it beside ``required``, the
    amount the bound prices at. ``hold_seconds`` is how long the hold stands
    from the answer. An amount a refusal did not state is ``None``.
    """

    ok: bool
    balance: int | None
    held: int = 0
    available: int | None = None
    required: int | None = None
    hold_seconds: int = 0
    reason: str | None = None  # set when ok is False


@dataclass(frozen=True)
class SettleResult:
    """A settled metered request, or its refusal.

    ``charge`` is what the usage prices at and ``debited`` what the key paid,
    less where its allowance could not cover the charge; ``position`` is the
    usage report's. A repeat of a settled request is answered from what the
    authority recorded, ``duplicate`` set.
    """

    ok: bool
    balance: int | None
    charge: int = 0
    debited: int = 0
    position: int = 0
    duplicate: bool = False
    reason: str | None = None  # set when ok is False


class TokensClient:
    """Calls the authority for one gated app.

    Pass ``http`` (an ``httpx.AsyncClient``) to reuse a pooled
    connection across requests; tests pass one backed by a
    ``MockTransport``. When omitted, a client is created per call —
    convenient but unpooled.

    ``signing`` selects how the authority is authenticated to. With it, each
    request is signed under the marketplace's version 3 request profile in the
    ``service`` role and every answer — refusals included — is verified as the
    authority's. Without it, the legacy ``X-Admin-Key`` shared
    secret is sent, which is all the TypeScript and Rust siblings can
    currently do. Both are supported because the authority accepts exactly
    one of them at a time, chosen by its own configuration.

    Each call takes an optional ``request_id``: an exact retry passes the ID
    of the signed request it repeats, with the same arguments -- for a
    consumption, the same idempotency key -- and is signed with that
    request's origin. Without signing the ID is ignored. A metered request's
    own identity on its key, which its reserve and settle carry in their
    bodies, is ``metered_request_id``.
    """

    def __init__(
        self,
        *,
        service_url: str,
        admin_key: str = "",
        timeout: float = 10.0,
        http: httpx.AsyncClient | None = None,
        signing: AuthoritySigning | None = None,
    ) -> None:
        self._base = service_url.rstrip("/")
        self._headers = {"X-Admin-Key": admin_key} if admin_key else {}
        self._timeout = timeout
        self._http = http
        self._signing = signing

    def _sign(
        self,
        body: dict[str, Any],
        *,
        operation: str,
        resource: str | None,
        request_id: str | None,
    ) -> SignedCall | None:
        """The signed call for ``body``, or ``None`` for a client presenting the
        shared secret. A request ID reused for other content raises
        ``ValueError`` here, before anything is sent."""
        if self._signing is None:
            return None
        return self._signing.sign(
            method="POST", operation=operation, resource=resource, body=body,
            request_id=request_id,
        )

    async def _post(
        self, path: str, body: dict[str, Any], call: SignedCall | None,
    ) -> httpx.Response:
        """POST ``body`` to ``path``: the signed call and its verified answer, or
        under the shared secret."""
        url = self._base + path
        if call is None:
            return await self._send(url, json=body, headers=self._headers)
        assert self._signing is not None
        response = await self._send(url, content=call.content, headers=call.headers)
        self._signing.verify(
            call,
            headers=response.headers,
            status=response.status_code,
            body=response.content,
        )
        return response

    async def _send(self, url: str, **kwargs: Any) -> httpx.Response:
        if self._http is not None:
            return await self._http.post(url, **kwargs)
        async with httpx.AsyncClient(timeout=self._timeout) as http:
            return await http.post(url, **kwargs)

    async def verify(
        self,
        *,
        key_id: str,
        secret: str,
        service: str | None = None,
        resource_id: str | None = None,
        request_id: str | None = None,
    ) -> VerifyResult:
        body = {"secret": secret, **scope_fields(service, resource_id)}
        call = self._sign(body, operation=VERIFY_OPERATION, resource=key_id, request_id=request_id)
        try:
            resp = await self._post(VERIFY_PATH.format(key_id=key_id), body, call)
            if resp.status_code >= 500:
                return _UNAVAILABLE
            if resp.status_code != 200:
                return VerifyResult(valid=False, status=None, balance=0)
            data = resp.json()
            if not isinstance(data, dict):
                return _UNAVAILABLE
            terms = data.get("accepted_terms")
            if terms is not None and not isinstance(terms, dict):
                return _UNAVAILABLE
            return VerifyResult(
                valid=_flag(data, "valid", required=True),
                status=_text(data, "status"),
                balance=_whole(data, "balance"),
                accepted_terms=terms,
                terms_digest=_text(data, "terms_digest"),
                request_charge=None if data.get("request_charge") is None else _whole(data, "request_charge"),
            )
        except (ResponseAuthenticationError, httpx.TransportError, KeyError, ValueError):
            # An answer that cannot be authenticated, an unsigned proxy outage
            # included, says nothing about the key.
            return _UNAVAILABLE

    async def consume(
        self,
        *,
        key_id: str,
        amount: int,
        idempotency_key: str | None = None,
        service: str | None = None,
        resource_id: str | None = None,
        request_id: str | None = None,
    ) -> ConsumeResult:
        """Spend ``amount`` of a key's credits.

        The authority requires an idempotency key, by which it recognises a
        repeat of this consumption and charges it once; one is minted where
        the caller gives none.
        """
        body: dict[str, Any] = {
            "amount": wire_amount(amount),
            "idempotency_key": idempotency_key or _new_idempotency_key(),
        }
        body.update(scope_fields(service, resource_id))
        unavailable = ConsumeResult(ok=False, balance=None, reason=CREDITS_UNAVAILABLE)
        call = self._sign(body, operation=CONSUME_OPERATION, resource=key_id, request_id=request_id)
        try:
            resp = await self._post(CONSUME_PATH.format(key_id=key_id), body, call)
            data = resp.json() if resp.content else {}
            if not isinstance(data, dict):
                return unavailable
            if resp.status_code == 200 and _flag(data, "ok"):
                return ConsumeResult(
                    ok=True,
                    balance=_whole(data, "balance"),
                    consumed=_whole(data, "consumed"),
                    duplicate=_flag(data, "duplicate"),
                )
            reason = data.get("error") or data.get("reason")
            if not (400 <= resp.status_code < 500 and isinstance(reason, str) and reason):
                return unavailable
            return ConsumeResult(ok=False, balance=_refusal_balance(data), reason=reason)
        except ResponseAuthenticationError:
            # Fails closed, and says which kind of closed: an unverifiable
            # answer is not evidence the key is out of credits.
            return ConsumeResult(
                ok=False, balance=None, reason=UNAUTHENTICATED_SERVICE,
            )
        except (httpx.TransportError, ValueError):
            return unavailable

    async def consume_batch(
        self, items: list[dict[str, Any]], *, request_id: str | None = None,
    ) -> list[ConsumeResult]:
        """Settle ``items``; each carries its own key, amount, idempotency key, and scope.

        An item without an idempotency key is given one.
        """
        items = [
            {
                **item,
                **({"amount": wire_amount(item["amount"])} if "amount" in item else {}),
                "idempotency_key": item.get("idempotency_key") or _new_idempotency_key(),
            }
            for item in items
        ]
        body = {"items": items}
        call = self._sign(
            body, operation=CONSUME_BATCH_OPERATION, resource=BATCH_RESOURCE, request_id=request_id,
        )
        try:
            resp = await self._post(CONSUME_BATCH_PATH, body, call)
        except ResponseAuthenticationError:
            return [
                ConsumeResult(
                    ok=False, balance=None, reason=UNAUTHENTICATED_SERVICE,
                )
                for _ in items
            ]
        if resp.status_code != 200:
            # The whole flush failed at the transport/auth layer; report
            # every item as a soft failure so the caller can retry.
            return [
                ConsumeResult(ok=False, balance=None, reason=BATCH_UNAVAILABLE)
                for _ in items
            ]
        try:
            results = resp.json().get("results") or []
        except (ValueError, AttributeError):
            results = []
        out: list[ConsumeResult] = []
        for r in results:
            try:
                if not isinstance(r, dict):
                    raise ValueError("not an object")
                if _flag(r, "ok"):
                    out.append(ConsumeResult(
                        ok=True,
                        balance=_whole(r, "balance"),
                        consumed=_whole(r, "consumed"),
                        duplicate=_flag(r, "duplicate"),
                    ))
                elif isinstance(reason := r.get("reason") or r.get("error"), str) and reason:
                    out.append(ConsumeResult(ok=False, balance=_refusal_balance(r), reason=reason))
                else:
                    raise ValueError("neither a result nor a refusal")
            except ValueError:
                out.append(ConsumeResult(ok=False, balance=None, reason=BATCH_UNAVAILABLE))
        return out

    async def reserve(
        self,
        *,
        key_id: str,
        metered_request_id: str,
        bound: dict[str, Any],
        service: str | None = None,
        resource_id: str | None = None,
        request_id: str | None = None,
    ) -> ReserveResult:
        """Hold what ``bound`` prices at on ``key_id`` for one metered request.

        ``bound`` is sent as given: the authority prices it with its domain's
        derivation, so the gate reads nothing of it. A repeat under the same
        metered request identity is answered from the hold it placed.
        """
        body: dict[str, Any] = {"request_id": metered_request_id, "bound": bound}
        body.update(scope_fields(service, resource_id))
        call = self._sign(body, operation=RESERVE_OPERATION, resource=key_id, request_id=request_id)
        try:
            answer = await self._answer(RESERVE_PATH.format(key_id=key_id), body, call)
            if answer is None:
                return ReserveResult(ok=False, balance=None, reason=CREDITS_UNAVAILABLE)
            admitted, data = answer
            if admitted:
                return ReserveResult(
                    ok=True,
                    balance=_stated_whole(data, "balance"),
                    held=_stated_whole(data, "held"),
                    available=_stated_whole(data, "available"),
                    hold_seconds=_count(data, "hold_seconds", least=0),
                )
            return ReserveResult(
                ok=False,
                balance=_refusal_balance(data),
                available=_stated(data, "available"),
                required=_stated(data, "required"),
                reason=data["error"],
            )
        except ResponseAuthenticationError:
            return ReserveResult(ok=False, balance=None, reason=UNAUTHENTICATED_SERVICE)
        except (httpx.TransportError, ValueError):
            return ReserveResult(ok=False, balance=None, reason=CREDITS_UNAVAILABLE)

    async def settle(
        self,
        *,
        key_id: str,
        metered_request_id: str,
        usage: dict[str, Any],
        service: str | None = None,
        resource_id: str | None = None,
        request_id: str | None = None,
    ) -> SettleResult:
        """Settle one metered request's measured ``usage`` on ``key_id``.

        ``usage`` is sent as given, as a reserve's bound is. A repeat under the
        same metered request identity and usage is answered from the report
        the authority recorded, so it debits the key once.
        """
        body: dict[str, Any] = {"request_id": metered_request_id, "usage": usage}
        body.update(scope_fields(service, resource_id))
        call = self._sign(body, operation=SETTLE_OPERATION, resource=key_id, request_id=request_id)
        try:
            answer = await self._answer(SETTLE_PATH.format(key_id=key_id), body, call)
            if answer is None:
                return SettleResult(ok=False, balance=None, reason=CREDITS_UNAVAILABLE)
            admitted, data = answer
            if admitted:
                return SettleResult(
                    ok=True,
                    balance=_stated_whole(data, "balance"),
                    charge=_stated_whole(data, "charge"),
                    debited=_stated_whole(data, "debited"),
                    position=_count(data, "position", least=1),
                    duplicate=_flag(data, "duplicate"),
                )
            return SettleResult(ok=False, balance=_refusal_balance(data), reason=data["error"])
        except ResponseAuthenticationError:
            return SettleResult(ok=False, balance=None, reason=UNAUTHENTICATED_SERVICE)
        except (httpx.TransportError, ValueError):
            return SettleResult(ok=False, balance=None, reason=CREDITS_UNAVAILABLE)

    async def _answer(
        self, path: str, body: dict[str, Any], call: SignedCall | None,
    ) -> tuple[bool, dict[str, Any]] | None:
        """The authority's answer to a metered call: ``(True, result)`` for a
        ``200`` admitting it, or ``(False, refusal)`` for a ``4xx``, its reason
        under ``error`` -- `CALL_REFUSED` where it names none. ``None`` for any
        other answer, which says nothing of whether the call was applied, a
        ``408`` or ``429`` among them: a timeout or a limit on the path, which
        a repeat may pass; and the admission core's answer to a repeat whose
        first attempt is still in progress or ended unrecorded, named by its
        ``code``."""
        resp = await self._post(path, body, call)
        if 400 <= resp.status_code < 500 and resp.status_code not in _NOT_ANSWERED:
            try:
                data = resp.json() if resp.content else {}
            except ValueError:
                data = {}
            data = data if isinstance(data, dict) else {}
            code = data.get("code")
            if isinstance(code, str) and code in _NOT_ANSWERED_CODES:
                return None
            reason = data.get("error")
            return False, (data if isinstance(reason, str) and reason else {**data, "error": CALL_REFUSED})
        data = resp.json() if resp.content else {}
        if resp.status_code == 200 and isinstance(data, dict) and data.get("ok") is True:
            return True, data
        return None


def _new_idempotency_key() -> str:
    return uuid.uuid4().hex
