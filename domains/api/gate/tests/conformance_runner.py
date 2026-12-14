"""Reference harness that replays ``conformance/session.json`` and ``conformance/metered.json``.

Drives the real ``TokenGate`` + ``TokensClient`` against an
``httpx.MockTransport`` scripted from the fixture, so the test exercises
request shaping and response parsing — not a stub. The TS and Rust
harnesses mirror this structure at the HTTP layer for the session trace
(see ``conformance/README.md``).
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import httpx

from arkhai_api_gate.client import TokensClient
from arkhai_api_gate.config import GateConfig, PurchasePointer
from arkhai_api_gate.gate import GateDecision, Reservation, TokenGate

CONFORMANCE_DIR = (
    Path(__file__).resolve().parents[2] / "gate-ports" / "conformance"
)


def load_session(name: str = "session.json") -> dict[str, Any]:
    return json.loads((CONFORMANCE_DIR / name).read_text(encoding="utf-8"))


class _ScriptedService:
    """Replays scripted responses: verify and consume by key, reserve and
    settle by request identity. Counts calls and records each metered body."""

    def __init__(self, service: dict[str, Any]) -> None:
        self._verify = service.get("verify", {})
        self._consume = service.get("consume", {})
        self._metered = {"reserve": service.get("reserve", {}), "settle": service.get("settle", {})}
        self._cursor: dict[tuple[str, str], int] = defaultdict(int)
        self.verify_calls: dict[str, int] = defaultdict(int)
        self.verified_secrets: list[str] = []
        self.consume_calls: dict[str, int] = defaultdict(int)
        self.metered_calls: dict[str, int] = defaultdict(int)
        self.metered_sent: list[Any] = []

    def _next(self, kind: str, key_id: str, script: dict[str, Any]) -> dict[str, Any]:
        entries = script.get(key_id) or [{}]
        idx = min(self._cursor[(kind, key_id)], len(entries) - 1)
        self._cursor[(kind, key_id)] += 1
        return entries[idx]

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        parts = path.strip("/").split("/")
        # /api/v1/keys/{key_id}/verify | /consume ; /api/v1/keys/consume-batch
        if path.endswith("/verify"):
            key_id = parts[-2]
            self.verify_calls[key_id] += 1
            self.verified_secrets.append(_sent_secret(request))
            body = self._next("verify", key_id, self._verify)
            return httpx.Response(200, json=body)
        if path.endswith("/consume"):
            key_id = parts[-2]
            self.consume_calls[key_id] += 1
            entry = self._next("consume", key_id, self._consume)
            return httpx.Response(entry.get("status", 200), json=entry.get("body", {}))
        if path.endswith(("/reserve", "/settle")):
            kind = parts[-1]
            self.metered_calls[kind] += 1
            body = json.loads(request.content)
            self.metered_sent.append(body)
            entry = self._next(kind, body.get("request_id"), self._metered[kind])
            if entry.get("lost"):
                # The answer never arrives, as when a connection drops after the
                # service applied the call.
                raise httpx.ReadTimeout("the scripted answer is lost", request=request)
            return httpx.Response(entry.get("status", 200), json=entry.get("body", {}))
        raise AssertionError(f"unexpected request to {path}")


def _sent_secret(request: httpx.Request) -> str | None:
    """The verify body's secret, or None when it carries none, so the step fails rather than the harness."""
    try:
        body = json.loads(request.content)
    except ValueError:
        return None
    return body.get("secret") if isinstance(body, dict) else None


def _config_from(fixture: dict[str, Any]) -> GateConfig:
    cfg = fixture["config"]
    p = cfg.get("purchase", {})
    return GateConfig(
        service_url="http://credits-service",
        authority_label="credits-service",
        admin_key="conformance-admin-key",
        amount_per_request=cfg.get("amount_per_request", 1),
        verify_ttl_seconds=cfg.get("verify_ttl_seconds", 30),
        low_balance_threshold=cfg.get("low_balance_threshold", 0),
        flush_interval_seconds=cfg.get("flush_interval_seconds", 0),
        settle_attempts=cfg.get("settle_attempts", 3),
        settle_retry_seconds=cfg.get("settle_retry_seconds", 1.0),
        purchase=PurchasePointer(
            service_name=p.get("service_name"),
            listing_id=p.get("listing_id"),
            storefront_url=p.get("storefront_url"),
            registry_url=p.get("registry_url"),
        ),
    )


async def run_session(fixture: dict[str, Any]) -> None:
    service = _ScriptedService(fixture["service"])
    transport = httpx.MockTransport(service.handle)
    config = _config_from(fixture)
    async with httpx.AsyncClient(transport=transport) as http:
        client = TokensClient(
            service_url=config.service_url, admin_key=config.admin_key, http=http,
        )
        gate = TokenGate(config, client)

        for step in fixture["steps"]:
            before_v = sum(service.verify_calls.values())
            before_c = sum(service.consume_calls.values())
            before_s = len(service.verified_secrets)
            decision = await gate.authorize(step["authorization"])
            made_v = sum(service.verify_calls.values()) - before_v
            made_c = sum(service.consume_calls.values()) - before_c

            exp = step["expect"]
            name = step["name"]
            assert decision.allowed == exp["allowed"], (
                f"[{name}] allowed: got {decision.allowed}, want {exp['allowed']}"
            )
            assert decision.status == exp["status"], (
                f"[{name}] status: got {decision.status}, want {exp['status']}"
            )
            if "error" in exp:
                got_error = (decision.body or {}).get("error")
                assert got_error == exp["error"], (
                    f"[{name}] error: got {got_error!r}, want {exp['error']!r}"
                )
            if "purchase" in exp:
                has_purchase = "purchase" in (decision.body or {})
                assert has_purchase == exp["purchase"], (
                    f"[{name}] purchase pointer: got {has_purchase}, want {exp['purchase']}"
                )
            if "balance" in exp:
                # `null` states that the body carries no balance at all, so an
                # absent field and a stated one are told apart.
                body = decision.body or {}
                got_balance = body["balance"] if "balance" in body else None
                assert ("balance" in body, got_balance) == (exp["balance"] is not None, exp["balance"]), (
                    f"[{name}] balance: got {body.get('balance', 'none')!r}, want {exp['balance']!r}"
                )
            assert made_v == step["verify_calls"], (
                f"[{name}] verify calls: got {made_v}, want {step['verify_calls']}"
            )
            assert made_c == step["consume_calls"], (
                f"[{name}] consume calls: got {made_c}, want {step['consume_calls']}"
            )
            sent = service.verified_secrets[before_s:]
            assert sent == step["verified_secrets"], (
                f"[{name}] verified secrets: got {sent}, want {step['verified_secrets']}"
            )


def _check_amount(name: str, body: dict[str, Any], exp: dict[str, Any], field: str) -> None:
    """A stated amount the body must carry, or ``null`` for one it must not."""
    if field not in exp:
        return
    got = body[field] if field in body else None
    assert (field in body, got) == (exp[field] is not None, exp[field]), (
        f"[{name}] {field}: got {body.get(field, 'none')!r}, want {exp[field]!r}"
    )


async def run_metered_session(fixture: dict[str, Any]) -> None:
    service = _ScriptedService(fixture["service"])
    transport = httpx.MockTransport(service.handle)
    config = _config_from(fixture)
    async with httpx.AsyncClient(transport=transport) as http:
        client = TokensClient(
            service_url=config.service_url, admin_key=config.admin_key, http=http,
        )
        gate = TokenGate(config, client)

        for step in fixture["steps"]:
            name = step["name"]
            before_v = sum(service.verify_calls.values())
            before = dict(service.metered_calls)
            before_sent = len(service.metered_sent)
            exp = step["expect"]

            if step["action"] == "reserve":
                verified = await gate.verify(step["authorization"])
                decision = (
                    verified if isinstance(verified, GateDecision)
                    else await gate.reserve(verified, step["request_id"], step["bound"])
                )
                if isinstance(decision, Reservation):
                    # An admitted reserve is answered with the hold itself.
                    allowed, status = True, 200
                    body = {
                        field: getattr(decision, field)
                        for field in ("held", "balance", "available", "hold_seconds")
                    }
                else:
                    allowed, status, body = decision.allowed, decision.status, decision.body or {}
                assert (allowed, status) == (exp["allowed"], exp["status"]), (
                    f"[{name}] decision: got {(allowed, status)}, want {(exp['allowed'], exp['status'])}"
                )
                if "error" in exp:
                    assert body.get("error") == exp["error"], (
                        f"[{name}] error: got {body.get('error')!r}, want {exp['error']!r}"
                    )
                if "purchase" in exp:
                    assert ("purchase" in body) == exp["purchase"], (
                        f"[{name}] purchase pointer: got {'purchase' in body}, want {exp['purchase']}"
                    )
                for field in ("balance", "available", "required", "held", "hold_seconds"):
                    _check_amount(name, body, exp, field)
            elif step["action"] == "release":
                gate.release(step["request_id"])
            else:
                result = await gate.settle(step["request_id"], step["usage"])
                for field, want in exp["result"].items():
                    got = getattr(result, field)
                    assert got == want, f"[{name}] settle {field}: got {got!r}, want {want!r}"

            made_v = sum(service.verify_calls.values()) - before_v
            assert made_v == step["verify_calls"], (
                f"[{name}] verify calls: got {made_v}, want {step['verify_calls']}"
            )
            for kind in ("reserve", "settle"):
                made = service.metered_calls[kind] - before.get(kind, 0)
                assert made == step[f"{kind}_calls"], (
                    f"[{name}] {kind} calls: got {made}, want {step[f'{kind}_calls']}"
                )
            sent = service.metered_sent[before_sent:]
            assert sent == step["sent"], f"[{name}] sent: got {sent}, want {step['sent']}"
            assert not service.consume_calls, f"[{name}] a metered request was consumed"
