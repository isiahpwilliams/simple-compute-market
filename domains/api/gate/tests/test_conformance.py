"""The Python gate reproduces the shared conformance session."""

from __future__ import annotations

import copy

import pytest

from conformance_runner import load_session, run_session


async def test_recorded_session_matches():
    await run_session(load_session())


def _restated(name_prefix: str, balance: int | None) -> dict:
    """The session with the first step named ``name_prefix`` stating ``balance``."""
    session = copy.deepcopy(load_session())
    step = next(step for step in session["steps"] if step["name"].startswith(name_prefix))
    step["expect"]["balance"] = balance
    return session


@pytest.mark.parametrize(
    ("name_prefix", "balance"),
    [
        ("fourth request", 1),
        ("fourth request", None),
        ("an exhausted key short-circuits", 0),
    ],
    ids=["another-number", "none-where-one-is-carried", "one-where-none-is-carried"],
)
async def test_a_body_differing_from_the_stated_balance_fails_the_step(name_prefix, balance):
    with pytest.raises(AssertionError, match=r"\] balance: "):
        await run_session(_restated(name_prefix, balance))
