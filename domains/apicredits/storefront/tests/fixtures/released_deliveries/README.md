# Deliveries the released API-credit storefronts recorded

For each release since the storefront chain's floor, the settlement evidence that
release's API-credit storefront recorded for a new-key delivery, and the request
digest the authority recorded for its grant: what a current storefront re-derives
to repeat that grant on its buyer's read. A digest it cannot reproduce is refused
`fulfillment_conflict`, leaving the delivery unreadable.

- `marketplace_0_3_0.json` — marketplace 0.3.0, `arkhai-apicredits-storefront`
  0.20.0 and `arkhai-apicredits-domain` 0.9.0.
- `marketplace_0_4_0.json` — marketplace 0.4.0, `arkhai-apicredits-storefront`
  0.23.0 and `arkhai-apicredits-domain` 0.10.0.

Each holds:
- `agreement`: the accepted Agreement's bytes;
- `settlement_evidence`: the evidence as the release's `SettlementEvidence.to_dict`
  wrote it;
- `fulfillment_id` and `request_digest`: the grant's, as the release's
  `prepare_credit_issuance_request` built them from that evidence.

The deal's parties and listing are the payment-settlement harness's
(`tests/integration/test_payment_settlement.py`), so its typed client reads it.
Every key and identifier is a deterministic development value.

The records were produced from each release's published wheels rather than from a
build of its tag, since a rebuild may resolve different dependencies than the
release shipped. For each release, in an isolated environment:

1. Install its `arkhai-apicredits-storefront` from PyPI, every distribution
   constrained to the version `domains/apicredits/storefront/uv.lock` names at the
   release's tag (`marketplace-v0.3.0`, `marketplace-v0.4.0`).
2. Run the script below with that environment's interpreter, isolated (`python -I`),
   passing the release's name (`"marketplace 0.3.0"`), and write its output as the
   release's file.

```python
"""Write one release's settlement evidence for a new-key delivery and its grant's request digest.

Run with the release's published wheels installed: the evidence is built by
the storefront's own ``settlement_evidence``, and the digest by the domain's
own ``prepare_credit_issuance_request``, as that release's settle path builds
them. Every key and identifier is a deterministic development value.
"""

import json
import sys

from apicredits_storefront.settlement_stages import settlement_evidence
from arkhai_apicredits.negotiation.terms import make_api_credits_provision_terms
from arkhai_apicredits.settlement.fulfillment import prepare_credit_issuance_request
from market_arkhai_payments.fixtures import dispute_lifecycle
from market_core.schemas import Agreement, SettlementOption, derive_settlement_option_id
from market_identity import Ed25519Signer

BUYER = Ed25519Signer(b"\x41" * 32).identity
SELLER = Ed25519Signer(b"\x42" * 32).identity
ACCEPTED_AT = "2026-01-01T00:00:00Z"
TRANSACTION = "ab" * 32
LISTING_RESOURCE = {
    "service_name": "sample", "resource_id": "svc-quota", "capacity_site_id": "quota",
    "offering_mode": "api_credits", "base_url": "http://sample.local",
}

price = {"asset": "USD/2", "rates": []}
settlement = {
    "schema": "arkhai.payments.v1",
    "payee_account": "22222222-2222-4222-8222-222222222222",
    "window": "P7D",
    "deposit_agreement": False,
}
lifecycle = dispute_lifecycle("33333333-3333-4333-8333-333333333333")
option = SettlementOption(
    option_id=derive_settlement_option_id(price=price, settlement=settlement, lifecycle=lifecycle),
    price=price, settlement=settlement, lifecycle=lifecycle,
)
terms = make_api_credits_provision_terms(quantity=3, key_mode="new")
agreement = Agreement(
    negotiation_id="neg-released", listing_id="credits-listing", listing_hash="0" * 64,
    buyer=BUYER.model_dump(mode="json"), seller=SELLER.model_dump(mode="json"),
    settlement=option, settlement_params={"payer_account": "11111111-1111-4111-8111-111111111111"},
    amount=300, asset="USD/2", duration_seconds=0,
    start_utc=ACCEPTED_AT, accepted_at=ACCEPTED_AT, provision_terms=terms.model_dump(mode="json"),
)
raw = agreement.model_dump_json(exclude_none=True).encode()
evidence = settlement_evidence(
    agreement, raw, reference=TRANSACTION, status="verified",
    source={"transaction_id": TRANSACTION}, order={"listing_resource": LISTING_RESOURCE},
)
request = prepare_credit_issuance_request(evidence=evidence)
json.dump(
    {
        "release": sys.argv[1],
        "agreement": raw.decode(),
        "settlement_evidence": evidence.to_dict(),
        "fulfillment_id": request.fulfillment_id,
        "request_digest": request.request_digest,
    },
    sys.stdout, indent=2, sort_keys=True,
)
sys.stdout.write("\n")
```

The two releases wrote the same record but for its `release`. A record is
regenerated only to correct it against its release; a later release since the floor
adds its own.
