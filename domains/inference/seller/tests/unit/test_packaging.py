"""The tool installs on a host that only writes files: no service, storefront or chain package."""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
SERVICES = {"inference_service", "inference_meter_service"}
#: The one storefront package a tool that reads a storefront needs: its client.
STOREFRONT_CLIENT = "storefront_client"


def _is_composed(name: str) -> bool:
    """Whether a distribution or import package is a service's, a storefront's or the chain's."""
    root = name.replace("-", "_").removeprefix("arkhai_")
    return (
        root in SERVICES
        or "alkahest" in root
        or root.startswith("api_selling")
        or ("storefront" in root and not root.endswith(STOREFRONT_CLIENT))
    )


def _imported_roots(module: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(ast.parse(module.read_text())):
        if isinstance(node, ast.Import):
            roots |= {alias.name.partition(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.partition(".")[0])
    return roots


def test_no_module_imports_a_service_a_storefront_or_the_chain():
    modules = sorted((PROJECT / "src").rglob("*.py"))

    assert modules
    for module in modules:
        assert not {root for root in _imported_roots(module) if _is_composed(root)}, module.name


def test_no_installed_dependency_reaches_a_service_or_the_chain():
    packages = {package["name"]: package for package in tomllib.loads((PROJECT / "uv.lock").read_text())["package"]}
    reached: set[str] = set()
    waiting = ["arkhai-inference-seller"]
    while waiting:
        name = waiting.pop()
        if name not in reached:
            reached.add(name)
            waiting += [dependency["name"] for dependency in packages[name].get("dependencies", [])]

    assert "arkhai-inference-domain" in reached
    assert not {name for name in reached if _is_composed(name)}


def test_the_services_the_tests_load_are_among_what_the_rule_refuses():
    composed = {"arkhai-inference-service", "arkhai-inference-meter-service", "arkhai-inference-storefront"}
    composed |= {"arkhai-kit-alkahest", "arkhai-core-storefront", "arkhai-kit-storefront", "arkhai-api-selling"}

    assert all(_is_composed(name) for name in composed)
    assert not _is_composed("arkhai-core-storefront-client")
