## MODIFIED Requirements

### Requirement: A settlement option states price, settlement and lifecycle

A settlement option MUST state its `price` (`asset`, `rates`, and, when it prices consumption, a `usage` list; absent on a rateless option) and `settlement` (a `schema` naming the mechanism, its parameters flat beside it, none named `schema`), and MAY state a `lifecycle` carrying adjudication (version, dispute, dispute_window_seconds, case_hold_max_seconds), early_termination (version, payer/payee entitlements with notice_seconds/settles_through, term-end settles_through, premature_stop_penalty), `delivery_deadline_seconds` and reserved bond.

#### Scenario: A lifecycle option is encoded

- **WHEN** a seller publishes an Arkhai payments option with a one-day dispute window and a payer entitlement
- **THEN** the option carries `price`, `settlement` and `lifecycle` as three objects, `settlement.schema` names the mechanism with its parameters beside it, and `lifecycle` holds the adjudication and early_termination terms

#### Scenario: A priced option states usage rates

- **WHEN** a seller publishes an option whose price carries a `usage` list beside its asset and rates
- **THEN** the option is well formed, its `usage` sits inside `price`, and its settlement and lifecycle are read as they are without it
