"""The gate's local spelling of the routes it calls equals the contracts' declarations.

The gate depends on httpx alone, so it cannot read `arkhai_api_contracts`; it
spells the routes it calls itself. Each test names the route whose
spelling drifted. Request bodies are captured from the real client and gate,
and response bodies are built from the contracts' models, so a field either
side renames fails here rather than at a deployment.
"""

from __future__ import annotations

import dataclasses
import json
import re
import tomllib
from pathlib import Path

import httpx
import pytest

from arkhai_api.amounts import write_amount
from arkhai_api_contracts import models, refusals
from arkhai_api_contracts.routes import SERVICE_ROLE, route
from arkhai_api_gate import client, signing
from arkhai_api_gate.config import GateConfig
from arkhai_api_gate.gate import Reservation, TokenGate
from market_identity.wire import RefusalCode

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"

GATE_ROUTES = (
    ("verify", client.VERIFY_OPERATION, client.VERIFY_PATH, "key_id"),
    ("consume", client.CONSUME_OPERATION, client.CONSUME_PATH, "key_id"),
    ("consume-batch", client.CONSUME_BATCH_OPERATION, client.CONSUME_BATCH_PATH, None),
    ("reserve", client.RESERVE_OPERATION, client.RESERVE_PATH, "key_id"),
    ("settle", client.SETTLE_OPERATION, client.SETTLE_PATH, "key_id"),
)


def _declaration(name: str, operation: str) -> dict:
    try:
        return route(operation)
    except KeyError:
        pytest.fail(f"[{name}] the gate's operation {operation!r} is not declared")


@pytest.mark.parametrize(("name", "operation", "path", "resource"), GATE_ROUTES, ids=[r[0] for r in GATE_ROUTES])
def test_each_route_is_spelled_as_declared(name, operation, path, resource):
    declaration = _declaration(name, operation)

    assert declaration["method"] == "POST", f"[{name}] method"
    assert re.fullmatch(declaration["path"], path.format(key_id="ak_x")), f"[{name}] path {path!r}"
    assert signing.GATED_APP_ROLE == SERVICE_ROLE, f"[{name}] the gate's role"
    assert SERVICE_ROLE in declaration["roles"], f"[{name}] roles"
    assert declaration.get("path_resource") == resource, f"[{name}] signed resource"
    assert declaration.get("body_resource") is None, f"[{name}] signed resource"
    if resource is None:
        assert client.BATCH_RESOURCE is None, f"[{name}] signed resource"


def test_the_refusal_reasons_are_the_declared_ones():
    assert (
        client.KEY_NOT_FOUND,
        client.KEY_REVOKED,
        client.INSUFFICIENT_CREDITS,
        client.KEY_OUT_OF_SCOPE,
    ) == refusals.CONSUME_REFUSALS, "[consume] refusal reasons"
    assert (client.REQUEST_MISMATCH, client.REQUEST_SETTLED) == (
        refusals.REQUEST_MISMATCH,
        refusals.REQUEST_SETTLED,
    ), "[reserve/settle] refusal reasons"


def test_the_admission_codes_read_as_unanswered_are_the_admission_cores():
    assert client._NOT_ANSWERED_CODES == {
        RefusalCode.REQUEST_IN_PROGRESS.value,
        RefusalCode.EXACT_RETRY_OUTCOME_UNKNOWN.value,
    }


def test_the_parsed_results_carry_the_declared_response_fields():
    assert {f.name for f in dataclasses.fields(client.VerifyResult)} == set(
        models.VerifyResponse.model_fields
    ), "[verify] response fields"
    assert {f.name for f in dataclasses.fields(client.ConsumeResult)} == set(
        models.ConsumeOutcome.model_fields
    ), "[consume] response fields"
    # A metered result carries its outcome's fields and its refusal's, the
    # refusal's ``error`` read as ``reason`` as a consume's is.
    assert {f.name for f in dataclasses.fields(client.ReserveResult)} == (
        set(models.ReserveOutcome.model_fields) | set(models.ReserveRefusal.model_fields) - {"error"} | {"reason"}
    ), "[reserve] response fields"
    assert {f.name for f in dataclasses.fields(client.SettleResult)} == (
        set(models.SettleOutcome.model_fields) | {"reason"}
    ), "[settle] response fields"


class _Authority:
    """Answers with bodies built from the contracts' models and records every body sent, by route."""

    def __init__(self) -> None:
        self.sent: dict[str, list[dict]] = {}
        self.methods: dict[str, str] = {}

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        name = request.url.path.rsplit("/", 1)[-1]
        self.methods[name] = request.method
        self.sent.setdefault(name, []).append(body)
        if name == "verify":
            answer = models.VerifyResponse(valid=True, status="active", balance=9)
        elif name == "reserve":
            if body["request_id"] == "req-over":
                refusal = models.ReserveRefusal(error=refusals.INSUFFICIENT_CREDITS, balance=9, available=5, required=6)
                return httpx.Response(402, json=refusal.model_dump())
            answer = models.ReserveOutcome(ok=True, held=4, balance=9, available=5, hold_seconds=60)
        elif name == "settle":
            if body["request_id"] == "req-mismatch":
                # A refused settle is answered as a reserve refusal stating no allowance.
                refusal = models.ReserveRefusal(error=refusals.REQUEST_MISMATCH, balance=6)
                return httpx.Response(409, json=refusal.model_dump())
            answer = models.SettleOutcome(ok=True, charge=4, debited=3, balance=6, position=2, duplicate=True)
        elif name == "consume-batch":
            items = [
                models.ConsumeOutcome(ok=True, consumed=1, balance=7).model_dump(),
                models.ConsumeOutcome(ok=False, balance=0, reason=refusals.KEY_REVOKED).model_dump(),
            ]
            answer = models.ConsumeBatchResponse(results=items)
        else:
            if body["amount"] > 5:
                refusal = models.ConsumeRefusal(error=refusals.INSUFFICIENT_CREDITS, balance=2)
                return httpx.Response(402, json=refusal.model_dump())
            answer = models.ConsumeOutcome(ok=True, consumed=body["amount"], balance=8, duplicate=True)
        return httpx.Response(200, json=answer.model_dump())


async def test_requests_are_the_declared_bodies_and_responses_parse_from_the_declared_models():
    authority = _Authority()
    async with httpx.AsyncClient(transport=httpx.MockTransport(authority.handle)) as http:
        tokens = client.TokensClient(service_url="http://authority", http=http)

        verified = await tokens.verify(key_id="ak_x", secret="ak_x.s")
        consumed = await tokens.consume(key_id="ak_x", amount=1, idempotency_key="idem-1")
        refused = await tokens.consume(key_id="ak_x", amount=6, idempotency_key="idem-2")

        gate = TokenGate(
            GateConfig(
                service_url="http://authority",
                authority_label="test-authority",
                flush_interval_seconds=60.0,
                low_balance_threshold=1,
            ),
            tokens,
        )
        assert (await gate.authorize("Bearer ak_y.s")).allowed
        await gate.flush()
        batched = await tokens.consume_batch(
            [
                {"key_id": "ak_x", "amount": 1, "idempotency_key": "idem-3"},
                {"key_id": "ak_z", "amount": 1, "idempotency_key": "idem-4"},
            ]
        )
        held_too_much = await tokens.reserve(key_id="ak_x", metered_request_id="req-over", bound={"units": 6})
        held = await gate.reserve(await gate.verify("Bearer ak_m.s"), "req-1", {"units": 4})
        settled = await gate.settle("req-1", {"units": 4})
        mismatched = await tokens.settle(key_id="ak_x", metered_request_id="req-mismatch", usage={"units": 1})

    for name, _operation, _path, _resource in GATE_ROUTES:
        assert authority.methods[name] == route(_operation)["method"], f"[{name}] method sent"

    # An unscoped client and gate send every required field and no optional
    # one they were not given, in every body.
    for name, model in (
        ("verify", models.VerifyRequest),
        ("consume", models.ConsumeRequest),
        ("reserve", models.ReserveRequest),
        ("settle", models.SettleRequest),
    ):
        required = {field for field, info in model.model_fields.items() if info.is_required()}
        for sent in authority.sent[name]:
            assert model.model_validate(sent)
            assert required <= set(sent) <= set(model.model_fields), f"[{name}] request fields"
            assert not {"service", "resource_id"} & set(sent), f"[{name}] unscoped body"
    assert [len(authority.sent[name]) for name in ("reserve", "settle")] == [2, 2], "the client's and the gate's"
    last_batch = authority.sent["consume-batch"][-1]
    batch = models.ConsumeBatchRequest.model_validate(last_batch)
    assert set(last_batch) == set(models.ConsumeBatchRequest.model_fields), (
        "[consume-batch] request fields"
    )
    assert [set(item) for item in last_batch["items"]] == [
        set(models.ConsumeBatchItem.model_fields) - {"service", "resource_id"}
    ] * len(batch.items), "[consume-batch] unscoped item fields"

    assert verified == client.VerifyResult(valid=True, status="active", balance=9)
    assert consumed == client.ConsumeResult(ok=True, balance=8, consumed=1, duplicate=True)
    assert refused == client.ConsumeResult(ok=False, balance=2, reason=refusals.INSUFFICIENT_CREDITS)
    assert batched == [
        client.ConsumeResult(ok=True, balance=7, consumed=1),
        client.ConsumeResult(ok=False, balance=0, reason=refusals.KEY_REVOKED),
    ]
    assert held_too_much == client.ReserveResult(
        ok=False, balance=9, available=5, required=6, reason=refusals.INSUFFICIENT_CREDITS
    )
    assert held == Reservation(key_id="ak_m", request_id="req-1", held=4, balance=9, available=5, hold_seconds=60)
    assert settled == client.SettleResult(ok=True, balance=6, charge=4, debited=3, position=2, duplicate=True)
    assert mismatched == client.SettleResult(ok=False, balance=6, reason=refusals.REQUEST_MISMATCH)


def test_the_runtime_dependencies_are_httpx_and_the_time_source_alone():
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]

    def names(requirements: list[str]) -> set[str]:
        return {re.split(r"[\s<>=!~;\[]", requirement, maxsplit=1)[0] for requirement in requirements}

    assert names(project["dependencies"]) == {"httpx", "arkhai-injected-time"}
    assert {extra: names(reqs) for extra, reqs in project["optional-dependencies"].items()} == {
        "signed": {"arkhai-kit-identity"}
    }


async def test_a_scoped_gate_sends_its_scope_on_reserve_and_settle():
    sent: dict[str, dict] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        sent[name] = json.loads(request.content)
        answers = {
            "verify": models.VerifyResponse(valid=True, status="active", balance=9),
            "reserve": models.ReserveOutcome(ok=True, held=4, balance=9, available=5, hold_seconds=60),
            "settle": models.SettleOutcome(ok=True, charge=4, debited=4, balance=5, position=1),
        }
        return httpx.Response(200, json=answers[name].model_dump())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        gate = TokenGate(
            GateConfig(
                service_url="http://authority",
                authority_label="test-authority",
                scope_service="svc",
                scope_resource_id="quota",
            ),
            client.TokensClient(service_url="http://authority", http=http),
        )
        assert isinstance(await gate.reserve(await gate.verify("Bearer ak_m.s"), "req-1", {"units": 4}), Reservation)
        assert (await gate.settle("req-1", {"units": 4})).ok

    for name, model in (("reserve", models.ReserveRequest), ("settle", models.SettleRequest)):
        assert model.model_validate(sent[name])
        assert (sent[name]["service"], sent[name]["resource_id"]) == ("svc", "quota"), f"[{name}] scope"


async def test_a_scoped_client_sends_its_scope_and_parses_a_pinned_keys_terms():
    sent: dict[str, dict] = {}
    pinned = {"accepted_terms": {"rate_card": {}}, "terms_digest": "sha256:" + "a" * 64, "request_charge": 3}

    def handle(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        sent[name] = json.loads(request.content)
        if name == "verify":
            answer = models.VerifyResponse(valid=True, status="active", balance=9, **pinned)
        else:
            answer = models.ConsumeOutcome(ok=True, consumed=3, balance=6)
        return httpx.Response(200, json=answer.model_dump())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        tokens = client.TokensClient(service_url="http://authority", http=http)
        verified = await tokens.verify(key_id="ak_x", secret="ak_x.s", service="svc", resource_id="quota")
        await tokens.consume(key_id="ak_x", amount=3, service="svc", resource_id="quota")

    for name, model in (("verify", models.VerifyRequest), ("consume", models.ConsumeRequest)):
        assert model.model_validate(sent[name])
        assert (sent[name]["service"], sent[name]["resource_id"]) == ("svc", "quota"), f"[{name}] scope"
    assert (verified.accepted_terms, verified.terms_digest, verified.request_charge) == tuple(pinned.values())


async def test_a_scoped_gate_sends_its_scope_on_every_batched_item():
    sent: list[dict] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/verify"):
            return httpx.Response(200, json=models.VerifyResponse(valid=True, status="active", balance=9).model_dump())
        sent.append(json.loads(request.content))
        results = [models.ConsumeOutcome(ok=True, consumed=1, balance=8).model_dump()] * len(sent[-1]["items"])
        return httpx.Response(200, json=models.ConsumeBatchResponse(results=results).model_dump())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        gate = TokenGate(
            GateConfig(
                service_url="http://authority",
                authority_label="test-authority",
                flush_interval_seconds=60.0,
                low_balance_threshold=1,
                scope_service="svc",
                scope_resource_id="quota",
            ),
            client.TokensClient(service_url="http://authority", http=http),
        )
        for _ in range(2):
            assert (await gate.authorize("Bearer ak_y.s")).allowed
        await gate.flush()

    (batch,) = sent
    assert len(models.ConsumeBatchRequest.model_validate(batch).items) == 2
    assert [(item["service"], item["resource_id"]) for item in batch["items"]] == [("svc", "quota")] * 2


async def test_an_amount_beyond_the_canonical_integer_domain_is_the_declared_form_both_ways():
    large = 10**20
    sent: list[dict] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.read()))
        answer = models.ConsumeOutcome(ok=True, consumed=large, balance=2**53 + 1)
        return httpx.Response(200, content=answer.model_dump_json().encode(), headers={"Content-Type": "application/json"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        result = await client.TokensClient(service_url="http://authority", http=http).consume(
            key_id="ak_x", amount=large, idempotency_key="idem-1"
        )

    # The contracts' model reads the gate's body, and the gate reads the model's answer, exactly.
    assert models.ConsumeRequest.model_validate(sent[0]).amount == large
    assert sent[0]["amount"] == "100000000000000000000"
    assert (result.consumed, result.balance) == (large, 2**53 + 1)


@pytest.mark.parametrize(
    "value", [0, 1, 2**53 - 1, 2**53, 10**20, 2**256 - 1, -(2**53 - 1), -(2**53), -(10**20)]
)
def test_the_gates_amount_rule_is_the_familys(value):
    assert client.wire_amount(value) == write_amount(value)
