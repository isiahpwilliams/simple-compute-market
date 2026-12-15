## MODIFIED Requirements

### Requirement: Usage record and deterministic charge derivation

A usage record MUST carry the model and key the request ran under, a request
identity, prompt, completion, and cached-prompt token counts, a count of image
units, and an outcome of `completed`, `cancelled`, `failed`, or `unmeasured`.
Its prompt token count MUST exclude the cached prompt tokens it counts
separately. The charge for a record MUST be derived only from that record and
the usage rates of the price the grant pins: for `completed` and `cancelled`
outcomes, the ceiling, to a whole base unit, of the exact sum of each token
count multiplied by its per-million rate and divided by one million, plus the
image units multiplied by the image rate, plus the request rate; and zero for
`failed` and `unmeasured`. The sum MUST be computed on the rates' exact decimal
values, never through binary floating point or a fixed-precision context, and
rounded once. A rate the price does not state MUST be read as zero. Two
independent implementations given the same record and price MUST derive the
same integer charge.

#### Scenario: Cached prompt tokens are priced at their own rate

- **WHEN** a completed record carries 1,000,000 prompt tokens and 1,000,000
  cached prompt tokens against a price of 500 base units per million prompt
  tokens and a request rate of zero
- **THEN** its charge is 500 where the price states no cached rate, and 600
  where it states 100 per million cached prompt tokens

#### Scenario: Streamed response is cancelled midway

- **WHEN** a client stops a streamed request after 400 completion tokens were
  produced against a price of 200 base units per million completion tokens with
  a request rate of 1
- **THEN** the record's outcome is `cancelled` and its charge is 2: the ceiling
  of 1.08

#### Scenario: Fractional rates are rounded once

- **WHEN** a completed record carries 100,000 prompt tokens and 100,000
  completion tokens against `USD/2` rates of `"7.5"` and `"7.5"` per million and a
  request rate of `"0.5"`
- **THEN** its charge is 2 cents, the sum 0.75 + 0.75 + 0.5 rounded once, not
  the 3 that rounding each part would give

#### Scenario: Upstream fails to answer

- **WHEN** the model server returns an error and no usable response
- **THEN** the record's outcome is `failed` and its charge is zero regardless of
  any token count it carries

#### Scenario: The model server reports no usage

- **WHEN** a record's outcome is `unmeasured`
- **THEN** its charge is zero, including the request rate

### Requirement: Usage evidence is secret-free

Inference usage evidence MUST carry the usage record, the pinned price, the
derived charge, the amount the authority debited for it, which MUST be a whole
number of base units at most the derived charge, the request identity, and the grant and
fulfillment identities, and MUST NOT carry the bearer secret, the prompt, the
completion, or any response payload. Its format MUST admit no free-form field:
an attestation it carries is a reference — a `kind`, a `schema_version`, and a
`sha256` digest of the proof, which is held elsewhere — never an opaque
payload. Verification MUST bind evidence to the grant and the request the
consumer expects; the grant and request identities together name one usage
record.

#### Scenario: Evidence is emitted for a completed request

- **WHEN** a usage evidence body is produced for any request
- **THEN** a canary bearer secret, prompt text, and completion text supplied to
  the producing code are absent from the serialized body

#### Scenario: A producer places a secret in the attestation slot

- **WHEN** a usage evidence body is built with a canary bearer secret or prompt
  text as its attestation's payload, digest, or kind
- **THEN** the body is refused, so no signed evidence carries it: the reference
  admits no payload, a digest only as `sha256:` hex, and a kind only as a short
  lowercase identifier

#### Scenario: Evidence for another request is presented

- **WHEN** valid evidence for one request is verified against expected facts
  naming another request on the same grant
- **THEN** verification refuses it

#### Scenario: Evidence states a debit above its charge

- **WHEN** a usage evidence body states an amount debited greater than its
  derived charge
- **THEN** the body is refused

### Requirement: The issuance projection names the served model and pins the accepted terms

The inference storefront's issuance projection MUST digest the accepted
listing's `served_model_name` as the service identity and its `resource_id`
as the resource, MUST fill the subject's accepted terms with the canonical
JSON of the selected option's `price` and the accepted listing's `attestation`,
and their digest, MUST pin no per-request charge on the subject, and MUST NOT
name an address, so a grant is bound to the model name the meter admits and to
the price and attestation the buyer accepted, and a key's charges are derived
from its pinned price at settle alone: an option whose request rate is zero
issues. The connection payload's base URL is the address the inference
authority resolves from the route at issuance. The storefront MUST refuse
settlement evidence that names no selected option before anything is issued, so
no inference key pins no price.

#### Scenario: Two listings of one model are purchased

- **WHEN** a buyer purchases from two sellers whose cards share a `model_id`
  but serve under different names
- **THEN** the two grants' digested service identities differ, and each
  credential's base URL is the address its own seller's route registers

#### Scenario: Two options of one listing are purchased

- **WHEN** two buyers purchase from one listing, one selecting an option whose
  request rate is 1 and the other one whose request rate is 3
- **THEN** the projection, given the option each Agreement selected, pins each
  grant to its own option's price

#### Scenario: A token-priced option with no request rate is bought

- **WHEN** a buyer buys an option whose price states token rates and a request
  rate of zero
- **THEN** the key is issued with the option's price pinned and no
  per-request charge, and `verify` returns none

#### Scenario: A buyer tops up from another model's listing

- **WHEN** a buyer holding a key issued for one served model purchases onto it
  from the same seller's listing for another
- **THEN** the storefront's issuance is refused by the authority, the buyer
  plugin reports the key's scope, and the first model's balance is unchanged

#### Scenario: Settlement evidence names no selected option

- **WHEN** the storefront fulfils from settlement evidence whose delivery names
  no selected option
- **THEN** it refuses the evidence, and no issuance is requested of the
  authority

### Requirement: Inference roles are composed from independent distributions

The inference domain MUST be served by four roles, each an independently
installable distribution: a storefront that publishes model-card listings,
negotiates, verifies settlement, requests issuance, and keeps the commercial
ledger of reported usage; an authority that holds keys, grants and their
allowances, the quota ledger, and the signed usage reports; a metering service
that admits requests to the provider's model servers and measures what they
consume; and a buyer plugin that discovers, negotiates, and settles. The
storefront and buyer plugin MUST register through the market-domain entry
points under the identity `inference`. No inference distribution may import an
API-credits distribution.

#### Scenario: Roles are installed

- **WHEN** the inference storefront and buyer distributions are installed from
  built wheels
- **THEN** each registers the `inference.v1` contract once under its entry-point
  group and loads without any API-credits distribution present

#### Scenario: A sibling domain is imported

- **WHEN** an inference module imports an API-credits module, including under
  `TYPE_CHECKING`
- **THEN** the boundary test fails naming the import

## ADDED Requirements

### Requirement: Each inference party, the meter included, sets its time through its own control

The inference service MUST install its process time source from `time.source`,
`"wall"` by default or `"injected"`. It MUST serve
`GET /api/v1/system/status`, a signed route admitting only the `admin` role,
carrying the time section, in either mode. Under injected time alone it MUST
serve `POST /api/v1/system/time`, a signed route admitting only the `admin`
role, taking `{"now": <Unix seconds>}`, answering
`{"source": "injected", "now": <Unix seconds>}`, refusing an earlier instant
with `409 time_moves_forward` and an invalid body with `422 invalid_time`. It
MUST serve both through the family authority's system route service, under the
family authority's route contracts, and MUST admit the meter's `service` role
to neither.

The inference storefront MUST take its time source, its time-setting route and
its status's time section as `market-composition`'s "Storefront time is
configured and set through one kit route service" requires of every storefront.

The metering service MUST load its settings through the shared
configuration loader, its image setting only the resolver variables. It MUST
install its process time source from `time.source`, `"wall"` by default or
`"injected"`, refusing to start on any other value, naming the setting and
the value, and its gates MUST read that source for every timestamp they sign
and every response they verify. Under injected time alone the meter MUST serve
`POST /test/time`, taking `{"now": <Unix seconds>}` and answering
`{"source": "injected", "now": <Unix seconds>}`, and `GET /test/status`,
reporting its source and now, each behind the control bearer token its
`time.control_token` setting names, supplied from a secret profile, ahead of
its gates and whether or not it has read its routes. A call without that token MUST be refused
`401 authentication_required` and change nothing. A meter configured for
injected time with no control token MUST refuse to start, naming the token's
setting. On wall time the meter MUST serve neither path.

#### Scenario: The administrator sets and reads the inference service's time

- **WHEN** the administrator sets an injected inference service at 1794822300
  to 1794823200, then to 1794822300
- **THEN** the first set answers source `injected` and now 1794823200 and the
  status reports the same, and the second is refused `409 time_moves_forward`

#### Scenario: The meter's role reaches the service's time routes

- **WHEN** a request signed in the `service` role reaches
  `POST /api/v1/system/time` or `GET /api/v1/system/status`
- **THEN** each is refused `403` and the service's time is unchanged

#### Scenario: A wall-time inference service

- **WHEN** the inference service runs with `time.source` unset
- **THEN** its status reports source `wall` and `POST /api/v1/system/time`
  answers `404`

#### Scenario: The administrator sets the inference storefront's time

- **WHEN** the administrator sets an injected inference storefront at
  1794822300 to 1794823200 through the canonical storefront client
- **THEN** it answers source `injected` and now 1794823200, its status reports
  the same, and a set back to 1794822300 is refused `409`

#### Scenario: A wall-time inference storefront

- **WHEN** the inference storefront runs on wall time
- **THEN** its status reports source `wall` and its time-setting route answers
  `404`

#### Scenario: The meter's time is set before it has read its routes

- **WHEN** an injected meter whose authority has not answered its route read,
  and whose health reports it unready, is set one hour forward through its
  control, with its control token
- **THEN** the control answers source `injected` and the new instant, and the
  status reports the same

#### Scenario: A control call carries another token

- **WHEN** `POST /test/time` reaches an injected meter with a bearer token
  other than its control token
- **THEN** it is refused `401 authentication_required` and the meter's time
  is unchanged

#### Scenario: An injected meter has no control token

- **WHEN** a meter is composed on injected time with no control token
- **THEN** it refuses to start, naming `time.control_token`

#### Scenario: A wall-time meter serves no control

- **WHEN** a meter on wall time receives `POST /test/time`
- **THEN** it answers `404` as for any path it does not serve, and nothing is
  forwarded to a model server

### Requirement: The metering service admits a request against its grant before the model server

The metering service MUST be a plain HTTP service that a deployment's own
ingress forwards buyers' requests to, terminating no TLS and routing by no
host, and MUST expose chat completions and completions in the OpenAI version-1
style. For each request it MUST read the request's `model` and refuse one that
no route it serves names before anything is charged; verify the bearer
credential against the scope of that route; call the verification hook; and
reserve the request's pre-flight bound at the authority before the model
server receives anything. It MUST answer `401` for a missing or unknown
credential, `403` for a revoked or out-of-scope one, and `402` for a key
whose free allowance does not cover the bound, the refusal stating the key's
balance, its free allowance as `available`, and the amount required, beside a
purchase pointer naming the route's served model and the storefront and
registry addresses the meter's configuration names. Only a reserved request
is forwarded, and every reserved request MUST be settled with what its
response consumed, or, on an error of the meter's own, as `failed`.

#### Scenario: A request names an unlisted model

- **WHEN** a request with a valid, funded key names a model no route the meter
  serves names
- **THEN** the meter answers `404 model_not_found`, the model server receives
  nothing, and the key's balance is unchanged

#### Scenario: A key bought for another model is presented

- **WHEN** a buyer presents a funded key issued for model B's route and
  requests model A, which the meter also serves
- **THEN** the meter answers `403`, model A's server receives nothing, and the
  key's balance is unchanged

#### Scenario: The bound exceeds the free allowance

- **WHEN** a key whose free allowance is 2 credits sends a request whose
  pre-flight bound prices at 3
- **THEN** the meter answers `402 insufficient_credits` with the balance, 2
  available, 3 required and the purchase pointer, and the model server
  receives nothing

#### Scenario: A metered request is charged what it consumed

- **WHEN** an admitted request's response reports 1,203 prompt and 311
  completion tokens against a price of 500 and 1,500 base units per million and a
  request rate of one
- **THEN** the key's balance falls by exactly 3, the ceiling of
  2.068, and its hold is released

#### Scenario: The meter fails after the reserve

- **WHEN** the meter meets an error of its own after a request's reserve and
  before its settle
- **THEN** the request is settled `failed`, charged nothing, and its hold is
  released

### Requirement: One meter serves the routes its configuration names

A meter's configuration MUST name each route it serves by its `route_id`, with
that route's upstream address, an optional upstream credential reference,
and whether its model server reports usage on every chunk, cumulative for the
chunk's own choice, and MUST name the storefront's and the registry's addresses
once. The meter MUST
read the routes from its authority and serve a request whose `model` is the
`served_model_name` of an enabled route it is configured for, admitting it
through a gate of that route's own, which sends that route's service and
resource as the key scope on every authority call. Its `/v1/models` MUST list
the served model names of the enabled routes it is configured for, and no
other. A configuration naming one route twice MUST be refused at startup, and
one whose routes the authority registers under one served model name MUST
leave a starting meter unready, its health naming the two routes, its routes
not read again. A running meter that reads two such routes MUST serve that name
only by the route already serving it, and only while that route is enabled, and
MUST apply the rest of what it read. A route withdrawn at the authority MUST
stop being served once the meter has read its routes again. The meter MUST NOT hold a reserved
request back for the number of requests it is already forwarding.

#### Scenario: One meter serves two models

- **WHEN** a meter is configured for two enabled routes serving two models
  from two model servers
- **THEN** a request naming each model reaches that model's server alone, and
  each is charged against its own key's scope

#### Scenario: More than a hundred requests are forwarded at once

- **WHEN** 101 funded requests reach a meter whose model server answers none of
  them until it has received them all
- **THEN** the model server receives all 101

#### Scenario: A client lists the models

- **WHEN** a client reads `/v1/models` from a meter configured for two routes,
  one of them not enabled at the authority
- **THEN** the list names the enabled route's served model alone

#### Scenario: A configured route is withdrawn

- **WHEN** the operator registers a route the meter serves as not enabled and
  the meter reads its routes
- **THEN** a request naming that route's model is answered `404` uncharged

#### Scenario: A route is withdrawn while two others share a model name

- **WHEN** one read of a running meter shows a second configured route registered
  under a model name the meter serves, and another model's route withdrawn
- **THEN** the shared name is still served by the route that served it, and a
  request naming the withdrawn route's model is answered `404` uncharged

### Requirement: The inference authority refuses an unscoped call

The inference authority MUST refuse a verification, a reserve, a settle, or a
consume, batched or not, that names no key scope, as `scope_required`, so no
caller can reach a key except through the route it was bought for.

#### Scenario: A caller names no scope

- **WHEN** a trusted caller verifies, reserves, settles or consumes against an
  inference key, singly or in a batch, without naming a service and resource
- **THEN** the authority refuses it as `scope_required` and the key's balance
  is unchanged

### Requirement: The pre-flight bound is computed without a tokenizer

The bound a meter reserves for a request MUST be computed from the request
body and the route's served facts alone, for a request carrying k prompts —
one for a chat request, and for a completions request one where its `prompt`
is a string or a list of token ids, and the list's length where it is a list
of strings or a list of token-id lists:
prompt tokens as the body's UTF-8 byte length capped at k times the route's
`context_length`, or k times the route's `context_length` where a chat message
carries any content part that is not text; completion tokens as k times the
greater of the request's `n` and `best_of` times the least of its
`max_completion_tokens` or `max_tokens` where given — the greater of the two
where it gives both, since a model server honours one of them —, the route's
`max_completion_tokens` where registered, and its `context_length`; no cached
prompt tokens and no image units. The body MUST be read as UTF-8 and a body
that is not refused, since its byte length bounds the prompt only in UTF-8. A
body the meter cannot read, or whose bound exceeds 2^53 - 1 completion tokens,
more than a signed request carries, MUST be refused `400 invalid_request` before
anything is reserved. The authority
MUST price the bound's prompt tokens at the higher of the prompt and
cached-prompt rates.

#### Scenario: A request states its completion limit

- **WHEN** a 1,840-byte request asks for at most 512 completion tokens with
  `n` of one on a route of context length 8,192
- **THEN** the bound is 1,840 prompt tokens and 512 completion tokens

#### Scenario: A chat request carries an image

- **WHEN** a 900-byte chat request with an image part asks for at most 256
  completion tokens on a route of context length 8,192
- **THEN** the bound is 8,192 prompt tokens and 256 completion tokens

#### Scenario: A completions request carries several prompts

- **WHEN** a 600-byte completions request carries a list of three prompts with
  `n` of one, `best_of` of two and at most 100 completion tokens, on a route of
  context length 8,192
- **THEN** the bound is 600 prompt tokens and 600 completion tokens

#### Scenario: A completions prompt is a list of token ids

- **WHEN** a 5,200-byte completions request carries one prompt as a list of
  1,000 token ids with `n` of one and at most 100 completion tokens, on a route
  of context length 8,192
- **THEN** the request carries one prompt, and the bound is 5,200 prompt
  tokens and 100 completion tokens

#### Scenario: A request states no completion limit

- **WHEN** a 1,840-byte request states no completion limit on a route of
  context length 8,192 that registers no completion limit
- **THEN** the bound is 1,840 prompt tokens and 8,192 completion tokens

#### Scenario: A request asks for more choices than a bound can state

- **WHEN** a request with `n` of 10^13 names a route of context length 8,192
- **THEN** the meter answers `400 invalid_request`, and nothing is reserved or
  forwarded

### Requirement: The meter measures what each response consumed

The meter MUST set `stream_options.include_usage` on every streamed request it
forwards, and, for a route whose configuration says its server reports
usage on every chunk, `stream_options.continuous_usage_stats`; it
MUST remove from the stream it relays the usage the client did not ask for. It
MUST settle a request from the usage the model server reported: `completed`
for a response read to its end; `cancelled` when the client disconnected —
on a route reporting usage on every chunk, after closing the upstream, from the
usage reported, and on another, after reading the upstream to its end;
`failed` for a non-2xx answer, or a transport failure before a streamed answer
begins or before another is read whole; and `unmeasured` for a 2xx answer that
reported no usage. Where a stream stopped before its whole response's usage was
reported, the usage reported MUST be read as the last of each choice, their
completion tokens summed and each prompt's tokens counted once. The meter MUST
stop
reading a forwarded request at the instant it sent the reserve plus the hold
period the reserve answered, less the worst case of its settle and its
retries, closing the upstream and ending a streamed client's stream, and
settle it: for a stream that has begun, `cancelled` from the usage reported,
or, where none was, with as many completion tokens as the content-bearing
deltas the meter read, a reasoning model's reasoning among their content, and
no prompt tokens; and for a request that is not
streamed, or whose stream has not begun, `unmeasured`, answering the client
`504`. A stream the model server breaks off MUST be settled as one the meter
cuts off.
Where the hold period a reserve answers does not exceed that worst case, the
meter MUST forward nothing and answer `503`, settling nothing.

#### Scenario: A streamed completion is relayed as asked

- **WHEN** a client requests a streamed completion without asking for usage
- **THEN** the model server receives `include_usage`, the client's stream ends
  without a usage-only chunk, and the request is settled from the reported
  usage

#### Scenario: A client disconnects mid-stream

- **WHEN** a client disconnects after receiving part of a streamed completion
  from a route whose server reports usage on every chunk
- **THEN** the meter closes the upstream and settles `cancelled` with the
  usage the model server reported

#### Scenario: A client disconnects from a stream of several choices

- **WHEN** a completions request of two prompts with `n` of two, on a route
  whose server reports usage on every chunk, loses its client after the last
  chunks of the first prompt's choices reported 20 prompt tokens with 5 and 2
  completion tokens, and of the second's 30 with 3 and 4
- **THEN** the request is settled `cancelled` with 50 prompt and 14 completion
  tokens

#### Scenario: A client disconnects from a server reporting usage at the end

- **WHEN** a client disconnects after receiving part of a streamed completion
  from a route whose server reports usage only at the end
- **THEN** the meter reads the upstream to its end and settles `cancelled`
  with the usage the model server reported

#### Scenario: A stream outlives the meter's deadline

- **WHEN** a streamed completion on a route reporting usage on every chunk is
  still running at the meter's deadline for its hold
- **THEN** the meter closes it and settles `cancelled` with the usage
  reported, before the hold lapses

#### Scenario: A stream outlives the deadline on a server reporting usage at the end

- **WHEN** a streamed completion on a route whose server reports usage only at
  the end is still running at the meter's deadline, after the meter read 40
  content-bearing deltas
- **THEN** the meter closes the upstream, the client's stream ends, and the
  request is settled `cancelled` with 40 completion tokens and no prompt
  tokens, before the hold lapses

#### Scenario: An unstreamed request outlives the deadline

- **WHEN** a request that is not streamed has no answer from the model server
  at the meter's deadline
- **THEN** the meter closes the upstream, answers the client `504`, and
  settles the request `unmeasured`, charged nothing

#### Scenario: A streamed request is unanswered at the deadline

- **WHEN** a streamed request's answer has not begun at the meter's deadline
- **THEN** the meter closes the upstream, answers the client `504`, and
  settles the request `unmeasured`, charged nothing

#### Scenario: The hold period leaves no time to settle

- **WHEN** a reserve answers a hold period no longer than the meter's worst
  case for its settle and its retries
- **THEN** the meter forwards nothing, answers the client `503`, and settles
  nothing, the hold lapsing unsettled

#### Scenario: The model server fails

- **WHEN** the model server answers a forwarded request with a `5xx`
- **THEN** the request is settled `failed` and the key's balance is unchanged

#### Scenario: The model server breaks off a stream

- **WHEN** a model server reporting usage only at the end breaks off a stream
  after the meter read two content-bearing deltas
- **THEN** the client's stream ends and the request is settled `cancelled` with
  two completion tokens and no prompt tokens

#### Scenario: The model server reports no usage

- **WHEN** the model server answers `200` with no usage block
- **THEN** the request is settled `unmeasured`, the key's balance is unchanged,
  and its hold is released

### Requirement: The buyer's credential stops at the meter

The meter MUST NOT forward the buyer's bearer credential to a model server. A
credential a model server requires MUST be the meter's own for that route,
supplied from a mounted secret.

#### Scenario: A request is forwarded

- **WHEN** an admitted request is forwarded
- **THEN** the model server receives no `Authorization` value supplied by the
  buyer

### Requirement: Streaming responses are relayed unbuffered

The meter MUST relay a streamed response to the buyer as it arrives and MUST
NOT hold it until the model server finishes.

#### Scenario: A completion is streamed

- **WHEN** a buyer requests a streamed completion
- **THEN** the first event reaches the buyer before the model server has sent
  the last

### Requirement: The meter and buyer carry verification seams for a later proof

The meter MUST call a verification hook after the key is verified and before
its bound is reserved, and the buyer plugin MUST call one before it proposes
settlement; the meter's receives the key's accepted terms and digest as
verification returned them, the plugin's the envelope of the listing being
bought, and either may refuse. In this version both hooks admit everything,
and the meter image MUST be built from digest-pinned inputs so a later proof
format can measure it.

#### Scenario: No proof format is configured

- **WHEN** a request is admitted and forwarded, or a purchase proceeds to
  settlement, with no verification configured
- **THEN** behaviour is as without the hooks, and the hooks' presence is
  observable only in the meter's and plugin's extension points

### Requirement: A listing publishes no image rate the meter cannot count

The storefront MUST refuse to publish an inference option whose price states a
non-zero image rate, naming it, since the meter counts no image units.

#### Scenario: An image rate is configured

- **WHEN** a seller configures an option with a non-zero image rate
- **THEN** publication is refused naming the image rate and nothing is
  published

## REMOVED Requirements

### Requirement: Only request-priced options are publishable without metered consumption

**Reason**: Consumption is metered: a listing publishes with token rates, and
the meter charges each request what it consumed.

**Migration**: A seller states token rates in the option's price; the image
rate stays zero ("A listing publishes no image rate the meter cannot count").

### Requirement: The gateway admits only paid requests for listed models

**Reason**: The gateway is removed; the metering service admits requests
against the grant before the model server.

**Migration**: "The metering service admits a request against its grant
before the model server" and "One meter serves the routes its configuration
names"; the authority's refusal of an unscoped call is "The inference authority
refuses an unscoped call", and a top-up from another model's listing is a
scenario of "The issuance projection names the served model and pins the
accepted terms".

### Requirement: The gateway and buyer carry verification seams for a later proof

**Reason**: The gateway is removed.

**Migration**: "The meter and buyer carry verification seams for a later
proof".

### Requirement: The buyer's credential stops at the gateway

**Reason**: The gateway is removed.

**Migration**: "The buyer's credential stops at the meter".

### Requirement: Streaming responses are forwarded unbuffered

**Reason**: The gateway is removed.

**Migration**: "Streaming responses are relayed unbuffered".

### Requirement: Each inference party's time is configured and set through its own control

**Reason**: The gateway is removed; the requirement is restated for the
metering service.

**Migration**: "Each inference party, the meter included, sets its time
through its own control", with the meter's `time.source` and
`time.control_token`, loaded through the configuration loader, in place of the
gateway's environment settings.
