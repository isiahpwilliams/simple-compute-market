"""The service composes the site ledger over the pool authority's reader, and metering over the domain's pricing.

The ledger learns every pool fact from the reader it is built with. This
service delivers quotas through no host, so its reader carries no host
requirement and no pool needs a host: a requirement here would refuse every
quota declaration, which names none. Its provider declares no default delivery
deadline either, so a quota pool stating none of its own resolves none.
"""

from __future__ import annotations

from arkhai_inference.usage.evidence import decode_signed_usage_evidence
from market_identity import Ed25519Signer
from market_resource_pools import ResourcePoolFacts
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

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


def test_metering_prices_by_the_domain_and_signs_with_the_services_credential():
    metering = build_metering(SIGNER)
    usage = {"prompt_tokens": 1203, "completion_tokens": 311, "outcome": "completed"}

    assert isinstance(metering.usage, InferenceUsage)
    assert (metering.hold_seconds, metering.report_retention_days) == (600, None)
    assert metering.usage.price_bound({"prompt_tokens": 1840, "completion_tokens": 512}, TERMS) == 3
    assert metering.usage.price_usage(usage, TERMS, model_id="m", key_id="ik_1", request_id="r-1") == 3
    report = metering.usage.signed_report(
        usage,
        TERMS,
        model_id="m",
        key_id="ik_1",
        request_id="r-1",
        debited=2,
        grant_id="g-1",
        fulfillment_id="g-1",
        recorded_at_unix=1_794_822_300,
    )
    evidence = decode_signed_usage_evidence(report)
    assert (evidence.body.issuer, evidence.body.charge, evidence.body.debited) == (SIGNER.identity, 3, 2)
