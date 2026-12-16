"""The storefront routes both sides share are the buyer's, and none is the authority's."""

from arkhai_api_contracts import operations
from arkhai_api_contracts.routes import AUTHORITY_ROUTES
from arkhai_api_contracts.storefront_routes import BUYER_KEYS_LIST, BUYER_USAGE_REPORTS_LIST, STOREFRONT_ROUTES


def test_the_buyer_key_read_is_declared_field_for_field():
    assert (BUYER_KEYS_LIST.method, BUYER_KEYS_LIST.path, BUYER_KEYS_LIST.operation, BUYER_KEYS_LIST.role) == (
        "GET",
        "/api/v1/keys",
        "buyer_keys_list",
        "buyer",
    )


def test_the_buyer_usage_reports_read_is_declared_field_for_field():
    read = BUYER_USAGE_REPORTS_LIST
    assert (read.method, read.path, read.operation, read.role) == (
        "GET",
        "/api/v1/keys/{key_id}/usage-reports",
        "buyer_usage_reports_list",
        "buyer",
    )


def test_no_storefront_route_is_an_authority_route():
    authority_operations = {declaration["operation"] for declaration in AUTHORITY_ROUTES}
    authority_names = {value for name, value in vars(operations).items() if name.isupper()}
    for route in STOREFRONT_ROUTES:
        assert route.operation not in authority_operations
        assert route.operation not in authority_names


def test_every_storefront_route_admits_the_buyer_alone():
    assert {route.role for route in STOREFRONT_ROUTES} == {"buyer"}
