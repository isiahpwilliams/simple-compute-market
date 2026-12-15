"""The meter's image: built from digest-pinned bases, its settings left to the configuration it is given."""

from __future__ import annotations

import re
from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parents[2] / "Dockerfile"
# The shared loader's resolver variables; every other setting is the configuration's.
RESOLVERS = {"CONFIG_DIRECTORY", "ACTIVE_PROFILES"}


def _lines() -> list[str]:
    return DOCKERFILE.read_text().splitlines()


def test_every_base_is_pinned_to_a_digest():
    bases = [line for line in _lines() if line.startswith("FROM ")]

    assert bases
    assert all(re.search(r"@sha256:[0-9a-f]{64}\b", line) for line in bases), bases


def test_the_image_records_the_wheelhouse_it_was_built_from():
    lines = _lines()
    runtime = next(index for index, line in enumerate(lines) if " AS runtime" in line)
    declared = [index for index, line in enumerate(lines) if line == "ARG WHEELHOUSE_DIGEST"]
    copied = next(index for index, line in enumerate(lines) if line.startswith("COPY .dist/"))
    labelled = next(index for index, line in enumerate(lines) if "org.arkhai.wheelhouse-digest" in line)
    first_cross_stage_copy = next(index for index, line in enumerate(lines) if line.startswith("COPY --from="))

    assert any(index < copied for index in declared) and any(runtime < index < labelled for index in declared)
    assert runtime < labelled < first_cross_stage_copy


def test_the_runtime_image_sets_only_the_resolver_variables():
    runtime = _lines()[next(index for index, line in enumerate(_lines()) if " AS runtime" in line):]
    # Every name an ENV instruction sets, however many it sets at once.
    set_names = {
        name for line in runtime if line.startswith("ENV ") for name in re.findall(r"([A-Z_][A-Z0-9_]*)=", line)
    }

    assert set_names - {"PATH"} <= RESOLVERS
    assert "CONFIG_DIRECTORY" in set_names
    assert not any(name.startswith("INFERENCE_METER") for name in set_names)
