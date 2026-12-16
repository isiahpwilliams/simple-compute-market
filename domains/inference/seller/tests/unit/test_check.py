"""Checking a seller: what each read is held to, and that every problem is named at once."""

from __future__ import annotations

import errno
import functools
import socket
from pathlib import Path

import httpx
import pytest
from arkhai_inference_seller import cli
from arkhai_inference_seller.checking import TIMEOUT_SECONDS
from arkhai_inference_seller.document import read_document
from arkhai_inference_seller.keys import read_storefront_credentials
from arkhai_inference_seller.layout import SellerDirectory
from documents import DOCUMENT, REGISTRY_KEY, named, replaced
from market_config.registry_url import lookup_registry_auth
from market_identity import create_signer
from market_identity.fixtures.messages import development_authority, development_signer
from registry_client import RegistryClientError, SyncRegistryClient
from registry_double import signed_answer
from sellers import PIN, REGISTRY_TOKEN, WALLET_KEY, seeds, seller, signers, state_overlay
from stack_double import PRIVATE, PUBLIC, at_registry, card, healthy, mechanism, pinned, selling
from storefront_client import StorefrontClientError, SyncStorefrontClient
from typer.testing import CliRunner

NAME = "qwen2.5-7b-instruct"
OTHER = "llama-3.1-8b"
WITHDRAWN = "\nenabled = false\n"
STOREFRONT = "https://market.seller.example"
METER = "https://api.seller.example/v1"
REGISTRY = "https://registry.example"
REFUSED = httpx.ConnectError("[Errno 61] Connection refused")
NOT_LISTED = "the storefront holds no open listing for it"


class Seller:
    """A rendered seller beside a stack that is selling every model the document enables."""

    def __init__(self, root, monkeypatch, document: str) -> None:
        self._monkeypatch = monkeypatch
        self.directory = seller(root, document)
        monkeypatch.chdir(root)
        self.render()
        self.models = {model.served_model_name: model for model in read_document(document).document.models}
        self.identity = signers(self.directory)[2]
        self.stack = selling(tuple(model for model in self.models.values() if model.sale.enabled), self.identity)
        self.clients = {
            "storefront_client": self.stack.storefront,
            "registry_client": self.stack.registry,
            "resolver": self.stack.resolve,
            "http_get": self.stack.get,
        }

    def render(self) -> None:
        rendered = CliRunner().invoke(cli.app, ["render"])
        assert rendered.exit_code == 0, rendered.output

    def check(self, *options: str):
        for factory, client in self.clients.items():
            self._monkeypatch.setattr(cli, factory, lambda client=client: client)
        return CliRunner().invoke(cli.app, ["check", *options])


@pytest.fixture
def selling_one(tmp_path, monkeypatch) -> Seller:
    return Seller(tmp_path / "seller", monkeypatch, DOCUMENT)


@pytest.fixture
def selling_two(tmp_path, monkeypatch) -> Seller:
    return Seller(tmp_path / "seller", monkeypatch, DOCUMENT + named(OTHER))


def _problems(result) -> list[str]:
    """What a failed check reported, one line for each problem."""
    assert result.exit_code == 1, result.output
    return result.stderr.splitlines()


def _only(result) -> str:
    (problem,) = _problems(result)
    return problem


def _answering(answer) -> functools.partial:
    """The real storefront client, whose every request ``answer`` answers."""
    return functools.partial(SyncStorefrontClient, transport=httpx.MockTransport(answer))


def _registry_answering(answer) -> functools.partial:
    """The real registry client, whose every request ``answer`` answers."""
    return functools.partial(SyncRegistryClient, transport=httpx.MockTransport(answer))


def _derived(*, holds=(), refusals=(), reports=()) -> dict:
    return {"default": {"holds": list(holds), "refusals": list(refusals), "reports": list(reports)}}


def test_a_selling_stack_passes_and_names_an_address_to_open_elsewhere(selling_two):
    result = selling_two.check()

    assert result.exit_code == 0, result.output
    assert f"Listed at {REGISTRY} and served by the meter: {NAME}, {OTHER}" in result.stdout
    assert "ran on this host, which cannot show that another network reaches the stack" in result.stdout
    assert f"Open {STOREFRONT}/api/v1/listings?status=open from another network" in result.stdout
    assert result.stderr == ""


def test_each_read_is_made_as_the_storefront_of_what_the_document_pins(selling_one):
    selling_one.check()

    built, identity = selling_one.stack.built, selling_one.identity
    storefront, registry = built["storefront"], built["registry"]
    assert storefront["base_url"] == STOREFRONT
    assert (storefront["signer"].identity, storefront["caller_role"]) == (identity, "admin")
    assert storefront["expected_publishers"] == pinned(identity)
    assert registry["base_url"] == REGISTRY
    assert (registry["signer"].identity, registry["caller_role"]) == (identity, "seller")
    assert [principal.identifier for principal in registry["expected_registries"].identities] == [REGISTRY_KEY]
    assert registry["registry_authority"] == "example-registry"
    assert registry["api_key"] == REGISTRY_TOKEN
    assert built["meter"] == {"url": f"{METER}/models"}
    assert storefront["timeout"] == registry["timeout"] == TIMEOUT_SECONDS


def test_the_real_clients_read_a_selling_stack(selling_one):
    """The answers pass each client's own verification and parsing, which the doubles stand in front of."""
    stack = selling_one.stack
    storefront = create_signer("ed25519", seeds(selling_one.directory)[2])

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/system/status":
            return signed_answer(request, healthy(), signer=storefront)
        assert request.url.path == "/api/v1/listings" and request.url.params["status"] == "open"
        return httpx.Response(200, json={"listings": stack.held, "count": len(stack.held), "limit": 200, "offset": 0})

    def listings(request: httpx.Request) -> httpx.Response:
        assert request.url.params["status"] == "open"
        body = {"items": stack.listed, "count": len(stack.listed), "total_after_filter": len(stack.listed)}
        return signed_answer(request, body, signer=development_authority())

    selling_one.clients["storefront_client"] = _answering(answer)
    selling_one.clients["registry_client"] = _registry_answering(listings)
    assert selling_one.check().exit_code == 0

    stack.listed.clear()
    assert "has not taken it" in _only(selling_one.check())


@pytest.mark.parametrize(
    ("stated", "sent"),
    [
        (f'[registry.auth]\n"HTTPS://Registry.Example/" = "{REGISTRY_TOKEN}"', REGISTRY_TOKEN),
        (f'[registry.auth]\n"https://elsewhere.example" = "{REGISTRY_TOKEN}"', None),
        (f'[registry.auth]\n"{PIN.url}" = ""', None),
        ("", None),
    ],
    ids=["another spelling", "another registry", "blank", "none"],
)
def test_the_registry_is_sent_the_token_stated_for_it_alone(selling_one, stated, sent):
    selling_one.directory.overlay.write_text(f'[wallet]\nprivate_key = "{WALLET_KEY}"\n{stated}\n')
    selling_one.render()

    assert selling_one.check().exit_code == 0
    assert selling_one.stack.built["registry"]["api_key"] == sent


def test_a_registry_the_document_spells_another_way_is_sent_its_token(tmp_path, monkeypatch):
    document = replaced(DOCUMENT, (f'"{REGISTRY}"', '"https://Registry.Example/"'))
    selling = Seller(tmp_path / "seller", monkeypatch, document)

    assert selling.check().exit_code == 0
    assert selling.stack.built["registry"]["api_key"] == REGISTRY_TOKEN


@pytest.mark.parametrize(
    "stated",
    [REGISTRY, f"{REGISTRY}/", "HTTPS://REGISTRY.example", f" {REGISTRY} ", f"{REGISTRY}:443", f"{REGISTRY}/path", f"{REGISTRY}//", "http://registry.example"],
)
@pytest.mark.parametrize("url", [REGISTRY, "https://Registry.Example/", f"{REGISTRY}/path", f"{REGISTRY}/path/"])
def test_a_token_is_found_wherever_the_storefront_finds_it(selling_one, stated, url):
    directory = selling_one.directory
    directory.overlay.write_text(f'[registry.auth]\n"{stated}" = "{REGISTRY_TOKEN}"\n')

    found = read_storefront_credentials(directory, url, []).registry_token

    assert found == lookup_registry_auth({stated: REGISTRY_TOKEN}, url)


def test_a_token_stated_for_no_url_is_named_by_its_file(selling_one):
    selling_one.directory.overlay.write_text(f'[registry.auth]\n"https://[registry" = "{REGISTRY_TOKEN}"\n')

    problem = _only(selling_one.check())

    assert problem == "secrets/storefront.secrets.toml [registry.auth]: states a registry by something that is no URL"


def test_a_check_changes_nothing(selling_one):
    def state():
        return {
            path: (path.read_bytes(), path.stat().st_mode, path.stat().st_mtime_ns)
            for path in selling_one.directory.root.rglob("*")
            if path.is_file()
        }

    before = state()
    selling_one.check()

    assert state() == before


# --- what is not yet a stack -------------------------------------------------------------


def _unread(*_args, **_options):
    raise AssertionError("nothing may be read")


@pytest.mark.parametrize("place", ["created", "half rendered", "elsewhere"])
def test_a_stack_not_rendered_is_said_to_be_before_anything_is_read(tmp_path, monkeypatch, place):
    directory = SellerDirectory(tmp_path)
    if place != "elsewhere":
        directory = seller(tmp_path / "seller")
    monkeypatch.chdir(directory.root)
    if place == "half rendered":
        CliRunner().invoke(cli.app, ["render"])
        directory.environment.unlink()
    for factory in ("storefront_client", "registry_client", "resolver", "http_get"):
        monkeypatch.setattr(cli, factory, lambda: _unread)

    problem = _only(CliRunner().invoke(cli.app, ["check"]))

    assert "no stack is rendered here" in problem and "arkhai-inference render" in problem
    assert ("compose.yml" in problem) is (place != "half rendered")
    assert ".env missing" in problem


def test_each_rendered_file_is_one_a_stack_needs(selling_one):
    selling_one.clients = dict.fromkeys(selling_one.clients, _unread)
    for path in selling_one.directory.rendered:
        content = path.read_bytes()
        path.unlink()

        assert f"here: {selling_one.directory.named(path)} missing" in _only(selling_one.check())

        path.write_bytes(content)


def test_a_document_or_key_broken_since_is_named_before_anything_is_read(selling_one):
    selling_one.clients = dict.fromkeys(selling_one.clients, _unread)
    directory = selling_one.directory
    directory.storefront_environment.write_text("ARKHAI_IDENTITY_CREDENTIAL=broken\n")

    assert "secrets/inference-storefront.env: holds no Ed25519 signing key" in _only(selling_one.check())

    directory.document.write_text(replaced(DOCUMENT, ('release = "1.2.3"', 'release = ""')))
    assert _only(selling_one.check()) == "release: must not be blank"


# --- the public names --------------------------------------------------------------------


@pytest.mark.parametrize("address", [PRIVATE, "127.0.0.1", "fd00::5", "100.64.1.1"])
def test_a_private_address_is_named_unless_the_run_allows_it(selling_one, address):
    selling_one.stack.addresses["api.seller.example"] = (PUBLIC, address)

    problem = _only(selling_one.check())

    assert problem.startswith(f"[meter].public_url: api.seller.example resolves to {address}, a private address")
    assert selling_one.check("--allow-private-addresses").exit_code == 0


@pytest.mark.parametrize(
    "error", [socket.gaierror(8, "name not known"), UnicodeError("label too long")], ids=["unknown", "no name"]
)
def test_allowing_private_addresses_allows_nothing_else(selling_one, error):
    selling_one.stack.addresses["api.seller.example"] = (PRIVATE,)
    selling_one.stack.addresses["market.seller.example"] = error
    selling_one.stack.status = REFUSED

    unresolved, unconfirmed = _problems(selling_one.check("--allow-private-addresses"))

    assert unresolved == "[storefront].public_url: market.seller.example does not resolve on this host: " + str(error)
    assert "not confirmed from this host" in unconfirmed


def test_one_name_for_both_services_is_reported_once(tmp_path, monkeypatch):
    shared = replaced(DOCUMENT, ("https://api.seller.example/v1", "https://market.seller.example/v1"))
    selling = Seller(tmp_path / "seller", monkeypatch, shared)
    selling.stack.addresses = {"market.seller.example": (PRIVATE,)}

    assert _only(selling.check()).startswith("[storefront].public_url and [meter].public_url: market.seller.example")


# --- the storefront ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("answer", "detail"),
    [
        (lambda request: signed_answer(request, healthy(), signer=development_signer(index=7)), "HTTP 200"),
        (lambda _request: httpx.Response(502, text="<html>Bad Gateway"), "HTTP 502"),
    ],
    ids=["another storefront", "an ingress"],
)
def test_an_address_another_answers_at_is_named(selling_one, answer, detail):
    selling_one.clients["storefront_client"] = _answering(answer)

    problem = _only(selling_one.check())

    assert f"{STOREFRONT} answered, but not provably as this seller's storefront" in problem
    assert detail in problem
    assert "not confirmed" not in problem


def test_a_storefront_that_refuses_or_gives_no_status_is_not_taken_for_another(selling_one):
    signer = create_signer("ed25519", seeds(selling_one.directory)[2])
    for status, body, expected in (
        (403, {"detail": "not an administrator"}, "which refused the read"),
        (503, {"code": "admission_unavailable"}, 'which could not give its status: {"code": "admission_unavailable"}'),
    ):
        selling_one.clients["storefront_client"] = _answering(
            lambda request, status=status, body=body: signed_answer(request, body, signer=signer, status=status)
        )

        problem = _only(selling_one.check())

        assert "reached this seller's storefront" in problem and expected in problem


def test_an_address_that_does_not_answer_is_unconfirmed_and_the_registry_still_read(selling_two):
    selling_two.stack.status = REFUSED
    del selling_two.stack.listed[1]

    unconfirmed, unlisted = _problems(result := selling_two.check())

    assert f"{STOREFRONT} is not confirmed from this host" in unconfirmed and "Connection refused" in unconfirmed
    assert f"open {STOREFRONT}/api/v1/listings?status=open from another network" in unconfirmed
    assert unlisted.startswith(f'model "{OTHER}": the registry at {REGISTRY} holds no open listing for it')
    assert "ran on this host" in result.stdout


@pytest.mark.parametrize("error", [httpx.InvalidURL("no host"), UnicodeError("label too long")], ids=["URL", "name"])
def test_an_address_no_request_can_be_sent_to_is_unconfirmed(selling_one, error):
    selling_one.stack.status = selling_one.stack.meter = error

    storefront, meter = _problems(selling_one.check())

    assert all("not confirmed from this host" in problem and str(error) in problem for problem in (storefront, meter))


def test_a_failure_with_no_text_is_named_by_its_kind(selling_one):
    selling_one.stack.status = httpx.ReadTimeout("")

    assert "ReadTimeout" in _only(selling_one.check())


def test_a_mechanism_that_is_not_ready_is_named_with_what_blocks_it(selling_one):
    unconfigured = {"mechanism": "other.v1", "configured": False, "enabled": False, "ready": False, "blockers": []}
    selling_one.stack.status["settlement"] = [mechanism("the chain does not answer", "the wallet has no gas"), unconfigured]

    assert _only(selling_one.check()) == (
        "storefront: its settlement mechanism alkahest.v1 is not ready: the chain does not answer; the wallet has no gas"
    )


def test_a_degraded_status_names_each_failing_check_and_no_other(selling_one):
    selling_one.stack.status["status"] = "degraded"
    selling_one.stack.status["checks"] |= {"credits_service": "unreachable", "registry": "http_503", "database": "error: locked"}
    selling_one.stack.status["checks"] |= {"api": "", "alkahest": "unknown: no answer"}

    assert _problems(selling_one.check()) == [
        "storefront: its api check fails: it states nothing",
        "storefront: its database check fails: error: locked",
        "storefront: its registry check fails: http_503",
        "storefront: its credits_service check fails: unreachable",
        "storefront: its alkahest check fails: unknown: no answer",
    ]


def test_a_degraded_status_naming_nothing_is_still_a_problem(selling_one):
    selling_one.stack.status["status"] = "degraded"

    assert "its status is degraded, and names no failing check" in _only(selling_one.check())


def test_a_paused_storefront_or_listing_is_not_selling(selling_one):
    selling_one.stack.status["paused"] = True
    selling_one.stack.held[0]["paused"] = True
    selling_one.stack.listed.clear()

    storefront, listing = _problems(selling_one.check())

    assert "storefront: is paused" in storefront
    assert f'model "{NAME}": its listing is paused at the storefront' in listing


def test_a_paused_listing_beside_an_open_one_is_no_problem(selling_one):
    paused = {**selling_one.stack.held[0], "listing_id": "listing-paused", "paused": True}
    selling_one.stack.held.append(paused)

    assert selling_one.check().exit_code == 0


# --- the listings ------------------------------------------------------------------------


ROUTE = {"pool_id": "pool", "resource_id": NAME}


@pytest.mark.parametrize(
    ("derivation", "reason"),
    [
        (_derived(refusals=[{**ROUTE, "reason": "pool_unavailable", "error": "the pool is disabled"}]), "pool_unavailable: the pool is disabled"),
        (_derived(holds=[{"reason": "site_projection_unknown", "error": "projection_unread"}]), "site_projection_unknown: projection_unread"),
        (_derived(reports=[{**ROUTE, "reason": "publication_view_unbuildable", "problems": ["no model_id", "no kind"]}]), "publication_view_unbuildable: no model_id: no kind"),
        (_derived(reports=[{"service_identity": NAME, "reason": "offer_unreadable", "error": "no price"}]), "offer_unreadable: no price"),
        (_derived(reports=[{"reason": "offer_unreadable", "error": "entry 2"}]), "offer_unreadable: entry 2"),
    ],
    ids=["its route", "the whole site", "its route's view", "its offer", "an offer naming no model"],
)
def test_a_model_the_storefront_does_not_list_is_named_with_its_reason(selling_one, derivation, reason):
    selling_one.stack.held.clear()
    selling_one.stack.listed.clear()
    selling_one.stack.status["publication_derivation"] = derivation

    assert _only(selling_one.check()) == f'model "{NAME}": {NOT_LISTED}: {reason}'


def test_a_route_named_apart_from_its_model_is_known_for_it(tmp_path, monkeypatch):
    document = replaced(DOCUMENT, (f'"{NAME}"', '"org/model"'))
    selling = Seller(tmp_path / "seller", monkeypatch, document)
    selling.stack.held.clear()
    refusal = {"pool_id": "pool", "resource_id": "org-model", "reason": "pool_unavailable"}
    selling.stack.status["publication_derivation"] = _derived(refusals=[refusal])

    assert _only(selling.check()) == f'model "org/model": {NOT_LISTED}: pool_unavailable'


@pytest.mark.parametrize(
    "derivation",
    [
        None,
        {},
        _derived(
            refusals=[{"pool_id": "pool", "resource_id": OTHER, "reason": "pool_unavailable"}],
            reports=[
                {"service_identity": OTHER, "reason": "offer_unreadable"},
                {"listing_id": "listing-earlier", "reason": "no_successor"},
            ],
        ),
    ],
    ids=["no derivation", "no site yet", "reasons for others"],
)
def test_a_model_with_no_reason_stated_is_given_none_that_is_not_its_own(selling_one, derivation):
    selling_one.stack.held.clear()
    selling_one.stack.status["publication_derivation"] = derivation

    problem = _only(selling_one.check())

    assert f'model "{NAME}": {NOT_LISTED} and states no reason' in problem
    for cause in ("sales limit may be sold out", "closed by hand", "route not read yet", "last rendered"):
        assert cause in problem


def test_a_listing_the_registry_did_not_take_is_named_with_where_to_look(selling_two):
    del selling_two.stack.listed[0]

    problem = _only(selling_two.check())

    assert problem.startswith(f'model "{NAME}": the storefront holds its listing open (listing-{NAME})')
    assert f"the registry at {REGISTRY} has not taken it" in problem
    assert "secrets/storefront.secrets.toml" in problem and "[registry]" in problem


def test_an_earlier_listing_left_at_the_registry_does_not_stand_in_for_the_current_one(selling_one):
    earlier = at_registry("listing-earlier", card(selling_one.models[NAME]), selling_one.identity)
    selling_one.stack.listed = [earlier]

    assert "has not taken it" in _only(selling_one.check())


def test_a_listing_on_a_later_page_is_found_at_both(selling_one):
    stack, identity = selling_one.stack, selling_one.identity
    other = {**card(selling_one.models[NAME]), "served_model_name": OTHER}
    stack.held[:0] = [{"listing_id": f"other-{n}", "status": "open", "listing_resource": other} for n in range(200)]
    stack.listed[:0] = [at_registry(f"other-{n}", other, identity) for n in range(200)]

    assert selling_one.check().exit_code == 0

    stack.status = REFUSED
    assert "not confirmed" in _only(selling_one.check())


def test_only_this_sellers_open_listing_counts_where_the_storefront_is_unread(selling_one):
    model = card(selling_one.models[NAME])
    selling_one.stack.status = REFUSED
    selling_one.stack.listed = [
        at_registry("listing-closed", model, selling_one.identity, status="closed"),
        at_registry("listing-of-another", model, development_signer(index=7).identity),
    ]

    _, unlisted = _problems(selling_one.check())

    assert f'model "{NAME}": the registry at {REGISTRY} holds no open listing for it' in unlisted


@pytest.mark.parametrize(
    ("page", "message"),
    [(REFUSED, "Connection refused"), (httpx.Response(404, text="<html>"), "could not be read"), (httpx.Response(200, json=[]), "something other than listings")],
    ids=["unanswered", "refused", "another page"],
)
def test_listings_the_storefront_does_not_give_leave_the_registrys_to_be_judged_by_model(selling_one, page, message):
    signer = create_signer("ed25519", seeds(selling_one.directory)[2])

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/status"):
            return signed_answer(request, healthy(), signer=signer)
        if isinstance(page, Exception):
            raise page
        return page

    selling_one.clients["storefront_client"] = _answering(answer)

    problem = _only(selling_one.check())

    assert f"{STOREFRONT}/api/v1/listings?status=open" in problem and message in problem


# --- the registry ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (REFUSED, "could not be read: [Errno 61] Connection refused"),
        (httpx.InvalidURL("no host"), "could not be read: no host"),
        (UnicodeError("label too long"), "can be sent no request; check that address"),
        (RegistryClientError("GET", REGISTRY, 403, "token required"), "refused the read, HTTP 403: token required"),
    ],
    ids=["unreachable", "no URL", "no name", "refused"],
)
def test_an_unread_registry_is_one_problem_whatever_is_listed(selling_two, error, message):
    selling_two.stack.listed = error

    problem = _only(selling_two.check())

    assert problem.startswith(f"[registry].url: {REGISTRY} ") and message in problem


@pytest.mark.parametrize(
    ("signed_by", "message"),
    [(7, "gave no answer that can be trusted: invalid registry response: wrong_principal"), (None, "gave listings that cannot be read")],
    ids=["another key", "a listing of no publisher"],
)
def test_the_registrys_answer_is_held_to_its_pin_and_its_form(selling_one, signed_by, message):
    signer = development_authority() if signed_by is None else development_signer(index=signed_by)
    sent = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request.headers["Authorization"])
        return signed_answer(request, {"items": [{"id": "listing"}]}, signer=signer)

    selling_one.clients["registry_client"] = _registry_answering(answer)

    assert message in _only(selling_one.check())
    assert sent == [f"Bearer {REGISTRY_TOKEN}"]


# --- the meter ---------------------------------------------------------------------------


def test_a_model_the_meter_does_not_serve_is_named(selling_two):
    selling_two.stack.served.remove(OTHER)

    assert f'model "{OTHER}": the meter at {METER} does not serve it' in _only(selling_two.check())


def test_a_meter_that_does_not_answer_is_unconfirmed(selling_one):
    selling_one.stack.meter = REFUSED

    problem = _only(selling_one.check())

    assert f"[meter].public_url: {METER} is not confirmed from this host" in problem
    assert f"open {METER}/models from another network" in problem


def test_a_meter_that_is_not_ready_is_said_to_be_with_its_reason(selling_one):
    reason = "the routes have not been read yet"
    selling_one.stack.meter = httpx.Response(503, json={"status": "not_ready", "reason": reason})

    assert _only(selling_one.check()) == f"[meter].public_url: the meter answers there, and is not ready: {reason}"


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(502, text="Bad Gateway"),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json=["qwen"]),
        httpx.Response(404, json={"error": "no such route"}),
    ],
    ids=["an ingress", "a page", "another list", "another service"],
)
def test_an_answer_that_is_no_model_list_is_not_a_meters(selling_one, answer):
    selling_one.stack.meter = answer

    problem = _only(selling_one.check())

    assert "answered by something other than a meter" in problem and f"HTTP {answer.status_code}" in problem


# --- every problem, and nothing but problems ---------------------------------------------


def test_every_problem_is_reported_together(selling_two):
    stack = selling_two.stack
    stack.addresses["api.seller.example"] = (PRIVATE,)
    stack.status |= {"status": "degraded", "settlement": [mechanism("no gas")]}
    stack.status["checks"]["credits_service"] = "timeout"
    del stack.held[0], stack.listed[:]
    stack.served.clear()

    found = _problems(selling_two.check())

    assert [problem.partition(": ")[0] for problem in found] == [
        "[meter].public_url",
        "storefront",
        "storefront",
        f'model "{NAME}"',
        f'model "{OTHER}"',
        f'model "{NAME}"',
        f'model "{OTHER}"',
    ]


def test_a_withdrawn_model_nothing_offers_is_never_reported(tmp_path, monkeypatch):
    document = DOCUMENT + named(OTHER) + WITHDRAWN
    selling = Seller(tmp_path / "seller", monkeypatch, document)
    assert [row["listing_id"] for row in selling.stack.held] == [f"listing-{NAME}"]

    passed = selling.check()
    selling.stack.status = selling.stack.meter = REFUSED
    selling.stack.listed.clear()
    failed = selling.check()

    assert passed.exit_code == 0, passed.output
    assert failed.exit_code == 1
    assert OTHER not in passed.output + failed.output


def test_a_stack_with_every_model_withdrawn_is_said_to_list_and_serve_none(tmp_path, monkeypatch):
    result = Seller(tmp_path / "seller", monkeypatch, DOCUMENT + WITHDRAWN).check()

    assert result.exit_code == 0
    assert f"none is listed at {REGISTRY} or served by the meter" in result.stdout and "Listed" not in result.stdout


@pytest.fixture
def withdrawn_and_selling(tmp_path, monkeypatch) -> Seller:
    """A stack still selling the one model its document, as rendered, withdraws."""
    made = Seller(tmp_path / "seller", monkeypatch, DOCUMENT + WITHDRAWN)
    stack = selling(tuple(made.models.values()), made.identity)
    made.stack.held, made.stack.listed, made.stack.served = stack.held, stack.listed, stack.served
    return made


def test_a_withdrawn_model_still_on_sale_is_reported_wherever_it_is_offered(withdrawn_and_selling):
    result = withdrawn_and_selling.check()

    listing, meter = _problems(result)
    assert listing.startswith(f'model "{NAME}": the document withdraws it, and the storefront still holds')
    assert f"(listing-{NAME}), which the registry at {REGISTRY} lists;" in listing
    assert "docker compose up -d --wait" in listing
    assert meter.startswith(f'model "{NAME}": the document withdraws it, and the meter at {METER} still serves it')
    assert "Every model is withdrawn" not in result.output


@pytest.mark.parametrize("unread", [False, True], ids=["closed at the storefront", "storefront unread"])
def test_a_withdrawn_model_only_the_registry_still_lists_is_reported_as_the_registrys(withdrawn_and_selling, unread):
    stack = withdrawn_and_selling.stack
    stack.held.clear()
    stack.served.clear()
    if unread:
        stack.status = REFUSED

    *rest, problem = _problems(withdrawn_and_selling.check())

    assert len(rest) == unread
    assert problem.startswith(f'model "{NAME}": the document withdraws it, and the registry at {REGISTRY} still lists it')


# --- what was changed and not rendered ---------------------------------------------------


@pytest.mark.parametrize(
    ("change", "files"),
    [
        (('completion = "0.40"', 'completion = "4.00"'), "config/inference-storefront/storefront.json, .env"),
        (('"5000"', '"1"'), "config/inference-service/route-definitions.yaml, .env"),
    ],
    ids=["price", "sales limit"],
)
def test_a_term_changed_and_not_rendered_is_reported_naming_the_files_it_changes(selling_one, change, files):
    directory = selling_one.directory
    directory.document.write_text(replaced(DOCUMENT, change))
    before = {path: path.read_bytes() for path in directory.rendered}

    problem = _only(selling_one.check())

    assert problem.startswith(f"{files}: not what `arkhai-inference render` writes now")
    assert "docker compose up -d --wait" in problem
    assert {path: path.read_bytes() for path in directory.rendered} == before


def test_a_secret_changed_and_not_rendered_is_reported_and_not_shown(selling_one):
    state_overlay(selling_one.directory, "0x" + "cd" * 32)

    problem = _only(selling_one.check())

    assert problem.startswith(".env: not what") and "cdcd" not in problem


def test_a_rendered_file_that_cannot_be_read_is_reported_beside_what_the_stack_does(selling_one, monkeypatch):
    read_bytes = Path.read_bytes

    def closed(path: Path) -> bytes:
        if path.name == "compose.yml" and not path.is_absolute():
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", closed)
    selling_one.stack.served.clear()

    unread, unserved = _problems(selling_one.check())

    assert unread == "compose.yml: could not be read: Permission denied"
    assert unserved.startswith(f'model "{NAME}": the meter')


def test_what_a_render_would_refuse_is_reported_beside_what_the_stack_does(selling_two):
    selling_two.directory.document.write_text(DOCUMENT)
    selling_two.stack.served.clear()

    dropped, unserved = _problems(selling_two.check())

    assert dropped.startswith(f'[[models]] "{OTHER}": was rendered before')
    assert unserved.startswith(f'model "{NAME}": the meter')


@pytest.mark.parametrize(
    "listed",
    [
        None,
        # What the HTTP library says of a token it cannot put in a header.
        httpx.LocalProtocolError(f"Illegal header value b'Bearer {REGISTRY_TOKEN}\\n'"),
        RegistryClientError("GET", REGISTRY, 401, "token refused"),
    ],
    ids=["selling", "a token no header holds", "a token refused"],
)
def test_no_secret_is_in_any_output(selling_one, listed):
    if listed is not None:
        selling_one.stack.listed = listed
        selling_one.stack.status = StorefrontClientError("refused", status_code=403, body={"detail": "refused"})

    output = selling_one.check().output

    if isinstance(listed, httpx.LocalProtocolError):
        assert "and the write token in" in output
    for secret in (*seeds(selling_one.directory), WALLET_KEY, WALLET_KEY.removeprefix("0x"), REGISTRY_TOKEN):
        assert secret not in output


def test_a_token_outside_ascii_is_named_and_not_shown(selling_one):
    directory = selling_one.directory
    directory.overlay.write_text(directory.overlay.read_text().replace(REGISTRY_TOKEN, f"{REGISTRY_TOKEN}é"), encoding="utf-8")
    selling_one.render()
    selling_one.clients["registry_client"] = _registry_answering(_unread)

    problem = _only(selling_one.check())

    assert "check that address, and the write token" in problem and REGISTRY_TOKEN not in problem


FORGED = "x\nListed at forged\x07"


@pytest.mark.parametrize(
    "state",
    [
        lambda stack: stack.status.update(status=FORGED),
        lambda stack: stack.status.update(status="degraded", checks={FORGED: "timeout"}),
        lambda stack: stack.status.update(settlement=[mechanism("blocked")]) or stack.status["settlement"][0]["blockers"][0].update(message=FORGED),
        lambda stack: stack.held[0].update(listing_id=FORGED),
        lambda stack: setattr(stack, "meter", httpx.Response(503, json={"status": "not_ready", "reason": FORGED})),
    ],
    ids=["status", "check name", "blocker", "listing", "meter's reason"],
)
def test_no_single_text_of_another_party_draws_a_line(selling_one, state):
    state(selling_one.stack)

    problem = _only(selling_one.check())

    assert "Listed at forged" in problem and "\x07" not in problem


def test_another_partys_text_cannot_draw_a_line_of_its_own(selling_one):
    forged = FORGED
    selling_one.stack.status |= {"status": "degraded", "settlement": [{**mechanism(), "ready": False, "mechanism": forged}]}
    selling_one.stack.status["checks"] |= {"api": f"error: {forged}"}
    selling_one.stack.status["publication_derivation"] = _derived(holds=[{"reason": forged}])
    selling_one.stack.held.clear()
    selling_one.stack.listed = RegistryClientError("GET", REGISTRY, 500, forged)

    result = selling_one.check()

    assert len(_problems(result)) == 4
    assert "\x07" not in result.output
