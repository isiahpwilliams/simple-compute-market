"""The control token file the stub's environment names, and what refuses its start."""

from __future__ import annotations

import pytest

from inference_model_stub.app import configured_app


@pytest.mark.parametrize("held", [None, "", " \n", "two tokens"])
def test_a_control_token_file_holding_no_single_token_refuses_the_start(tmp_path, held):
    token_file = tmp_path / "token"
    if held is not None:
        token_file.write_text(held)

    with pytest.raises(ValueError, match="MODEL_STUB_CONTROL_TOKEN_FILE"):
        configured_app({"MODEL_STUB_CONTROL_TOKEN_FILE": str(token_file)})
