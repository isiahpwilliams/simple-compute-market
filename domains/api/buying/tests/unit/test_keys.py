"""`keys` asks each storefront the buyer's delivery runs record, and falls back to the buyer's record.

Unit: the typed call over a storefront double that signs as a publisher would;
the storefronts and principals chosen from run-log events; and the command
through its factories -- the runs it reads, the identity a run was recorded
under, its signed listing refresh, and the transport storefronts are reached
over. The refresh test writes real run logs, so the recovery reader records the
refreshed principals as a settle does. Every key and address is a
deterministic development value, never used on a public network.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Iterator, Mapping
from typing import Any

import httpx
import injected_time
import pytest
from arkhai_api_contracts.models import OwnerKeysResponse
from core_buyer.run_log import RunLog, read_run
from injected_time import InjectedTime
from market_core import SettlementStageTable
from market_identity import (
    Ed25519Signer,
    TrustedIdentitySet,
    principal_text,
    sign_market_response,
    stated_request_binding,
    verify_market_request,
)
from storefront_client import StorefrontClientError
from typer.testing import CliRunner

from arkhai_api_buying import keys
from arkhai_api_buying.commands import command_group
from arkhai_api_buying.settlement_composition import BuyerSettlementComposition
from tests.bundles import CONTRIBUTIONS

_NOW = 2_000_000_000
BUYER = Ed25519Signer(bytes.fromhex("21" * 32))
SELLER_A = Ed25519Signer(bytes.fromhex("22" * 32))
SELLER_B = Ed25519Signer(bytes.fromhex("23" * 32))
ROTATED = Ed25519Signer(bytes.fromhex("24" * 32))
STRANGER = Ed25519Signer(bytes.fromhex("25" * 32))
URL_A = "http://storefront-a.test"
URL_B = "http://storefront-b.test"
SECRET = "sk_canary_never_shown"


def _trust(*signers: Ed25519Signer) -> TrustedIdentitySet:
    return TrustedIdentitySet(identities=tuple(signer.identity for signer in signers))


def _owner_keys(key_id: str, balance: int, *, enabled: bool = True) -> dict[str, Any]:
    return {
        "keys": [
            {
                "key_id": key_id,
                "status": "active",
                "balance": balance,
                "scope": {"service": "svc-quota", "resource_id": "route-1"},
                "route": {"base_url": "http://gateway.test:8090/v1", "enabled": enabled},
                "recent_usage": [{"amount": 2, "occurred_at": "2033-05-18T03:33:20+00:00"}],
            }
        ]
    }


@pytest.fixture(autouse=True)
def _source_at_now() -> Iterator[None]:
    before = injected_time.installed()
    injected_time.install(InjectedTime(start=_NOW))
    yield
    injected_time.install(before)


class Storefront:
    """A storefront's buyer routes: signs ``answer`` as ``signer``, recording each verified request."""

    def __init__(self, signer: Ed25519Signer, status: int = 200, body: Any = None) -> None:
        self.signer = signer
        self.status = status
        self.body = body if body is not None else {"keys": []}
        self.requests: list[Any] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, mark, query = request.url.raw_path.decode().partition("?")
        verified = verify_market_request(
            method=request.method, headers=request.headers, body=request.content, query=mark + query
        )
        assert verified.request is not None, verified.code
        self.requests.append((request.method, path, verified.request))
        binding = stated_request_binding(method=request.method, headers=request.headers)
        assert binding is not None
        content = json.dumps(self.body).encode()
        signature = sign_market_response(
            signer=self.signer, status=self.status, body=content, request=binding, created=injected_time.now()
        )
        return httpx.Response(
            self.status,
            content=content,
            headers={"Content-Type": "application/json", **signature.headers},
            request=request,
        )


def _transport(storefronts: Mapping[str, Storefront]) -> httpx.MockTransport:
    return httpx.MockTransport(
        lambda request: storefronts[f"{request.url.scheme}://{request.url.host}"](request)
    )


# --- the typed call -------------------------------------------------------------------


def test_the_call_signs_the_shared_operation_as_the_buyer_and_parses_the_answer():
    storefront = Storefront(SELLER_A, body=_owner_keys("ak_1", 40))

    answer = asyncio.run(
        keys.read_storefront_keys(
            URL_A, signer=BUYER, publishers=_trust(SELLER_A), transport=_transport({URL_A: storefront})
        )
    )

    assert answer == OwnerKeysResponse.model_validate(_owner_keys("ak_1", 40))
    ((method, path, request),) = storefront.requests
    assert (method, path) == ("GET", "/api/v1/keys")
    assert (request.role, request.operation, request.resource) == ("buyer", "buyer_keys_list", None)
    assert request.principal == BUYER.identity


def test_an_answer_another_principal_signed_is_not_accepted():
    storefront = Storefront(STRANGER, body=_owner_keys("ak_1", 40))

    with pytest.raises(StorefrontClientError) as refused:
        asyncio.run(
            keys.read_storefront_keys(
                URL_A, signer=BUYER, publishers=_trust(SELLER_A), transport=_transport({URL_A: storefront})
            )
        )

    assert refused.value.body is None


def test_the_reports_call_signs_for_the_key_it_reads_and_escapes_it_in_the_path():
    page = {"key_id": "ak/1", "authority": [SELLER_B.identity.model_dump(mode="json")], "reports": [], "next": 7}
    storefront = Storefront(SELLER_A, body=page)

    answer = asyncio.run(
        keys.read_key_usage_reports(
            URL_A, "ak/1", signer=BUYER, publishers=_trust(SELLER_A), after=4, limit=3,
            transport=_transport({URL_A: storefront}),
        )
    )

    assert (answer.key_id, answer.authority, answer.next) == ("ak/1", [SELLER_B.identity], 7)
    ((method, path, request),) = storefront.requests
    assert (method, path) == ("GET", "/api/v1/keys/ak%2F1/usage-reports")
    assert (request.role, request.operation, request.resource) == ("buyer", "buyer_usage_reports_list", "ak/1")


# --- what the runs record --------------------------------------------------------------


def _event(kind: str, ts: int = _NOW, **fields: Any) -> dict[str, Any]:
    return {"event": kind, "ts": f"2033-05-18T03:{ts % 3600 // 60:02d}:{ts % 60:02d}+00:00", **fields}


def _principals(*signers: Ed25519Signer) -> dict[str, Any]:
    return _trust(*signers).model_dump(mode="json")


def _negotiate_run(
    url: str, seller: Ed25519Signer, *deliveries: dict[str, Any], command: str = "market example negotiate"
) -> list[dict]:
    return [
        _event("run_started", command=command, seller_url=url, publisher_principals=_principals(seller)),
        _event("run_ended", status="agreed", publisher_principals=_principals(seller)),
        *deliveries,
    ]


def _delivered(key_id: str, balance: int, ts: int, **fields: Any) -> dict[str, Any]:
    return _event(
        "credentials_delivered", ts, key_id=key_id, base_url="http://gateway.test:8090/v1", balance=balance,
        delivery_ref=f"file:{key_id}", **fields,
    )


def test_a_buy_run_that_negotiated_with_two_storefronts_gives_only_the_one_it_agreed_with():
    events = [
        _event("run_started", command="market example buy"),
        _event(
            "negotiation_completed",
            status="rejected",
            seller_url=URL_A,
            publisher_principals=_principals(SELLER_A),
        ),
        _event(
            "negotiation_completed",
            status="agreed",
            seller_url=URL_B + "/",
            publisher_principals=_principals(SELLER_B),
        ),
        _delivered("ak_b", 40, 10),
        _event("run_ended", status="ok"),
    ]

    (storefront,) = keys.recorded_storefronts([("run-1", events)], command_path="market example")

    assert (storefront.seller_url, storefront.publishers) == (URL_B, _trust(SELLER_B))


def test_a_refreshed_trust_replaces_the_principals_the_run_agreed_with():
    events = [
        *_negotiate_run(URL_A, SELLER_A, _delivered("ak_1", 40, 10)),
        _event("publisher_trust_refreshed", publisher_principals=_principals(ROTATED)),
    ]

    assert keys.run_storefront(events) == (URL_A, _trust(ROTATED))


def test_an_escrow_starts_terms_name_the_storefront_and_a_runs_end_its_principals():
    events = [
        _event("run_started", command="market example buy"),
        _event("escrow_create_start", terms={"seller_url": URL_A, "listing_id": "listing-1"}),
        _event("run_ended", status="ok", publisher_principals=_principals(SELLER_A)),
    ]

    assert keys.run_storefront(events) == (URL_A, _trust(SELLER_A))


def test_the_run_whose_delivery_was_recorded_last_gives_a_storefronts_principals():
    later = _negotiate_run(URL_A, ROTATED, _delivered("ak_2", 10, 30))
    earlier = _negotiate_run(URL_A, SELLER_A, _delivered("ak_1", 40, 10), _delivered("ak_1", 80, 20))

    (storefront,) = keys.recorded_storefronts(
        [("later", later), ("earlier", earlier)], command_path="market example"
    )

    assert (storefront.run_id, storefront.publishers) == ("later", _trust(ROTATED))
    # Each key is its last delivery: a top-up's balance, from whichever run.
    assert {(k.key_id, k.balance, k.run_id) for k in storefront.keys} == {
        ("ak_1", 80, "earlier"),
        ("ak_2", 10, "later"),
    }


def _as(principal: Ed25519Signer, events: list[dict]) -> list[dict]:
    for event in events:
        if event["event"] == "run_started":
            event["buyer_principal"] = principal.identity.model_dump(mode="json")
    return events


def _two_profiles_at_one_storefront() -> list[tuple[str, list[dict]]]:
    return [
        ("mine", _as(BUYER, _negotiate_run(URL_A, SELLER_A, _delivered("ak_mine", 40, 30)))),
        ("another-profile", _as(STRANGER, _negotiate_run(URL_A, SELLER_A, _delivered("ak_other", 7, 10)))),
    ]


def test_a_storefront_is_read_once_for_each_principal_its_runs_were_recorded_under():
    storefronts = keys.recorded_storefronts(_two_profiles_at_one_storefront(), command_path="market example")

    assert sorted(
        (s.seller_url, s.principal, s.run_id, tuple(k.key_id for k in s.keys)) for s in storefronts
    ) == sorted(
        [
            (URL_A, principal_text(BUYER.identity), "mine", ("ak_mine",)),
            (URL_A, principal_text(STRANGER.identity), "another-profile", ("ak_other",)),
        ]
    )


def test_a_key_shown_once_because_the_store_refused_it_still_names_its_storefront():
    unsaved = _event(
        "credentials_unsaved", 10, key_id="ak_1", base_url="http://gateway.test:8090/v1", balance=40
    )

    (storefront,) = keys.recorded_storefronts(
        [("run-1", _negotiate_run(URL_A, SELLER_A, unsaved))], command_path="market example"
    )

    assert [(k.key_id, k.balance) for k in storefront.keys] == [("ak_1", 40)]


def test_runs_of_another_domain_or_with_no_delivery_name_no_storefront():
    other_domain = _negotiate_run(
        URL_A, SELLER_A, _delivered("ak_1", 40, 10), command="market other negotiate"
    )
    undelivered = _negotiate_run(URL_B, SELLER_B)

    assert keys.recorded_storefronts(
        [("other", other_domain), ("undelivered", undelivered)], command_path="market example"
    ) == []


def test_a_run_whose_records_do_not_parse_is_skipped_with_a_warning(capsys):
    unparsed = _negotiate_run(URL_A, SELLER_A, {**_delivered("ak_1", 40, 10), "ts": "yesterday"})
    readable = _negotiate_run(URL_B, SELLER_B, _delivered("ak_2", 40, 10))

    storefronts = keys.recorded_storefronts(
        [("unparsed", unparsed), ("readable", readable)], command_path="market example"
    )

    assert [s.run_id for s in storefronts] == ["readable"]
    assert "unparsed's records cannot be read and are skipped" in capsys.readouterr().err


# --- the command ----------------------------------------------------------------------


@pytest.fixture
def run_keys(monkeypatch, tmp_path):
    """Invoke ``keys`` over ``runs`` and ``storefronts`` (doubles by URL, or a
    transport), the refresh answering ``refreshed``."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    group = command_group(BuyerSettlementComposition(CONTRIBUTIONS, SettlementStageTable({})))
    refreshes: list[str] = []

    def invoke(runs, storefronts, *args: str, refreshed: Any = None, signers: Mapping[str, Any] | None = None):
        if runs is not None:
            monkeypatch.setattr(keys, "delivery_runs", lambda: runs)
        monkeypatch.setattr(keys, "run_signer", lambda run_id: (signers or {}).get(run_id, BUYER))
        transport = storefronts if isinstance(storefronts, httpx.MockTransport) else _transport(storefronts)
        monkeypatch.setattr(keys, "storefront_transport", lambda: transport)

        def publisher_refresh(run_id, signer):
            refreshes.append(run_id)
            if isinstance(refreshed, Exception):
                raise refreshed
            return lambda *binding: refreshed

        monkeypatch.setattr(keys, "publisher_refresh", publisher_refresh)
        # Wide enough that no asserted phrase wraps inside a panel.
        return CliRunner().invoke(group, ["keys", *args], env={"COLUMNS": "200"})

    invoke.refreshes = refreshes
    return invoke


def _two_storefronts() -> list[tuple[str, list[dict]]]:
    return [
        ("run-a", _negotiate_run(URL_A, SELLER_A, _delivered("ak_a", 40, 10))),
        ("run-b", _negotiate_run(URL_B, SELLER_B, _delivered("ak_b", 9, 20))),
    ]


def test_every_recorded_storefront_is_listed_with_its_current_keys(run_keys):
    storefronts = {
        URL_A: Storefront(SELLER_A, body=_owner_keys("ak_a", 37)),
        URL_B: Storefront(SELLER_B, body=_owner_keys("ak_b", 0, enabled=False)),
    }

    shown = run_keys(_two_storefronts(), storefronts)
    emitted = run_keys(_two_storefronts(), storefronts, "--json")

    assert shown.exit_code == 0, shown.output
    for text in (URL_A, URL_B, "ak_a", "37", "ak_b", "withdrawn", "svc-quota / route-1", "2 at 2033-05-18"):
        assert text in shown.output
    assert emitted.exit_code == 0, emitted.output
    assert json.loads(emitted.output) == {
        "storefronts": [
            {"seller_url": URL_A, **_owner_keys("ak_a", 37)},
            {"seller_url": URL_B, **_owner_keys("ak_b", 0, enabled=False)},
        ]
    }
    assert run_keys.refreshes == []


def test_a_metered_keys_ledger_is_shown_beside_its_balance_and_carried_in_json(run_keys):
    metered = _owner_keys("ak_a", 1_999_238)
    metered["keys"][0]["ledger"] = {"purchased": 2_000_000, "charged": 762, "cancelled": 0, "remaining": 1_999_238}
    storefronts = {
        URL_A: Storefront(SELLER_A, body=metered),
        URL_B: Storefront(SELLER_B, body=_owner_keys("ak_b", 9)),
    }

    shown = run_keys(_two_storefronts(), storefronts)
    emitted = run_keys(_two_storefronts(), storefronts, "--json")

    assert "1999238 remaining of 2000000 purchased, 762 charged" in shown.output
    # The key of a storefront that meters nothing shows no ledger.
    assert shown.output.count("Ledger") == 1
    answered, unmetered = json.loads(emitted.output)["storefronts"]
    assert answered["keys"] == metered["keys"]
    assert "ledger" not in unmetered["keys"][0]


def test_seller_url_narrows_to_one_recorded_storefront_and_refuses_one_no_run_records(run_keys):
    storefronts = {URL_A: Storefront(SELLER_A, body=_owner_keys("ak_a", 37)), URL_B: Storefront(SELLER_B)}

    narrowed = run_keys(_two_storefronts(), storefronts, "--seller-url", URL_A + "/", "--json")
    unknown = run_keys(_two_storefronts(), storefronts, "--seller-url", "http://never-bought.test")

    assert narrowed.exit_code == 0, narrowed.output
    assert [s["seller_url"] for s in json.loads(narrowed.output)["storefronts"]] == [URL_A]
    assert storefronts[URL_B].requests == []
    assert unknown.exit_code == 1
    assert "never-bought" in unknown.output


class StorefrontPerPrincipal(Storefront):
    """A storefront answering each buyer principal its own keys."""

    def __init__(self, signer: Ed25519Signer, bodies: Mapping[str, Any]) -> None:
        super().__init__(signer)
        self.bodies = bodies

    def __call__(self, request: httpx.Request) -> httpx.Response:
        verified = verify_market_request(
            method=request.method, headers=request.headers, body=request.content, query=""
        )
        assert verified.request is not None, verified.code
        self.body = self.bodies[principal_text(verified.request.principal)]
        return super().__call__(request)


def test_keys_held_under_two_profiles_at_one_storefront_are_each_read_as_their_own_principal(run_keys):
    mine, other = principal_text(BUYER.identity), principal_text(STRANGER.identity)
    storefront = StorefrontPerPrincipal(
        SELLER_A, {mine: _owner_keys("ak_mine", 37), other: _owner_keys("ak_other", 5)}
    )
    signers = {"mine": BUYER, "another-profile": STRANGER}

    emitted = run_keys(_two_profiles_at_one_storefront(), {URL_A: storefront}, "--json", signers=signers)
    shown = run_keys(_two_profiles_at_one_storefront(), {URL_A: storefront}, signers=signers)

    assert emitted.exit_code == 0, emitted.output
    assert sorted(
        json.loads(emitted.output)["storefronts"], key=lambda entry: entry["buyer_principal"]
    ) == sorted(
        [
            {"seller_url": URL_A, "buyer_principal": mine, **_owner_keys("ak_mine", 37)},
            {"seller_url": URL_A, "buyer_principal": other, **_owner_keys("ak_other", 5)},
        ],
        key=lambda entry: entry["buyer_principal"],
    )
    assert {request.principal for _method, _path, request in storefront.requests} == {
        BUYER.identity,
        STRANGER.identity,
    }
    assert shown.exit_code == 0, shown.output
    for text in (f"as {mine}", f"as {other}", "ak_mine", "ak_other"):
        assert text in shown.output


def test_an_unavailable_key_authority_falls_back_to_the_buyers_record_and_exits_non_zero(run_keys):
    unavailable = {"detail": {"error": "key_authority_unavailable", "hint": "retry later"}}
    storefronts = {
        URL_A: Storefront(SELLER_A, body=_owner_keys("ak_a", 37)),
        URL_B: Storefront(SELLER_B, status=503, body=unavailable),
    }

    shown = run_keys(_two_storefronts(), storefronts)
    emitted = run_keys(_two_storefronts(), storefronts, "--json")

    assert shown.exit_code == 1
    assert "The buyer's record, not current" in shown.output
    assert "key_authority_unavailable" in shown.output
    (read, fallen_back) = json.loads(emitted.output)["storefronts"]
    assert read["keys"][0]["balance"] == 37
    assert fallen_back["refusal"] == "key_authority_unavailable"
    assert fallen_back["recorded"] == [
        {"run_id": "run-b", "key_id": "ak_b", "base_url": "http://gateway.test:8090/v1", "balance": 9}
    ]
    assert emitted.exit_code == 1


def test_a_refused_read_is_reported_by_its_code_and_exits_non_zero(run_keys):
    refused = {"detail": {"error": "key_authority_refused", "authority_error": "http_403", "hint": "…"}}
    storefronts = {URL_A: Storefront(SELLER_A, status=502, body=refused)}

    shown = run_keys(_two_storefronts()[:1], storefronts)
    emitted = run_keys(_two_storefronts()[:1], storefronts, "--json")

    assert shown.exit_code == 1
    assert "Refused: key_authority_refused" in shown.output
    assert json.loads(emitted.output) == {
        "storefronts": [{"seller_url": URL_A, "refusal": "key_authority_refused"}]
    }


def test_a_storefronts_text_is_shown_as_written_not_as_markup(run_keys):
    storefronts = {URL_A: Storefront(SELLER_A, status=502, body={"error": "[bold]refused[/bold]"})}

    shown = run_keys(_two_storefronts()[:1], storefronts)

    assert "Refused: [bold]refused[/bold]" in shown.output


def test_an_answer_that_is_not_the_key_reads_falls_back_without_a_refresh(run_keys):
    storefronts = {URL_A: Storefront(SELLER_A, body={"keys": [{"key_id": "ak_a"}]})}

    shown = run_keys(_two_storefronts()[:1], storefronts)

    assert shown.exit_code == 1
    assert "The buyer's record, not current: its answer is not the key read's" in shown.output
    assert run_keys.refreshes == []


def test_an_unreachable_storefront_falls_back_to_the_buyers_record(run_keys):
    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    shown = run_keys(_two_storefronts()[:1], httpx.MockTransport(unreachable))

    assert shown.exit_code == 1
    assert "could not be reached" in shown.output
    assert "ak_a" in shown.output


def test_no_delivered_secret_is_shown_even_from_a_legacy_record(run_keys):
    legacy = _event(
        "credentials_delivered", 10,
        credentials={
            "key_id": "ak_a", "secret": SECRET, "base_url": "http://gateway.test:8090/v1", "balance": 40
        },
    )
    runs = [("run-a", _negotiate_run(URL_A, SELLER_A, legacy))]
    unavailable = {"detail": {"error": "key_authority_unavailable"}}
    storefronts = {URL_A: Storefront(SELLER_A, status=503, body=unavailable)}

    shown = run_keys(runs, storefronts)
    emitted = run_keys(runs, storefronts, "--json")

    assert "ak_a" in shown.output and "ak_a" in emitted.output
    assert SECRET not in shown.output and SECRET not in emitted.output


# --- a rotated principal, over real run logs ------------------------------------------------


def _agreed_run(seller: Ed25519Signer) -> str:
    log = RunLog.start(profile_id=uuid.uuid4(), principal=BUYER.identity, command="market example buy")
    log.event(
        "negotiation_completed",
        status="agreed",
        seller_url=URL_A,
        publisher_principals=_principals(seller),
        publisher_id="publisher-1",
        source_registry_url="http://registry.test",
        source_registry_authority="registry-authority",
        listing_id="listing-1",
        negotiation_id="negotiation-1",
        agreed_amount=40,
    )
    log.event("credentials_delivered", key_id="ak_a", base_url="http://gateway.test:8090/v1", balance=40)
    log.end("ok")
    return log.run_id


def test_a_rotated_principal_is_recovered_by_one_refresh_and_recorded(run_keys, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    run_id = _agreed_run(SELLER_A)
    storefronts = {URL_A: Storefront(ROTATED, body=_owner_keys("ak_a", 31))}

    shown = run_keys(None, storefronts, "--json", refreshed=_trust(ROTATED))

    assert shown.exit_code == 0, shown.output
    assert json.loads(shown.output)["storefronts"][0]["keys"][0]["balance"] == 31
    assert run_keys.refreshes == [run_id]
    (recorded,) = [e for e in read_run(run_id) if e["event"] == "publisher_trust_refreshed"]
    assert TrustedIdentitySet.model_validate(recorded["publisher_principals"]) == _trust(ROTATED)
    assert [request.principal for _m, _p, request in storefronts[URL_A].requests] == [BUYER.identity] * 2


@pytest.mark.parametrize(
    "refreshed",
    [_trust(STRANGER), RuntimeError("publisher refresh listing no longer exists")],
    ids=["no-principal-set-verifies", "refresh-fails"],
)
def test_an_answer_that_never_authenticates_falls_back_to_the_buyers_record(
    run_keys, monkeypatch, tmp_path, refreshed
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    run_id = _agreed_run(SELLER_A)
    storefronts = {URL_A: Storefront(ROTATED, body=_owner_keys("ak_a", 31))}

    shown = run_keys(None, storefronts, refreshed=refreshed)

    assert shown.exit_code == 1
    assert "The buyer's record, not current" in shown.output
    assert "did not authenticate" in shown.output
    assert run_keys.refreshes == [run_id]


def test_a_refusal_after_a_refresh_still_says_the_refreshed_principals_were_recorded(
    run_keys, monkeypatch, tmp_path
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    _agreed_run(SELLER_A)
    refused = {"detail": {"error": "key_authority_refused", "authority_error": "http_403"}}
    storefronts = {URL_A: Storefront(ROTATED, status=502, body=refused)}

    emitted = run_keys(None, storefronts, "--json", refreshed=_trust(ROTATED))

    assert emitted.exit_code == 1
    (answer,) = json.loads(emitted.output)["storefronts"]
    assert answer["refusal"] == "key_authority_refused"
    assert answer["notes"] == ["the storefront's principals changed; the refreshed principals are recorded"]


def test_a_run_log_that_cannot_be_read_is_skipped_and_the_others_are_read(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    run_id = _agreed_run(SELLER_A)
    (tmp_path / "state" / "arkhai" / "buy-runs" / "torn.jsonl").write_text('{"event": "run_started"')

    runs = keys.delivery_runs()

    assert [rid for rid, _events in runs] == [run_id]
    assert "torn cannot be read and is skipped" in capsys.readouterr().err
