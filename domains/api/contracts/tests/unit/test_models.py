"""The wire models reproduce the API-credits service's OpenAPI components under its label."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from arkhai_api.labels import IssuanceLabel
from arkhai_api_contracts import models

BASELINE = Path(__file__).resolve().parents[1] / "fixtures" / "baseline"
COMPONENTS = json.loads((BASELINE / "openapi.json").read_text(encoding="utf-8"))["components"]["schemas"]
API_CREDITS = IssuanceLabel("api-credits", "api-credit-fulfillment.v1")
INFERENCE = IssuanceLabel("inference")


def _without_nulls(value):
    if isinstance(value, dict):
        return {k: _without_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_without_nulls(v) for v in value]
    return value


def _component(model, mode: str) -> dict:
    """The model's schema as the service's OpenAPI document renders it, null defaults omitted."""

    schema = model.model_json_schema(ref_template="#/components/schemas/{model}", mode=mode)
    schema.pop("$defs", None)
    return _without_nulls(schema)


@pytest.mark.parametrize(
    ("model", "mode"),
    [
        (models.issuance_request_model(API_CREDITS), "validation"),
        (models.KeyDisposition, "validation"),
        (models.ConsumeRequest, "validation"),
        (models.ConsumeBatchItem, "validation"),
        (models.ConsumeBatchRequest, "validation"),
        (models.VerifyRequest, "validation"),
        (models.AdjustRequest, "validation"),
        (models.GrantCancelRequest, "validation"),
        (models.issuance_response_model(API_CREDITS), "serialization"),
        (models.ConsumeBatchResponse, "serialization"),
        (models.GrantCancellation, "serialization"),
        (models.KeyListResponse, "serialization"),
        (models.GrantListResponse, "serialization"),
        (models.UsageListResponse, "serialization"),
        (models.RouteDocument, "validation"),
        (models.RouteDefinitionsImportRequest, "validation"),
        (models.Route, "serialization"),
        (models.RouteListResponse, "serialization"),
        (models.RouteDefinitionsImportResponse, "serialization"),
        (models.OwnerKeysResponse, "serialization"),
    ],
    ids=lambda value: value if isinstance(value, str) else value.__name__,
)
def test_a_wire_model_is_the_recorded_openapi_component(model, mode):
    assert _component(model, mode) == COMPONENTS[model.__name__]


CANCEL = {"reason": "payment_reversed", "reference": "tx-1:events:7"}
CANCELLED = {"key_id": "ak_1", "fulfillment_id": "f-1", "cancelled": 300, "balance": str(2**53 + 1)}


def test_a_cancellation_and_its_answer_are_read_as_sent():
    assert models.GrantCancelRequest.model_validate(CANCEL).model_dump(mode="json") == CANCEL
    answered = models.GrantCancellation.model_validate(CANCELLED)
    assert (answered.cancelled, answered.balance) == (300, 2**53 + 1)
    assert answered.model_dump(mode="json") == CANCELLED


@pytest.mark.parametrize(
    "changed",
    [{"reason": "goodwill"}, {"reference": ""}, {"reference": 7}, {"amount": 5}],
    ids=["another-reason", "empty-reference", "reference-not-text", "unknown-field"],
)
def test_a_cancellation_outside_its_form_is_refused(changed):
    with pytest.raises(ValidationError):
        models.GrantCancelRequest.model_validate({**CANCEL, **changed})


@pytest.mark.parametrize(
    "changed", [{"cancelled": -1}, {"balance": 1.5}, {"note": "x"}], ids=["negative", "fraction", "unknown-field"]
)
def test_an_answer_outside_its_form_is_refused(changed):
    with pytest.raises(ValidationError):
        models.GrantCancellation.model_validate({**CANCELLED, **changed})


def test_the_response_is_bound_to_its_label_and_carries_the_secret():
    identity = "api-credit-fulfillment.v1:" + "a" * 64
    wire = {
        "schema": API_CREDITS.issuance_result_schema,
        "fulfillment_id": identity,
        "grant_id": identity,
        "negotiation_id": "neg-1",
        # A development value never used on any network.
        "owner": {"scheme": "eip191", "identifier": "0xabcdef0000000000000000000000000000000001"},
        "service": "weather-api",
        "resource_id": "weather-quota",
        "quantity": 3,
        "key_mode": "new",
        "key_id": "ak_1",
        "balance": 3,
        "request_digest": "sha256:" + "b" * 64,
        "committed_at_unix": 2_000_000_000,
        "secret": "ak_1.private",
    }
    response = models.issuance_response_model(API_CREDITS).model_validate(wire)
    assert response.model_dump(mode="json")["secret"] == "ak_1.private"
    assert "private" not in repr(response)
    assert "base_url" not in response.model_dump(mode="json")
    addressed = models.issuance_response_model(API_CREDITS).model_validate(
        {**wire, "schema": API_CREDITS.addressed_issuance_result_schema, "base_url": "https://api.provider.example"}
    )
    assert addressed.model_dump(mode="json")["base_url"] == "https://api.provider.example"
    with pytest.raises(ValidationError):
        models.issuance_response_model(INFERENCE).model_validate(wire)
    assert models.issuance_response_model(API_CREDITS) is models.issuance_response_model(API_CREDITS)


@pytest.mark.parametrize(
    ("model", "body"),
    [
        (models.ConsumeOutcome, {"ok": True, "balance": 1, "unexpected": 1}),
        (models.ConsumeOutcome, {"ok": True}),
        (models.VerifyResponse, {"valid": True, "status": "active", "balance": 1, "unexpected": 1}),
        (models.ConsumeRefusal, {"error": "insufficient_credits", "balance": 0, "unexpected": 1}),
    ],
    ids=["outcome with an unknown field", "outcome missing a field", "verify with an unknown field", "refusal with an unknown field"],
)
def test_a_gate_facing_response_refuses_a_body_it_does_not_declare(model, body):
    with pytest.raises(ValidationError):
        model.model_validate(body)


# Optional key scope and pinned terms


def test_unset_scope_and_terms_are_omitted_from_the_bodies():
    assert models.VerifyRequest(secret="s").model_dump(mode="json") == {"secret": "s"}
    assert models.ConsumeRequest(amount=1, idempotency_key="i").model_dump(mode="json") == {
        "amount": 1, "idempotency_key": "i",
    }
    assert models.ConsumeBatchItem(key_id="k", amount=1, idempotency_key="i").model_dump(mode="json") == {
        "key_id": "k", "amount": 1, "idempotency_key": "i",
    }
    assert models.VerifyResponse(valid=True, status="active", balance=3).model_dump(mode="json") == {
        "valid": True, "status": "active", "balance": 3,
    }


def test_set_scope_and_terms_are_carried():
    scoped = {"service": "svc", "resource_id": "quota"}
    assert models.VerifyRequest(secret="s", **scoped).model_dump(mode="json") == {"secret": "s", **scoped}
    assert models.ConsumeRequest(amount=1, idempotency_key="i", **scoped).model_dump(mode="json")["service"] == "svc"
    batch = models.ConsumeBatchRequest(
        items=[models.ConsumeBatchItem(key_id="k", amount=1, idempotency_key="i", **scoped)]
    )
    assert batch.model_dump(mode="json")["items"][0] == {"key_id": "k", "amount": 1, "idempotency_key": "i", **scoped}
    pinned = {"accepted_terms": {"rate_card": {}}, "terms_digest": "sha256:" + "a" * 64, "request_charge": 1}
    response = models.VerifyResponse.model_validate({"valid": True, "status": "active", "balance": 3, **pinned})
    assert response.model_dump(mode="json") == {"valid": True, "status": "active", "balance": 3, **pinned}


@pytest.mark.parametrize("charge", [0, 2**256, True, 1.0, "1.5", "-1"])
def test_a_verified_charge_outside_the_ledger_domain_is_refused(charge):
    with pytest.raises(ValidationError):
        models.VerifyResponse.model_validate({"valid": True, "status": "active", "balance": 3, "request_charge": charge})


@pytest.mark.parametrize("model", [models.ConsumeRequest, models.ConsumeBatchItem])
@pytest.mark.parametrize("key", [None, "", "k" * 256])
def test_a_consumption_without_a_usable_idempotency_key_is_refused(model, key):
    body = {"key_id": "k", "amount": 1} if model is models.ConsumeBatchItem else {"amount": 1}
    if key is not None:
        body["idempotency_key"] = key
    with pytest.raises(ValidationError):
        model.model_validate(body)


def _route_document(**overrides):
    fields = {
        "pool_id": "default",
        "capacity": {"units": 5},
        "endpoint": {"base_url": "https://api.provider.example/v1"},
        "resource": {"kind": "example.v1", "service": "weather"},
    }
    return {**fields, **overrides}


def test_a_route_document_is_enabled_unless_it_says_otherwise_and_carries_its_block_as_given():
    document = models.RouteDocument.model_validate(_route_document())

    assert document.enabled is True
    assert document.resource == {"kind": "example.v1", "service": "weather"}
    assert models.RouteDocument.model_validate(_route_document(enabled=False)).enabled is False


@pytest.mark.parametrize(
    "base_url",
    [
        "http://models.provider.example",
        "https://models.provider.example:8443/v1",
        "https://models.provider.example/v1/",
        "http://127.0.0.1:8000",
        "http://[::1]:8000/v1",
        "https://api.provider.example/a%20b",
        "http://inference-meter:8090/v1",
    ],
)
def test_an_absolute_http_or_https_address_is_admitted_and_kept_as_given(base_url):
    assert models.RouteEndpoint(base_url=base_url).base_url == base_url


@pytest.mark.parametrize(
    "base_url",
    [
        "",
        "models.provider.example/v1",
        "/v1",
        "ftp://models.provider.example",
        "https://",
        "https:///v1",
        "http://[::1",
        " https://api.provider.example",
        "https://api.provider.example ",
        "https://api.provider.example/a b",
        "https://api.provider.example/\nx",
        "https://api\t.provider.example",
        "https://api.provider.example/\x7f",
        "https://user:secret@api.provider.example",
        "https://user@api.provider.example",
        "https://api.provider.example/v1?key=1",
        "https://api.provider.example/v1?",
        "https://api.provider.example/v1#top",
        "https://api.provider.example:0",
        "https://api.provider.example:/v1",
        "https://api.provider.example:65536",
        "https://api.provider.example:port",
    ],
)
def test_an_address_the_rule_refuses(base_url):
    with pytest.raises(ValidationError):
        models.RouteEndpoint(base_url=base_url)


@pytest.mark.parametrize(
    "overrides",
    [
        {"capacity": {"units": -1}},
        {"capacity": {"units": "5.0"}},
        {"capacity": {"units": True}},
        {"capacity": {"units": 5, "requests_per_minute": 60}},
        {"enabled": "true"},
        {"pool_id": ""},
        {"address": "https://api.provider.example"},
    ],
)
def test_a_malformed_route_document_is_refused(overrides):
    with pytest.raises(ValidationError):
        models.RouteDocument.model_validate(_route_document(**overrides))


def test_a_route_capacity_beyond_the_json_safe_range_is_carried_exactly():
    route = models.RouteDocument.model_validate(_route_document(capacity={"units": str(10**21)}))
    assert route.capacity.units == 10**21
    assert route.model_dump(mode="json")["capacity"] == {"units": "1000000000000000000000"}
    assert models.RouteDocument.model_validate(_route_document()).model_dump(mode="json")["capacity"]["units"] == (
        _route_document()["capacity"]["units"]
    )


@pytest.mark.parametrize(
    "route_id",
    ["weather", "svc_quota", "a b", " a ", "a?b#c", "100%", ".hidden", "...", "é", "a\u0085b", "a\u009f", "a" * 255],
)
def test_a_route_identity_a_release_could_have_declared_is_admitted(route_id):
    assert models.Route.model_validate(_route_document(route_id=route_id)).route_id == route_id


@pytest.mark.parametrize("route_id", ["", "a/b", "/", ".", "..", "a\nb", "a\x00", "a\x1f", "a\x7f", "a" * 256])
def test_a_route_identity_is_one_path_segment_of_at_most_255_characters(route_id):
    with pytest.raises(ValidationError):
        models.Route.model_validate(_route_document(route_id=route_id))


# An owner's keys as the authority answers them, one current and one revoked.
OWNER_KEYS = {
    "keys": [
        {
            "key_id": "inf_7Qx2mL",
            "status": "active",
            "balance": 1999240,
            "scope": {"service": "llama-3.1-8b-instruct", "resource_id": "route-llama-8b"},
            "route": {"base_url": "https://llm2.provider.example/v1", "enabled": True},
            "recent_usage": [
                {"amount": 1, "occurred_at": "2026-12-12T15:02:11+00:00"},
                {"amount": 1, "occurred_at": "2026-12-12T15:01:58+00:00"},
            ],
        },
        {
            "key_id": "apc_k2Nf0a",
            "status": "revoked",
            "balance": 40,
            "scope": {"service": "geo-search", "resource_id": "route-geo"},
            "route": None,
            "recent_usage": [],
        },
    ]
}


def test_an_owners_keys_are_read_as_answered():
    answered = models.OwnerKeysResponse.model_validate(OWNER_KEYS)

    assert answered.model_dump(mode="json") == OWNER_KEYS
    assert models.OwnerKeysResponse.model_validate_json(answered.model_dump_json()) == answered


def test_an_owners_balance_and_usage_beyond_2_53_are_read_exactly_and_written_as_text():
    usage = {"amount": "9007199254740993", "occurred_at": "2026-12-12T15:02:11+00:00"}
    key = {**OWNER_KEYS["keys"][0], "balance": "100000000000000000000", "recent_usage": [usage]}

    read = models.OwnerKey.model_validate(key)

    assert (read.balance, read.recent_usage[0].amount) == (10**20, 2**53 + 1)
    assert read.model_dump(mode="json") == key


def test_a_metered_keys_ledger_is_read_exactly_and_a_key_with_none_states_none():
    ledger = {"purchased": "100000000000000000000", "charged": 762, "cancelled": 0, "remaining": "99999999999999999238"}
    metered = {**OWNER_KEYS["keys"][0], "ledger": ledger}

    read = models.OwnerKey.model_validate(metered)

    assert (read.ledger.purchased, read.ledger.charged, read.ledger.remaining) == (10**20, 762, 10**20 - 762)
    assert read.model_dump(mode="json") == metered
    unmetered = models.OwnerKey.model_validate(OWNER_KEYS["keys"][0])
    assert unmetered.ledger is None
    assert "ledger" not in unmetered.model_dump(mode="json")


def test_a_key_with_no_scope_states_no_scope_and_no_route():
    unscoped = {**OWNER_KEYS["keys"][1], "scope": None, "route": None}

    read = models.OwnerKey.model_validate(unscoped)

    assert (read.scope, read.route) == (None, None)


def test_a_consumption_carrying_its_idempotency_key_is_refused():
    usage = {"amount": 1, "occurred_at": "2026-12-12T15:02:11+00:00", "idempotency_key": "req-1"}
    key = {**OWNER_KEYS["keys"][0], "recent_usage": [usage]}

    with pytest.raises(ValidationError, match="idempotency_key"):
        models.OwnerKeysResponse.model_validate({"keys": [key]})


@pytest.mark.parametrize(
    "change",
    [
        {"grants": []},
        {"balance": "1999240.5"},
        {"balance": True},
        {"route": {"base_url": "https://llm2.provider.example/v1", "enabled": "true"}},
        {"scope": {"service": "llama-3.1-8b-instruct"}},
    ],
    ids=[
        "unknown-field", "balance-as-fractional-text", "balance-as-boolean", "enabled-as-text", "partial-scope",
    ],
)
def test_a_key_the_model_does_not_declare_is_refused(change):
    with pytest.raises(ValidationError):
        models.OwnerKey.model_validate({**OWNER_KEYS["keys"][0], **change})


@pytest.mark.parametrize(
    "ledger",
    [
        {"purchased": 10, "charged": 4, "cancelled": 0},
        {"purchased": 10, "charged": 11, "cancelled": 0, "remaining": -1},
    ],
    ids=["partial", "negative"],
)
def test_a_ledger_without_a_remaining_amount_is_refused(ledger):
    with pytest.raises(ValidationError, match=r"ledger\.remaining"):
        models.OwnerKey.model_validate({**OWNER_KEYS["keys"][0], "ledger": ledger})


def test_a_ledger_without_its_cancelled_amount_is_refused():
    ledger = {"purchased": 10, "charged": 4, "remaining": 6}

    with pytest.raises(ValidationError, match=r"ledger\.cancelled"):
        models.OwnerKey.model_validate({**OWNER_KEYS["keys"][0], "ledger": ledger})


USAGE_REPORT = {"position": 3, "last_position": 3, "status": "charged", "evidence": "{}", "reason": None}


def test_a_keys_usage_reports_are_read_as_they_were_written():
    page = {
        "key_id": "ik_1", "authority": [], "next": 6,
        "reports": [
            USAGE_REPORT,
            {"position": 4, "last_position": 6, "status": "missing", "evidence": None, "reason": "pruned"},
        ],
    }

    assert models.KeyUsageReportsResponse.model_validate(page).model_dump(mode="json") == page


@pytest.mark.parametrize(
    "change", [{"position": 0}, {"status": "gap"}, {"grant_id": "g-1"}], ids=["position", "status", "unknown-field"]
)
def test_a_usage_report_the_model_does_not_declare_is_refused(change):
    with pytest.raises(ValidationError):
        models.KeyUsageReport.model_validate({**USAGE_REPORT, **change})


@pytest.mark.parametrize("field", ["scope", "route", "recent_usage"])
def test_a_key_states_every_field_even_when_null(field):
    key = dict(OWNER_KEYS["keys"][1])
    del key[field]

    with pytest.raises(ValidationError, match=field):
        models.OwnerKey.model_validate(key)


# Exact amounts: a JSON integer within 2^53 - 1, decimal-digit text beyond, either read

LARGE = 10**20


@pytest.mark.parametrize("value", [True, 1.0, 1.5, "1.5", "-5", "1e3", " 5"])
def test_a_quantity_is_not_an_exact_integer(value):
    for model, body in (
        (models.ConsumeRequest, {"amount": value, "idempotency_key": "i"}),
        (models.ConsumeBatchItem, {"key_id": "k", "amount": value, "idempotency_key": "i"}),
        (models.VerifyResponse, {"valid": True, "status": "active", "balance": value}),
        (models.ConsumeOutcome, {"ok": True, "balance": value}),
        (models.ConsumeRefusal, {"error": "insufficient_credits", "balance": value}),
    ):
        with pytest.raises(ValidationError):
            model.model_validate(body)


def test_a_quantity_beyond_the_json_safe_range_is_purchased():
    consume = models.ConsumeRequest.model_validate({"amount": str(LARGE), "idempotency_key": "i"})
    assert consume.amount == LARGE
    assert consume.model_dump(mode="json")["amount"] == "100000000000000000000"
    # Within the range both forms are one amount, written as a JSON integer.
    assert models.ConsumeRequest.model_validate({"amount": "5", "idempotency_key": "i"}) == models.ConsumeRequest(
        amount=5, idempotency_key="i"
    )
    assert models.ConsumeRequest(amount=5, idempotency_key="i").model_dump(mode="json")["amount"] == 5
    verify = models.VerifyResponse.model_validate(
        {"valid": True, "status": "active", "balance": "9007199254740993", "request_charge": str(10**16)}
    )
    assert (verify.balance, verify.request_charge) == (2**53 + 1, 10**16)
    assert verify.model_dump(mode="json") == {
        "valid": True, "status": "active", "balance": "9007199254740993", "request_charge": "10000000000000000",
    }


def test_an_adjustment_carries_its_sign_exactly():
    assert models.AdjustRequest.model_validate({"delta": "-" + str(LARGE)}).delta == -LARGE
    assert models.AdjustRequest(delta=-LARGE).model_dump(mode="json")["delta"] == "-100000000000000000000"
    assert models.AdjustRequest(delta=-5).model_dump(mode="json")["delta"] == -5
    for refused in ("+5", "- 5", 1.5, True):
        with pytest.raises(ValidationError):
            models.AdjustRequest.model_validate({"delta": refused})


# Metered admission: a reserve and a settle carry their domain's bound and usage
# as opaque objects, and every amount they answer is exact.


def test_a_reserve_and_a_settle_omit_an_unset_scope_and_carry_their_object_as_given():
    reserve = models.ReserveRequest(request_id="req-1", bound={"prompt_tokens": 1840, "completion_tokens": 512})
    settle = models.SettleRequest(
        request_id="req-1", usage={"prompt_tokens": 1203, "outcome": "completed"}, service="m", resource_id="r"
    )

    assert reserve.model_dump(mode="json") == {
        "request_id": "req-1",
        "bound": {"prompt_tokens": 1840, "completion_tokens": 512},
    }
    assert settle.model_dump(mode="json") == {
        "request_id": "req-1",
        "usage": {"prompt_tokens": 1203, "outcome": "completed"},
        "service": "m",
        "resource_id": "r",
    }


@pytest.mark.parametrize(
    "request_id",
    ["", "x" * 256, "req 1", "-req-1", "req/1", "req\n1", "req-1\n"],
    ids=["empty", "too-long", "a-space", "a-leading-dash", "a-slash", "a-newline", "a-trailing-newline"],
)
def test_a_metered_request_without_a_usable_identity_is_refused(request_id):
    with pytest.raises(ValidationError):
        models.ReserveRequest(request_id=request_id, bound={})
    with pytest.raises(ValidationError):
        models.SettleRequest(request_id=request_id, usage={})


def test_a_hold_and_a_settle_beyond_2_53_are_read_exactly_and_written_as_text():
    big = 2**53 + 1
    hold = models.ReserveOutcome.model_validate(
        {"ok": True, "held": str(big), "balance": str(big), "available": 0, "hold_seconds": 600}
    )
    settled = models.SettleOutcome.model_validate(
        {"ok": True, "charge": str(big), "debited": 3, "balance": 2, "position": 42}
    )

    assert (hold.held, hold.balance) == (big, big)
    assert hold.model_dump(mode="json")["held"] == str(big)
    assert (settled.charge, settled.debited, settled.duplicate) == (big, 3, False)
    assert settled.model_dump(mode="json")["charge"] == str(big)


def test_a_refusal_for_credit_states_the_free_allowance_and_the_amount_required():
    refused = models.ReserveRefusal(error="insufficient_credits", balance=5, available=2, required=3)
    revoked = models.ReserveRefusal(error="key_revoked", balance=5)

    assert refused.model_dump(mode="json") == {
        "error": "insufficient_credits",
        "balance": 5,
        "available": 2,
        "required": 3,
    }
    assert revoked.model_dump(mode="json") == {"error": "key_revoked", "balance": 5}


@pytest.mark.parametrize(
    "body",
    [
        {"ok": True, "held": 1, "balance": 1, "available": 0, "hold_seconds": -1},
        {"ok": True, "held": "1.5", "balance": 1, "available": 0, "hold_seconds": 1},
        {"ok": True, "held": 1, "balance": 1, "available": 0},
        {"ok": True, "held": 1, "balance": 1, "available": 0, "hold_seconds": 1, "deadline": 9},
    ],
)
def test_a_hold_the_model_does_not_declare_is_refused(body):
    with pytest.raises(ValidationError):
        models.ReserveOutcome.model_validate(body)


def test_usage_reports_are_read_in_order_with_the_position_to_read_after():
    page = models.UsageReportsResponse.model_validate(
        {"reports": [{"position": 42, "evidence": "{}"}, {"position": 43, "evidence": "{}"}], "next": 43}
    )

    assert [report.position for report in page.reports] == [42, 43]
    assert page.next == 43
    with pytest.raises(ValidationError):
        models.UsageReportsResponse.model_validate({"reports": [{"position": 0, "evidence": "{}"}], "next": 0})
