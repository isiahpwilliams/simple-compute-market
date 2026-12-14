"""The library's settlement composition, assembled over real SQLite from what a storefront passes."""

from __future__ import annotations

import pytest
from arkhai_api.evidence import ExpectedIssuanceEvidenceV1, IssuanceEvidenceError
from market_core import SettlementStageTable
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_core.schemas import derive_settlement_option_id
from market_resource_pools_contracts import ResolvedPool
from market_resource_pools_contracts.backing import BACKED
from market_settlement_runtime import MechanismReadiness, MechanismRegistration
from market_storefront_kit.dispute_configuration import RegistryDisputePolicy
from pydantic import BaseModel, ConfigDict

from arkhai_api_selling.evidence_store import IssuanceEvidenceRepository, IssuanceEvidenceService
from arkhai_api_selling.listings import OfferSettlementTerms
from arkhai_api_selling.offers import Offer
from arkhai_api_selling.quota_listing import QuotaPool
from arkhai_api_selling.settlement_composition import build_selling_settlement_composition
from tests.bundles import BUYER, CLAIMANT, DOMAIN, EXAMPLE, ISSUER, create_tables

# Deterministic development key; never use it on a public network.
OTHER = Ed25519Signer(bytes(range(4, 36)))
COMMITTED_AT = 1_700_000_000
_EXPECTED_FIELDS = (
    "condition_anchor", "obligation_ref", "fulfillment_id", "grant_id", "service", "resource_id",
    "quantity", "key_mode", "key_id", "owner", "buyer", "claimant", "issuer", "request_digest",
)


class _Section(BaseModel):
    enabled: bool = False


class _PublicationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Stage:
    """A seller stage that records what the builder asks of it and refuses a configuration when told to."""

    def __init__(self, refusal: str | None = None) -> None:
        self.validated: list = []
        self.clients_built = 0
        self._refusal = refusal

    def registration(self) -> MechanismRegistration:
        return MechanismRegistration(
            mechanism_id="example.v1", config_key="example", config_model=_Section,
            roles=frozenset({"seller"}), preflight=lambda *_a, **_k: None, client_factory=None,
            option_builder=lambda *_a, **_k: {}, buyer_compatibility=lambda *_a, **_k: True,
            clause_fields=(), publication_input_model=_PublicationInput,
            publication_input_validator=lambda *_a, **_k: None,
        )

    def validate_configuration(self, settlement_config):
        self.validated.append(settlement_config)
        if self._refusal:
            raise ValueError(self._refusal)

    def client(self, _resources):
        self.clients_built += 1
        return "example-client"

    def servicing(self, _settlement_config):
        return "example-servicing"


STAGED = {"priority": ["example.v1"], "example": {"enabled": True}}


def _compose(db_path, resources=None, *, stages=None, configuration=None, **options):
    return build_selling_settlement_composition(
        contributions=EXAMPLE,
        stages=SettlementStageTable({} if stages is None else stages),
        domain=DOMAIN,
        database_path=str(db_path),
        settlement_configuration={} if configuration is None else configuration,
        resources={"chains": {}} if resources is None else resources,
        signer=ISSUER,
        credits_client=object(),
        failure_policy=None,
        worker_id="example-storefront:test",
        servicing_interval_seconds=60,
        on_event=lambda _event, _fields: None,
        **options,
    )


def _body(service, signer):
    return service.body(
        condition_anchor="condition:1",
        obligation_ref="obligation:1",
        fulfillment_id="example-fulfillment.v1:" + "a" * 64,
        grant_id="example-fulfillment.v1:" + "a" * 64,
        service="alpha",
        resource_id="quota-a",
        quantity=5,
        key_mode="new",
        key_id="ak_public",
        owner=BUYER,
        buyer=BUYER,
        claimant=CLAIMANT,
        issuer=signer.identity,
        committed_at_unix=COMMITTED_AT,
        request_digest="sha256:" + "b" * 64,
    )


def _expected(body):
    return ExpectedIssuanceEvidenceV1(
        **{name: getattr(body, name) for name in _EXPECTED_FIELDS},
        funding_expiration_unix=COMMITTED_AT + 3600,
    )


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "storefront.db"
    create_tables(path)
    return path


def test_a_composition_without_a_dispute_policy_offers_no_dispute_authority(db_path):
    resources = {"chains": {}}
    composition = _compose(db_path, resources)

    assert composition.local_principal == ISSUER.identity
    assert composition.contributions is EXAMPLE and composition.domain is DOMAIN
    assert composition.mechanism_clients == {} and composition.servicing == {}
    assert composition.mechanism_resources is resources
    assert composition.disputes.for_publication() == RegistryDisputePolicy.from_document({}).for_publication()
    assert composition.dispute_interfaces == frozenset()


def test_a_composition_with_a_dispute_policy_carries_it_and_its_interfaces(db_path):
    disputes = RegistryDisputePolicy.from_document({})

    composition = _compose(db_path, disputes=disputes, dispute_interfaces=frozenset({"example.mediation.v1"}))

    assert composition.disputes is disputes
    assert composition.dispute_interfaces == frozenset({"example.mediation.v1"})


def test_the_evidence_service_trusts_only_the_signer_passed(db_path):
    composition = _compose(db_path)
    own = _body(composition.evidence_service, ISSUER)
    published = composition.evidence_service.publish(own)
    other = IssuanceEvidenceService(
        IssuanceEvidenceRepository(str(db_path), EXAMPLE),
        contributions=EXAMPLE,
        signer=OTHER,
        trusted_issuers=TrustedIdentitySet(identities=(OTHER.identity,)),
    )
    another_fulfillment = "example-fulfillment.v1:" + "c" * 64
    foreign_body = _body(other, OTHER).model_copy(
        update={"fulfillment_id": another_fulfillment, "grant_id": another_fulfillment}
    )
    foreign = other.publish(foreign_body)

    assert composition.evidence_service.resolve_verified(
        published.evidence_digest, expected=_expected(own)
    ) == published.evidence
    with pytest.raises(IssuanceEvidenceError, match="issuer is not trusted"):
        composition.evidence_service.resolve_verified(foreign.evidence_digest, expected=_expected(foreign_body))


def test_each_stage_validates_the_resolved_configuration_before_its_client_is_built(db_path):
    stage = _Stage()

    composition = _compose(db_path, stages={"example.v1": stage}, configuration=STAGED)

    assert stage.validated == [composition.settlement_config]
    assert composition.settlement_config.priority == ("example.v1",)
    assert composition.mechanism_clients == {"example.v1": "example-client"}
    assert composition.servicing == {"example.v1": "example-servicing"}


def test_a_configuration_a_stage_refuses_builds_nothing(db_path):
    stage = _Stage(refusal="contradicts itself")

    with pytest.raises(ValueError, match="contradicts itself"):
        _compose(db_path, stages={"example.v1": stage}, configuration=STAGED)
    assert stage.clients_built == 0


# ---------------------------------------------------------------------------
# A clause compiled by an escrow mechanism, with and without that mechanism named
# ---------------------------------------------------------------------------

_WIRE = {"chain_name": "dev", "escrow_address": "0x" + "34" * 20}


def _escrow_compiling_option_builder(_section, _readiness, resources, _role):
    """An escrow mechanism's builder: the option, and the escrow wire it compiles beside it."""
    del resources
    settlement = {"schema": "example.v1", "accepted_escrow": {**_WIRE, "demand": {"chain_name": "dev"}}}
    price = {"asset": "usd", "rates": [{"field": "amount", "per": "credit", "value": "1"}]}
    option = {"option_id": derive_settlement_option_id(price=price, settlement=settlement),
              "price": price, "settlement": settlement}
    return {"accepted_escrows": [dict(_WIRE)], "settlement_options": [option]}


class _EscrowStage(_Stage):
    fulfils_through_capacity = True

    def readiness_resources(self, _clauses, _resources):
        return {}

    def validate_publication(self, _resources):
        return None

    def registration(self) -> MechanismRegistration:
        async def preflight(*_args, **_kwargs):
            return MechanismReadiness(mechanism="example.v1", configured=True, enabled=True, ready=True)

        return MechanismRegistration(
            mechanism_id="example.v1", config_key="example", config_model=_Section,
            roles=frozenset({"seller"}), preflight=preflight, client_factory=None,
            option_builder=_escrow_compiling_option_builder, buyer_compatibility=lambda *_a, **_k: True,
            clause_fields=(), publication_input_model=_PublicationInput,
            publication_input_validator=lambda _section, value, _role: _PublicationInput.model_validate(value),
        )


@pytest.mark.parametrize("escrow_mechanism", [None, "example.v1"], ids=["none", "named"])
async def test_a_compiled_escrow_is_published_only_under_a_named_escrow_mechanism(db_path, escrow_mechanism):
    composition = _compose(db_path, stages={"example.v1": _EscrowStage()}, configuration=STAGED)
    terms = OfferSettlementTerms(
        composition=lambda: composition,
        seller_principal=lambda: CLAIMANT,
        settlement_defaults=lambda: (),
        escrow_mechanism=escrow_mechanism,
        release_conditions=lambda escrows, *, readiness: [{"chain_name": e["chain_name"]} for e in escrows],
    )
    candidate = {
        "offer": Offer(service_identity="alpha", settlement_clauses=({"mechanism": "example.v1", "asset": "usd"},)),
        "pool": QuotaPool("default", ResolvedPool(BACKED, frozenset({"example"}), True)),
        "resource_id": "quota-a",
    }

    payload = await terms(candidate)

    (option,) = payload.settlement_options
    assert option["settlement"]["accepted_escrow"]["escrow_address"] == _WIRE["escrow_address"]
    if escrow_mechanism is None:
        assert (payload.accepted_escrows, payload.demands) == ((), ())
    else:
        assert payload.accepted_escrows == (_WIRE,)
        assert payload.demands == ({"chain_name": "dev"},)
