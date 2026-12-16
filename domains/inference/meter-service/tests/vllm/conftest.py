"""The running vLLM the tests here share, and the gate that fails when they skip.

`VLLM_GATE=1`, which `make test-vllm` sets, runs vLLM, and then a skipped test, no
test at all, or Docker, the image or the model missing fails the run. Otherwise
every test here skips, so the default suite downloads nothing.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator

import pytest

from tests.vllm.server import Unavailable, VllmServer, running

GATE = os.environ.get("VLLM_GATE") == "1"
TARGET = "make test-inference-meter-vllm"

_skipped = 0
_lines: list[str] = []


def pytest_collectreport(report: pytest.CollectReport) -> None:
    global _skipped
    _skipped += report.skipped


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    global _skipped
    _skipped += report.skipped


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    # The gate verifies the meter only by running vLLM: a skip is a failure there.
    if not GATE:
        return
    if session.testscollected == 0:
        _lines.append("VLLM_GATE=1 fails this run: it collected no test")
    elif _skipped:
        _lines.append(f"VLLM_GATE=1 fails this run: it skipped {_skipped}")
    else:
        return
    if exitstatus == 0:
        session.exitstatus = 1


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    # What ran and what each request cost, which pytest captures from a passing test.
    for line in _lines:
        terminalreporter.write_line(line)


@pytest.fixture(scope="session")
def vllm() -> Iterator[VllmServer]:
    if not GATE:
        pytest.skip(f"a running vLLM is verified by `{TARGET}`")
    try:
        with running() as server:
            _lines.append(f"vLLM: {server.provenance}")
            yield server
    except Unavailable as missing:
        pytest.fail(str(missing), pytrace=False)


@pytest.fixture
def recorded(request: pytest.FixtureRequest) -> Callable[[str], None]:
    """Adds a line to the run's summary, under the test's name."""
    return lambda line: _lines.append(f"{request.node.name}: {line}")
