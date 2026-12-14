## ADDED Requirements

### Requirement: The authority answers an owner's keys

The authority MUST serve `GET /api/v1/owners/{owner}/keys`, `owner` the
principal as the identity profile writes it, `<scheme>:<identifier>`, to the
`seller` role, beside the operator, binding the request to the whole `owner`
as its signed resource and running an exact retry again. It MUST refuse `400`,
naming the owner and answering no key, an `owner` that is not a marketplace
principal written as the profile writes it. It MUST answer every key whose
stored owner is that scheme and that identifier exactly, and MUST NOT answer a
key with no recorded owner. Each key MUST carry its id, its status, its
balance, its scope — the service and resource of the grant that created it, or
`null` where that grant records no service or no resource — its route, and its
twenty most recent consumptions, newest first, each with its amount and its
time; its route MUST be the endpoint record's `base_url` and the route's
declared `enabled` for the scope's resource, or `null` where the scope is
`null`, that resource has no endpoint record, or it has no declaration. A
consumption's idempotency key MUST NOT be answered. Each key's balance, usage
and route MUST be one snapshot: no consumption and no route registration is
seen in part.

#### Scenario: An owner's keys are read

- **WHEN** the storefront reads the keys of a principal holding an inference
  key bought for one route and an API-credits key bought for another
- **THEN** the authority answers both keys, each with its balance, its first
  grant's service and resource, its route's address and enabled state, and its
  most recent consumptions with no idempotency key

#### Scenario: Another scheme shares the identifier

- **WHEN** a key is owned by a principal of one scheme and the read names
  another scheme with the same identifier
- **THEN** the key is not answered

#### Scenario: A key has no recorded owner

- **WHEN** a key with no recorded owner exists and any principal's keys are
  read
- **THEN** that key is not answered

#### Scenario: A key's route was withdrawn

- **WHEN** a key's route has been registered `enabled: false`
- **THEN** the key is answered with the route's address and `enabled` false

#### Scenario: A key's resource has no route

- **WHEN** a key's resource has no endpoint record
- **THEN** the key is answered with its route `null`

#### Scenario: The owner is not a canonical principal

- **WHEN** the owner read names an owner of an unknown scheme, or one not
  written as the identity profile writes it
- **THEN** the authority refuses it `400` naming the owner and answers no key

#### Scenario: A buyer calls the owner read

- **WHEN** a principal holding neither the `seller` role nor the operator's
  signs the owner read
- **THEN** the authority refuses it and answers no key

### Requirement: A buyer reads its own keys through its storefront

Every api-family storefront MUST serve `GET /api/v1/keys`, under the operation
`buyer_keys_list`, to any principal whose signature verifies, as the buyer
role, running an exact retry again, and MUST answer it with the authority's
owner read for the signer's canonical principal, unchanged. The storefront
MUST NOT keep any part of the answer. It MUST refuse the read `503
key_authority_unavailable` when the authority gives no readable answer —
none, a `5xx`, or one that does not parse or cannot be authenticated as the
authority's — and `502 key_authority_refused`, naming the authority's error,
when the authority refuses the storefront's call; neither refusal carries any
key. The operation's name and path MUST be declared once, where both the
selling and the buying library read them.

#### Scenario: A buyer reads its balance after a purchase

- **WHEN** a buyer that has bought credits reads its keys from the storefront
- **THEN** it is answered its key with the balance the authority holds, its
  scope and the current address of its route

#### Scenario: A buyer reads its balance after use and after a top-up

- **WHEN** a buyer's key is charged for a request, then topped up, and the
  buyer reads its keys after each
- **THEN** each answer carries the balance the authority held at that read

#### Scenario: A route's address changed after delivery

- **WHEN** the operator registers a new address for a key's route after the
  key was delivered and the buyer reads its keys
- **THEN** the key is answered with the new address, while the delivery's
  record keeps the address issued

#### Scenario: Another principal reads

- **WHEN** a principal that owns none of a buyer's keys reads its keys from the
  same storefront
- **THEN** it is answered none of the buyer's keys

#### Scenario: The authority cannot be reached

- **WHEN** a buyer reads its keys while the storefront's authority gives no
  answer
- **THEN** the storefront answers `503 key_authority_unavailable` carrying no
  key

#### Scenario: The authority refuses the storefront

- **WHEN** the authority refuses the storefront's owner read
- **THEN** the storefront answers `502 key_authority_refused` naming the
  authority's error and carrying no key

### Requirement: The buying library reports a principal's keys

The api family's buying library MUST register a `keys` command in every
domain's command group. It MUST read keys from each storefront the buyer's
delivery run logs for the domain record, once per storefront and buyer
principal its delivery runs record, each read signed as that principal, and
MUST NOT ask a storefront no run of the buyer's records; `--seller-url` MUST
narrow it to one recorded storefront. A run's storefront MUST be that of its
agreed attempt. It MUST verify each answer against the publisher principals
recorded last by that principal's run whose delivery to that storefront was
recorded last, a refreshed trust replacing the agreed
principals, and, where the answer does not authenticate against them, MUST
refresh them once through that run's signed listing refresh, recording the
refreshed trust when it changed, and verify again; an answer that still cannot
be authenticated, or whose refresh fails, MUST be treated as a `503
key_authority_unavailable` is. It MUST show each key's balance, scope, route and
recent usage under the domain's label, and with `--json` emit each
storefront's answer. Where a storefront answers `503
key_authority_unavailable`, it MUST show that storefront's keys from the
buyer's own delivery records — key id, delivered address and balance at
delivery — marked as the buyer's record and not current; a command that could
not read every storefront it asked MUST exit non-zero. It MUST NOT print a
delivered secret.

#### Scenario: A buyer lists its keys

- **WHEN** a buyer that bought from two storefronts of one domain runs `keys`
- **THEN** it is shown each storefront's keys with their balances, verified
  against the principals its run logs recorded

#### Scenario: A buyer bought from one storefront under two profiles

- **WHEN** a buyer that bought from one storefront under two buyer principals
  runs `keys`
- **THEN** the storefront is read once as each principal, and each
  principal's keys are shown, named by the principal they were read as

#### Scenario: A storefront cannot reach its authority

- **WHEN** a buyer runs `keys` and a storefront answers `503
  key_authority_unavailable`
- **THEN** that storefront's keys are shown from the buyer's delivery records,
  marked not current, and the command exits non-zero

#### Scenario: A storefront rotated its signing principal

- **WHEN** a buyer runs `keys` after a storefront it bought from has rotated
  the principal it signs with, and the listing names the new principal
- **THEN** the answer is verified after one signed listing refresh, the run
  records the refreshed trust, and the keys are shown as current

#### Scenario: A storefront's answer cannot be authenticated

- **WHEN** a buyer runs `keys` and a storefront's answer verifies against
  neither the recorded nor the refreshed principals
- **THEN** that storefront's keys are shown from the buyer's delivery records,
  marked not current, and the command exits non-zero

#### Scenario: A domain registers its buyer commands

- **WHEN** a buyer plugin registers the buying library's command group
- **THEN** the group carries the `keys` command

### Requirement: A refusal for exhausted credit states the authority's balance

A bearer gate's `402 insufficient_credits` MUST carry `balance`, the balance
the authority's refusal carried, when the authority refused that request's
charge with a balance. It MUST NOT carry a balance when the authority's
refusal carried none, or none that is a whole number, and MUST NOT carry one
when the gate refused without asking the authority, as it does inside its
recheck window. The Python gate and its TypeScript and Rust ports MUST answer
alike, and the shared conformance trace MUST hold all three refusals, each
step stating the balance its body must carry or that it must carry none, and
every runner MUST check that statement.

#### Scenario: The authority refuses a charge for credit

- **WHEN** the authority refuses a request's charge as `insufficient_credits`
  with a balance of three
- **THEN** the gate answers `402` with `error` `insufficient_credits`,
  `balance` three, and the purchase pointer

#### Scenario: The authority's refusal carries no balance

- **WHEN** the authority refuses a request's charge as `insufficient_credits`
  and its refusal carries no balance
- **THEN** the gate answers `402` with `error` `insufficient_credits` and the
  purchase pointer, and no balance

#### Scenario: The gate refuses inside its recheck window

- **WHEN** a key exhausted at the authority is presented again before the
  recheck window ends
- **THEN** the gate answers `402 insufficient_credits` with the purchase
  pointer and no balance, without calling the authority

#### Scenario: Every gate replays the refusals

- **WHEN** the conformance trace is replayed against the Python, TypeScript
  and Rust gates
- **THEN** each answers the authority's refusal with its balance, and the
  authority's refusal carrying none and the window's refusal without one
