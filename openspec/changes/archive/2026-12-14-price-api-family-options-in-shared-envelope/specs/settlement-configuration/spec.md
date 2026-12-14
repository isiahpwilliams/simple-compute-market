## MODIFIED Requirements

### Requirement: Settlement options keep mechanism-owned parameters opaque

A listing MUST advertise choices as `{option_id, price?, settlement, lifecycle?}`. `price`, when present, contains the asset and rates, and MAY contain a `usage` list pricing consumption, which no mechanism reads. `settlement` contains a nonempty `schema` naming the mechanism, with its parameters flat beside it; a mechanism MUST NOT define a parameter named `schema`. Core MUST keep mechanism parameters opaque. Lifecycle terms MUST have their own key, owned by the lifecycle codec, not a mechanism model. Rateless introductions MUST omit price; hosted parameters MUST NOT repeat its asset.

#### Scenario: Alkahest option is published

- **WHEN** a seller publishes an Alkahest choice
- **THEN** its escrow policy is interpreted by the Alkahest kit under `settlement`, with no lifecycle terms

#### Scenario: A publication clause states usage rates

- **WHEN** a seller's settlement publication clause states a `usage` list beside its asset and rate
- **THEN** the mechanism that compiles the clause copies the list into the option's `price` before deriving its option ID, and reads none of it as an obligation field
