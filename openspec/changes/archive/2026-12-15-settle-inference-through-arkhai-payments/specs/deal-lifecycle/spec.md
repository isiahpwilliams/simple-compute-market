## MODIFIED Requirements

### Requirement: Lifecycle servicing is composed by the compute domains

The VM and bare-metal roles MUST compose the buyer half, the seller half, both evidence stores and `watch`. Api-family roles — API credits and inference — MUST compose the authority list they need to check options at publication, selection and the mandate check, and are not required to compose the halves, the evidence stores or `watch`. An api-family storefront MUST read each `arkhai.payments.v1` purchase's recorded reversals from the payment authority until its parts pay out, and an api-family buyer MUST be able to file a case about a payment purchase with the Agreement's dispute authority.

#### Scenario: An API-credit storefront publishes a hosted option

- **WHEN** an API-credit storefront publishes an `arkhai.payments.v1` option
- **THEN** the option carries `adjudication` checked against the storefront's authority list, and the storefront runs no lifecycle loop

#### Scenario: An api-family storefront reads a reversal

- **WHEN** the dispute authority applies a ruling's `reverse` to an api-family payment purchase's held `once` part
- **THEN** the storefront reads the reverse from the payment authority's signed record and acts on it as the api family requires, sending no stop or reverse of its own
