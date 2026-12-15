"""OpenAI requests read for their bound and stream options, and responses read for their usage."""

from __future__ import annotations

import json
from typing import Any

import pytest

from arkhai_inference.openai import (
    CHAT,
    COMPLETIONS,
    EventStream,
    InvalidRequest,
    forwarded_body,
    parse_request,
    preflight_bound,
    usage_counts,
    usage_from_body,
)

CONTEXT = 8192


def _sized(size: int, fields: dict[str, Any], *, pad: tuple[str, ...]) -> bytes:
    """``fields`` serialised at exactly ``size`` bytes, the string at ``pad`` grown to fit."""
    body = json.loads(json.dumps(fields))
    target = body
    for step in pad[:-1]:
        target = target[int(step)] if isinstance(target, list) else target[step]
    last: int | str = int(pad[-1]) if isinstance(target, list) else pad[-1]
    target[last] = ""
    target[last] = "x" * (size - len(json.dumps(body).encode()))
    encoded = json.dumps(body).encode()
    assert len(encoded) == size
    return encoded


def _chat(size: int, **fields: Any) -> bytes:
    return _sized(
        size,
        {"model": "stub-instruct", "messages": [{"role": "user", "content": ""}], **fields},
        pad=("messages", "0", "content"),
    )


def _bound(request_body: bytes, endpoint=CHAT, **route: Any) -> dict[str, int]:
    return preflight_bound(parse_request(endpoint, request_body), context_length=CONTEXT, **route)


# -- the pre-flight bound ------------------------------------------------------


def test_a_request_states_its_completion_limit():
    bound = _bound(_chat(1840, max_tokens=512, n=1))

    assert bound == {"prompt_tokens": 1840, "completion_tokens": 512, "cached_prompt_tokens": 0, "image_units": 0}


def test_a_chat_request_carries_an_image():
    body = _sized(
        900,
        {
            "model": "stub-instruct",
            "max_tokens": 256,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": ""},
                {"type": "image_url", "image_url": {"url": "https://images.example/cat.png"}},
            ]}],
        },
        pad=("messages", "0", "content", "0", "text"),
    )

    assert _bound(body) == {"prompt_tokens": 8192, "completion_tokens": 256, "cached_prompt_tokens": 0, "image_units": 0}


def test_a_completions_request_carries_several_prompts():
    body = _sized(
        600,
        {"model": "stub-instruct", "prompt": ["a", "b", ""], "n": 1, "best_of": 2, "max_tokens": 100},
        pad=("prompt", "2"),
    )

    bound = _bound(body, COMPLETIONS)

    assert (bound["prompt_tokens"], bound["completion_tokens"]) == (600, 600)


def test_a_completions_prompt_is_a_list_of_token_ids():
    fields = {"model": "stub-instruct", "prompt": [7] * 1000, "n": 1, "max_tokens": 100, "user": ""}
    body = _sized(5200, fields, pad=("user",))

    request = parse_request(COMPLETIONS, body)

    assert request.prompts == 1
    bound = preflight_bound(request, context_length=CONTEXT)
    assert (bound["prompt_tokens"], bound["completion_tokens"]) == (5200, 100)


def test_a_request_states_no_completion_limit():
    bound = _bound(_chat(1840))

    assert (bound["prompt_tokens"], bound["completion_tokens"]) == (1840, 8192)


def test_the_route_s_completion_limit_bounds_a_request_stating_none():
    assert _bound(_chat(1840), max_completion_tokens=1024)["completion_tokens"] == 1024


@pytest.mark.parametrize("endpoint", [CHAT, COMPLETIONS])
def test_the_greater_of_the_request_s_two_limits_bounds_it(endpoint):
    # A server honours one of the two, which one depending on the server and
    # the endpoint, so a small limit beside a large one bounds nothing.
    fields = {"max_tokens": 1, "max_completion_tokens": 200}
    body = _chat(400, **fields) if endpoint == CHAT else json.dumps({"model": "m", "prompt": "p", **fields}).encode()

    assert _bound(body, endpoint, max_completion_tokens=1024)["completion_tokens"] == 200


def test_a_completions_prompt_string_is_one_prompt():
    body = _sized(700, {"model": "m", "prompt": "", "max_tokens": 9}, pad=("prompt",))

    assert _bound(body, COMPLETIONS) == {
        "prompt_tokens": 700, "completion_tokens": 9, "cached_prompt_tokens": 0, "image_units": 0,
    }


def test_a_completions_prompt_of_token_id_lists_is_one_prompt_per_list():
    body = json.dumps({"model": "m", "prompt": [[1, 2], [3], [4, 5, 6]], "max_tokens": 10}).encode()

    request = parse_request(COMPLETIONS, body)

    assert request.prompts == 3
    assert preflight_bound(request, context_length=CONTEXT)["completion_tokens"] == 30


def test_a_chat_message_of_text_parts_alone_is_bounded_by_its_bytes():
    body = _sized(
        500,
        {"model": "m", "max_tokens": 4, "messages": [{"role": "user", "content": [{"type": "text", "text": ""}]}]},
        pad=("messages", "0", "content", "0", "text"),
    )

    assert _bound(body)["prompt_tokens"] == 500


def test_a_prompt_longer_than_the_context_is_capped_at_it():
    assert _bound(_chat(20_000, max_tokens=10))["prompt_tokens"] == CONTEXT


def test_a_completions_prompt_list_caps_its_prompt_bound_at_a_context_per_prompt():
    body = _sized(30_000, {"model": "m", "prompt": ["", "b"], "max_tokens": 1}, pad=("prompt", "0"))

    assert _bound(body, COMPLETIONS)["prompt_tokens"] == 2 * CONTEXT


def test_n_multiplies_a_chat_request_s_completion_bound():
    assert _bound(_chat(300, n=3, max_tokens=50))["completion_tokens"] == 150


@pytest.mark.parametrize(
    ("endpoint", "body"),
    [
        (CHAT, b"not json"),
        # UTF-16 JSON parses, in fewer bytes than its UTF-8 for many scripts.
        (CHAT, json.dumps({"model": "m", "messages": []}).encode("utf-16")),
        (CHAT, b"[]"),
        # Nested past the depth a JSON parser reads.
        pytest.param(
            CHAT, b'{"model": "m", "messages": ' + b"[" * 200_000 + b"]" * 200_000 + b"}", id="nested too deeply",
        ),
        (CHAT, json.dumps({"messages": []}).encode()),
        (CHAT, json.dumps({"model": "m"}).encode()),
        (CHAT, json.dumps({"model": "m", "messages": [], "stream": "yes"}).encode()),
        (CHAT, json.dumps({"model": "m", "messages": [], "stream_options": []}).encode()),
        (CHAT, json.dumps({"model": "m", "messages": [], "max_tokens": 0}).encode()),
        (CHAT, json.dumps({"model": "m", "messages": [], "n": True}).encode()),
        (CHAT, json.dumps({"model": "m", "messages": [], "best_of": 1.5}).encode()),
        (COMPLETIONS, json.dumps({"model": "m"}).encode()),
        (COMPLETIONS, json.dumps({"model": "m", "prompt": []}).encode()),
        (COMPLETIONS, json.dumps({"model": "m", "prompt": ["a", 1]}).encode()),
    ],
)
def test_a_body_no_bound_can_be_computed_for_is_refused(endpoint, body):
    with pytest.raises(InvalidRequest):
        parse_request(endpoint, body)


def test_a_bound_beyond_the_integers_a_signed_request_carries_is_refused():
    largest = (2**53 - 1) // CONTEXT

    assert _bound(_chat(300, n=largest))["completion_tokens"] == largest * CONTEXT
    with pytest.raises(InvalidRequest):
        _bound(_chat(300, n=largest + 1))


# -- the forwarded body --------------------------------------------------------


def test_a_streamed_request_is_forwarded_asking_for_usage():
    request = parse_request(CHAT, _chat(200, stream=True))

    forwarded = json.loads(forwarded_body(request, continuous_usage=False))

    assert forwarded["stream_options"] == {"include_usage": True}
    assert (request.usage_asked, request.continuous_usage_asked) == (False, False)


def test_a_continuous_usage_route_is_also_asked_for_usage_on_every_chunk():
    request = parse_request(CHAT, _chat(200, stream=True, stream_options={"include_usage": False}))

    forwarded = json.loads(forwarded_body(request, continuous_usage=True))

    assert forwarded["stream_options"] == {"include_usage": True, "continuous_usage_stats": True}
    assert forwarded["messages"] == request.payload["messages"]


def test_the_client_s_own_stream_options_are_read():
    request = parse_request(
        CHAT, _chat(200, stream=True, stream_options={"include_usage": True, "continuous_usage_stats": True}),
    )

    assert (request.usage_asked, request.continuous_usage_asked) == (True, True)


def test_a_client_s_other_stream_options_are_forwarded_beside_the_usage_asked():
    request = parse_request(CHAT, _chat(200, stream=True, stream_options={"chunk_size": 4}))

    forwarded = json.loads(forwarded_body(request, continuous_usage=False))

    assert forwarded["stream_options"] == {"chunk_size": 4, "include_usage": True}


def test_an_unstreamed_request_is_forwarded_unchanged():
    body = _chat(200, max_tokens=5)

    assert forwarded_body(parse_request(CHAT, body), continuous_usage=True) == body


# -- usage ---------------------------------------------------------------------


def test_cached_prompt_tokens_are_counted_apart_from_the_prompt():
    usage = {"prompt_tokens": 1203, "completion_tokens": 311, "prompt_tokens_details": {"cached_tokens": 200}}

    assert usage_counts(usage) == {
        "prompt_tokens": 1003, "completion_tokens": 311, "cached_prompt_tokens": 200, "image_units": 0,
    }


@pytest.mark.parametrize(
    "usage",
    [
        None,
        {"prompt_tokens": 1},
        {"prompt_tokens": -1, "completion_tokens": 1},
        {"prompt_tokens": True, "completion_tokens": 1},
        {"prompt_tokens": 1, "completion_tokens": 1, "prompt_tokens_details": {"cached_tokens": 2}},
    ],
)
def test_a_usage_block_that_cannot_be_read_reports_nothing(usage):
    assert usage_counts(usage) is None


def test_an_unstreamed_response_s_usage_is_read_from_its_body():
    body = json.dumps({"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 4}}).encode()

    assert usage_from_body(body) == {
        "prompt_tokens": 12, "completion_tokens": 4, "cached_prompt_tokens": 0, "image_units": 0,
    }
    assert usage_from_body(b'{"choices": []}') is None
    assert usage_from_body(b"<html>") is None


# -- event streams, in the shape an OpenAI-style server streams them ------------
# Written by hand, each event a `data:` line of one chunk and a blank line, as
# the OpenAI interface describes a stream and vLLM sends one.


def _event(chunk: dict[str, Any] | str) -> bytes:
    return b"data: " + (chunk if isinstance(chunk, str) else json.dumps(chunk)).encode() + b"\n\n"


def _content(text: str, usage: dict[str, int] | None = None) -> dict[str, Any]:
    chunk: dict[str, Any] = {"object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"content": text}}]}
    if usage is not None:
        chunk["usage"] = usage
    return chunk


_FINAL_USAGE = {"prompt_tokens": 20, "completion_tokens": 3, "total_tokens": 23}
# A server answering `include_usage`: content, then the usage-only chunk.
END_USAGE_STREAM = [
    _event({"object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant"}}]}),
    _event(_content("Hel")),
    _event(_content("lo")),
    _event(_content("!")),
    _event({"object": "chat.completion.chunk", "choices": [], "usage": _FINAL_USAGE}),
    _event("[DONE]"),
]
# A server answering `continuous_usage_stats` too: cumulative usage on every chunk.
CONTINUOUS_STREAM = [
    _event(_content("Hel", {"prompt_tokens": 20, "completion_tokens": 1, "total_tokens": 21})),
    _event(_content("lo", {"prompt_tokens": 20, "completion_tokens": 2, "total_tokens": 22})),
    _event(_content("!", {"prompt_tokens": 20, "completion_tokens": 3, "total_tokens": 23})),
    _event({"object": "chat.completion.chunk", "choices": [], "usage": _FINAL_USAGE}),
    _event("[DONE]"),
]


def _relay(events: list[bytes], **asked: bool) -> tuple[EventStream, bytes]:
    stream = EventStream(**{"relay_usage_chunk": False, "relay_chunk_usage": False, **asked})
    relayed = b"".join(stream.feed(event) for event in events) + stream.finish()
    return stream, relayed


def test_a_stream_s_usage_only_chunk_is_read_and_not_relayed_unasked():
    stream, relayed = _relay(END_USAGE_STREAM)

    assert relayed == b"".join(END_USAGE_STREAM[:4] + END_USAGE_STREAM[5:])
    assert stream.usage == {"prompt_tokens": 20, "completion_tokens": 3, "cached_prompt_tokens": 0, "image_units": 0}
    assert stream.content_deltas == 3


def test_a_client_asking_for_usage_receives_the_usage_only_chunk():
    _, relayed = _relay(END_USAGE_STREAM, relay_usage_chunk=True)

    assert relayed == b"".join(END_USAGE_STREAM)


def _choice(index: int, prompt_tokens: int, completion_tokens: int) -> bytes:
    """A chunk of one choice, its usage counting that choice alone, as vLLM's continuous usage does."""
    usage = {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}
    return _event({"object": "text_completion", "choices": [{"index": index, "text": "x"}], "usage": usage})


def test_interleaved_choices_usage_is_summed_and_their_one_prompt_counted_once():
    stream, _ = _relay([_choice(0, 20, 1), _choice(1, 20, 1), _choice(0, 20, 4), _choice(1, 20, 3)], choices_per_prompt=2)

    assert stream.usage == {"prompt_tokens": 20, "completion_tokens": 7, "cached_prompt_tokens": 0, "image_units": 0}


def test_each_prompt_of_several_is_counted_once_however_many_choices_answer_it():
    events = [_choice(0, 20, 5), _choice(1, 20, 6), _choice(2, 30, 7), _choice(3, 30, 8)]

    stream, _ = _relay(events, choices_per_prompt=2)

    assert (stream.usage["prompt_tokens"], stream.usage["completion_tokens"]) == (50, 26)


@pytest.mark.parametrize("choices", [[], [{"index": 0, "text": "x"}, {"index": 1, "text": "y"}]])
def test_a_usage_on_a_chunk_of_no_choice_or_several_is_the_whole_response_s(choices):
    # vLLM ends a stream with the first, and answers a request whose best_of
    # exceeds its n in one event, the second.
    whole = _event({"choices": choices, "usage": {"prompt_tokens": 20, "completion_tokens": 9}})

    stream, _ = _relay([_choice(0, 20, 4), _choice(1, 20, 3), whole], choices_per_prompt=2)

    assert stream.usage == {"prompt_tokens": 20, "completion_tokens": 9, "cached_prompt_tokens": 0, "image_units": 0}


def test_the_choices_of_each_prompt_are_the_request_s_n():
    def read(**fields: Any) -> tuple[int, int]:
        request = parse_request(COMPLETIONS, json.dumps({"model": "m", "prompt": "p", **fields}).encode())
        return request.choices_per_prompt, request.choices

    assert (read(), read(n=2, best_of=4)) == ((1, 1), (2, 4))


def test_per_chunk_usage_is_read_and_stripped_where_the_client_did_not_ask_for_it():
    stream = EventStream(relay_usage_chunk=False, relay_chunk_usage=False)

    first = stream.feed(CONTINUOUS_STREAM[0])

    assert json.loads(first.removeprefix(b"data: ")) == _content("Hel")
    assert stream.usage == {"prompt_tokens": 20, "completion_tokens": 1, "cached_prompt_tokens": 0, "image_units": 0}
    second = stream.feed(CONTINUOUS_STREAM[1])
    assert b"usage" not in second
    assert stream.usage["completion_tokens"] == 2


def test_a_continuous_stream_is_relayed_with_no_usage_the_client_did_not_ask_for():
    stream, relayed = _relay(CONTINUOUS_STREAM)

    assert b"usage" not in relayed
    assert relayed.endswith(b"data: [DONE]\n\n")
    assert relayed.count(b"data: ") == 4
    assert stream.usage == {"prompt_tokens": 20, "completion_tokens": 3, "cached_prompt_tokens": 0, "image_units": 0}
    assert stream.content_deltas == 3


def test_a_client_asking_for_usage_alone_receives_the_usage_only_chunk_and_no_per_chunk_usage():
    _, relayed = _relay(CONTINUOUS_STREAM, relay_usage_chunk=True)

    events = relayed.split(b"\n\n")[:-1]
    assert [b"usage" in event for event in events] == [False, False, False, True, False]
    assert events[3] + b"\n\n" == CONTINUOUS_STREAM[3]


def test_per_chunk_usage_the_client_asked_for_is_relayed_as_sent():
    _, relayed = _relay(CONTINUOUS_STREAM, relay_usage_chunk=True, relay_chunk_usage=True)

    assert relayed == b"".join(CONTINUOUS_STREAM)


def test_an_event_split_across_reads_is_relayed_once_whole():
    stream = EventStream(relay_usage_chunk=False, relay_chunk_usage=False)
    event = END_USAGE_STREAM[1]

    assert stream.feed(event[:10]) == b""
    assert stream.feed(event[10:-1]) == b""
    assert stream.feed(event[-1:]) == event
    assert stream.content_deltas == 1


def test_carriage_return_line_endings_delimit_events():
    stream = EventStream(relay_usage_chunk=False, relay_chunk_usage=False)
    usage_only = b'data: {"choices": [], "usage": {"prompt_tokens": 2, "completion_tokens": 1}}\r\n\r\n'
    rewritten = b'id: 7\r\ndata: {"choices": [{"text": "a"}], "usage": {"prompt_tokens": 2, "completion_tokens": 1}}\r\n\r\n'

    assert stream.feed(usage_only) == b""
    assert stream.feed(rewritten) == b'id: 7\r\ndata: {"choices": [{"text": "a"}]}\r\n\r\n'
    assert stream.feed(b"data: [DONE]\r\r") == b"data: [DONE]\r\r"
    assert stream.content_deltas == 1


def test_content_bearing_deltas_are_counted_per_choice():
    stream = EventStream(relay_usage_chunk=False, relay_chunk_usage=False)
    chunk = {"choices": [
        {"index": 0, "delta": {"content": "a"}},
        {"index": 1, "delta": {"reasoning_content": "b"}},
        {"index": 2, "delta": {"tool_calls": [{"index": 0, "function": {"arguments": "{"}}]}},
        {"index": 3, "delta": {"content": ""}},
        {"index": 4, "delta": {"role": "assistant"}},
        {"index": 5, "finish_reason": "stop", "delta": {}},
        {"index": 6, "text": "c"},
        {"index": 7, "text": ""},
        {"index": 8, "delta": {"reasoning": "d"}},
        {"index": 9, "delta": {"reasoning": "e", "reasoning_content": "e"}},
        {"index": 10, "delta": {"reasoning": ""}},
    ]}

    stream.feed(_event(chunk))

    assert stream.content_deltas == 6


def test_what_follows_the_last_whole_event_is_relayed_at_the_end():
    stream = EventStream(relay_usage_chunk=False, relay_chunk_usage=False)

    assert stream.feed(b": keep-alive\n\ndata: {\"cho") == b": keep-alive\n\n"
    assert stream.finish() == b'data: {"cho'
