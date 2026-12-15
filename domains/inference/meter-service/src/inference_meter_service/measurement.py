"""What a forwarded request is settled with, from how its response ended.

A settle carries the usage record's counts and an outcome:

- ``completed``: a response read to its end, from the usage it reported.
- ``cancelled``: a stream whose client left, or one not read to its end — the
  meter's deadline cut it off, or its model server broke it off — from the
  usage reported; where none was, from the content-bearing deltas the meter
  read, as that many completion tokens and no prompt tokens. Each such delta
  carries at least one whole token, so the count never charges a token not
  produced.
- ``failed``: a non-2xx answer, a transport failure before a stream began or
  before another answer was read whole, or an error of the meter's own;
  charged nothing.
- ``unmeasured``: a 2xx answer read to its end that reported no usage, or a
  request cut off at the deadline that was not streamed or whose stream had not
  begun; charged nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from arkhai_inference.openai import EventStream

_NOTHING = {"prompt_tokens": 0, "completion_tokens": 0, "cached_prompt_tokens": 0, "image_units": 0}


@dataclass(frozen=True)
class StreamEnd:
    """How a stream's reading ended: read to its end or not, and whether its client had left."""

    ended: bool
    client_left: bool


def failed() -> dict[str, Any]:
    return {**_NOTHING, "outcome": "failed"}


def unmeasured() -> dict[str, Any]:
    return {**_NOTHING, "outcome": "unmeasured"}


def unstreamed_usage(success: bool, counts: dict[str, int] | None) -> dict[str, Any]:
    """An answer read whole: ``failed`` unless 2xx, else ``completed`` with ``counts``, or ``unmeasured`` with none."""
    if not success:
        return failed()
    if counts is None:
        return unmeasured()
    return {**counts, "outcome": "completed"}


def streamed_usage(events: EventStream, end: StreamEnd) -> dict[str, Any]:
    """A 2xx stream's settle from what ``events`` read of it and how its reading ended."""
    if events.usage is not None:
        outcome = "completed" if end.ended and not end.client_left else "cancelled"
        return {**events.usage, "outcome": outcome}
    if end.ended:
        return unmeasured()
    return {**_NOTHING, "completion_tokens": events.content_deltas, "outcome": "cancelled"}
