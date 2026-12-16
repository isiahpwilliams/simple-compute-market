"""What the inference scenarios share: the purchase, the request, what each stage reads
of its effects, and what it programs at the model stub.

A charge or a refusal is asserted through ``KeyReads``, one per seller: the balance the
buyer reads of its own keys at the storefront that sold them, beside the stub's journal
of what reached it. No charge is read from an answer, or from the stub's token table.

A stage installs a rule at the stub only through ``programmed``, which deletes it
however the stage ends. The payments and mediation doubles' rules are deleted when
their module ends (``lane_doubles.lane_double_rules``); the stub's match any chat
request, so one left to the module's end would hold or refuse the requests of the
stages after its own. Nothing here reads the lane's settings.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx
from arkhai_api_client import SyncAuthorityClient
from arkhai_api_contracts.models import OwnerKey
from arkhai_inference.usage import InferenceUsageEvidenceBodyV1, decode_signed_usage_evidence
from lane_double_controls import ControlClient, Rule, RuleView
from storefront_client import SyncStorefrontClient
from storefront_client.models import ListingSummary

from tests.e2e.roles.buyer_cli import BuyerCli
from tests.e2e.roles.helpers.compute_deal import advance_storefront, assert_storefront_loops_held
from tests.e2e.roles.helpers.domain_deal import assert_market_run_succeeded

#: The development chain's MockERC20, the token every offer of the lane settles in
#: (``storefront.inference.lane.toml``, ``storefront.inference.lane-second.toml``).
LANE_TOKEN = "0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0"
#: The first seller's usage rates, in credits (``storefront.inference.lane.toml``,
#: one base unit a credit): 100000000000000.25 a prompt token and
#: 2000000000000000 a completion token.
MILLION_PROMPT_TOKENS = 100_000_000_000_000_250_000
MILLION_COMPLETION_TOKENS = 2_000_000_000_000_000_000_000
#: The deal's query: the model, and an option in the lane's token at no more than those
#: rates: the inference schema's version-3 filters, met within one option.
MODEL_QUERY = (
    f'model_id="arkhai/stub-instruct" option_asset in [{LANE_TOKEN}] '
    f"prompt_rate<={MILLION_PROMPT_TOKENS} completion_rate<={MILLION_COMPLETION_TOKENS}"
)
SERVED_MODEL = "stub-instruct"

# Sent as these bytes, whose length is the most prompt tokens it is admitted on,
# and ``max_tokens`` the most completion tokens.
HELLO = b'{"model": "stub-instruct", "max_tokens": 8, "messages": [{"role": "user", "content": "hello"}]}'
# What the first seller charges HELLO, which the stub answers with 12 prompt and 5
# completion tokens:
# 12 * 100000000000000.25 + 5 * 2000000000000000 = 1200000000000003 + 10000000000000000.
HELLO_CHARGE = 11_200_000_000_000_003

#: The most reports the authority answers in one page.
REPORTS_PAGE = 1000


@contextmanager
def programmed(stub: ControlClient, rule: Rule) -> Iterator[Callable[[], RuleView]]:
    """``rule`` on the model stub for the block, yielding a read of its matched and waiting counts.

    Deleted as the block ends, whatever its outcome, which also releases any
    stream it still holds.
    """

    def view() -> RuleView:
        listed = [view for view in stub.rules().rules if view.rule.rule_id == rule.rule_id]
        assert len(listed) == 1, f"the model stub lists rule {rule.rule_id} {len(listed)} times"
        return listed[0]

    stub.install_rule(rule)
    try:
        yield view
    finally:
        stub.delete_rule(rule.rule_id)


def key_usage_reports(operator: SyncAuthorityClient, key_id: str) -> list[InferenceUsageEvidenceBodyV1]:
    """What the authority's signed usage reports state of ``key_id``'s requests, oldest first.

    Every page is read, since a report names its key only inside its evidence.
    """
    bodies, after = [], 0
    while reports := operator.list_usage_reports(after=after, limit=REPORTS_PAGE).reports:
        bodies += [decode_signed_usage_evidence(report.evidence).body for report in reports]
        after = reports[-1].position
    return [body for body in bodies if body.record.key_id == key_id]


def derived_listings(storefront_admin: SyncStorefrontClient) -> list[ListingSummary]:
    """A storefront's open listings once its chain probe and then a derivation pass are
    stepped, so discovery reads them instead of racing the derivation's timer."""
    assert_storefront_loops_held(storefront_admin)
    advance_storefront(storefront_admin, "alkahest-chain-probe")
    advance_storefront(storefront_admin, "listing-derivation")
    return storefront_admin.list_listings(status="open").listings


def stub_reply(prompt: str) -> str:
    """The model stub's reply to ``prompt``: a digest of it, so any change shows."""
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    return f"Stub reply {digest[:8]} {digest[8:16]} {digest[16:24]}."


def buy_credits(cli: BuyerCli, *key: str, quantity: int, query: str = MODEL_QUERY) -> Any:
    """One `market inference buy` of ``quantity`` credits into ``key``, run to its end."""
    run = cli.run([
        "inference", "buy",
        "--quantity", str(quantity),
        *key,
        "--resource", query,
        "--max-matches", "5",
        "--max-rounds", "10",
        "--poll-interval", "1.0",
        "--settlement-timeout", "300",
        "--expiration", "3600",
        "--yes",
    ], timeout=320.0)
    assert_market_run_succeeded(run, command=f"market inference buy {' '.join(key)}")
    return run


@dataclass
class BoughtKey:
    """A key the scenario bought, as its client holds it, and what it should hold and have been charged."""

    key_id: str
    #: Kept out of a failed assertion's report, which prints the key.
    secret: str = field(repr=False)
    base_url: str
    balance: int
    charged: int = 0

    def charge(self, amount: int) -> None:
        self.balance -= amount
        self.charged += amount


def bearer(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"}


def chat(base_url: str, secret: str, body: bytes) -> httpx.Response:
    with httpx.Client(timeout=15) as client:
        return client.post(f"{base_url.rstrip('/')}/chat/completions", headers=bearer(secret), content=body)


@dataclass(frozen=True)
class KeyReads:
    """What a stage reads the effects of a request at one seller through: the
    buyer's keys at that seller's storefront, and the stub's journal."""

    keys: Callable[[], dict[str, OwnerKey]]
    stub: ControlClient

    @contextmanager
    def reaching_the_model(self, *bodies: dict[str, Any]) -> Iterator[None]:
        """The block's requests reach the model server as exactly ``bodies``, none with an ``Authorization`` header."""
        last = self.stub.journal().last
        yield
        entries = self.stub.journal(after=last).entries
        reached = [(entry.path, entry.body, entry.authorization) for entry in entries]
        expected = [("/v1/chat/completions", body, False) for body in bodies]
        assert reached == expected, f"the model server received {reached}, not {expected}"

    def holds(self, key: BoughtKey) -> OwnerKey:
        """The key as one read of the buyer's keys answers it, holding what it should."""
        held = self.keys()[key.key_id]
        assert held.balance == key.balance, f"holds {held.balance}, not {key.balance}: {held}"
        return held

    def answered(self, key: BoughtKey, body: bytes, *, charge: int) -> None:
        """``body`` is admitted at once, answered by the model, and charged ``charge``."""
        request = json.loads(body)
        with self.reaching_the_model(request):
            response = chat(key.base_url, key.secret, body)
        assert response.status_code == 200, f"{response.status_code}: {response.text}"
        reply = response.json()["choices"][0]["message"]["content"]
        assert reply == stub_reply(request["messages"][0]["content"]), reply
        key.charge(charge)
        self.holds(key)

    def refused(self, key: BoughtKey, body: bytes, *, status: int, answer: dict[str, Any]) -> None:
        """``body`` is refused with exactly ``status`` and ``answer``, reaches no
        model server, and leaves the key as it was."""
        with self.reaching_the_model():
            response = chat(key.base_url, key.secret, body)
        assert (response.status_code, response.json()) == (status, answer), (
            f"answered {response.status_code} {response.text}, not {status} {answer}"
        )
        self.holds(key)
