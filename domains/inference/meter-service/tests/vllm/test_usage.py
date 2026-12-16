"""What the meter settles for a running vLLM's answers, whole and cut short.

External-process integration: the meter composed by its own ``create_app`` and
the real inference service, both in process, in front of vLLM's CPU server in a
container. A running vLLM cannot be held, so a client that leaves does so on an
event, every choice having reached it ``CHUNKS`` times, with each choice asked for
all the context leaves.

What a cut stream should cost is derived from the bytes the meter read: the
tokens ``logprobs`` gives each chunk, and each prompt's own count asked of vLLM
alone. The cumulative usage in the same chunks is what the meter itself reads, so
it is never the expectation. Each charge is the fall in the key's balance.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from tests.integration.authority import WatchedAuthority, balance, issue, load_authority, register_route, unload_authority
from tests.integration.meter import Exchange, asked, bounded, meter, payloads, running
from tests.market import PRICE, STUB_ROUTE, route_document
from tests.vllm.server import ANSWER_SECONDS, VllmServer

# One base unit a prompt token, a thousand a completion token and one a request,
# so a charge differs wherever either count does.
TERMS = {
    "attestation": None,
    "price": {
        **PRICE,
        "usage": [
            {"per": "million_prompt_tokens", "value": "1000000"},
            {"per": "million_completion_tokens", "value": "1000000000"},
            {"per": "request", "value": "1"},
        ],
    },
}
#: More than four choices of a whole context are bounded at.
QUANTITY = 5_000_000
#: How many chunks of each choice reach a client before it leaves. vLLM's count is
#: cumulative, which one chunk could not tell from a count of that chunk alone.
CHUNKS = 3
#: Of different lengths, so one prompt's count never stands for the other's.
SHORT, LONG = "Count the stars", "The old lighthouse keeper wrote in the log every night that"


def charge(prompt_tokens: int, completion_tokens: int) -> int:
    return prompt_tokens + 1000 * completion_tokens + 1


class ReadStream(httpx.AsyncByteStream):
    """An answer's body, each part kept as its reader takes it."""

    def __init__(self, body: httpx.AsyncByteStream, read: bytearray) -> None:
        self._body = body
        self._read = read

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for part in self._body:
            self._read += part
            yield part

    async def aclose(self) -> None:
        await self._body.aclose()


class Upstream(httpx.AsyncBaseTransport):
    """vLLM as the meter reaches it, keeping the bytes the meter read of its answers."""

    def __init__(self) -> None:
        self._network = httpx.AsyncHTTPTransport()
        self.read = bytearray()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await self._network.handle_async_request(request)
        return httpx.Response(
            response.status_code, headers=response.headers, extensions=response.extensions,
            stream=ReadStream(response.stream, self.read),
        )

    async def aclose(self) -> None:
        await self._network.aclose()


class Metered:
    """The meter on vLLM's one route, a key issued for it, and what passed between them."""

    def __init__(self, directory: Path, authority, vllm: VllmServer, issued, *, continuous_usage: bool) -> None:
        self._authority = authority
        self._vllm = vllm
        self._issued = issued
        self._watched = WatchedAuthority(authority)
        self.upstream = Upstream()
        self.secret = issued.secret
        self.service = meter(directory, self._watched, self.upstream, routes=[
            {"route_id": STUB_ROUTE, "upstream_base_url": vllm.base_url, "continuous_usage": continuous_usage},
        ])

    def ask(self, path: str, body: dict) -> Exchange:
        return Exchange(self.service, path, body, secret=self.secret, seconds=ANSWER_SECONDS)

    @property
    def outcomes(self) -> list[str]:
        return [usage["outcome"] for usage in self._watched.settled]

    async def charged(self) -> int:
        """The fall in the key's balance."""
        return QUANTITY - await balance(
            self._authority, self._issued, service=self._vllm.model, resource_id=STUB_ROUTE,
        )


@pytest.fixture
async def metered(vllm: VllmServer, tmp_path: Path, monkeypatch):
    """Builds the meter for a route's form of report."""
    try:
        authority = load_authority(tmp_path, monkeypatch)
        await register_route(authority, STUB_ROUTE, route_document(vllm.model, context_length=vllm.context_length))
        issued = await issue(
            authority, quantity=QUANTITY, service=vllm.model, resource_id=STUB_ROUTE, terms=TERMS,
        )
        yield lambda *, continuous_usage: Metered(
            tmp_path, authority, vllm, issued, continuous_usage=continuous_usage,
        )
    finally:
        unload_authority()


def _tokens_by_choice(read: bytes) -> Counter[int]:
    """Each choice's tokens in the whole events of ``read``, as their ``logprobs`` list them."""
    whole = read[: read.rindex(b"\n\n") + 2]
    tokens: Counter[int] = Counter()
    for chunk in payloads(whole):
        for choice in chunk["choices"]:
            tokens[choice["index"]] += len(choice["logprobs"]["tokens"])
    return tokens


@pytest.mark.parametrize(("prompts", "n"), [([SHORT], 3), ([SHORT, LONG], 2)], ids=["one-prompt", "two-prompts"])
async def test_a_client_leaving_is_charged_every_choice_s_tokens_and_each_prompt_s_once(
    vllm: VllmServer, metered, recorded, prompts: list[str], n: int,
):
    prompt_tokens = [vllm.prompt_tokens(prompt) for prompt in prompts]
    limit = vllm.context_length - max(prompt_tokens)
    served = metered(continuous_usage=True)

    async with running(served.service):
        exchange = served.ask("/v1/completions", {
            "model": vllm.model, "prompt": prompts if len(prompts) > 1 else prompts[0], "n": n, "stream": True,
            "max_tokens": limit, "ignore_eos": True, "logprobs": 0,
        })
        assert await exchange.status() == 200
        reached = dict.fromkeys(range(len(prompts) * n), 0)
        while min(reached.values()) < CHUNKS:
            for chunk in payloads(await exchange.part()):
                for choice in chunk["choices"]:
                    reached[choice["index"]] += 1
        await exchange.leave()
        await bounded(served.service.meter.idle())

    produced = _tokens_by_choice(bytes(served.upstream.read))
    completion_tokens = sum(produced.values())
    charged = await served.charged()
    recorded(f"prompts {prompt_tokens}, choices {sorted(produced.items())}, charged {charged}")
    # Cut short: a stream read whole would settle `cancelled` too, its client gone.
    assert max(produced.values()) < limit
    assert served.outcomes == ["cancelled"]
    assert charged == charge(sum(prompt_tokens), completion_tokens)


async def test_an_unstreamed_answer_is_charged_the_usage_in_its_body(vllm: VllmServer, metered, recorded):
    served = metered(continuous_usage=False)

    async with running(served.service) as client:
        answer = await bounded(
            client.post("/v1/chat/completions", **asked(served.secret, vllm.model, max_tokens=5, ignore_eos=True)),
            ANSWER_SECONDS,
        )
        await bounded(served.service.meter.idle())

    assert answer.status_code == 200
    usage = json.loads(served.upstream.read)["usage"]
    charged = await served.charged()
    recorded(f"prompt {usage['prompt_tokens']}, completion {usage['completion_tokens']}, charged {charged}")
    assert usage["completion_tokens"] == 5
    assert served.outcomes == ["completed"]
    assert charged == charge(usage["prompt_tokens"], usage["completion_tokens"])


async def test_a_stream_read_to_its_end_is_charged_the_usage_in_its_last_chunk(vllm: VllmServer, metered, recorded):
    served = metered(continuous_usage=False)

    async with running(served.service):
        request = asked(served.secret, vllm.model, max_tokens=7, ignore_eos=True, stream=True)
        exchange = served.ask("/v1/chat/completions", request["json"])
        assert await exchange.status() == 200
        await exchange.rest()
        await bounded(served.service.meter.idle())

    *chunks, last, done = payloads(bytes(served.upstream.read))
    usage = last["usage"]
    charged = await served.charged()
    recorded(f"prompt {usage['prompt_tokens']}, completion {usage['completion_tokens']}, charged {charged}")
    # The form the model stub streams in, on which every stubbed stack's charge rests.
    assert (done, last["choices"]) == ("[DONE]", [])
    assert all(chunk["choices"] and chunk.get("usage") is None for chunk in chunks)
    assert usage["completion_tokens"] == 7
    assert served.outcomes == ["completed"]
    assert charged == charge(usage["prompt_tokens"], usage["completion_tokens"])
