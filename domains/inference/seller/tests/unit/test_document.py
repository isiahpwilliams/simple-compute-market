"""The seller's document: what it holds, its defaults, and every problem named together."""

from __future__ import annotations

import pytest
from arkhai_api_contracts.models import Route
from arkhai_inference.listings.pricing import (
    CACHED_PROMPT_RATE,
    COMPLETION_RATE,
    PROMPT_RATE,
    validate_price,
)
from arkhai_inference_seller.document import read_document, route_identity
from market_core.schemas import SettlementPrice
from documents import DOCUMENT, MODEL, SECTIONS, named, replaced


def _problems(text: str) -> dict[str, str]:
    reading = read_document(text)
    assert reading.document is None
    return {problem.subject: problem.message for problem in reading.problems}


def _document(text: str):
    reading = read_document(text)
    assert reading.problems == ()
    return reading.document


def test_a_complete_document_is_read_whole():
    document = _document(DOCUMENT)

    assert document.header.project == "my-seller-3f9a1c"
    assert (document.header.images, document.header.release) == ("images.example/arkhai", "1.2.3")
    assert document.registry.authority == "example-registry"
    assert document.alkahest.chain_id == 84532
    (model,) = document.models
    assert model.resource.model_id == "qwen/qwen2.5-7b-instruct"
    assert model.route_id == "qwen2.5-7b-instruct"
    assert model.sales_limit.base_units == "5000000000"


def test_optional_keys_have_their_defaults():
    document = _document(DOCUMENT)

    assert document.storefront.listen == "127.0.0.1:8103"
    assert document.meter.listen == "127.0.0.1:8105"
    assert document.header.allow_insecure_http is False
    assert document.models[0].sale.enabled is True


def test_optional_keys_are_read_where_stated():
    document = _document(
        replaced(
            DOCUMENT,
            ('release = "1.2.3"', 'release = "1.2.3"\nallow_insecure_http = true'),
            ('"https://market.seller.example"', '"http://market.seller.example"\nlisten = "[::1]:9000"'),
            ('"https://api.seller.example/v1"', '"http://api.seller.example/v1"\nlisten = "10.0.0.4:80"'),
            ("continuous_usage     = true", "continuous_usage = true\nenabled = false"),
        )
    )

    assert document.storefront.listen == "[::1]:9000"
    assert document.meter.listen == "10.0.0.4:80"
    assert document.models[0].sale.enabled is False


@pytest.mark.parametrize(
    ("old", "new", "subject", "message"),
    [
        ('release = "1.2.3"', 'release = "1.2.3"\nmystery = 1', "mystery", "is not a key"),
        ("[alkahest]", "[payments]\nkey = 1\n[alkahest]", "payments", "is not a section"),
        ('"https://rpc.example"', '"https://rpc.example"\ngas = 1', "[alkahest].gas", "is not a key"),
        ('images  = "images.example/arkhai"\n', "", "images", "must be stated"),
        ('release = "1.2.3"', 'release = " "', "release", "must not be blank"),
        ('release = "1.2.3"', 'release = "$TAG"', "release", "release's number"),
        ('"images.example/arkhai"', '"images example"', "images", "image repository"),
        ('"images.example/arkhai"', '"images.example/Arkhai"', "images", "image repository"),
        ('"images.example/arkhai"', '"images.example/arkhai:latest"', "images", "with no tag"),
        ('"images.example/arkhai"', '"images.example/arkhai:"', "images", "with no tag"),
        ('"my-seller-3f9a1c"', '"My Seller"', "project", "lowercase letters"),
        ('"https://market.seller.example"', '""', "[storefront].public_url", "must not be blank"),
        ('"https://market.seller.example"', '"market.seller.example"', "[storefront].public_url", "absolute http"),
        (
            '"https://market.seller.example"',
            '"http://market.seller.example"',
            "[storefront].public_url",
            "http://market.seller.example is not https",
        ),
        (
            '"https://api.seller.example/v1"',
            '"http://api.seller.example/v1"',
            "[meter].public_url",
            "http://api.seller.example/v1 is not https",
        ),
        ('"https://registry.example"', '"http://registry.example"', "[registry].url", "is not https"),
        ('"https://api.seller.example/v1"', '"https://api.seller.example"', "[meter].public_url", "must end in /v1"),
        ('authority  = "example-registry"', 'authority = ""', "[registry].authority", "must not be blank"),
        ('scheme = "ed25519"', 'scheme = "eip191"', "[registry].principals.0.identifier", "hexadecimal address"),
        ("chain_id = 84532", 'chain_id = ""', "[alkahest].chain_id", "must not be blank"),
        ("decimals = 6", "decimals = 256", "[alkahest].decimals", "less than or equal to 255"),
        ('"https://rpc.example"', '"rpc.example"', "[alkahest].rpc_url", "http, https, ws or wss"),
        ('"https://rpc.example"', '"https://"', "[alkahest].rpc_url", "http, https, ws or wss"),
        ('"https://rpc.example"', '"https://rpc example"', "[alkahest].rpc_url", "http, https, ws or wss"),
        ('"https://rpc.example"', '"https://user:pass/word@rpc.example"', "[alkahest].rpc_url", "http, https, ws or wss"),
        (f'token    = "0x{"11" * 20}"', 'token = "0x11"', "[alkahest].token", "token contract's address"),
    ],
)
def test_a_problem_outside_the_models_names_its_key(old, new, subject, message):
    problems = _problems(replaced(DOCUMENT, (old, new)))

    assert list(problems) == [subject]
    assert message in problems[subject]


@pytest.mark.parametrize("address", ["https://user:canary@rpc.example", "https://canary@rpc.example", "wss://:canary@rpc.example/v2"])
def test_a_node_address_with_credentials_is_sent_to_the_secret_overlay(address):
    problems = _problems(replaced(DOCUMENT, ('"https://rpc.example"', f'"{address}"')))

    assert list(problems) == ["[alkahest].rpc_url"]
    assert "secrets/storefront.secrets.toml" in problems["[alkahest].rpc_url"]
    assert "canary" not in problems["[alkahest].rpc_url"]


@pytest.mark.parametrize("listen", ["8103", "127.0.0.1", "localhost:8103", "127.0.0.1:0", "127.0.0.1:65536", "300.0.0.1:80", "::1:80"])
def test_a_listen_is_an_address_and_a_port(listen):
    problems = _problems(replaced(DOCUMENT, ("[meter]", f'listen = "{listen}"\n[meter]')))

    assert "an address and a port" in problems["[storefront].listen"]


@pytest.mark.parametrize(
    ("old", "new", "key", "message"),
    [
        ('"hf://Qwen/Qwen2.5-7B-Instruct"', '"Qwen2.5"', "artifact_ref", "names no model"),
        ('"hf://Qwen/Qwen2.5-7B-Instruct"', '""', "artifact_ref", "must not be blank"),
        ('artifact_ref         = "hf://Qwen/Qwen2.5-7B-Instruct"\n', "", "artifact_ref", "must be stated"),
        ('"hf://Qwen/Qwen2.5-7B-Instruct"', f'"hf://{"a" * 200}/{"b" * 100}"', "artifact_ref", "names a model whose id"),
        ("32768", "0", "context_length", "greater than 0"),
        ("32768", '"32768"', "context_length", "valid integer"),
        ("32768", "true", "context_length", "valid integer"),
        ('quantization         = "none"', 'quantization = "q9"', "quantization", "'none'"),
        ('modality = "text->text"', 'modality = ""', "architecture.modality", "must not be blank"),
        ('"self-hosted"', '"borrowed"', "provenance", "'resold'"),
        ('display_name         = "Qwen2.5 7B Instruct"\n', "", "display_name", "must be stated"),
        ('"Qwen2.5 7B Instruct"', '"@none"', "display_name", 'must not start with an "@" word'),
        ('"Qwen2.5 7B Instruct"', '"@title qwen chat"', "display_name", 'must not start with an "@" word'),
        ('"http://vllm:8000/v1"', '"http://user:pw@vllm:8000/v1"', "upstream_base_url", "no credentials"),
        ("continuous_usage     = true", 'continuous_usage = "yes"', "continuous_usage", "valid boolean"),
        ('"5000"', '"5000.0000001"', "sales_limit", "finer than one base unit"),
        ('"5000"', "5000", "sales_limit", "valid string"),
        ('"5000"', f'"1{"0" * 80}"', "sales_limit", "more base units than"),
        ('prompt = "0.10", cached', "prompt = 0.10, cached", "price.prompt", "valid string"),
        ('completion = "0.40"', 'completion = "1e-1"', "price.completion", "plain decimal text"),
        ("continuous_usage     = true", 'continuous_usage = true\nmodel_id = "a/b"', "model_id", "is not a key"),
    ],
)
def test_a_problem_in_a_model_names_the_model_and_its_key(old, new, key, message):
    problems = _problems(replaced(DOCUMENT, (old, new)))

    assert list(problems) == [f'[[models]] "qwen2.5-7b-instruct".{key}']
    assert message in next(iter(problems.values()))


def test_a_model_with_no_served_name_is_named_by_its_place():
    problems = _problems(SECTIONS + named("first") + named(""))

    assert problems == {"[[models]] entry 2.served_model_name": "must not be blank"}


@pytest.mark.parametrize("name", ["@none", "@int 5", "@note hi"])
def test_a_served_name_a_configuration_loader_would_act_on_is_refused(name):
    assert 'must not start with an "@" word' in next(iter(_problems(SECTIONS + named(name)).values()))


def test_a_served_name_under_an_at_signed_owner_is_accepted():
    assert read_document(SECTIONS + named("@cf/meta/llama")).problems == ()


@pytest.mark.parametrize("name", [" padded", "bell\\u0007"])
def test_a_served_name_the_authority_would_not_start_with_is_refused(name):
    assert "no surrounding whitespace" in next(iter(_problems(SECTIONS + named(name)).values()))


def test_a_document_naming_no_model_is_refused():
    for text in (SECTIONS, "models = []\n" + SECTIONS):
        assert "names no model" in _problems(text)["[[models]]"]


def test_two_models_may_not_share_a_served_name():
    assert "more than once" in _problems(DOCUMENT + MODEL)['[[models]] "qwen2.5-7b-instruct"']


def test_two_models_may_not_share_a_route_identity():
    message = _problems(SECTIONS + named("org/model") + named("org-model"))["[[models]]"]

    assert '"org/model", "org-model" would share the route identity "org-model"' in message


def test_a_text_that_is_not_toml_is_one_problem():
    assert list(_problems("project = ")) == ["seller.toml"]


def test_every_problem_is_named_at_once():
    problems = _problems(
        replaced(
            DOCUMENT,
            ('release = "1.2.3"', 'release = ""'),
            ("[alkahest]", "[payments]\nkey = 1\n[alkahest]"),
            ('"https://api.seller.example/v1"', '"http://api.seller.example/v1"'),
            ('"5000"', '"0.0000001"'),
            ("32768", "-1"),
        )
        + named("other", replaced(MODEL, ('"hf://Qwen/Qwen2.5-7B-Instruct"', '"Qwen2.5"')))
    )

    assert set(problems) == {
        "payments",
        "release",
        "[meter].public_url",
        '[[models]] "qwen2.5-7b-instruct".sales_limit',
        '[[models]] "qwen2.5-7b-instruct".context_length',
        '[[models]] "other".artifact_ref',
    }


SALES_LIMIT = '[[models]] "qwen2.5-7b-instruct".sales_limit'
FINER = ('"5000"', '"0.0000001"')


@pytest.mark.parametrize(
    ("changes", "subjects"),
    [
        ((('"https://rpc.example"', '""'), FINER), {"[alkahest].rpc_url", SALES_LIMIT}),
        (
            (('"Qwen2.5 7B Instruct"', '""'), FINER),
            {'[[models]] "qwen2.5-7b-instruct".display_name', SALES_LIMIT},
        ),
        (
            (('"https://market.seller.example"', '"http://market.seller.example"\nlisten = "8103"'),),
            {"[storefront].listen", "[storefront].public_url"},
        ),
        (
            (('"example-registry"', '""'), ('"https://registry.example"', '"http://registry.example"')),
            {"[registry].authority", "[registry].url"},
        ),
        (
            (("32768", "0"), ('"qwen2.5-7b-instruct"', '" qwen"')),
            {'[[models]] " qwen".context_length', '[[models]] " qwen".served_model_name'},
        ),
    ],
)
def test_a_problem_in_one_key_hides_no_problem_in_another(changes, subjects):
    assert set(_problems(replaced(DOCUMENT, *changes))) == subjects


@pytest.mark.parametrize(
    "images",
    ["arkhai", "images.example/team/arkhai", "localhost:5000/arkhai", "Images.Example:443/a-b/c_d"],
)
def test_an_image_repository_is_read_as_stated(images):
    document = _document(replaced(DOCUMENT, ('"images.example/arkhai"', f'"{images}"')))

    assert document.header.images == images


def test_a_blank_optional_key_is_refused_as_blank():
    problems = _problems(replaced(DOCUMENT, ("[meter]", 'listen = ""\n[meter]')))

    assert problems == {"[storefront].listen": "must not be blank"}


def test_an_absent_section_names_each_key_it_owes():
    problems = _problems(MODEL)

    assert {"project", "images", "release", "[storefront].public_url", "[alkahest].decimals"} <= set(problems)
    assert set(problems.values()) == {"must be stated"}


def test_the_served_names_of_a_document_with_problems_are_still_read():
    reading = read_document(replaced(SECTIONS, ('release = "1.2.3"', "")) + named("first") + named("second"))

    assert reading.document is None
    assert reading.served_model_names == {"first", "second"}


@pytest.mark.parametrize("name", ["org/model", "a/b/c", ".", "..", "/", "qwen2.5-7b-instruct", "名前", "x" * 255])
def test_a_route_identity_is_one_the_authority_admits(name):
    identity = route_identity(name)

    route = Route(
        route_id=identity,
        pool_id="default",
        capacity={"units": 1},
        endpoint={"base_url": "https://api.seller.example/v1"},
        resource={},
    )
    assert route.route_id == identity == route_identity(name)


def test_a_served_name_holding_a_slash_keeps_its_name():
    (model,) = _document(SECTIONS + named("org/model")).models

    assert (model.served_model_name, model.route_id) == ("org/model", "org-model")


def _rates(model) -> dict[str, str]:
    return {
        PROMPT_RATE: model.price.prompt.base_units,
        CACHED_PROMPT_RATE: model.price.cached_prompt.base_units,
        COMPLETION_RATE: model.price.completion.base_units,
    }


@pytest.mark.parametrize(
    ("price", "decimals", "rates"),
    [
        ('{ prompt = "0.10", cached_prompt = "0.05", completion = "0.40" }', 6, ("100000", "50000", "400000")),
        ('{ prompt = "0.075", completion = "1" }', 2, ("7.5", "7.5", "100")),
        ('{ prompt = "0.10", cached_prompt = "0", completion = "0.40" }', 6, ("100000", "0", "400000")),
        ('{ prompt = "0.1", completion = "0.4" }', 18, ("1" + "0" * 17, "1" + "0" * 17, "4" + "0" * 17)),
    ],
)
def test_usage_prices_are_base_units_the_domain_accepts(price, decimals, rates):
    stated = '{ prompt = "0.10", cached_prompt = "0.05", completion = "0.40" }'
    (model,) = _document(replaced(DOCUMENT, (stated, price), ("decimals = 6", f"decimals = {decimals}"))).models

    assert tuple(_rates(model).values()) == rates
    validate_price(
        SettlementPrice(
            asset=f"0x{'11' * 20}",
            rates=[{"field": "amount", "per": "credit", "value": "1"}],
            usage=[{"per": per, "value": value} for per, value in _rates(model).items()],
        )
    )


def test_both_forms_of_an_amount_are_returned():
    (model,) = _document(DOCUMENT).models

    assert (model.price.prompt.tokens, model.price.prompt.base_units) == ("0.10", "100000")
    assert (model.sales_limit.tokens, model.sales_limit.base_units) == ("5000", "5000000000")
