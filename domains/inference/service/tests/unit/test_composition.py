"""The service composes the site ledger over the pool authority's reader, and builds metering over the domain's pricing.

The ledger learns every pool fact from the reader it is built with. This
service delivers quotas through no host, so its reader carries no host
requirement and no pool needs a host: a requirement here would refuse every
quota declaration, which names none. Its provider declares no default delivery
deadline either, so a quota pool stating none of its own resolves none.
"""

from __future__ import annotations

from arkhai_inference.usage.evidence import (
    ExpectedInferenceUsageEvidenceV1,
    decode_signed_usage_evidence,
    verify_inference_usage_evidence,
)
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_resource_pools import ResourcePoolFacts
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from inference_service.config import MeteringSettings
from inference_service.container import InferenceUsage, build_capacity_ledger, build_metering

# A deterministic development seed for this test only; never used on any network.
SIGNER = Ed25519Signer(b"inference-metering-seed-32-byte!")
# An inference option's price as a grant pins it: 500 and 1,500 base units per
# million prompt and completion tokens and one per request, paid in credits.
PRICE = {
    "asset": "0x" + "01" * 20,
    "usage": [
        {"per": "million_prompt_tokens", "value": "500"},
        {"per": "million_completion_tokens", "value": "1500"},
        {"per": "request", "value": "1"},
    ],
    "rates": [{"field": "amount", "per": "credit", "value": "1"}],
}
TERMS = {"attestation": None, "price": PRICE}


def test_the_ledger_reads_pools_through_a_reader_with_no_host_requirement():
    session_factory = sessionmaker(bind=create_engine("sqlite://"))

    ledger = build_capacity_ledger(session_factory)

    assert isinstance(ledger._pool_facts, ResourcePoolFacts)
    assert ledger._pool_facts.host_requirement is None
    assert ledger._session_factory is session_factory


def test_the_ledgers_reader_supplies_no_provider_delivery_deadline():
    ledger = build_capacity_ledger(sessionmaker(bind=create_engine("sqlite://")))

    assert ledger._pool_facts.delivery_deadlines is None


def test_metering_prices_by_the_domain_and_signs_reports_the_signers_principal_verifies():
    metering = build_metering(SIGNER, MeteringSettings(hold_seconds=90, report_retention_days=7))
    usage = {"prompt_tokens": 1203, "completion_tokens": 311, "outcome": "completed"}
    facts = {"model_id": "llama-3.1-8b-instruct", "key_id": "ik_1", "request_id": "req-1"}

    assert isinstance(metering.usage, InferenceUsage)
    assert (metering.hold_seconds, metering.report_retention_days) == (90, 7)
    assert metering.usage.price_bound({"prompt_tokens": 1840, "completion_tokens": 512}, TERMS) == 3
    assert metering.usage.price_usage(usage, TERMS, **facts) == 3
    report = metering.usage.signed_report(
        usage,
        TERMS,
        **facts,
        debited=2,
        grant_id="grant-1",
        fulfillment_id="fulfillment-1",
        recorded_at_unix=1_794_822_300,
    )
    verified = verify_inference_usage_evidence(
        decode_signed_usage_evidence(report),
        trusted_issuers=TrustedIdentitySet(identities=(SIGNER.identity,)),
        expected=ExpectedInferenceUsageEvidenceV1.model_validate(
            {
                **facts,
                "grant_id": "grant-1",
                "fulfillment_id": "fulfillment-1",
                "price": PRICE,
                "issuer": SIGNER.identity.model_dump(mode="json"),
            }
        ),
        now_unix=1_794_822_300,
    )
    assert (verified.issuer, verified.charge, verified.debited) == (SIGNER.identity, 3, 2)
