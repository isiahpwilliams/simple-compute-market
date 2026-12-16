## MODIFIED Requirements

### Requirement: Marketplace roles hold no payment ledger

Marketplace roles MUST NOT own payment ledger state or implement cash movement, Stripe top-ups, payouts, or provider recovery. Mechanism kits MUST keep no settlement servicing state or daemon; headless callers supply owner-scoped credentials per request and verify service-signed receipts through the identity kit. A storefront MAY keep lifecycle observation state (watch cursors, funding timers, the end-service journal, and evidence records), which records what an authority reported and never a balance. The one ledger a storefront MAY keep is a commercial ledger of the usage a provider's authority reported for keys the storefront sold, charging what the authority reported it debited and checked against the storefront's own derivation; it is no payment ledger and moves no money.

#### Scenario: A headless caller checks a payment

- **WHEN** a buyer or seller process checks a payment
- **THEN** it supplies its owner-scoped credential for that request and verifies the service-signed receipt through the identity kit, keeping no servicing state between calls

#### Scenario: A storefront watches a deal

- **WHEN** a storefront watches a hosted deal
- **THEN** it stores the payment authority's event sequence and the dispute authority's record sequence as its cursors and stores no balance or settled amount of its own

#### Scenario: A storefront prices reported usage

- **WHEN** a storefront records a provider's usage report for a key it sold
- **THEN** it records the amount the authority debited, the charge it derived, and the key's remaining purchased amount, and moves no money
