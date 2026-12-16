"""An opening: the one write the repository is handed, and the listing the seller negotiates against."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from market_core import SettlementStageTable
from market_negotiation_runtime import NegotiationTerms, OpeningWrite
from market_policy.listing_source import ListingSourceVerdict

from arkhai_api.purchase import provision_terms_model
from arkhai_api_selling.negotiation import (
    RoundSettings,
    build_negotiation_runtime,
    default_seller_round_hook,
    open_negotiation,
)
from arkhai_api_selling.persistence import TERMS_TABLE
from tests.bundles import BUYER, CLAIMANT, DOMAIN, EXAMPLE


class _Repository:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def open_negotiation(self, *, thread, message, domain_writes=None) -> int:
        self.calls.append({"thread": thread, "message": message, "domain_writes": domain_writes})
        return 0


def _write(terms) -> OpeningWrite:
    opening = SimpleNamespace(negotiation_id="neg-1", terms=NegotiationTerms(decoded=terms, wire=None))
    return OpeningWrite(thread={"negotiation_id": "neg-1"}, message={"negotiation_id": "neg-1"}, opening=opening)


def _terms_table() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        f"CREATE TABLE {TERMS_TABLE} (negotiation_id TEXT PRIMARY KEY, quantity INTEGER NOT NULL, "
        "key_mode TEXT NOT NULL DEFAULT 'new', key_id TEXT)"
    )
    return conn


async def test_the_terms_are_written_in_the_repositorys_opening_transaction():
    repository = _Repository()
    terms = provision_terms_model(EXAMPLE.kind).purchase(quantity=3, key_mode="existing", key_id="ak_1")

    await open_negotiation(repository, _write(terms))

    (call,) = repository.calls
    assert call["thread"] == {"negotiation_id": "neg-1"}
    assert call["message"] == {"negotiation_id": "neg-1"}
    conn = _terms_table()
    call["domain_writes"](conn)
    assert conn.execute(f"SELECT negotiation_id, quantity, key_mode, key_id FROM {TERMS_TABLE}").fetchall() == [
        ("neg-1", 3, "existing", "ak_1")
    ]


async def test_an_opening_without_a_quantity_writes_no_terms():
    repository = _Repository()

    await open_negotiation(repository, _write(None))

    (call,) = repository.calls
    assert call["domain_writes"] is None


# Placeholder development addresses, never used on a public network.
_TOKEN = "0x" + "01" * 20
_ESCROW = "0x" + "11" * 20
_DEMAND = {"chain_name": "anvil", "arbiter": "0x" + "22" * 20, "demand_data": {"recipient": "0x" + "33" * 20}}
_ESCROW_ENTRY = {
    "chain_name": "anvil", "escrow_address": _ESCROW, "literal_fields": {"token": _TOKEN},
    "rates": [{"field": "amount", "per": "credit", "value": "2"}], "demand": _DEMAND,
}


def _record() -> dict:
    """A stored listing publishing no accepted escrow: its escrow sits under its option."""
    return {
        "listing_id": "lst-1", "status": "open",
        "listing_resource": {"product": "svc", "quota": "q-1"},
        "settlement_options": [{"option_id": "a" * 64, "settlement": {"schema": "escrow.test", "accepted_escrow": _ESCROW_ENTRY}}],
    }


def _view(record: dict) -> dict:
    """The record listing its option's escrow as its own, with a resource of its own so the two cannot be confused."""
    return {
        **record, "accepted_escrows": [_ESCROW_ENTRY], "demands": [_DEMAND],
        "listing_resource": {"product": "view", "quota": "q-1"},
    }


def _repository(record: dict) -> AsyncMock:
    """The store an opening reads its listing from and records its acceptance in."""
    repository = AsyncMock()
    repository.load_listing.return_value = record
    repository.is_listing_paused.return_value = False
    return repository


def _escrow(view=None) -> MagicMock:
    """An escrow acceptance building no artifacts; it answers ``negotiation_listing`` only when given ``view``."""
    methods = ["offer", "accept"] + (["negotiation_listing"] if view is not None else [])
    escrow = MagicMock(spec=methods)
    escrow.offer.return_value = {}
    escrow.accept.return_value = {}
    if view is not None:
        escrow.negotiation_listing.side_effect = view
    return escrow


def _runtime(escrow, *, normalized: list, seen: list):
    def normalize(proposal, accepted):
        normalized.append(accepted)
        return dict(proposal)

    capacity = AsyncMock()
    capacity.snapshot.return_value = None
    chain = default_seller_round_hook(EXAMPLE, capacity, floor_key="example.min_price", normalize_escrow_proposal=normalize)

    async def round_hook(*, listing, **kwargs):
        seen.append(listing)
        return await chain(listing=listing, **kwargs)

    async def source_matches(_repository, _listing_id):
        return ListingSourceVerdict("matches")

    return build_negotiation_runtime(
        EXAMPLE, DOMAIN, stages=SettlementStageTable({}),
        round_settings=lambda: RoundSettings(floor_key="example.min_price"),
        capacity_client=lambda _repository: None, key_lookup=None,
        storefront_is_paused=lambda: False, listing_source_check=source_matches,
        stage_event=lambda *_args, **_kwargs: None, escrow=escrow, seller_round_hook=round_hook,
    )


_PROPOSAL = {
    "chain_name": "anvil", "escrow_address": _ESCROW, "literal_fields": {"token": _TOKEN},
    "fields": {"token": _TOKEN, "amount": 6}, "demand": _DEMAND, "expiration_unix": 1_800_000_000,
}


def wire(identity) -> dict:
    return identity.model_dump(mode="json")


def _record_digest(record: dict) -> str:
    return hashlib.sha256(json.dumps(record, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


async def _open(runtime, repository):
    return await runtime.start(
        repository=repository, listing_id="lst-1", buyer_principal=BUYER,
        seller_principal=CLAIMANT, actor_principal=BUYER, proposal=_PROPOSAL,
        terms=provision_terms_model(EXAMPLE.kind).purchase(quantity=3),
        seller_agent_url="https://seller.invalid", buyer_agent_url="https://buyer.invalid",
    )


async def test_an_escrow_acceptance_answering_another_listing_has_the_seller_negotiate_against_it():
    record = _record()
    repository = _repository(record)
    escrow = _escrow(_view)
    normalized: list = []
    seen: list = []

    response = await _open(_runtime(escrow, normalized=normalized, seen=seen), repository)

    # The seller's policies, the round-zero normalization and the reference
    # amount read the escrow acceptance's listing: the guards pass a proposal
    # for the escrow only that listing lists, and the reference amount scales
    # its rate of 2 by the quantity of 3.
    assert seen == [_view(record)]
    assert normalized == [[_ESCROW_ENTRY]]
    assert response["action"] == "accept"
    assert repository.open_negotiation.await_args.kwargs["thread"]["our_initial_price"] == 6
    # What is stored, hashed and recorded is the record.
    assert escrow.accept.call_args.args[0].listing_record is record
    assert response["agreement"].listing_hash == _record_digest(record)
    assert repository.save_domain_artifact.await_args.kwargs["value"] == {
        "listing_resource": {"product": "svc", "quota": "q-1", "url": None, "offering_mode": None}
    }


async def test_a_continuation_negotiates_against_the_escrow_acceptances_listing():
    record = _record()
    repository = _repository(record)
    repository.load_negotiation_thread_row.return_value = {
        "negotiation_id": "neg-1", "our_listing_id": "lst-1", "terminal_state": None,
        "buyer_principal": wire(BUYER), "seller_principal": wire(CLAIMANT),
        "buyer_escrow_proposal": _PROPOSAL,
        "provision_terms": provision_terms_model(EXAMPLE.kind).purchase(quantity=3).model_dump(mode="json"),
    }
    repository.load_negotiation_thread.return_value = [
        {"round": 0, "sender_role": "buyer", "sender_principal": wire(BUYER), "action_taken": "make_offer", "proposed_price": 6},
        {"round": 1, "sender_role": "seller", "sender_principal": wire(CLAIMANT), "action_taken": "counter_offer", "proposed_price": 6},
    ]
    repository.load_credit_terms.return_value = {"quantity": 3, "key_mode": "new", "key_id": None}
    escrow = _escrow(_view)

    response = await _runtime(escrow, normalized=[], seen=[]).continue_negotiation(
        repository=repository, negotiation_id="neg-1", buyer_action="accept", buyer_proposal=None,
        buyer_reason=None, buyer_principal=BUYER, actor_principal=BUYER, actor_role="buyer",
    )

    # The resumed thread's reference amount is the view's rate of 2 × 3 credits.
    assert repository.save_negotiation_message.await_args.kwargs["our_price"] == 6
    acceptance = escrow.accept.call_args.args[0]
    assert acceptance.listing == _view(record)
    assert acceptance.listing_record is record
    assert response["agreement"].listing_hash == _record_digest(record)


async def test_an_escrow_acceptance_without_the_method_negotiates_against_the_record_itself():
    record = _view(_record())
    seen: list = []

    response = await _open(_runtime(_escrow(), normalized=[], seen=seen), _repository(record))

    assert response["action"] == "accept"
    (listing,) = seen
    assert listing is record
