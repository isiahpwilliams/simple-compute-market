"""What both suites need of the process they run in."""

from __future__ import annotations

import os

import pytest


@pytest.fixture
def umask():
    """Sets the process's umask, as a seller's shell does, and restores it."""
    previous = os.umask(0o022)
    yield os.umask
    os.umask(previous)
