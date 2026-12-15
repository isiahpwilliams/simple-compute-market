"""The signed operation names of the authority's routes."""

ISSUE = "credits_issue"
ISSUANCE_GET = "credits_issuance_get"
KEY_CONSUME_BATCH = "credits_key_consume_batch"
KEY_CONSUME = "credits_key_consume"
KEY_VERIFY = "credits_key_verify"
KEY_RESERVE = "credits_key_reserve"
KEY_SETTLE = "credits_key_settle"
USAGE_REPORTS_LIST = "usage_reports_list"
KEY_REVOKE = "credits_key_revoke"
KEY_ADJUST = "credits_key_adjust"
GRANT_CANCEL = "credits_grant_cancel"
KEY_GRANTS_LIST = "credits_key_grants_list"
KEY_USAGE_LIST = "credits_key_usage_list"
KEYS_LIST = "credits_keys_list"
KEY_GET = "credits_key_get"
OWNER_KEYS_LIST = "owner_keys_list"
ROUTE_DEFINITIONS_IMPORT = "credits_route_definitions_import"
ROUTE_DEFINITIONS_EXPORT = "credits_route_definitions_export"
ROUTE_PUT = "credits_route_put"
ROUTES_LIST = "credits_routes_list"
SYSTEM_STATUS = "credits_system_status"
SYSTEM_TIME = "credits_system_time"

#: The operations only a root composing metering serves: a domain that meters
#: nothing mounts none of them.
METERED_OPERATIONS = frozenset({KEY_RESERVE, KEY_SETTLE, USAGE_REPORTS_LIST})
