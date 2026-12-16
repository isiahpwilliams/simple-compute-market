"""The ``arkhai-inference`` command.

Each command's collaborators outside this process come from the module-level
factories below.
"""

from __future__ import annotations

import functools
import os
import socket
from collections.abc import Callable, Iterable
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, NoReturn

import httpx
import typer
from market_identity import CredentialProviderError, Identity
from registry_client import RegistryClientError, RegistryDescriptor, SyncRegistryClient
from storefront_client import SyncStorefrontClient

from arkhai_inference_seller.amounts import TokenAmount
from arkhai_inference_seller.checking import TIMEOUT_SECONDS, Reads, check_stack, listings_page
from arkhai_inference_seller.creation import RegistryPin, create_seller
from arkhai_inference_seller.document import Model, http_address, registry_problems
from arkhai_inference_seller.keys import read_storefront_credentials
from arkhai_inference_seller.layout import SellerDirectory
from arkhai_inference_seller.shown import printable
from arkhai_inference_seller.stack import Unrenderable, read_stated, render_stack, unrendered_changes

DISTRIBUTION = "arkhai-inference-seller"
#: The schema of a registry that lists inference models.
REGISTRY_SCHEMA = "inference"

app = typer.Typer(
    name="arkhai-inference",
    help="Generate an inference seller's Compose stack from one document, and check that it is selling.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)


def registry_bootstrap() -> Callable[..., RegistryDescriptor]:
    """How a registry no key is known for yet is read."""
    return SyncRegistryClient.bootstrap_registry_descriptor


def storefront_client() -> Callable[..., SyncStorefrontClient]:
    """How the seller's own storefront is read."""
    return SyncStorefrontClient


def registry_client() -> Callable[..., SyncRegistryClient]:
    """How the pinned registry is read."""
    return SyncRegistryClient


def resolver() -> Callable[[str], Iterable[str]]:
    """How a name's addresses are found, as any program on this host finds them."""
    return lambda host: sorted({found[4][0] for found in socket.getaddrinfo(host, None)})


def http_get() -> Callable[[str], httpx.Response]:
    """How a page no service signs is read."""
    return functools.partial(httpx.get, timeout=TIMEOUT_SECONDS)


def _print_version(requested: bool) -> None:
    if requested:
        typer.echo(f"arkhai-inference {version(DISTRIBUTION)}")
        raise typer.Exit


@app.callback()
def main(
    _version: Annotated[
        bool,
        typer.Option("--version", callback=_print_version, is_eager=True, help="Print the tool's version and exit."),
    ] = False,
) -> None:
    """Generate an inference seller's Compose stack from one document, and check that it is selling."""


@app.command()
def init(
    directory: Annotated[Path, typer.Argument(help="The directory to create. It must not exist.")],
    registry: Annotated[str, typer.Option("--registry", help="The address of the registry to list in.")],
    allow_insecure_http: Annotated[
        bool,
        typer.Option(
            "--allow-insecure-http",
            help="Read the registry over plain HTTP. For a private test: anyone on the path could name another key.",
        ),
    ] = False,
) -> None:
    """Create a seller: its directory, its three signing keys, and a document to fill in.

    The registry is read once, and the key it signs with is written into the
    document, which is the only place it changes afterwards.
    """
    if os.path.lexists(directory):
        _refuse([f"{directory} exists; name a directory to create"])
    descriptor = _read_descriptor(registry, allow_insecure_http=allow_insecure_http)
    if descriptor.schema_identity.id != REGISTRY_SCHEMA:
        _refuse(
            [
                f"{registry} lists the {printable(descriptor.schema_identity.id)} schema, "
                f"and a seller of models needs {REGISTRY_SCHEMA}"
            ]
        )
    pin = RegistryPin(
        url=descriptor.base_url,
        authority=descriptor.authority.name,
        principals=tuple(
            Identity(scheme=principal.scheme, identifier=principal.identifier)
            for principal in descriptor.authority.principals
        ),
    )
    unusable = registry_problems(pin.table())
    if unusable:
        _refuse(f"{registry} describes itself as no document can state: {problem}" for problem in unusable)
    try:
        create_seller(SellerDirectory(directory), pin)
    except OSError as exc:
        _refuse([f"{directory} could not be created: {exc.strerror}"])
    except CredentialProviderError as exc:
        _refuse([f"{directory} could not be created: {exc}"])
    typer.echo(f"Registry   {printable(descriptor.display_name)}, {pin.url}")
    typer.echo(f"Operator   {printable(descriptor.operator_identity)}")
    for principal in pin.principals:
        typer.echo(f"Key        {principal.scheme.value} {principal.identifier}")
    if descriptor.write_admission.gated:
        typer.echo("Writes     need a token, which its operator gives: state it in secrets/storefront.secrets.toml")
    else:
        typer.echo("Writes     need no token")
    typer.echo(
        f"\nCreated {directory}. It accepts an answer as the registry's under any key above: compare each with "
        "those its operator publishes.\n"
        f"Next, fill in {SellerDirectory(directory).document} and {SellerDirectory(directory).overlay}."
    )


@app.command()
def render() -> None:
    """Write the stack from seller.toml, in the directory `init` made.

    Everything wrong with the document and the secrets beside it is reported
    together, and nothing is written until all of it is right. No network is
    read, and compose.override.yml is never written.
    """
    directory = SellerDirectory(Path())
    try:
        rendering = render_stack(directory)
    except Unrenderable as exc:
        _refuse(map(str, exc.problems))
    except OSError as exc:
        _refuse([f"{exc.filename} could not be written: {exc.strerror}"])
    document = rendering.document
    for warning in rendering.warnings:
        typer.echo(f"Warning: {warning}", err=True)
    typer.echo(f"Release    {document.header.release}, with arkhai-inference {version(DISTRIBUTION)}; upgrade them together")
    typer.echo(f"Account    {rendering.account}; fund it with gas on {document.alkahest.chain}")
    typer.echo(f"Token      {document.alkahest.token}, of {document.alkahest.decimals} decimals; each amount below is in whole tokens, then in base units")
    for model in document.models:
        _show_terms(model)
    typer.echo("\nThe stack is written. Start it, or apply a change to it, with `docker compose up -d --wait`.")


@app.command()
def check(
    allow_private_addresses: Annotated[
        bool,
        typer.Option(
            "--allow-private-addresses",
            help="Accept a public name that resolves to a private address, for a stack on a private network.",
        ),
    ] = False,
) -> None:
    """Say whether the running stack is selling, as this host sees it, in the directory `init` made.

    It reads the stack through its public addresses and the registry, compares
    the rendered files with what `render` would write now, changes nothing, and
    reports everything wrong together.
    """
    directory = SellerDirectory(Path())
    missing = [directory.named(path) for path in directory.rendered if not path.is_file()]
    if missing:
        _refuse(
            [
                f"no stack is rendered here: {', '.join(missing)} missing; run `arkhai-inference render` first, in the "
                "directory `init` made"
            ]
        )
    reading = read_stated(directory)
    document, problems = reading.document, list(reading.problems)
    credentials = None if document is None else read_storefront_credentials(directory, document.registry.url, problems)
    if document is None or credentials is None:
        _refuse(map(str, problems))
    reads = Reads(storefront=storefront_client(), registry=registry_client(), addresses=resolver(), get=http_get())
    found = (
        *unrendered_changes(directory),
        *check_stack(document, credentials, reads, allow_private_addresses=allow_private_addresses),
    )
    for problem in found:
        typer.echo(str(problem), err=True)
    enabled = [model.served_model_name for model in document.models if model.sale.enabled]
    if not found:
        typer.echo(
            f"Listed at {document.registry.url} and served by the meter: {', '.join(enabled)}"
            if enabled
            else f"Every model is withdrawn: none is listed at {document.registry.url} or served by the meter."
        )
    typer.echo(
        "\nThis check ran on this host, which cannot show that another network reaches the stack. Open "
        f"{listings_page(document)} from another network, such as a phone's own: it lists what is on sale."
    )
    if found:
        raise typer.Exit(1)


def _show_terms(model: Model) -> None:
    """A model's price and limit in both forms, for the seller to confirm before either is on sale."""

    def show(term: str, amount: TokenAmount, note: str = "") -> None:
        typer.echo(f"  {term:<32}{amount.tokens} = {amount.base_units} base units{note}")

    typer.echo(f"\n{model.served_model_name}")
    show("a million prompt tokens", model.price.prompt)
    unstated = model.sale.price.cached_prompt is None
    show("a million cached prompt tokens", model.price.cached_prompt, ", the prompt price" if unstated else "")
    show("a million completion tokens", model.price.completion)
    show("on sale", model.sales_limit)
    if not model.sale.enabled:
        typer.echo("  Withdrawn: keys already sold on it stop working until it is enabled again.")


def _read_descriptor(url: str, *, allow_insecure_http: bool) -> RegistryDescriptor:
    try:
        http_address(url)
    except ValueError as exc:
        _refuse([f"--registry {exc}"])
    if not url.lower().startswith("https://") and not allow_insecure_http:
        _refuse([f"{url} is not https; --allow-insecure-http reads it anyway, for a private test"])
    try:
        return registry_bootstrap()(url, allow_insecure_http=allow_insecure_http)
    except RegistryClientError as exc:
        _refuse([f"{url} gave no registry description that can be trusted: {printable(exc.body)}"])
    # The last two are an address that names no host a request can be sent to.
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
        _refuse([f"{url} could not be read: {printable(str(exc))}"])


def _refuse(problems: Iterable[str]) -> NoReturn:
    for problem in problems:
        typer.echo(problem, err=True)
    raise typer.Exit(1)
