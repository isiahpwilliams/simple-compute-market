"""The stub's controls: a journal of the requests it received, and the rules a scenario programs.

They are the ``model-stub`` party's routes of the lane doubles' control contract
(``tools/lane-double-controls``), behind its bearer token. Every request under
``/v1/`` is journalled as it is received, whatever it is then answered, and
meets the first installed rule that matches it: a refusal answers it, and a hold
goes with it to the route that streams its reply.

The app runs on one event loop and nothing here awaits between reading and
writing its state, so that state needs no lock.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse
from lane_double_controls import routes as controls
from lane_double_controls.models import (
    ControlError,
    Journal,
    JournalEntry,
    Refusal,
    Rule,
    RuleList,
    RuleView,
)
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

from inference_model_stub.wire import error_body, json_body, whole_number

#: The paths a model server's API is served under, and so the journal's.
API_PREFIX = "/v1/"
#: Each completion path, and the name a rule's ``route`` matches.
ROUTES = {"/v1/chat/completions": "chat", "/v1/completions": "completions"}
STREAM_VALUES = frozenset({"true", "false"})


@dataclass
class _Entry:
    rule: Rule
    matched: int = 0
    installed: bool = True
    #: The release of each stream the rule holds.
    held: set[asyncio.Event] = field(default_factory=set)

    def view(self) -> RuleView:
        return RuleView(rule=self.rule, matched=self.matched, waiting=len(self.held))

    def release(self) -> None:
        for released in self.held:
            released.set()
        self.held.clear()


class Hold:
    """A hold rule as one matching stream meets it, after ``after_chunks`` of its chunks."""

    def __init__(self, entry: _Entry, after_chunks: int) -> None:
        self._entry = entry
        self.after_chunks = after_chunks

    @contextmanager
    def waiting(self) -> Iterator[asyncio.Event]:
        """Count the stream as waiting inside the block, and yield its release.

        The stream enters the block before it sends the last chunk it may, so a
        client that has read that chunk finds the stream waiting. Leaving the
        block, as a stream whose client left does, ends the wait. A rule deleted
        after the stream matched it holds nothing.
        """
        released = asyncio.Event()
        if self._entry.installed:
            self._entry.held.add(released)
        else:
            released.set()
        try:
            yield released
        finally:
            self._entry.held.discard(released)


class RuleBook:
    """The rules installed on the stub, in install order."""

    def __init__(self) -> None:
        self._entries: dict[str, _Entry] = {}

    def install(self, rule: Rule) -> RuleView:
        rule.check_supported("model-stub")
        # A value no request has would install a rule that never matches.
        for name, known in (("route", frozenset(ROUTES.values())), ("stream", STREAM_VALUES)):
            value = rule.match.get(name)
            if value is not None and value not in known:
                raise ControlError(422, "invalid_request",
                                   f"no request at the model stub has {name} {value!r}")
        if rule.rule_id in self._entries:
            raise ControlError(409, "rule_exists", f"rule {rule.rule_id} is installed")
        entry = self._entries[rule.rule_id] = _Entry(rule)
        return entry.view()

    def listing(self) -> RuleList:
        return RuleList(rules=[entry.view() for entry in self._entries.values()])

    def resume(self, rule_id: str) -> RuleView:
        """Release every stream the rule holds; holding none is no error."""
        entry = self._installed(rule_id)
        entry.release()
        return entry.view()

    def delete(self, rule_id: str) -> None:
        entry = self._installed(rule_id)
        del self._entries[rule_id]
        entry.installed = False
        entry.release()

    def meet(self, properties: dict[str, str]) -> Refusal | Hold | None:
        """What the first rule matching a request does to it, counted against that rule."""
        for entry in self._entries.values():
            if entry.rule.match.items() <= properties.items():
                entry.matched += 1
                if entry.rule.refusal is not None:
                    return entry.rule.refusal
                after_chunks = entry.rule.hold_stream_after_chunks
                assert after_chunks is not None  # The stub's rules take one of two actions.
                return Hold(entry, after_chunks)
        return None

    def _installed(self, rule_id: str) -> _Entry:
        entry = self._entries.get(rule_id)
        if entry is None:
            raise ControlError(404, "rule_not_found", f"no rule {rule_id} is installed")
        return entry


class RequestJournal:
    """Every request received, in order; it only grows."""

    def __init__(self) -> None:
        self._entries: list[JournalEntry] = []

    def record(self, path: str, body: Any, *, authorization: bool) -> None:
        self._entries.append(JournalEntry(
            seq=len(self._entries) + 1, path=path, body=body, authorization=authorization))

    def after(self, seq: int) -> Journal:
        return Journal(entries=self._entries[seq:], last=len(self._entries))


class Received:
    """Journals each API request and applies the rule it meets, around the stub's app."""

    def __init__(self, app: ASGIApp, *, journal: RequestJournal, rules: RuleBook) -> None:
        self._app = app
        self._journal = journal
        self._rules = rules

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(API_PREFIX):
            await self._app(scope, receive, send)
            return
        raw = await Request(scope, receive).body()
        body = json_body(raw)
        self._journal.record(scope["path"], body, authorization=any(
            name.lower() == b"authorization" for name, _ in scope["headers"]))
        met = self._rules.meet(_properties(scope["path"], body))
        if isinstance(met, Refusal):
            refused = JSONResponse(status_code=met.status, content=error_body(
                met.status, message="refused as programmed", code=met.code))
            await refused(scope, receive, send)
            return
        # The route that streams the reply reads the hold from its request's state.
        scope.setdefault("state", {})["hold"] = met
        unread = [{"type": "http.request", "body": raw, "more_body": False}]

        async def replay() -> Any:
            # The body is read already; what follows it, the client leaving, is not.
            return unread.pop() if unread else await receive()

        await self._app(scope, replay, send)


def _properties(path: str, body: Any) -> dict[str, str]:
    """The properties a rule may match of a request; one the request does not state is absent."""
    if path not in ROUTES:
        return {}
    stated = body if isinstance(body, dict) else {}
    properties = {"route": ROUTES[path], "stream": "true" if stated.get("stream") else "false"}
    if isinstance(stated.get("model"), str):
        properties["model"] = stated["model"]
    return properties


def serve_controls(app: FastAPI, token: str) -> None:
    """Serve the model stub's control routes on ``app``, admitting ``token`` alone."""
    journal = RequestJournal()
    rules = RuleBook()
    app.add_middleware(Received, journal=journal, rules=rules)

    @app.exception_handler(ControlError)
    async def control_error(_: Request, exc: ControlError) -> Response:
        return JSONResponse(exc.body(), status_code=exc.status)

    @app.exception_handler(StarletteHTTPException)
    async def unmatched(request: Request, exc: StarletteHTTPException) -> Response:
        # An unknown control path or method still answers with the controls' body.
        if controls.is_control_path(request.url.path):
            return await control_error(request, ControlError(
                exc.status_code, "invalid_request", "no such control route"))
        return await http_exception_handler(request, exc)

    async def install(request: Request) -> Response:
        view = rules.install(await _rule(request))
        return JSONResponse(view.model_dump(mode="json", exclude_none=True), status_code=201)

    async def listing(request: Request) -> Any:
        return rules.listing().model_dump(mode="json", exclude_none=True)

    async def delete(request: Request) -> Response:
        rules.delete(request.path_params["rule_id"])
        return Response(status_code=204)

    async def resume(request: Request) -> Any:
        return rules.resume(request.path_params["rule_id"]).model_dump(
            mode="json", exclude_none=True)

    async def read_journal(request: Request) -> Any:
        # Nulls are kept: a body that is not JSON is journalled as one.
        return journal.after(_after(request)).model_dump(mode="json")

    handlers: dict[controls.ControlRoute, Callable[[Request], Awaitable[Any]]] = {
        controls.RULES: install, controls.RULE_LIST: listing, controls.RULE_DELETE: delete,
        controls.RULE_RESUME: resume, controls.JOURNAL: read_journal,
    }
    # Every control route the contract gives the model stub has its handler, so a
    # route the contract adds cannot go unserved.
    if set(handlers) != set(controls.routes_for("model-stub", time_settable=False)):
        raise RuntimeError("the model stub serves a different set of control routes "
                           "than the control contract gives it")

    def authorized(handler: Callable[[Request], Awaitable[Any]]
                   ) -> Callable[[Request], Awaitable[Any]]:
        async def endpoint(request: Request) -> Any:
            controls.authorize(request.headers.get("authorization"), token)
            return await handler(request)
        return endpoint

    for route, handler in handlers.items():
        app.add_api_route(route.path, authorized(handler), methods=[route.method])


async def _rule(request: Request) -> Rule:
    try:
        return Rule.model_validate(json.loads(await request.body()))
    except ValueError as error:
        # A ValidationError is a ValueError, so a body the model refuses lands here too.
        raise ControlError(422, "invalid_request", str(error)) from None


def _after(request: Request) -> int:
    """The sequence number a journal read starts after: 0, before the first, when none is given."""
    given = request.query_params.getlist("after")
    if not given:
        return 0
    after = whole_number(given[0]) if len(given) == 1 else None
    if after is None:
        raise ControlError(422, "invalid_request", "after is one whole number from 0")
    return after


__all__ = ["Hold", "serve_controls"]
