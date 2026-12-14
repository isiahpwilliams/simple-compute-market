## MODIFIED Requirements

### Requirement: Multidimensional capacity accounting
A site resource MAY declare total capacity across more than one named quantity dimension (for example `gpu_count`, `vcpu_count`, `ram_gb`, `disk_gb`); a claim's requested quantities MUST be checked and held against every declared dimension, not only a single default quantity, with held/available accounting kept exact under concurrent holds. A dimension a resource does not declare MUST NOT be assumed to have room. This accounting is per resource row: it does not aggregate or cross-check declared or held capacity across multiple resource rows that happen to share a physical host (see "Cross-mode physical accounting" above for the one cross-row check that does exist, which is scoped to exclusive/shareable mode conflicts, not capacity sums).

Every declared capacity and claimed amount MUST lie within one bound — an integer part of at most 78 digits, so any uint256 value, and at most 18 fractional digits — measured by the places its digits occupy, so an exponent form such as `1e-90` or `1E+79` is beyond it; the site MUST refuse an amount beyond the bound where it reads it, naming the bound, with nothing written. Within the bound, the site's held and available accounting of integral amounts MUST be exact at any magnitude rather than rounded, and a reserve whose result the site cannot compute exactly MUST be refused before its hold is written, so no claim leaves a hold that breaks the site's later reads.

#### Scenario: A reservation would exceed a secondary dimension
- **WHEN** a claim requests more of a declared dimension (for example memory) than the resource has available, even though another dimension (for example GPU count) would fit
- **THEN** the reservation is rejected rather than admitted for a shape the resource cannot serve

#### Scenario: Concurrent holds accumulate per dimension
- **WHEN** two separate holds are placed on one shareable resource
- **THEN** each declared dimension's available quantity reflects the sum of both holds, not just the dimension the first hold happened to request

#### Scenario: Legacy single-quantity claims are unaffected
- **WHEN** a claim requests a quantity using a legacy single-quantity key (`units`, or a composition's alias such as the VM domain's `gpu_count`) instead of a dimensions map
- **THEN** it is checked and held exactly as it was before multidimensional capacity existed, translated internally to the composition's mirror dimension

#### Scenario: A dimension past 28 significant digits is held exactly
- **WHEN** a resource declares a dimension of 10^30 + 7 and a reservation holds 10^20 of it
- **THEN** its available quantity is exactly 10^30 + 7 − 10^20, and a claim for that much fits while one for a unit more does not

#### Scenario: An amount beyond the bound is refused where it is read
- **WHEN** a declaration states a capacity of `1E+79`, or a claim requests `1e-90` of a dimension
- **THEN** the site refuses it, naming the bound, registers or holds nothing, and its snapshot reads as before
