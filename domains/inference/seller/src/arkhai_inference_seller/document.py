"""The seller's document, ``seller.toml``, read into typed facts.

Reading collects every problem before it reports any, each naming the key it is
about, so a seller corrects the document once. A model's served facts are held to
the inference domain's route resource and its addresses to the authority's route
contract, so the document is refused for what those services would refuse.
"""

from __future__ import annotations

import ipaddress
import re
import tomllib
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Annotated, Any
from urllib.parse import urlsplit

from arkhai_api_contracts.models import RouteCapacity, RouteEndpoint
from arkhai_inference.listings.identity import model_id_from_artifact_ref
from arkhai_inference.routes import INFERENCE_ROUTE_KIND, InferenceRouteResource
from market_identity import TrustedIdentitySet
from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

from arkhai_inference_seller.amounts import DECIMAL_TEXT, TokenAmount, to_base_units

DOCUMENT_NAME = "seller.toml"
DEFAULT_STOREFRONT_LISTEN = "127.0.0.1:8103"
DEFAULT_METER_LISTEN = "127.0.0.1:8105"
METER_PATH = "/v1"

_SECTIONS = ("storefront", "meter", "registry", "alkahest")
#: The facts of a route's resource that the seller states; its kind, model id
#: and API style follow from them.
_SERVED_FACTS = (
    "served_model_name",
    "artifact_ref",
    "context_length",
    "quantization",
    "architecture",
    "supported_parameters",
    "provenance",
)

# Compose's own rule for a project name.
_PROJECT = re.compile(r"[a-z0-9][a-z0-9_-]*")
# An image repository as a reference names one: a registry host with an optional
# port, then a lowercase path, and no tag, since the stack's images append theirs.
# A value outside it would also be open to Compose's own reading of the stack's
# environment file, where a `$` is expanded and a `#` begins a comment.
_HOST_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
_PATH_PART = r"[a-z0-9]+(?:(?:\.|__?|-+)[a-z0-9]+)*"
_REPOSITORY = re.compile(
    rf"(?:{_HOST_LABEL}(?:\.{_HOST_LABEL})*(?::[0-9]+)?/)?{_PATH_PART}(?:/{_PATH_PART})*"
)
_RELEASE = re.compile(r"[A-Za-z0-9_.-]+")
_LISTEN = re.compile(r"(?:\[(?P<v6>[0-9A-Fa-f:.]+)\]|(?P<v4>[0-9.]+)):(?P<port>[0-9]{1,5})")
_CHAIN = re.compile(r"[A-Za-z0-9_-]+")
_TOKEN_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
# A word the meter's and the storefront's configuration loader acts on rather than
# reads, such as "@none" or "@int 5".
_LOADER_WORD = re.compile(r"@\w+(?: |$)")
_LOADER_WORD_REFUSAL = 'must not start with an "@" word, which the services would act on rather than read'
_RPC_SCHEMES = frozenset({"http", "https", "ws", "wss"})


@dataclass(frozen=True)
class Problem:
    """Something wrong with the document, a file beside it, or the running stack: what it is about, and what is wrong."""

    subject: str
    message: str

    def __str__(self) -> str:
        return f"{self.subject}: {self.message}"


def _matching(pattern: re.Pattern[str], message: str) -> AfterValidator:
    def check(value: str) -> str:
        if not pattern.fullmatch(value):
            raise ValueError(message)
        return value

    return AfterValidator(check)


def _stated(value: str) -> str:
    if not value or value != value.strip():
        raise ValueError("must have no surrounding whitespace")
    if _LOADER_WORD.match(value):
        raise ValueError(_LOADER_WORD_REFUSAL)
    return value


def http_address(value: str) -> str:
    """``value`` where it is an address the authority's route contract admits."""
    try:
        return RouteEndpoint(base_url=value).base_url
    except ValidationError:
        raise ValueError(
            "must be an absolute http or https URL with no credentials, query, fragment or whitespace"
        ) from None


def _listen(value: str) -> str:
    match = _LISTEN.fullmatch(value)
    if match:
        try:
            parse = ipaddress.IPv6Address if match["v6"] else ipaddress.IPv4Address
            parse(match["v6"] or match["v4"])
        except ValueError:
            match = None
    if not match or not 1 <= int(match["port"]) <= 65535:
        raise ValueError(f"must be an address and a port, such as {DEFAULT_STOREFRONT_LISTEN}")
    return value


def _meter_address(value: str) -> str:
    if not value.endswith(METER_PATH):
        raise ValueError(f"must end in {METER_PATH}, the path buyers' clients call")
    return value


def _rpc_address(value: str) -> str:
    try:
        parts = urlsplit(value)
        # Reading the port refuses one that is no number, which is what a password
        # holding an unescaped "/", "?" or "#" leaves there.
        parts.port
        usable = parts.scheme in _RPC_SCHEMES and bool(parts.hostname)
    except ValueError:
        usable = False
    if not usable or any(character.isspace() for character in value):
        raise ValueError("must be an http, https, ws or wss URL")
    # This address is written to a file every user of the host can read.
    if "@" in parts.netloc:
        raise ValueError(
            "must hold no user name or password: state the address without them here, "
            "and whole in secrets/storefront.secrets.toml"
        )
    return value


Stated = Annotated[str, AfterValidator(_stated)]
Address = Annotated[str, AfterValidator(http_address)]
Listen = Annotated[str, AfterValidator(_listen)]
Tokens = Annotated[str, _matching(DECIMAL_TEXT, 'must be plain decimal text in whole tokens, such as "0.10"')]
Pin = Annotated[
    TrustedIdentitySet,
    BeforeValidator(lambda value: {"identities": value} if isinstance(value, list) else value),
]


class _Table(BaseModel):
    """One table of the document: exactly its declared keys, with TOML's own types."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class HeaderTable(_Table):
    project: Annotated[
        str,
        _matching(_PROJECT, "must be lowercase letters, digits, hyphens and underscores, starting with a letter or digit"),
    ]
    images: Annotated[str, _matching(_REPOSITORY, "must be an image repository, with no tag")]
    release: Annotated[str, _matching(_RELEASE, "must be a marketplace release's number")]
    allow_insecure_http: bool = False


class StorefrontTable(_Table):
    public_url: Address
    listen: Listen = DEFAULT_STOREFRONT_LISTEN


class MeterTable(_Table):
    public_url: Annotated[Address, AfterValidator(_meter_address)]
    listen: Listen = DEFAULT_METER_LISTEN


class RegistryTable(_Table):
    url: Address
    authority: Stated
    principals: Pin


class AlkahestTable(_Table):
    chain: Annotated[str, _matching(_CHAIN, "must be a chain's name: letters, digits, hyphens and underscores")]
    chain_id: int = Field(gt=0)
    rpc_url: Annotated[str, AfterValidator(_rpc_address)]
    token: Annotated[str, _matching(_TOKEN_ADDRESS, "must be a token contract's address: 0x and 40 hex digits")]
    decimals: int = Field(ge=0, le=255)


class PriceTable(_Table):
    prompt: Tokens
    cached_prompt: Tokens | None = None
    completion: Tokens


class SaleTable(_Table):
    """What a model's entry states beside its served facts."""

    display_name: Stated
    upstream_base_url: Address
    continuous_usage: bool
    sales_limit: Tokens
    price: PriceTable
    enabled: bool = True


@dataclass(frozen=True)
class ModelPrice:
    """A model's usage rates, each per million tokens. ``cached_prompt`` is always set."""

    prompt: TokenAmount
    cached_prompt: TokenAmount
    completion: TokenAmount


@dataclass(frozen=True)
class Model:
    """One model on sale: its served facts, its terms, and the route identity all three services share."""

    resource: InferenceRouteResource
    route_id: str
    sale: SaleTable
    sales_limit: TokenAmount
    price: ModelPrice

    @property
    def served_model_name(self) -> str:
        return self.resource.served_model_name


@dataclass(frozen=True)
class SellerDocument:
    """A document with no problem."""

    header: HeaderTable
    storefront: StorefrontTable
    meter: MeterTable
    registry: RegistryTable
    alkahest: AlkahestTable
    models: tuple[Model, ...]


@dataclass(frozen=True)
class Reading:
    """What reading a document found.

    ``document`` is None where there is a problem. ``served_model_names`` is
    every name the document states, whatever else is wrong with it, so a caller
    can still tell which models it dropped; it is None where the document's
    models could not be read at all. ``project`` is the name the document gives
    the stack, None where it states none Compose would accept.
    """

    document: SellerDocument | None
    problems: tuple[Problem, ...] = ()
    served_model_names: frozenset[str] | None = None
    project: str | None = None


@dataclass(frozen=True)
class _Validated[T: BaseModel]:
    """One table as validated: whole, or None beside each stated value with no problem of its own.

    A check across keys reads ``sound``, so a problem in one key never hides a
    problem in another.
    """

    table: T | None
    sound: Mapping[str, Any]


def registry_problems(registry: Mapping[str, Any]) -> tuple[Problem, ...]:
    """Every problem a document stating ``registry`` as its ``[registry]`` section would have there."""
    problems: list[Problem] = []
    _section(RegistryTable, "registry", {"registry": registry}, problems)
    return tuple(problems)


def route_identity(served_model_name: str) -> str:
    """The route a served name is registered under at all three services.

    The authority admits any identity that is one path segment, so a name is its
    own identity but for what would divide or climb a path.
    """
    identity = served_model_name.replace("/", "-")
    return identity.replace(".", "-") if identity in {".", ".."} else identity


def read_document(text: str) -> Reading:
    """The document ``text`` states, or every problem in it."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        return Reading(None, (Problem(DOCUMENT_NAME, f"is not a TOML document: {exc}"),))
    problems: list[Problem] = []
    tables = {name: raw.pop(name, {}) for name in _SECTIONS}
    entries = raw.pop("models", [])
    header = _validated(HeaderTable, raw, problems, lambda key: key)
    storefront = _section(StorefrontTable, "storefront", tables, problems)
    meter = _section(MeterTable, "meter", tables, problems)
    registry = _section(RegistryTable, "registry", tables, problems)
    alkahest = _section(AlkahestTable, "alkahest", tables, problems)
    if raw.get("allow_insecure_http") is not True:
        for name, key, section in (
            ("storefront", "public_url", storefront),
            ("meter", "public_url", meter),
            ("registry", "url", registry),
        ):
            url = section.sound.get(key)
            if url is not None and not url.lower().startswith("https://"):
                problems.append(
                    Problem(
                        f"[{name}].{key}",
                        f"{url} is not https, so what buyers and you send to it crosses the network unencrypted; "
                        "state an https address, or allow_insecure_http = true for a private test",
                    )
                )
    models, names = _models(entries, alkahest.sound.get("decimals"), problems)
    project = header.sound.get("project")
    if problems:
        return Reading(None, tuple(problems), names, project)
    document = SellerDocument(
        header.table, storefront.table, meter.table, registry.table, alkahest.table, models
    )
    return Reading(document, (), names, project)


def _section[T: BaseModel](
    table: type[T], name: str, tables: Mapping[str, Any], problems: list[Problem]
) -> _Validated[T]:
    if not isinstance(tables[name], dict):
        problems.append(Problem(f"[{name}]", "must be a table"))
        return _Validated(None, {})
    return _validated(table, tables[name], problems, lambda key: f"[{name}].{key}")


def _models(
    entries: Any, decimals: int | None, problems: list[Problem]
) -> tuple[tuple[Model, ...], frozenset[str] | None]:
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        problems.append(Problem("[[models]]", "must be a list of tables"))
        return (), None
    if not entries:
        problems.append(Problem("[[models]]", "the document names no model, so there is nothing to sell"))
    models = [_model(index, entry, decimals, problems) for index, entry in enumerate(entries)]
    names = [name for entry in entries if isinstance(name := entry.get("served_model_name"), str) and name.strip()]
    for name in _repeated(names):
        problems.append(Problem(f'[[models]] "{name}"', "is stated more than once; each model has its own served_model_name"))
    distinct = dict.fromkeys(names)
    for identity in _repeated(route_identity(name) for name in distinct):
        sharing = ", ".join(f'"{name}"' for name in distinct if route_identity(name) == identity)
        problems.append(
            Problem("[[models]]", f'{sharing} would share the route identity "{identity}"; serve one under another name')
        )
    return tuple(model for model in models if model is not None), frozenset(names)


def _model(index: int, entry: dict[str, Any], decimals: int | None, problems: list[Problem]) -> Model | None:
    name = entry.get("served_model_name")
    label = f'[[models]] "{name}"' if isinstance(name, str) and name.strip() else f"[[models]] entry {index + 1}"

    def key(path: str) -> str:
        return f"{label}.{path}"

    sale = _validated(
        SaleTable, {item: value for item, value in entry.items() if item not in _SERVED_FACTS}, problems, key
    )
    resource = _resource(entry, problems, key)
    limit = sale.sound.get("sales_limit")
    sales_limit = None if limit is None or decimals is None else _sales_limit(limit, decimals, problems, key)
    if resource is None or sale.table is None or sales_limit is None or decimals is None:
        return None
    return Model(
        resource, route_identity(resource.served_model_name), sale.table, sales_limit, _price(sale.table.price, decimals)
    )


def _resource(
    entry: Mapping[str, Any], problems: list[Problem], key: Callable[[str], str]
) -> InferenceRouteResource | None:
    """The route's resource, its model id derived from the artifact reference."""
    facts = {fact: entry[fact] for fact in _SERVED_FACTS if fact in entry}
    reference = facts.get("artifact_ref")
    if isinstance(reference, str) and reference.strip():
        try:
            facts["model_id"] = model_id_from_artifact_ref(reference)
        except ValueError as exc:
            problems.append(Problem(key("artifact_ref"), f"names no model: {exc}"))
    found: list[Problem] = []
    # Strict, as the authority reads the same block.
    resource = _validated(InferenceRouteResource, {"kind": INFERENCE_ROUTE_KIND, **facts}, found, key, strict=True)
    for problem in found:
        # A model id that is absent is its artifact reference's problem, named as such already.
        if problem.subject != key("model_id"):
            problems.append(problem)
        elif "model_id" in facts:
            problems.append(Problem(key("artifact_ref"), f"names a model whose id {problem.message}"))
    name = resource.sound.get("served_model_name")
    # The authority refuses its whole route document for such a name, and so would not start.
    if name is not None and (
        name != name.strip() or any(unicodedata.category(character) == "Cc" for character in name)
    ):
        problems.append(
            Problem(key("served_model_name"), "must have no surrounding whitespace and no control character")
        )
    if name is not None and _LOADER_WORD.match(name):
        problems.append(Problem(key("served_model_name"), _LOADER_WORD_REFUSAL))
    return resource.table


def _sales_limit(
    stated: str, decimals: int, problems: list[Problem], key: Callable[[str], str]
) -> TokenAmount | None:
    limit = to_base_units(stated, decimals)
    try:
        RouteCapacity(units=limit.whole_base_units)
    except ValidationError:
        problems.append(Problem(key("sales_limit"), "is more base units than a settlement can carry"))
        return None
    except ValueError as exc:
        problems.append(Problem(key("sales_limit"), f"{stated} {exc}, which has {decimals} decimals"))
        return None
    return limit


def _price(stated: PriceTable, decimals: int) -> ModelPrice:
    prompt = to_base_units(stated.prompt, decimals)
    cached = prompt if stated.cached_prompt is None else to_base_units(stated.cached_prompt, decimals)
    return ModelPrice(prompt, cached, to_base_units(stated.completion, decimals))


def _repeated(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    repeated: dict[str, None] = {}
    for value in values:
        if value in seen:
            repeated[value] = None
        seen.add(value)
    return list(repeated)


def _validated[T: BaseModel](
    table: type[T],
    raw: Mapping[str, Any],
    problems: list[Problem],
    key: Callable[[str], str],
    *,
    strict: bool | None = None,
) -> _Validated[T]:
    """``raw`` as a ``table``, adding a problem for each key that is wrong.

    ``strict`` is for a model that does not itself refuse a value of another
    type, such as a quoted number; None leaves it to the model.
    """
    try:
        return _Validated(table.model_validate(raw, strict=strict), raw)
    except ValidationError as exc:
        errors = exc.errors(include_url=False)
    for error in errors:
        # A list whose every entry is wrong is also reported as too short.
        depth = len(error["loc"])
        if any(len(other["loc"]) > depth and other["loc"][:depth] == error["loc"] for other in errors):
            continue
        path = ".".join(str(part) for part in error["loc"] if part != "identities")
        problems.append(Problem(key(path), _message(error)))
    wrong = {error["loc"][0] for error in errors}
    return _Validated(None, {item: value for item, value in raw.items() if item not in wrong})


def _message(error: Mapping[str, Any]) -> str:
    value = error["input"]
    if error["type"] == "extra_forbidden":
        return "is not a section this tool knows" if isinstance(value, dict) else "is not a key this tool knows"
    if error["type"] == "missing":
        return "must be stated"
    if isinstance(value, str) and not value.strip():
        return "must not be blank"
    return error["msg"].removeprefix("Value error, ").replace("Input should", "should", 1)
