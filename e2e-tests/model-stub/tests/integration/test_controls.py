"""The stub's controls, driven as a lane's scenario drives them.

Application integration: the stub's own app on a loopback socket, its controls
called through the contract's typed client and its model routes as a caller of
a model server calls them. A request the typed client cannot send, such as one
with no token, is sent raw and asserted by its status alone.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from lane_double_controls import ControlClient, ControlError, Rule
from loopback import Gate, serving
from starlette.types import ASGIApp, Receive, Scope, Send

from inference_model_stub.app import configured_app, create_app, reply_to

MODEL = "stub-model"
TOKEN = "model-stub-suite-control-token"
CHAT = "/v1/chat/completions"
PIECES = len(reply_to("hello").split(" "))
#: How long a test waits for something the stub is already doing.
BOUND = 5


async def _no_pause() -> None:
    """The stub's chunks follow each other at once: no test here reads their pace."""


class Stub:
    """A served stub: its controls, and its model routes."""

    def __init__(self, origin: str, controls: ControlClient, http: httpx.Client) -> None:
        self.origin = origin
        self.controls = controls
        self.http = http

    def waiting(self, rule_id: str) -> int:
        return next(view.waiting for view in self.controls.rules().rules if view.rule.rule_id == rule_id)

    @contextmanager
    def streaming(self, **body: Any) -> Iterator[Iterator[str]]:
        """A streamed chat completion's events, read as they arrive."""
        with self.http.stream("POST", CHAT, json=_chat(stream=True, **body)) as response:
            assert response.status_code == 200
            yield (line.removeprefix("data: ") for line in response.iter_lines() if line)


@contextmanager
def _stub(**options: Any) -> Iterator[Stub]:
    app = create_app(model=MODEL, **{"pause": _no_pause, "control_token": TOKEN} | options)
    with _served(app) as stub:
        yield stub


@contextmanager
def _served(app: ASGIApp) -> Iterator[Stub]:
    with serving(app) as origin, \
            ControlClient(origin, token=TOKEN, timeout=BOUND) as controls, \
            httpx.Client(base_url=origin, timeout=BOUND, trust_env=False) as http:
        yield Stub(origin, controls, http)


@pytest.fixture
def stub() -> Iterator[Stub]:
    with _stub() as stub:
        yield stub


def _chat(**stated: Any) -> dict[str, Any]:
    return {"model": MODEL, "messages": [{"role": "user", "content": "hello"}]} | stated


def _rule(rule_id: str, match: dict[str, str], **action: Any) -> Rule:
    return Rule.model_validate({"rule_id": rule_id, "match": match, **action})


def _hold(after_chunks: int, rule_id: str = "hold") -> Rule:
    return _rule(rule_id, {"stream": "true"}, hold_stream_after_chunks=after_chunks)


def _refused(call: Callable[[], object]) -> tuple[int, str]:
    with pytest.raises(ControlError) as refused:
        call()
    return refused.value.status, refused.value.code


def _text(events: list[str]) -> str:
    return "".join(json.loads(data)["choices"][0]["delta"]["content"] for data in events if data != "[DONE]")


# --- the journal -----------------------------------------------------------


def test_a_request_is_journalled_after_the_sequence_number_read_before_it(stub: Stub) -> None:
    stub.http.post("/v1/completions", json={"model": MODEL, "prompt": "earlier"})
    before = stub.controls.journal().last

    sent = _chat(max_tokens=16)
    stub.http.post(CHAT, json=sent, headers={"Authorization": "Bearer caller-secret"})
    stub.http.get("/v1/models")
    journal = stub.controls.journal(after=before)

    assert before == 1
    assert [(entry.seq, entry.path, entry.body, entry.authorization) for entry in journal.entries] == [
        (2, CHAT, sent, True), (3, "/v1/models", None, False)]
    assert journal.last == 3
    assert "caller-secret" not in journal.model_dump_json()
    # With no sequence number the read starts from the first request received.
    assert [entry.seq for entry in stub.controls.journal().entries] == [1, 2, 3]


def test_the_journal_holds_no_control_or_health_request(stub: Stub) -> None:
    stub.http.get("/health")
    stub.controls.rules()

    assert stub.controls.journal().model_dump() == {"entries": [], "last": 0}


@pytest.mark.parametrize("after", [1, 7])
def test_a_journal_read_at_or_past_its_end_answers_no_entry_and_the_same_last(stub: Stub, after: int) -> None:
    stub.http.post(CHAT, json=_chat())

    journal = stub.controls.journal(after=after)

    assert (journal.entries, journal.last) == ([], 1)


def test_a_journal_read_after_anything_but_one_whole_number_is_refused(stub: Stub) -> None:
    assert _refused(lambda: stub.controls.journal(after=-1)) == (422, "invalid_request")
    # The typed client sends one whole number, so what is not one is sent raw.
    for after in ("one", "1&after=2"):
        answer = stub.http.get(f"/test/journal?after={after}", headers={"Authorization": f"Bearer {TOKEN}"})
        assert answer.status_code == 422


def test_a_body_that_is_not_json_is_journalled_null_and_refused(stub: Stub) -> None:
    answer = stub.http.post(CHAT, content=b"not json")

    assert answer.status_code == 400
    assert answer.json()["error"]["type"] == "invalid_request_error"
    assert [entry.body for entry in stub.controls.journal().entries] == [None]


# --- refusals --------------------------------------------------------------


def test_a_programmed_refusal_answers_in_openais_envelope_and_is_journalled(stub: Stub) -> None:
    stub.controls.install_rule(_rule("down", {"route": "chat"}, refusal={"status": 500, "code": "engine_dead"}))

    refused = stub.http.post(CHAT, json=_chat())
    other_route = stub.http.post("/v1/completions", json={"model": MODEL, "prompt": "hello"})

    assert refused.status_code == 500
    assert refused.json() == {"error": {
        "message": "refused as programmed", "type": "server_error", "code": "engine_dead"}}
    assert other_route.status_code == 200
    assert [entry.path for entry in stub.controls.journal().entries] == [CHAT, "/v1/completions"]
    assert [(view.matched, view.waiting) for view in stub.controls.rules().rules] == [(1, 0)]


@pytest.mark.parametrize(("match", "matching", "other"), [
    ({"route": "chat"}, _chat(), None),
    ({"model": MODEL}, _chat(), _chat(model="other")),
    ({"stream": "true"}, _chat(stream=True), _chat()),
    ({"stream": "false"}, _chat(stream=False), _chat(stream=True)),
    ({"route": "chat", "stream": "true"}, _chat(stream=True), _chat()),
])
def test_a_rule_meets_the_requests_its_match_states(stub: Stub, match, matching, other) -> None:
    stub.controls.install_rule(_rule("busy", match, refusal={"status": 429, "code": "busy"}))

    assert stub.http.post(CHAT, json=matching).status_code == 429
    if other is not None:
        assert stub.http.post(CHAT, json=other).status_code != 429
    assert [view.matched for view in stub.controls.rules().rules] == [1]


def test_an_empty_match_meets_every_model_server_call_and_no_other(stub: Stub) -> None:
    stub.controls.install_rule(_rule("all", {}, refusal={"status": 503, "code": "overloaded"}))

    assert stub.http.get("/v1/models").status_code == 503
    assert stub.http.post(CHAT, content=b"not json").status_code == 503
    assert stub.http.get("/health").status_code == 200
    assert [view.matched for view in stub.controls.rules().rules] == [2]


def test_the_first_installed_of_two_matching_rules_meets_a_request(stub: Stub) -> None:
    stub.controls.install_rule(_rule("first", {"route": "chat"}, refusal={"status": 500, "code": "first"}))
    stub.controls.install_rule(_rule("second", {}, refusal={"status": 503, "code": "second"}))

    assert stub.http.post(CHAT, json=_chat()).json()["error"]["code"] == "first"
    stub.controls.delete_rule("first")
    assert stub.http.post(CHAT, json=_chat()).json()["error"]["code"] == "second"


# --- holds -----------------------------------------------------------------


def test_a_held_stream_sends_its_chunks_then_the_rest_once_resumed(stub: Stub) -> None:
    stub.controls.install_rule(_hold(1))

    with stub.streaming(stream_options={"include_usage": True}) as events:
        first = next(events)
        # The stub answers while the stream waits, and has sent it nothing more.
        assert stub.waiting("hold") == 1
        resumed = stub.controls.resume_rule("hold")
        *rest, usage, done = events

    assert (resumed.matched, resumed.waiting) == (1, 0)
    assert json.loads(first)["choices"][0]["delta"]["content"] == reply_to("hello").split(" ")[0]
    assert _text([first, *rest]) == reply_to("hello")
    assert json.loads(usage)["choices"] == []
    assert done == "[DONE]"
    assert stub.waiting("hold") == 0


def test_resuming_releases_every_stream_the_rule_holds(stub: Stub) -> None:
    stub.controls.install_rule(_hold(1))

    with stub.streaming() as one, stub.streaming() as other:
        read = [[next(one)], [next(other)]]
        assert stub.waiting("hold") == 2
        stub.controls.resume_rule("hold")
        read[0] += one
        read[1] += other

    assert [_text(events) for events in read] == [reply_to("hello")] * 2
    assert stub.waiting("hold") == 0


def test_deleting_a_hold_releases_its_stream(stub: Stub) -> None:
    stub.controls.install_rule(_hold(1))

    with stub.streaming() as events:
        first = next(events)
        assert stub.waiting("hold") == 1
        stub.controls.delete_rule("hold")
        assert _text([first, *events]) == reply_to("hello")

    assert stub.controls.rules().rules == []


def test_a_held_stream_whose_client_leaves_no_longer_waits() -> None:
    ended = threading.Event()
    app = create_app(model=MODEL, pause=_no_pause, control_token=TOKEN)

    async def noting_the_end(scope: Scope, receive: Receive, send: Send) -> None:
        """Set ``ended`` once the stub is done with a completion request."""
        try:
            await app(scope, receive, send)
        finally:
            if scope["path"] == CHAT:
                ended.set()

    with _served(noting_the_end) as stub:
        stub.controls.install_rule(_hold(1))
        with stub.streaming() as events:
            next(events)
            assert stub.waiting("hold") == 1
        assert ended.wait(BOUND)

        assert stub.waiting("hold") == 0


def test_a_stream_reaching_its_count_after_a_resume_is_held_in_its_turn() -> None:
    gate = Gate(BOUND)
    with _stub(pause=gate.pause) as stub:
        stub.controls.install_rule(_hold(2))
        with stub.streaming() as events:
            read = [next(events)]
            # One chunk short of its count: the rule holds nothing, and resuming it is no error.
            assert stub.waiting("hold") == 0
            resumed = stub.controls.resume_rule("hold")
            gate.open()
            read.append(next(events))
            assert stub.waiting("hold") == 1
            stub.controls.resume_rule("hold")
            read += events

    assert (resumed.matched, resumed.waiting) == (1, 0)
    assert _text(read) == reply_to("hello")


def test_a_stream_reaching_its_count_after_its_rule_is_deleted_is_not_held() -> None:
    gate = Gate(BOUND)
    with _stub(pause=gate.pause) as stub:
        stub.controls.install_rule(_hold(2))
        with stub.streaming() as events:
            read = [next(events)]
            stub.controls.delete_rule("hold")
            gate.open()
            read += events

    assert _text(read) == reply_to("hello")


def test_a_stream_with_fewer_chunks_than_the_hold_ends_unheld(stub: Stub) -> None:
    stub.controls.install_rule(_hold(PIECES + 1))

    with stub.streaming(stream_options={"include_usage": True}) as events:
        # The usage chunk is not one of the reply's, so it does not reach the count.
        assert list(events)[-1] == "[DONE]"

    assert [(view.matched, view.waiting) for view in stub.controls.rules().rules] == [(1, 0)]


# --- what the stub refuses to install --------------------------------------


@pytest.mark.parametrize("rule", [
    pytest.param(_rule("r", {}, hold_stream_after_chunks=1), id="a-hold-of-any-request"),
    pytest.param(_rule("r", {"stream": "false"}, hold_stream_after_chunks=1), id="a-hold-of-unstreamed-requests"),
    pytest.param(_rule("r", {"account": "a"}, refusal={"status": 500, "code": "c"}), id="an-unknown-match-key"),
    pytest.param(_rule("r", {"route": "embeddings"}, refusal={"status": 500, "code": "c"}), id="an-unknown-route"),
    pytest.param(_rule("r", {"stream": "yes"}, refusal={"status": 500, "code": "c"}), id="an-unknown-stream-value"),
    pytest.param(_rule("r", {}, unavailable=True), id="unavailable"),
    pytest.param(_rule("r", {}, drop_response_after_commit=True), id="a-dropped-response"),
])
def test_a_rule_the_stub_cannot_evaluate_is_refused_and_not_installed(stub: Stub, rule: Rule) -> None:
    assert _refused(lambda: stub.controls.install_rule(rule)) == (422, "invalid_request")
    assert stub.controls.rules().rules == []


def test_an_installed_rules_id_is_taken_and_an_absent_rule_is_not_found(stub: Stub) -> None:
    stub.controls.install_rule(_hold(1))

    assert _refused(lambda: stub.controls.install_rule(_hold(2))) == (409, "rule_exists")
    assert _refused(lambda: stub.controls.resume_rule("absent")) == (404, "rule_not_found")
    assert _refused(lambda: stub.controls.delete_rule("absent")) == (404, "rule_not_found")


def test_a_control_call_with_another_token_is_refused_and_changes_nothing(stub: Stub) -> None:
    with ControlClient(stub.origin, token="another", timeout=BOUND) as stranger:
        for call in (stranger.rules, stranger.journal, lambda: stranger.install_rule(_hold(1)),
                     lambda: stranger.resume_rule("hold"), lambda: stranger.delete_rule("hold")):
            assert _refused(call) == (401, "authentication_required")
    # A request with no token at all, which the typed client cannot send.
    assert stub.http.get("/test/rules").status_code == 401

    assert stub.controls.rules().rules == []


def test_the_stub_admits_the_token_its_configured_file_held_at_the_start(tmp_path: Path) -> None:
    token_file = tmp_path / "token"
    token_file.write_text(f"{TOKEN}\n")
    app = configured_app({"MODEL_STUB_CONTROL_TOKEN_FILE": str(token_file)})
    token_file.write_text("a-later-token\n")

    with _served(app) as stub, ControlClient(stub.origin, token="a-later-token", timeout=BOUND) as later:
        assert stub.controls.rules().rules == []
        assert _refused(later.rules) == (401, "authentication_required")


def test_the_stub_serves_no_time_and_no_status(stub: Stub) -> None:
    assert _refused(lambda: stub.controls.set_time(1_800_000_000)) == (404, "invalid_request")
    assert _refused(stub.controls.status) == (404, "invalid_request")
