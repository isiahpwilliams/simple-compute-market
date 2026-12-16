"""The inference deal records each domain-neutral stage once, in order, and each inference scenario states its own charges.

Read from source rather than collected, so a scenario is checked without its
lane's settings or services. The deal is one test, as the API-credit deal is, so
each stage's bindings have one producer: its single ``complete`` call. What each
request is charged is a literal of the scenarios' own: one that read the usage an
answer reports, or the model stub's token table, would expect whatever the stub
or the meter got wrong.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.e2e.roles.helpers.domain_deal import _STAGE_ORDER

ROLES = Path(__file__).resolve().parents[1] / "e2e" / "roles"
SCENARIOS = ROLES / "scenarios" / "inference"
SCENARIO = SCENARIOS / "test_inference_deal_buyer_cli.py"
#: Every inference scenario, with the helper their requests and reads are in.
CHARGING = (*sorted(SCENARIOS.glob("test_*.py")), ROLES / "helpers" / "inference_lane.py")


DEAL = "test_inference_full_deal"


def _tree() -> ast.Module:
    return ast.parse(SCENARIO.read_text(), filename=str(SCENARIO))


def _calls(name: str, tree: ast.AST | None = None) -> list[ast.Call]:
    """The calls of a method ``name`` in ``tree``, by default anywhere in the module."""
    calls = [
        node for node in ast.walk(tree or _tree())
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == name
    ]
    return sorted(calls, key=lambda call: (call.lineno, call.col_offset))


def test_each_stage_is_completed_once_in_the_shared_order():
    stages = [
        call.args[0].attr
        for call in _calls("complete")
        if call.args and isinstance(call.args[0], ast.Attribute)
        and isinstance(call.args[0].value, ast.Name) and call.args[0].value.id == "DealStage"
    ]

    assert stages == [stage.name for stage in _STAGE_ORDER]


def test_the_deal_is_asserted_complete_after_its_last_stage():
    (asserted,) = _calls("assert_complete")
    last = _calls("complete")[-1]

    assert asserted.lineno > last.lineno


def test_only_the_deal_s_own_test_completes_a_stage():
    (deal,) = [
        node for node in _tree().body if isinstance(node, ast.FunctionDef) and node.name == DEAL
    ]

    assert [call.lineno for call in _calls("complete")] == [
        call.lineno for call in _calls("complete", deal)
    ]


def _usage_read_or_table_imported(tree: ast.AST) -> list[int]:
    """The lines that read a ``usage`` block out of an answer, or import from the model stub."""
    lines = []
    for node in ast.walk(tree):
        modules = (
            [node.module or ""] if isinstance(node, ast.ImportFrom)
            else [alias.name for alias in node.names] if isinstance(node, ast.Import)
            else []
        )
        read = (
            node.slice if isinstance(node, ast.Subscript)
            else node.args[0] if isinstance(node, ast.Call) and node.args
            and isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "pop")
            else None
        )
        if any(module.split(".")[0] == "inference_model_stub" for module in modules) or (
            isinstance(read, ast.Constant) and read.value == "usage"
        ):
            lines.append(node.lineno)
    return lines


@pytest.mark.parametrize("source", CHARGING, ids=lambda source: source.stem)
def test_no_charge_is_read_from_an_answer_or_from_the_stub_s_table(source: Path):
    assert _usage_read_or_table_imported(ast.parse(source.read_text(), filename=str(source))) == []


def test_the_charge_check_refuses_each_way_of_reading_one():
    planted = ast.parse(
        "from inference_model_stub.app import TOKEN_TABLE\n"
        "import inference_model_stub\n"
        "answer['usage']\n"
        "answer.get('usage')\n"
        "answer['choices']\n"
    )

    assert _usage_read_or_table_imported(planted) == [1, 2, 3, 4]
