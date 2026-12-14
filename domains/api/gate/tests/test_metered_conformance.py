"""The Python gate reproduces the metered conformance trace, and the shared session trace carries no metered step."""

from __future__ import annotations

import copy

import pytest

from conformance_runner import load_session, run_metered_session

METERED = "metered.json"


async def test_the_metered_trace_replays():
    await run_metered_session(load_session(METERED))


def _restated(name_prefix: str, path: tuple[str, ...], value) -> dict:
    """The metered trace with the first step named ``name_prefix`` stating ``value`` at ``path``."""
    trace = copy.deepcopy(load_session(METERED))
    step = next(step for step in trace["steps"] if step["name"].startswith(name_prefix))
    *parents, last = path
    for part in parents:
        step = step[part]
    step[last] = value
    return trace


@pytest.mark.parametrize(
    ("name_prefix", "path", "value", "match"),
    [
        ("a bound beyond", ("expect", "available"), None, r"\] available: "),
        ("a bound beyond", ("expect", "required"), 499, r"\] required: "),
        ("a settle whose answer is lost", ("settle_calls",), 1, r"\] settle calls: "),
        ("a settle whose answer is lost", ("expect", "result", "duplicate"), False, r"\] settle duplicate: "),
        ("a bound is held on", ("sent",), [{"request_id": "req-held", "bound": {"units": 11}}], r"\] sent: "),
        ("a settle the service never", ("settle_calls",), 2, r"\] settle calls: "),
        ("a settle whose answer is lost, then", ("settle_calls",), 2, r"\] settle calls: "),
        ("a bound is held on", ("expect", "hold_seconds"), 59, r"\] hold_seconds: "),
        ("the unserved request is released", ("settle_calls",), 1, r"\] settle calls: "),
    ],
    ids=[
        "an-allowance-where-none-is-stated",
        "another-required-amount",
        "a-lost-answer-not-resent",
        "a-resent-settle-not-a-duplicate",
        "another-bound-sent",
        "another-attempt-count",
        "an-in-progress-answer-not-resent",
        "another-hold-period",
        "a-release-that-settles",
    ],
)
async def test_a_trace_stating_another_exchange_than_the_gate_makes_fails_the_step(name_prefix, path, value, match):
    with pytest.raises(AssertionError, match=match):
        await run_metered_session(_restated(name_prefix, path, value))


def test_the_session_trace_carries_no_metered_step():
    session = load_session()

    assert set(session["service"]) == {"verify", "consume"}
    assert all("action" not in step and "sent" not in step for step in session["steps"])
