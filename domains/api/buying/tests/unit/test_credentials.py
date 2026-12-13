"""What a buyer may log or print of a delivered credential: its public fields and its errors' text."""

from __future__ import annotations

import json

import pytest
from core_buyer.negotiation_client import AuthenticatedHTTPError

from arkhai_api_buying.credentials import error_text, public_fields, public_text

# A canary secret for these tests only; it is not a real key.
_CREDENTIALS = {"key_id": "ak_1", "secret": "sk_canary", "base_url": "http://api", "balance": 3}


def test_public_fields_strips_the_secret_at_any_depth():
    body = {
        "status": "ready",
        "body": {"tenant_credentials": dict(_CREDENTIALS)},
        "history": [{"tenant_credentials": dict(_CREDENTIALS)}],
        "secret": "kept: not a delivered credential",
    }

    public = public_fields(body)

    assert "sk_canary" not in json.dumps(public)
    assert public["body"]["tenant_credentials"] == {"key_id": "ak_1", "base_url": "http://api", "balance": 3}
    assert public["secret"] == body["secret"]

def test_error_text_never_quotes_a_seller_error_body():
    body = {"status": "ready", "tenant_credentials": dict(_CREDENTIALS)}
    exc = AuthenticatedHTTPError(
        f"GET http://seller/api/v1/settle/x/status -> authenticated HTTP 409: {json.dumps(body)}",
        status_code=409, body=body,
    )

    text = error_text(exc)

    assert "sk_canary" not in text
    assert text == "GET http://seller/api/v1/settle/x/status -> authenticated HTTP 409"


@pytest.mark.parametrize(
    "text",
    [
        'refused: {"tenant_credentials": {"secret": "sk_canary", "key_id": "ak_1"}}',
        "refused: {'secret': 'sk_canary'}",
        'truncated: {"secret": "sk_can',
    ],
)
def test_public_text_redacts_a_quoted_secret(text):
    assert "sk_can" not in public_text(text)
