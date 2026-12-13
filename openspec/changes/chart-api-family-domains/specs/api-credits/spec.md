## ADDED Requirements

### Requirement: The credits service refuses a credential without trusted principals

The API-credits service MUST refuse to start, before it serves and naming
`trusted_principals`, when a site signing credential is configured and no trusted
principal is, rather than fall back to its shared admin-key gate, which with no admin key
configured admits every request. With both a credential and trusted principals it MUST
authenticate signed requests; with neither, its fallback to the shared admin-key gate is
unchanged.

#### Scenario: A credential is configured without trusted principals

- **WHEN** the credits service starts with `site_signing_key_file` naming its credential
  and no `trusted_principals`, or an empty set
- **THEN** it refuses to start, naming `trusted_principals`, and serves no route

#### Scenario: Both halves are configured

- **WHEN** the credits service starts with a signing credential and trusted principals
- **THEN** it starts and authenticates signed requests

#### Scenario: Neither half is configured

- **WHEN** the credits service starts with no signing credential and no trusted
  principals
- **THEN** it starts behind the shared admin-key gate, as before
