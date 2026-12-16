"""The stack rendered from a seller's document: what is written, and what stops it from being written.

Nothing is written where anything is wrong, and a file whose content is
unchanged is left as it is.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from arkhai_inference_seller import services
from arkhai_inference_seller.document import (
    DOCUMENT_NAME,
    Problem,
    Reading,
    SellerDocument,
    read_document,
    route_identity,
)
from arkhai_inference_seller.keys import MOUNTED_MODE, open_to_containers, read_secrets
from arkhai_inference_seller.layout import SECRETS_NAME, SellerDirectory

#: The variable Compose takes a stack's name from, after which it names the volumes.
PROJECT_VARIABLE = "COMPOSE_PROJECT_NAME"

_WITHDRAW = (
    "was rendered before and the document no longer names it; state it again with `enabled = false` to stop "
    "selling it, since its route stays on sale until it is disabled"
)


class Unrenderable(Exception):
    """Every problem that keeps a stack from being rendered."""

    def __init__(self, problems: tuple[Problem, ...]) -> None:
        super().__init__("; ".join(map(str, problems)))
        self.problems = problems


@dataclass(frozen=True)
class Rendering:
    """A stack as rendered: the document it came from, the account that sells, and what to warn of."""

    document: SellerDocument
    account: str
    warnings: tuple[str, ...]


def render_stack(directory: SellerDirectory) -> Rendering:
    """Write the stack ``directory``'s document describes, or raise ``Unrenderable`` and write nothing."""
    rendering, contents = _rendered(directory)
    open_to_containers(directory)
    for path, content in contents.items():
        _write(path, content)
    return rendering


def unrendered_changes(directory: SellerDirectory) -> tuple[Problem, ...]:
    """What keeps the files rendered in ``directory`` from being the ones a render would write now, writing none."""
    try:
        _, contents = _rendered(directory)
        changed = [directory.named(path) for path, content in contents.items() if not _holds(path, content)]
    except Unrenderable as exc:
        return exc.problems
    except OSError as exc:
        return (Problem(directory.named(Path(exc.filename)), f"could not be read: {exc.strerror}"),)
    if not changed:
        return ()
    return (
        Problem(
            ", ".join(changed),
            f"not what `arkhai-inference render` writes now: since the last one, {DOCUMENT_NAME}, a file in {SECRETS_NAME}/, "
            "this tool or the file named here has changed, and the stack may sell on other terms than the document's; "
            "`arkhai-inference render`, then `docker compose up -d --wait`, applies the document as it stands",
        ),
    )


def _rendered(directory: SellerDirectory) -> tuple[Rendering, dict[Path, bytes]]:
    """The stack ``directory``'s document describes, and what each file of it holds."""
    reading = read_stated(directory)
    problems = list(reading.problems)
    problems += _renamed_project(directory, reading.project)
    dropped, warnings = _dropped_models(directory, reading.served_model_names)
    problems += dropped
    credentials = read_secrets(directory, problems)
    if reading.document is None or credentials is None or problems:
        raise Unrenderable(tuple(problems))
    document, principals = reading.document, credentials.principals
    contents = {
        directory.route_definitions: services.route_definitions(document),
        directory.authority_profile: services.authority_profile(principals),
        directory.meter_profile: services.meter_profile(document, principals),
        directory.storefront_document: services.storefront_document(document, principals),
        directory.compose: packaged_compose(),
    }
    contents[directory.environment] = _environment(directory, document, contents)
    return Rendering(document, credentials.account, warnings), contents


def packaged_compose() -> bytes:
    """The one Compose file every seller runs."""
    return files("arkhai_inference_seller").joinpath("compose.yml").read_bytes()


def read_stated(directory: SellerDirectory) -> Reading:
    """The seller's document as ``directory`` holds it, or every problem in it."""
    try:
        text = directory.document.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return Reading(None, (Problem(DOCUMENT_NAME, "is not UTF-8 text"),))
    except OSError as exc:
        return Reading(
            None, (Problem(DOCUMENT_NAME, f"could not be read here: {exc.strerror}; run this in the directory `init` made"),)
        )
    return read_document(text)


def _renamed_project(directory: SellerDirectory, project: str | None) -> list[Problem]:
    """A problem where the document names another project than the stack was rendered under.

    Compose names the volumes after the project, so under another name the stack
    would start with empty databases.
    """
    rendered = _rendered_before(directory.environment, _project_of)
    if project is None or rendered is None or project == rendered:
        return []
    environment = directory.named(directory.environment)
    return [
        Problem(
            "project",
            f'is "{project}", and this stack was rendered as "{rendered}", which names the volumes its databases are in: '
            f'under another name it starts with empty ones, and every key sold on it stops working. State "{rendered}" '
            f"again. To start anew instead, run `docker compose down`, then delete {environment}",
        )
    ]


def _project_of(environment_text: str) -> str:
    """The project a ``.env`` rendered before names."""
    variables = dict(line.partition("=")[::2] for line in environment_text.splitlines())
    return variables[PROJECT_VARIABLE]


def _dropped_models(
    directory: SellerDirectory, names: frozenset[str] | None
) -> tuple[list[Problem], tuple[str, ...]]:
    """A problem for each model rendered before that ``names`` lacks, and a warning where that cannot be told.

    The authority keeps a route its document stops naming, so a model dropped
    in silence would stay on sale.
    """
    if names is None:
        return [], ()
    models = _rendered_before(directory.route_definitions, services.rendered_models)
    stated = {route_identity(name): name for name in names}
    if models is not None:
        return [
            Problem(
                f'[[models]] "{name}"',
                f'was rendered before under the route "{route}", which "{stated[route]}" would now take, and a route '
                "does not change what it serves; state the model under the name it had"
                if route in stated
                else _WITHDRAW,
            )
            for route, name in models.items()
            if name not in names
        ], ()
    routes = _rendered_before(directory.meter_profile, services.rendered_routes)
    if routes is not None:
        return [Problem(f'[[models]] the model of route "{route}"', _WITHDRAW) for route in routes if route not in stated], ()
    if not any(path.exists() for path in directory.rendered):
        return [], ()
    missing = f"{directory.named(directory.route_definitions)} and {directory.named(directory.meter_profile)}"
    return [], (
        f"{missing} are missing or unreadable, so a model rendered before and since dropped from {DOCUMENT_NAME} cannot "
        "be named. Any such model is still on sale: state it again with `enabled = false`",
    )


def _rendered_before[T](path: Path, read: Callable[[str], T]) -> T | None:
    """What ``read`` finds in a file rendered before, or None where it is missing or is not one."""
    try:
        return read(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _environment(directory: SellerDirectory, document: SellerDocument, contents: Mapping[Path, bytes]) -> bytes:
    """The variables the Compose file reads, each particular to this seller.

    A service's digest covers every file its container is given, so Compose
    replaces the container when one of them changes.
    """
    header = document.header

    def image(name: str) -> str:
        return f"{header.images}:{name}-{header.release}"

    def digest(name: str) -> str:
        combined = hashlib.sha256()
        for path in directory.given[name]:
            content = contents[path] if path in contents else path.read_bytes()
            combined.update(hashlib.sha256(content).digest())
        return combined.hexdigest()

    variables = {
        PROJECT_VARIABLE: header.project,
        "SELLER_AUTHORITY_IMAGE": image("inference-service"),
        "SELLER_METER_IMAGE": image("inference-meter"),
        "SELLER_STOREFRONT_IMAGE": image("inference-storefront"),
        "SELLER_METER_LISTEN": document.meter.listen,
        "SELLER_STOREFRONT_LISTEN": document.storefront.listen,
        "SELLER_AUTHORITY_DIGEST": digest("inference-service"),
        "SELLER_METER_DIGEST": digest("inference-meter"),
        "SELLER_STOREFRONT_DIGEST": digest("inference-storefront"),
    }
    lines = [f"# Written by `arkhai-inference render` from {DOCUMENT_NAME}; change that instead."]
    lines += [f"{name}={value}" for name, value in variables.items()]
    return ("\n".join(lines) + "\n").encode()


def _holds(path: Path, content: bytes) -> bool:
    return path.is_file() and path.read_bytes() == content


def _write(path: Path, content: bytes) -> None:
    """Replace ``path`` whole where its content differs, readable to the containers whatever the umask."""
    if not _holds(path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        staged = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
        try:
            staged.write_bytes(content)
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)
    path.chmod(MOUNTED_MODE)
