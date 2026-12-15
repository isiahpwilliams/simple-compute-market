"""OpenAI version-1 requests and responses, as a meter reads them.

A request is read for what it may consume, without a tokenizer: its body's
UTF-8 byte length bounds its prompt tokens, since a byte-level tokenizer makes
at most one token per byte and the body's JSON overhead covers a chat
template's added tokens; a prompt carrying a part that is not text is bounded
by the route's context instead, since an image URL of a few dozen bytes
becomes hundreds of tokens and no prompt exceeds the context.

A response is read for what it consumed: the usage block of a body, or of a
server-sent-event stream, mapped onto the usage record's counts, whose prompt
tokens exclude the cached prompt tokens counted apart. A streamed request is
forwarded asking for usage, so the stream reports it, and the usage the client
did not ask for is removed from what it is relayed. Where no usage is left to
read, the content-bearing deltas relayed are counted: each carries at least one
whole token, since a detokenizer holding back an incomplete character sends no
delta and adds that token to the next.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from market_core.schemas import JSON_SAFE_INT_MAX

#: The two generation endpoints a meter serves.
Endpoint = Literal["chat", "completions"]
CHAT: Endpoint = "chat"
COMPLETIONS: Endpoint = "completions"

#: The terminator of a server-sent event, in any of the line endings the format admits.
_EVENT_END = re.compile(rb"\r\n\r\n|\n\n|\r\r")
_LINE_END = re.compile(rb"\r\n|\n|\r")

#: A chat delta's fields that carry generated tokens. vLLM streams reasoning in
#: ``reasoning``; other servers, and its older versions, in ``reasoning_content``.
_CHAT_CONTENT_FIELDS = ("content", "reasoning", "reasoning_content", "refusal")


class InvalidRequest(ValueError):
    """A request body no bound can be computed or signed for; the message names why."""


@dataclass(frozen=True)
class OpenAIRequest:
    """One generation request, read for what it may consume and how it streams.

    ``prompts`` is how many prompts the request carries, each generating its
    own completions; ``non_text`` whether a chat message carries a content part
    that is not text; ``completion_limit`` the greater of the completion limits
    the request states, if any; ``choices`` the greater of its ``n`` and
    ``best_of``, and ``choices_per_prompt`` its ``n``, the choices answered for
    each prompt. ``usage_asked`` and ``continuous_usage_asked`` are what the
    client's own ``stream_options`` ask of a stream.
    """

    endpoint: Endpoint
    body: bytes
    payload: dict[str, Any] = field(repr=False)
    model: str
    stream: bool
    prompts: int
    non_text: bool
    completion_limit: int | None
    choices: int
    choices_per_prompt: int
    usage_asked: bool
    continuous_usage_asked: bool


def parse_request(endpoint: Endpoint, body: bytes) -> OpenAIRequest:
    """``body`` read as a request to ``endpoint``, or ``InvalidRequest`` naming what is unreadable.

    The model server validates the rest; only what the bound and the stream
    depend on is read here.
    """
    # Decoded as UTF-8 alone: the bound counts UTF-8 bytes, and a body in an
    # encoding of fewer bytes per character would undercut it.
    try:
        payload = json.loads(body.decode("utf-8"))
    except UnicodeDecodeError:
        raise InvalidRequest("the body is not UTF-8") from None
    except ValueError:
        raise InvalidRequest("the body is not JSON") from None
    except RecursionError:
        raise InvalidRequest("the body is nested too deeply") from None
    if not isinstance(payload, dict):
        raise InvalidRequest("the body is not a JSON object")
    model = payload.get("model")
    if not isinstance(model, str) or not model:
        raise InvalidRequest("the request names no model")
    stream = payload.get("stream")
    if stream is not None and not isinstance(stream, bool):
        raise InvalidRequest("stream is not a boolean")
    options = payload.get("stream_options")
    if options is not None and not isinstance(options, dict):
        raise InvalidRequest("stream_options is not an object")
    options = options or {}
    limits = [
        limit
        for limit in (_positive(payload, "max_tokens"), _positive(payload, "max_completion_tokens"))
        if limit is not None
    ]
    choices_per_prompt = _positive(payload, "n") or 1
    prompts, non_text = _chat_prompts(payload) if endpoint == CHAT else _completion_prompts(payload)
    return OpenAIRequest(
        endpoint=endpoint,
        body=body,
        payload=payload,
        model=model,
        stream=bool(stream),
        prompts=prompts,
        non_text=non_text,
        # A model server honours one of the two limits, which one depending on
        # the server and the endpoint, so the greater bounds what it generates.
        completion_limit=max(limits) if limits else None,
        choices=max(choices_per_prompt, _positive(payload, "best_of") or 1),
        choices_per_prompt=choices_per_prompt,
        usage_asked=options.get("include_usage") is True,
        continuous_usage_asked=options.get("continuous_usage_stats") is True,
    )


def _positive(payload: dict[str, Any], name: str) -> int | None:
    value = payload.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise InvalidRequest(f"{name} is not a positive whole number")
    return value


def _chat_prompts(payload: dict[str, Any]) -> tuple[int, bool]:
    messages = payload.get("messages")
    if not isinstance(messages, list):
        raise InvalidRequest("messages is not a list")
    non_text = any(
        isinstance(message, dict)
        and isinstance(message.get("content"), list)
        and any(not (isinstance(part, dict) and part.get("type") == "text") for part in message["content"])
        for message in messages
    )
    return 1, non_text


def _completion_prompts(payload: dict[str, Any]) -> tuple[int, bool]:
    prompt = payload.get("prompt")
    if isinstance(prompt, str):
        return 1, False
    if not isinstance(prompt, list) or not prompt:
        raise InvalidRequest("prompt is neither a string nor a non-empty list")
    if all(isinstance(item, int) and not isinstance(item, bool) for item in prompt):
        # One prompt given as its token ids.
        return 1, False
    if all(isinstance(item, (str, list)) for item in prompt):
        return len(prompt), False
    raise InvalidRequest("prompt mixes forms")


def preflight_bound(
    request: OpenAIRequest, *, context_length: int, max_completion_tokens: int | None = None,
) -> dict[str, int]:
    """The most ``request`` can consume on a route of the served facts given, as a usage bound.

    Prompt tokens are the body's byte length capped at a context per prompt,
    or a whole context per prompt where a chat message carries a part that is
    not text. Completion tokens are, per prompt, the greater of ``n`` and
    ``best_of`` times the least of the request's limit, the route's
    ``max_completion_tokens`` where registered, and its context. No prompt
    token is counted as cached and no image unit is counted: the authority
    prices the prompt bound at the higher of the two prompt rates.

    Raises ``InvalidRequest`` where the request asks for so many choices that
    the bound exceeds the integers a signed request carries.
    """
    contexts = request.prompts * context_length
    prompt_tokens = contexts if request.non_text else min(len(request.body), contexts)
    limits = [context_length]
    if max_completion_tokens is not None:
        limits.append(max_completion_tokens)
    if request.completion_limit is not None:
        limits.append(request.completion_limit)
    completion_tokens = request.prompts * request.choices * min(limits)
    if completion_tokens > JSON_SAFE_INT_MAX:
        raise InvalidRequest("the request asks for too many choices")
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "cached_prompt_tokens": 0,
        "image_units": 0,
    }


def forwarded_body(request: OpenAIRequest, *, continuous_usage: bool) -> bytes:
    """The body sent to the model server: unchanged unless streamed.

    A streamed request asks for usage at the stream's end, and, where the
    route's server reports usage on every chunk, for that too; the
    client's own stream options are kept beside them.
    """
    if not request.stream:
        return request.body
    options = dict(request.payload.get("stream_options") or {})
    options["include_usage"] = True
    if continuous_usage:
        options["continuous_usage_stats"] = True
    return json.dumps({**request.payload, "stream_options": options}).encode()


def usage_counts(usage: object) -> dict[str, int] | None:
    """An OpenAI usage block as the usage record's counts, or ``None`` where it cannot be read.

    The record's prompt tokens exclude the cached prompt tokens, which the
    block counts within its prompt tokens and states apart in
    ``prompt_tokens_details.cached_tokens``.
    """
    if not isinstance(usage, dict):
        return None
    prompt, completion = usage.get("prompt_tokens"), usage.get("completion_tokens")
    details = usage.get("prompt_tokens_details")
    cached = details.get("cached_tokens") if isinstance(details, dict) else None
    cached = 0 if cached is None else cached
    if not (_count(prompt) and _count(completion) and _count(cached)) or cached > prompt:
        return None
    return {
        "prompt_tokens": prompt - cached,
        "completion_tokens": completion,
        "cached_prompt_tokens": cached,
        "image_units": 0,
    }


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def usage_from_body(body: bytes) -> dict[str, int] | None:
    """The counts an unstreamed response's usage block reports, or ``None`` where it reports none."""
    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, ValueError):
        return None
    return usage_counts(payload.get("usage")) if isinstance(payload, dict) else None


class EventStream:
    """A server-sent-event stream read as it is relayed, one whole event at a time.

    ``feed`` takes the bytes the model server sent and answers those to relay:
    every event it completes, in order, the usage the client did not ask for
    removed — the usage-only chunk unless ``relay_usage_chunk``, and the usage
    on a chunk carrying choices unless ``relay_chunk_usage``. An event carrying
    no JSON object, ``[DONE]`` among them, is relayed as sent, and so is a
    chunk from which nothing is removed. ``finish`` answers what follows the
    last whole event.

    Read so far: ``usage``, what the usage reported says the whole response
    consumed; and ``content_deltas``, the choices relayed carrying generated
    content.

    The framing is read here rather than by an event-stream parser, which
    answers an event's fields and not its bytes: the relay passes on as sent
    every event it does not change. An event ends at a blank line written
    in one line-ending form, as the servers sending these streams write it.

    A usage on a chunk of one choice is cumulative for that choice alone, as
    vLLM's ``continuous_usage_stats`` reports it, its prompt tokens those of
    the choice's own prompt; a usage on any other chunk is the whole
    response's. A request's choices are indexed prompt by prompt,
    ``choices_per_prompt`` for each.
    """

    def __init__(self, *, relay_usage_chunk: bool, relay_chunk_usage: bool, choices_per_prompt: int = 1) -> None:
        self._relay_usage_chunk = relay_usage_chunk
        self._relay_chunk_usage = relay_chunk_usage
        self._choices_per_prompt = choices_per_prompt
        self._buffer = b""
        self._whole_usage: dict[str, int] | None = None
        self._choice_usage: dict[int, dict[str, int]] = {}
        self.content_deltas = 0

    @property
    def usage(self) -> dict[str, int] | None:
        """The whole response's usage where it was reported, else each choice's last summed, or ``None`` with neither.

        A prompt's tokens are counted once, however many choices answer it.
        """
        if self._whole_usage is not None or not self._choice_usage:
            return self._whole_usage
        by_prompt = {index // self._choices_per_prompt: counts for index, counts in self._choice_usage.items()}
        return {
            "prompt_tokens": sum(counts["prompt_tokens"] for counts in by_prompt.values()),
            "completion_tokens": sum(counts["completion_tokens"] for counts in self._choice_usage.values()),
            "cached_prompt_tokens": sum(counts["cached_prompt_tokens"] for counts in by_prompt.values()),
            "image_units": 0,
        }

    def feed(self, data: bytes) -> bytes:
        self._buffer += data
        relayed: list[bytes] = []
        while (end := _EVENT_END.search(self._buffer)) is not None:
            event, terminator = self._buffer[: end.start()], end.group()
            self._buffer = self._buffer[end.end():]
            kept = self._event(event, terminator)
            if kept is not None:
                relayed.append(kept)
        return b"".join(relayed)

    def finish(self) -> bytes:
        rest, self._buffer = self._buffer, b""
        return rest

    def _event(self, event: bytes, terminator: bytes) -> bytes | None:
        lines = _LINE_END.split(event)
        data = [line[5:].removeprefix(b" ") for line in lines if line.startswith(b"data:")]
        if not data:
            return event + terminator
        text = b"\n".join(data).decode("utf-8", errors="replace")
        try:
            chunk = json.loads(text)
        except ValueError:
            return event + terminator
        if not isinstance(chunk, dict):
            return event + terminator
        choices = chunk.get("choices")
        counts = usage_counts(chunk.get("usage"))
        if counts is not None:
            if isinstance(choices, list) and len(choices) == 1:
                self._choice_usage[_choice_index(choices[0])] = counts
            else:
                self._whole_usage = counts
        self.content_deltas += sum(_carries_content(choice) for choice in choices) if isinstance(choices, list) else 0
        if chunk.get("usage") is None:
            return event + terminator
        if not choices:
            return event + terminator if self._relay_usage_chunk else None
        if self._relay_chunk_usage:
            return event + terminator
        stripped = {name: value for name, value in chunk.items() if name != "usage"}
        # A terminator is two line endings of one form.
        newline = terminator[: len(terminator) // 2]
        others = [line for line in lines if not line.startswith(b"data:")]
        return newline.join([*others, b"data: " + json.dumps(stripped).encode()]) + terminator


def _choice_index(choice: object) -> int:
    index = choice.get("index") if isinstance(choice, dict) else None
    return index if _count(index) else 0


def _carries_content(choice: object) -> bool:
    if not isinstance(choice, dict):
        return False
    text = choice.get("text")
    if isinstance(text, str) and text:
        return True
    delta = choice.get("delta")
    if not isinstance(delta, dict):
        return False
    return any(isinstance(delta.get(name), str) and delta[name] for name in _CHAT_CONTENT_FIELDS) or bool(
        isinstance(delta.get("tool_calls"), list) and delta["tool_calls"]
    )
