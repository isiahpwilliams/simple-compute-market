"""The reasons an api-family storefront refuses a buyer's read with when it relays the key's authority.

The storefront relays the authority and presents nothing as current that the
authority did not answer, so a read it could not complete is refused whole.
"""

# The key's authority gave no readable answer — no answer, a server error, or
# one that does not parse or does not answer the request: 503, read again.
KEY_AUTHORITY_UNAVAILABLE = "key_authority_unavailable"
# The key's authority refused definitely; the refusal names its reason: 502.
KEY_AUTHORITY_REFUSED = "key_authority_refused"
