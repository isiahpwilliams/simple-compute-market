"""What a stream is settled with, from what was read of it and how its reading ended."""

from __future__ import annotations

import pytest
from arkhai_inference.openai import EventStream

from inference_meter_service.measurement import StreamEnd, failed, streamed_usage, unmeasured, unstreamed_usage

USAGE = {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15}
COUNTS = {"prompt_tokens": 12, "completion_tokens": 3, "cached_prompt_tokens": 0, "image_units": 0}


def _read(*events: bytes) -> EventStream:
    stream = EventStream(relay_usage_chunk=False, relay_chunk_usage=False)
    for item in events:
        stream.feed(item)
    return stream


def _delta(content: str) -> bytes:
    return b'data: {"choices":[{"index":0,"delta":{"content":"' + content.encode() + b'"}}]}\n\n'


USAGE_CHUNK = b'data: {"choices":[],"usage":{"prompt_tokens":12,"completion_tokens":3,"total_tokens":15}}\n\n'


@pytest.mark.parametrize(("end", "outcome"), [
    (StreamEnd(ended=True, client_left=False), "completed"),
    (StreamEnd(ended=True, client_left=True), "cancelled"),
    (StreamEnd(ended=False, client_left=False), "cancelled"),
])
def test_a_stream_reporting_usage_is_settled_from_it(end: StreamEnd, outcome: str):
    assert streamed_usage(_read(_delta("a"), USAGE_CHUNK), end) == {**COUNTS, "outcome": outcome}


def test_a_stream_read_to_its_end_with_no_usage_is_unmeasured():
    assert streamed_usage(_read(_delta("a")), StreamEnd(ended=True, client_left=False)) == unmeasured()


def test_a_stream_cut_off_with_no_usage_is_charged_its_content_bearing_deltas_alone():
    events = _read(_delta("a"), _delta(""), _delta("b"))

    assert streamed_usage(events, StreamEnd(ended=False, client_left=False)) == {
        "prompt_tokens": 0, "completion_tokens": 2, "cached_prompt_tokens": 0, "image_units": 0,
        "outcome": "cancelled",
    }


def test_an_answer_read_whole_is_failed_unless_2xx_and_unmeasured_without_usage():
    assert unstreamed_usage(False, COUNTS) == failed()
    assert unstreamed_usage(True, None) == unmeasured()
    assert unstreamed_usage(True, COUNTS) == {**COUNTS, "outcome": "completed"}
