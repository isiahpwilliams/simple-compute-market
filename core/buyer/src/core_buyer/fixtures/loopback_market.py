"""One registry and one storefront on loopback HTTP, for a buyer's command run whole.

A buyer plugin's command reads its registry and storefront addresses from its
configuration, so a test that serves both drives the command through its real
clients, with nothing inside it replaced.

One server is both: an ``/api/v1/`` path is the storefront's, which says what the test
gives it as ``storefront``, and every other the registry's, which serves one listing by
its id; :func:`countering_storefront` gives the storefront most need.

Each request is recorded, then admitted on what the services' shared admission checks:
the signature, the operation and resource the route binds, the audience, the instant
and the role, each refused with that admission's status over the request it answers.
It stands in for no more of it. A refusal's body says less, whatever is wrong with a
signature or its protocol is one 401, a path served under another method is a 404, a
repeated request is answered afresh, and any buyer is trusted.
"""

from __future__ import annotations

import io
import json
import logging
import threading
import traceback
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import injected_time
import typer
from market_identity import (
    Identity,
    RequestBinding,
    Signer,
    TrustedIdentitySet,
    sign_market_response,
    stated_request_binding,
    verify_market_request,
)
from market_identity.wire import RefusalCode
from typer.testing import CliRunner

from core_buyer.profile_conformance import PluginRun, PreparedProfiles

#: The operation and resource a storefront's route binds, and its answer; ``None``
#: for a route it does not serve.
StorefrontAnswer = tuple[str, str, dict[str, Any]] | None
Storefront = Callable[[str, str, Any], StorefrontAnswer]

REGISTRY_AUTHORITY = "loopback-registry"
MAX_SKEW_SECONDS = 300
NEGOTIATION_ID = "negotiation-0001"


def countering_storefront(seller: Signer) -> Storefront:
    """A storefront that counters an opening with the buyer's own terms, and then serves nothing.

    The buyer's run is left with a negotiation open and its next round unanswered,
    which is what a buyer interrupted mid-negotiation resumes.
    """

    def answer(method: str, path: str, body: Any) -> StorefrontAnswer:
        if (method, path) != ("POST", "/api/v1/negotiate/new"):
            return None
        # A seller returns what it would settle by: the selection, or where the
        # opening carried none, the escrow it proposed.
        selection = body["proposal"].get("settlement_selection")
        terms = {"accepted_escrow_proposal": body["proposal"]} if selection is None else {"settlement_selection": selection}
        return "negotiate_new", body["listing_id"], {
            "negotiation_id": NEGOTIATION_ID,
            "action": "counter",
            "proposal": body["proposal"],
            "accepted_provision_terms": body["provision_terms"],
            "buyer_principal": body["buyer_principal"],
            "seller_principal": seller.identity.model_dump(mode="json"),
            **terms,
        }

    return answer


class LoopbackMarket:
    """The registry and the storefront, and the requests that reached them."""

    def __init__(
        self, *, registry: Signer, seller: Signer, listing: Mapping[str, Any], storefront: Storefront,
    ) -> None:
        self._registry = registry
        self._seller = seller
        self._storefront = storefront
        self._listing = dict(listing)
        self.url = ""
        #: Each request that arrived, in order: its method, its path, and whom it was
        #: signed as, ``None`` where its signature did not verify.
        self.requests: list[tuple[str, str, Identity | None]] = []

    @property
    def listing(self) -> dict[str, Any]:
        """The listing as the registry serves it, published by the storefront's seller."""

        return {
            **self._listing,
            "publisher_id": 1,
            "publisher_principals": TrustedIdentitySet(identities=(self._seller.identity,)).model_dump(mode="json"),
            "storefront_url": self.url,
        }

    def registry_toml(self) -> str:
        """The buyer configuration's tables pinning this registry."""

        identity = self._registry.identity
        return (
            f'[registry]\nurls = ["{self.url}"]\n\n'
            f'[registry.authorities."{self.url}"]\nauthority = "{REGISTRY_AUTHORITY}"\n'
            f'identities = [{{ scheme = "{identity.scheme.value}", identifier = "{identity.identifier}" }}]\n'
        )

    @staticmethod
    def _is_storefronts(path: str) -> bool:
        return path.startswith("/api/v1/")

    @property
    def reached_seller(self) -> bool:
        """Whether any request recorded was for the storefront."""

        return any(self._is_storefronts(path) for _, path, _ in self.requests)

    def answer(
        self, method: str, target: str, headers: Mapping[str, str], raw: bytes,
    ) -> tuple[int, dict[str, str], bytes]:
        path, _, query = target.partition("?")
        verification = verify_market_request(
            method=method, headers=headers, body=raw, query=f"?{query}" if query else "",
        )
        verified = verification.request if verification.verified else None
        self.requests.append((method, path, None if verified is None else verified.principal))
        storefronts = self._is_storefronts(path)
        signer = self._seller if storefronts else self._registry
        if verified is None:
            stated = stated_request_binding(method=method, headers=headers)
            return self._signed(signer, stated, 401, {"detail": "Invalid request proof"})
        binding = verified.binding
        route: StorefrontAnswer
        if storefronts:
            route = self._storefront(method, path, json.loads(raw) if raw else None)
        elif (method, path) == ("GET", f"/listings/{self._listing['listing_id']}"):
            route = ("listing.get", str(self._listing["listing_id"]), self.listing)
        else:
            route = None
        if route is None:
            return self._signed(signer, binding, 404, {
                "code": RefusalCode.OPERATION_NOT_SERVED.value, "operation": verified.operation,
            })
        operation, resource, payload = route
        if (verified.operation, verified.resource) != (operation, resource):
            return self._signed(signer, binding, 400, {"code": RefusalCode.OPERATION_MISMATCH.value})
        if not verified.addressed_to(signer.identity):
            return self._signed(signer, binding, 421, {"code": RefusalCode.AUDIENCE_MISMATCH.value})
        if not verified.fresh(now=injected_time.now(), max_skew=MAX_SKEW_SECONDS):
            return self._signed(signer, binding, 401, {"detail": "Request timestamp is outside the allowed skew"})
        if verified.role != "buyer":
            return self._signed(signer, binding, 403, {"detail": "Marketplace role is not authorized"})
        return self._signed(signer, binding, 200, payload)

    @staticmethod
    def _signed(
        signer: Signer, binding: RequestBinding | None, status: int, payload: Mapping[str, Any],
    ) -> tuple[int, dict[str, str], bytes]:
        """``payload`` signed for the request ``binding`` names, unsigned where it named none."""

        body = json.dumps(payload).encode("utf-8")
        if binding is None:
            return status, {}, body
        signed = sign_market_response(
            signer=signer, status=status, body=body, request=binding, created=injected_time.now(),
        )
        return status, dict(signed.headers), body


@contextmanager
def serving(market: LoopbackMarket) -> Iterator[LoopbackMarket]:
    """``market`` served until the block ends, its ``url`` set."""

    class Handler(BaseHTTPRequestHandler):
        def _answer(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            status, headers, body = market.answer(
                self.command, self.path, dict(self.headers), self.rfile.read(length) if length else b"",
            )
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _answer

        def log_message(self, *_args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    market.url = f"http://127.0.0.1:{server.server_address[1]}"
    # shutdown() returns only at serve_forever's next poll, which nothing can wake,
    # so the poll is short rather than the library's half second.
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
    thread.start()
    try:
        yield market
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def configure(prepared: PreparedProfiles, text: str) -> None:
    """Keep ``text`` as the buyer's ``buyer.toml``, unless an earlier command found one there."""

    path = Path(prepared.environ["XDG_CONFIG_HOME"]) / "arkhai" / "buyer.toml"
    if not path.exists():
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")


def run_command(
    app: typer.Typer, arguments: Sequence[str], *, market: LoopbackMarket, prepared: PreparedProfiles,
) -> PluginRun:
    """One command of ``app`` run as ``prepared``'s buyer in ``market``, for a profile case's hook."""

    market.requests.clear()
    logged = io.StringIO()
    # A terminal shows what a command logs, which a test runner's own handlers keep
    # from its output.
    handler = logging.StreamHandler(logged)
    logging.getLogger().addHandler(handler)
    try:
        result = CliRunner().invoke(
            app, list(arguments), env={**prepared.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        )
    finally:
        logging.getLogger().removeHandler(handler)
    # An exception the command did not handle is an error the buyer's terminal shows.
    unhandled = None if isinstance(result.exception, SystemExit) else result.exception
    return PluginRun(
        signed_as=tuple(signer for _, _, signer in market.requests),
        reached_seller=market.reached_seller,
        exit_code=result.exit_code,
        shown=result.output + logged.getvalue()
        + ("" if unhandled is None else "".join(traceback.format_exception(unhandled))),
    )
