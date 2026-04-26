# Changelog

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
