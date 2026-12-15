"""The stub: its model list, exact replies, token table, streaming order and refusals, and no control route without a token file."""

from __future__ import annotations

import json

import httpx
import pytest

from lane_double_controls import routes as controls
from loopback import Gate, serving

from inference_model_stub.app import configured_app, create_app, reply_to

MODEL = "stub-model"


async def _no_pause() -> None:
    """The stub's chunks follow each other at once: what reads their order steps its own pause."""


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=create_app(model=MODEL, pause=_no_pause))
    async with httpx.AsyncClient(transport=transport, base_url="http://stub") as client:
        yield client


async def test_the_model_list_names_the_configured_model(client):
    response = await client.get("/v1/models")

    assert [m["id"] for m in response.json()["data"]] == [MODEL]


async def test_a_known_prompt_gets_the_same_exact_reply(client):
    body = {"model": MODEL, "messages": [{"role": "user", "content": "hello"}]}

    first = (await client.post("/v1/chat/completions", json=body)).json()
    second = (await client.post("/v1/chat/completions", json=body)).json()

    assert first["choices"][0]["message"]["content"] == reply_to("hello")
    assert second["choices"] == first["choices"]
    completion = await client.post("/v1/completions", json={"model": MODEL, "prompt": "hello"})
    assert completion.json()["choices"][0]["text"] == reply_to("hello")


def test_a_streamed_reply_arrives_in_order_before_it_finishes():
    gate = Gate(bound=5)
    body = {"model": MODEL, "messages": [{"role": "user", "content": "hello"}], "stream": True}
    with serving(create_app(model=MODEL, pause=gate.pause)) as origin, \
            httpx.Client(base_url=origin, timeout=5, trust_env=False) as client, \
            client.stream("POST", "/v1/chat/completions", json=body) as response:
        lines = (line for line in response.iter_lines() if line)
        # The stub sends nothing more until the gate opens, so the first event arrived alone.
        first = next(lines)
        gate.open()
        events = [line.removeprefix("data: ") for line in (first, *lines)]

    assert events[-1] == "[DONE]"
    pieces = [json.loads(data)["choices"][0]["delta"]["content"] for data in events[:-1]]
    assert "".join(pieces) == reply_to("hello")


def _usage(prompt_tokens: int, completion_tokens: int) -> dict[str, int]:
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
    }


#: Each row of the stub's token table, and a prompt it has no row for.
ROWS = [
    ("hello", _usage(12, 5)),
    ("count to three", _usage(11, 7)),
    ("a prompt of no row", _usage(16, 8)),
]


@pytest.mark.parametrize(("prompt", "usage"), ROWS)
@pytest.mark.parametrize("path", ["/v1/chat/completions", "/v1/completions"])
async def test_an_answer_reports_its_prompts_row_streamed_or_not(client, path, prompt, usage):
    body = {"model": MODEL, "prompt": prompt, "messages": [{"role": "user", "content": prompt}]}

    whole = await client.post(path, json=body)
    streamed = await client.post(
        path, json={**body, "stream": True, "stream_options": {"include_usage": True}})

    assert whole.json()["usage"] == usage
    *_, last, done = _events(streamed.text)
    assert (json.loads(last)["usage"], done) == (usage, "[DONE]")


def _events(text: str) -> list[str]:
    return [line.removeprefix("data: ") for line in text.splitlines() if line]


@pytest.mark.parametrize("path", ["/v1/chat/completions", "/v1/completions"])
async def test_a_stream_asked_for_usage_ends_with_a_chunk_of_usage_alone(client, path):
    body = {"model": MODEL, "prompt": "hello", "messages": [{"role": "user", "content": "hello"}], "stream": True}

    asked = _events((await client.post(path, json={**body, "stream_options": {"include_usage": True}})).text)
    plain = _events((await client.post(path, json=body)).text)

    *content, usage = [json.loads(data) for data in asked[:-1]]
    assert (usage["choices"], usage["usage"]) == ([], _usage(12, 5))
    # One content chunk for each of the reply's words, none stating usage.
    assert [chunk["usage"] for chunk in content] == [None] * 5
    assert asked[-1] == plain[-1] == "[DONE]"
    # A stream not asked reports none and has no such chunk.
    assert ["usage" in json.loads(data) for data in plain[:-1]] == [False] * 5


@pytest.mark.parametrize("path", ["/v1/chat/completions", "/v1/completions"])
async def test_another_model_is_refused_404(client, path):
    response = await client.post(path, json={"model": "other", "prompt": "hi", "messages": []})

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "model_not_found"


@pytest.mark.parametrize("body", [b"not json", b"[]"])
async def test_a_body_that_is_not_a_json_object_is_refused_400(client, body):
    response = await client.post("/v1/chat/completions", content=body)

    assert response.status_code == 400
    assert response.json()["error"]["type"] == "invalid_request_error"


async def test_with_no_control_token_file_every_control_path_answers_as_one_not_served():
    transport = httpx.ASGITransport(app=configured_app({"MODEL_STUB_MODEL": MODEL}))
    async with httpx.AsyncClient(transport=transport, base_url="http://stub") as client:
        unserved = await client.get("/not-a-path")
        answers = [
            await client.request(route.method, route.path, headers={"Authorization": "Bearer any"})
            for route in controls.ROUTES
        ]

    assert unserved.status_code == 404
    assert {(answer.status_code, answer.text) for answer in answers} == {(404, unserved.text)}
