"""What a seller's running stack looks like from the seller's own host.

Every read runs whatever another found, so the seller learns everything that is
wrong at once. Nothing here shows that another network reaches the stack: a
host can only say what it saw itself.
"""

from __future__ import annotations

import ipaddress
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
from market_identity import TrustedIdentitySet
from registry_client import RegistryClientError, SyncRegistryClient
from storefront_client import StorefrontClientError, SyncStorefrontClient
from storefront_client.models import HealthResponse, ListingSummary

from arkhai_inference_seller.document import Model, Problem, SellerDocument
from arkhai_inference_seller.keys import StorefrontCredentials
from arkhai_inference_seller.shown import printable

#: Long enough for a status read that waits on the storefront's own probes.
TIMEOUT_SECONDS = 15.0
#: The most listings the storefront and the registry each answer at once.
PAGE_SIZE = 200

_STOREFRONT = "[storefront].public_url"
_METER = "[meter].public_url"
_REGISTRY = "[registry].url"

_APPLY = "`arkhai-inference render`, then `docker compose up -d --wait`, applies the document as it stands"

# No answer came, or the address names no host a request can be sent to.
_UNANSWERED = (httpx.HTTPError, httpx.InvalidURL, UnicodeError)
# An answer that is not in the form the client reads.
_MALFORMED = (ValueError, LookupError, TypeError, AttributeError)
# What a storefront's check states where what it probes did not answer well.
_FAILURES = frozenset({"", "unreachable", "timeout"})
_FAILURE_PREFIXES = ("http_", "error:", "unknown:")


@dataclass(frozen=True)
class Reads:
    """Everything the check reaches outside this process."""

    storefront: Callable[..., SyncStorefrontClient]
    registry: Callable[..., SyncRegistryClient]
    addresses: Callable[[str], Iterable[str]]
    get: Callable[[str], httpx.Response]


def listings_page(document: SellerDocument) -> str:
    """The public page that shows what is on sale, which any browser can open."""
    return f"{document.storefront.public_url.rstrip('/')}/api/v1/listings?status=open"


def _models_page(document: SellerDocument) -> str:
    return f"{document.meter.public_url}/models"


def check_stack(
    document: SellerDocument, credentials: StorefrontCredentials, reads: Reads, *, allow_private_addresses: bool
) -> tuple[Problem, ...]:
    """Every problem seen with the running stack ``document`` describes."""
    problems: list[Problem] = []
    _check_names(document, reads, allow_private_addresses, problems)
    status = _storefront_status(document, credentials, reads, problems)
    # The listings are unsigned, so they are this storefront's only where its
    # signed status came from the same address.
    held = None if status is None else _storefront_listings(document, credentials, reads, problems)
    listed = _registry_listings(document, credentials, reads, problems)
    for model in document.models:
        wrong = (
            _unlisted(model, document, status, held, listed)
            if model.sale.enabled
            else _still_listed(model, document, held, listed)
        )
        if wrong is not None:
            problems.append(Problem(_named(model), wrong))
    _check_meter(document, reads, problems)
    return tuple(problems)


def _check_names(
    document: SellerDocument, reads: Reads, allow_private_addresses: bool, problems: list[Problem]
) -> None:
    """A problem for each public name that does not resolve, or resolves where only this network reaches."""
    hosts: dict[str, list[str]] = {}
    for subject, url in ((_STOREFRONT, document.storefront.public_url), (_METER, document.meter.public_url)):
        hosts.setdefault(urlsplit(url).hostname or "", []).append(subject)
    for host, subjects in hosts.items():
        subject = " and ".join(subjects)
        try:
            addresses = tuple(reads.addresses(host))
        except (OSError, UnicodeError) as exc:
            problems.append(Problem(subject, f"{host} does not resolve on this host: {_detail(exc)}"))
            continue
        # Not only the private ranges: an address shared by a carrier's
        # customers is no more reachable than one of the seller's own network.
        private = [address for address in addresses if not ipaddress.ip_address(address).is_global]
        if private and not allow_private_addresses:
            problems.append(
                Problem(
                    subject,
                    f"{host} resolves to {', '.join(private)}, a private address, which no buyer on another network "
                    "can reach; --allow-private-addresses accepts it, for a stack on a private network",
                )
            )


def _storefront_client(
    document: SellerDocument, credentials: StorefrontCredentials, reads: Reads
) -> SyncStorefrontClient:
    signer = credentials.signer
    return reads.storefront(
        document.storefront.public_url,
        signer,
        caller_role="admin",
        expected_publishers=TrustedIdentitySet(identities=(signer.identity,)),
        timeout=TIMEOUT_SECONDS,
    )


def _storefront_status(
    document: SellerDocument, credentials: StorefrontCredentials, reads: Reads, problems: list[Problem]
) -> HealthResponse | None:
    """The status this seller's storefront signed, or None beside the problem that kept it from being read."""
    url = document.storefront.public_url
    try:
        with _storefront_client(document, credentials, reads) as client:
            status = client.get_system_status()
    except _UNANSWERED as exc:
        problems.append(_unconfirmed(_STOREFRONT, url, listings_page(document), exc))
        return None
    except StorefrontClientError as exc:
        # Only a refusal whose signature verified carries a body.
        message = (
            f"{url} answered, but not provably as this seller's storefront: {_detail(exc)}. Another host may have the "
            "address, an ingress may answer there with the storefront stopped behind it, or this host's clock may be wrong"
            if exc.body is None
            else f"{url} reached this seller's storefront, which refused the read: {_detail(exc)}"
        )
        problems.append(Problem(_STOREFRONT, message))
        return None
    if not status.checks:
        # A storefront that cannot admit a request signs an answer that is no
        # status, which the client reads as one stating nothing.
        stated = printable(json.dumps(status.extra))
        problems.append(
            Problem(_STOREFRONT, f"{url} reached this seller's storefront, which could not give its status: {stated}")
        )
        return None
    _check_status(status, problems)
    return status


def _check_status(status: HealthResponse, problems: list[Problem]) -> None:
    if status.status != "ok":
        failing = {
            name: value
            for name, value in status.checks.items()
            if value in _FAILURES or value.startswith(_FAILURE_PREFIXES)
        }
        problems += [
            Problem("storefront", f"its {printable(name)} check fails: {printable(value) or 'it states nothing'}")
            for name, value in failing.items()
        ]
        if not failing:
            problems.append(Problem("storefront", f"its status is {printable(status.status)}, and names no failing check"))
    if status.paused:
        problems.append(Problem("storefront", "is paused, so it sells nothing until it is resumed"))
    for mechanism in status.settlement or ():
        # One this storefront was never given is not one that should be ready.
        if mechanism["ready"] or not mechanism["configured"]:
            continue
        blockers = "; ".join(printable(blocker["message"]) for blocker in mechanism["blockers"])
        problems.append(
            Problem("storefront", f"its settlement mechanism {printable(mechanism['mechanism'])} is not ready: {blockers}")
        )


def _storefront_listings(
    document: SellerDocument, credentials: StorefrontCredentials, reads: Reads, problems: list[Problem]
) -> list[ListingSummary] | None:
    try:
        with _storefront_client(document, credentials, reads) as client:
            return _every_page(lambda offset: client.list_listings(status="open", limit=PAGE_SIZE, offset=offset).listings)
    except (StorefrontClientError, httpx.HTTPError) as exc:
        problems.append(Problem(_STOREFRONT, f"{listings_page(document)} could not be read: {_detail(exc)}"))
    except _MALFORMED:
        problems.append(Problem(_STOREFRONT, f"{listings_page(document)} answered with something other than listings"))
    return None


@dataclass(frozen=True)
class _Listed:
    """What the registry lists open for this seller: each listing's id, and the model each card names."""

    ids: frozenset[str]
    models: frozenset[str]


def _registry_listings(
    document: SellerDocument, credentials: StorefrontCredentials, reads: Reads, problems: list[Problem]
) -> _Listed | None:
    registry = document.registry
    try:
        with reads.registry(
            registry.url,
            signer=credentials.signer,
            caller_role="seller",
            expected_registries=registry.principals,
            registry_authority=registry.authority,
            timeout=TIMEOUT_SECONDS,
            api_key=credentials.registry_token,
        ) as client:
            listings = _every_page(
                lambda offset: client.list_listings(
                    status="open", publisher=credentials.signer.identity, limit=PAGE_SIZE, offset=offset
                ).listings
            )
    except (httpx.LocalProtocolError, UnicodeError):
        # The address or the token is one no request can carry, and the first
        # error's text can quote the header that holds the token.
        message = "can be sent no request; check that address, and the write token in secrets/storefront.secrets.toml"
    except RegistryClientError as exc:
        # The client gives an answer it cannot verify this status, whatever came.
        message = (
            f"gave no answer that can be trusted: {printable(exc.body)}"
            if exc.status_code == 502
            else f"refused the read, HTTP {exc.status_code}: {printable(exc.body)}"
        )
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        message = f"could not be read: {_detail(exc)}"
    except _MALFORMED:
        message = "gave listings that cannot be read"
    else:
        return _Listed(
            frozenset(str(listing.id) for listing in listings),
            frozenset(str(listing.listing_resource.get("served_model_name")) for listing in listings),
        )
    problems.append(
        Problem(_REGISTRY, f"{registry.url} {message}; so what buyers find there is unknown")
    )
    return None


def _every_page[T](page: Callable[[int], list[T]]) -> list[T]:
    """Every entry, read a page at a time until one is short."""
    found: list[T] = []
    while True:
        entries = page(len(found))
        found += entries
        if len(entries) < PAGE_SIZE:
            return found


def _unlisted(
    model: Model,
    document: SellerDocument,
    status: HealthResponse | None,
    held: list[ListingSummary] | None,
    listed: _Listed | None,
) -> str | None:
    """Why no buyer can buy ``model`` from the registry, or None where nothing read shows that.

    The storefront's own open listing is looked for by its id: a listing left
    at the registry from earlier names the same model, and sells nothing.
    """
    name, registry = model.served_model_name, document.registry.url
    if held is None:
        if listed is None or name in listed.models:
            return None
        return f"the registry at {registry} holds no open listing for it, and the storefront could not be read to say why"
    own = [listing for listing in held if listing.listing_resource.get("served_model_name") == name]
    if not own:
        reasons = _stated_reasons(model, status)
        return (
            f"the storefront holds no open listing for it: {reasons}"
            if reasons
            else "the storefront holds no open listing for it and states no reason. Its sales limit may be sold out, its "
            "listing closed by hand, its route not read yet, or the document changed since it was last rendered and brought up"
        )
    if all(listing.paused for listing in own):
        return "its listing is paused at the storefront, so no buyer can buy it until it is resumed"
    if listed is None or any(listing.listing_id in listed.ids for listing in own):
        return None
    identifiers = ", ".join(printable(listing.listing_id) for listing in own)
    return (
        f"the storefront holds its listing open ({identifiers}), and the registry at {registry} has not taken it. Where "
        "it still has not in a minute, check the registry's write token in secrets/storefront.secrets.toml and its pin "
        "in [registry]"
    )


def _still_listed(
    model: Model, document: SellerDocument, held: list[ListingSummary] | None, listed: _Listed | None
) -> str | None:
    """Where a buyer can still find ``model``, which the document withdraws, or None where nothing read shows that."""
    name = model.served_model_name
    own = [listing for listing in held or () if listing.listing_resource.get("served_model_name") == name]
    if own:
        identifiers = ", ".join(printable(listing.listing_id) for listing in own)
        where = "" if listed is None or name not in listed.models else f", which the registry at {document.registry.url} lists"
        return f"the document withdraws it, and the storefront still holds its listing open ({identifiers}){where}; {_APPLY}"
    if listed is None or name not in listed.models:
        return None
    return (
        f"the document withdraws it, and the registry at {document.registry.url} still lists it. Where it still does a "
        "minute after the change was applied, check the registry's write token in secrets/storefront.secrets.toml and its "
        "pin in [registry]"
    )


def _stated_reasons(model: Model, status: HealthResponse | None) -> str:
    """Why the storefront derived no listing for ``model``, as its status states it."""
    if status is None:
        return ""
    reasons: dict[str, None] = {}
    for site in (status.publication_derivation or {}).values():
        for entry in (*site["holds"], *site["refusals"], *site["reports"]):
            if _concerns(entry, model):
                problems = entry.get("problems") or ()
                details = [str(detail) for detail in (entry.get("error"), *problems) if detail]
                reasons[printable(": ".join([str(entry["reason"]), *details]))] = None
    return "; ".join(reasons)


def _concerns(entry: Mapping[str, Any], model: Model) -> bool:
    """Whether an entry is about ``model``: its route, its offer, or the whole site."""
    if "resource_id" in entry:
        return entry["resource_id"] == model.route_id
    if "service_identity" in entry:
        return entry["service_identity"] == model.served_model_name
    return "listing_id" not in entry


def _check_meter(document: SellerDocument, reads: Reads, problems: list[Problem]) -> None:
    page = _models_page(document)
    try:
        response = reads.get(page)
    except _UNANSWERED as exc:
        problems.append(_unconfirmed(_METER, document.meter.public_url, page, exc))
        return
    try:
        answer = response.json()
        # A meter answers every path so until it has read its routes.
        if answer.get("status") == "not_ready":
            problems.append(Problem(_METER, f"the meter answers there, and is not ready: {printable(str(answer['reason']))}"))
            return
        served = {entry["id"] for entry in answer["data"]}
    except _MALFORMED:
        problems.append(
            Problem(
                _METER,
                f"{page} was answered by something other than a meter, with HTTP {response.status_code}. Another host has "
                "the address, or an ingress answers there with the meter stopped behind it",
            )
        )
        return
    problems += [
        Problem(
            _named(model),
            f"the meter at {document.meter.public_url} does not serve it; {_APPLY}"
            if model.sale.enabled
            else f"the document withdraws it, and the meter at {document.meter.public_url} still serves it; {_APPLY}",
        )
        for model in document.models
        if model.sale.enabled != (model.served_model_name in served)
    ]


def _unconfirmed(subject: str, url: str, page: str, exc: Exception) -> Problem:
    """That an address could not be read here, which alone does not show it is wrong."""
    return Problem(
        subject,
        f"{url} is not confirmed from this host, which could not read it: {_detail(exc)}. Many routers do not carry a "
        f"connection back to their own public address, so open {page} from another network: your models listed there confirm it",
    )


def _named(model: Model) -> str:
    return f'model "{model.served_model_name}"'


def _detail(exc: Exception) -> str:
    """An error's text, or its kind where it has none, as a timeout may not."""
    return printable(str(exc)) or type(exc).__name__
