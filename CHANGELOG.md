# Changelog

## v0.1.2 — 2026-04-27

- Refactor: SHR and SAT moved out of the canonical XSD into a side
  namespace (http://feel.aero/starlog/ext) defined in
  arinc633-2-navlog-ext-starlog.xsd. The canonical XSD is now strict
  633-2-shaped with no app-specific elements. Existing producers must
  add `xmlns:slx="..."` and prefix the two fields. Consumers that
  don't care about extensions are unaffected.

## v0.1.1 — 2026-04-27

- XSD: added optional `<shear>` (`ShearType`, 0–9 severity index) and `<staticAirTemperature>` (`TemperatureType`, integer with required `unit="C"|"F"` attribute) to `WaypointType`. Both sit between `cumulativeTime` and `fuelRemaining`.
- Two new simple/complex types defined: `ShearType`, `TemperatureType`, `TemperatureUnitType`.
- `examples/sample-anonymized.xml`: representative cruise-level waypoints (BUT, TOC, PIDEL, DIPUN, SIRAT, ENREP, NOPAT, OLMAR, KU, 2127S163E) gain SHR + SAT in canonical Celsius. ADEP/ADES omit both per the "ground-only zero" convention.
- `references/field-definitions.md`: documents both fields plus the rationale (optional per-waypoint scalar enrichments, common in dispatch OFPs).
- Validators unchanged — both new fields are optional and don't affect the existing layer-2 cross-checks.

## v0.1.0 — 2026-04-26

- First public release.
- Self-contained XSD (`references/arinc633-2-navlog.xsd`) covering the nav-log subset of ARINC 633-2: header, waypoint sequence, fuel block, weights, ETOPS, step climb. No external imports.
- Three-layer validation gate documented in `SKILL.md`: xmllint -> Python business-rule cross-checks -> LLM self-check against the source OFP.
- POSIX `validators/validate.sh` wrapping xmllint.
- Stdlib-only `validators/business-rules.py` checking fuel arithmetic, weight balance, ETO monotonicity, segment-distance sum within ±5 NM, ICAO airport codes, alternate / final-reserve fuel positivity. Reports PASS/FAIL with line numbers.
- Two example documents validated end-to-end: `examples/minimal.xml` (smallest possible flight plan) and `examples/sample-anonymized.xml` (long-haul ETOPS-180, ~50 waypoints, anonymized identifiers).
- Synthetic OFP text input (`examples/sample-anonymized.txt`) paired with the sample XML so Claude has a concrete few-shot example.
- Reference docs: `field-definitions.md`, `icao-2012-fpl-mapping.md`, `enums.md`.
- Anonymization stub in `scripts/anonymize.py` (configurable string-replace; v1.1 will add automated PII detection).
- `scripts/push.sh` convenience wrapper.
- GitHub Actions CI runs both validator layers on every push and PR.
- Issue templates for bug reports and new-OFP-format contributions.
- Disclaimer in `README.md` clarifying the relationship to the Jeppesen Electronic Flight Folder XSD and SAE-ITC ARINC 633.
