## ADDED Requirements

### Requirement: A key's allowance and standing bind each request at its reserve

The metering service MUST admit each request on the authority's answer to that request's
own reserve, whatever other requests the key has running. Requests arriving together MUST
be admitted only while the key's free allowance covers their bounds, and each of the
others MUST be refused `402` with the purchase pointer before the model server receives
anything. A key revoked while a request it was admitted for is running MUST NOT stop or
void that request, which is completed and charged its measured usage; the key's next
request MUST be refused `403`. A top-up made while a request is running MUST count toward
the key's next reserve. Each admitted request MUST be charged once.

#### Scenario: Requests arrive together on a short allowance

- **WHEN** a buyer sends N requests at once on a key whose allowance covers the bounds of
  k of them, and the model server holds its answers
- **THEN** exactly k reach the model server and the other N−k are refused `402
  insufficient_credits` with the purchase pointer while the k are held
- **AND** once the k are answered, the key's balance has fallen by exactly their k charges

#### Scenario: A key is revoked mid-stream

- **WHEN** a key is revoked after a stream it was admitted for has begun
- **THEN** the stream is relayed to its end and charged the usage reported
- **AND** the key's next request is refused `403 key_revoked` and reaches no model server

#### Scenario: A key is topped up while a request runs

- **WHEN** a request is refused for credit while another holds most of the key's
  allowance, and the key is topped up before the other ends
- **THEN** the refused request, sent again, is admitted
- **AND** each admitted request is charged once

## MODIFIED Requirements

### Requirement: Inference state is isolated

The inference authority and storefront MUST each persist to their own database,
shared with neither each other, nor any other domain's services, nor another inference
seller's. An inference key MUST NOT be accepted by another domain's authority, and
another domain's key MUST NOT be accepted by the inference authority. A key one inference
seller issued MUST NOT be accepted at another's metering service, though both serve one
model and publish to one registry, and a charge at one seller MUST change no balance at
another.

#### Scenario: The stack is stood up beside API credits

- **WHEN** the inference and API-credits stacks run together
- **THEN** each authority and storefront uses an independent volume and no key
  issued by one authority verifies at the other

#### Scenario: Two sellers serve one model

- **WHEN** a buyer holds a key from each of two inference sellers offering one model on
  one registry, and presents the first seller's key at the second's metering service
- **THEN** the request is refused `401`, the model server receives nothing, and both keys'
  balances are unchanged
