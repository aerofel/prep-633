# Changelog

## v0.3.0 — 2026-04-27

- **`scripts/prep_633.py`** — deterministic end-to-end navtech-CFP → ARINC 633-2 v0.2 XML pipeline. Stdlib only. Reads a PDF via pdftotext, parses every section a navtech OFP carries (general info, flight plan info, dispatch comments, specifications, MEL/CDL, VAAC, fuel summary, weight summary, route string, step-climb profile, fuel-burn adjustment alternatives, waypoint nav-log, FIR transitions, ETOPS scenarios with per-divert fuel breakdowns, suitability windows, en-route / descent / alternate winds-aloft grids, ICAO FPL message, company NOTAMs, per-airport NOTAM digest, METAR/TAF/SIGMET/runway inventory), emits the v0.2 XML, then runs xmllint + business-rules.py.
- Verified on all 12 navtech CFPs in the Aircalin operator's local archive (VTBS-NWWW, NWWW-VTBS, VTBS-LFPG, LFPG-VTBS, VTBS-NWWW, NWWW-WSSS, WSSS-NWWW, NZAA-NWWW): 12/12 pass both validation layers.
- Format variations encoded in the parser:
  - Three NOTAM-section formats: single-asterisk per NOTAM (`* A1253/26 …`), triple-asterisk-prefixed airport (`*** LFPG:`), inline-ICAO + first NOTAM on same line (`NWWW: A96/26 …`).
  - RCF (re-clear) flights with `DEST 2 (RCF)` and `DEST 2 ALTN` — second destination becomes a `DESTINATION` suitability window.
  - `EROPS` / `EXTRA` / `TANKERING` fuel categories fold into canonical `additional` so the layer-2 fuel-arithmetic invariant balances against `block`. Broken-out values stay under `slx:eropsFuel / slx:extraFuel / slx:tankeringFuel`.
  - `RTE.R` line variants: `3 PC` vs `5 PC` vs `5 MIN` (flexible token-skip regex).
  - Multi-page waypoint blocks: lat row on page N, page footer + page header + blank line, lon row on page N+1. The pre-processing step strips the page-break artefacts and the trailing blank that pdftotext leaves behind.
  - Synthetic SID turn point right after ADEP (unnamed lat/lon row before the first named fix) is silently dropped — it's a polyline vertex of the SID, not an operationally meaningful waypoint.
  - Multiple ETP scenarios at the same lat/lon (1EO_DEPRESS / 2ENG_DEPRESS / 1EO_DRIFTDOWN) collapse to a single waypoint labelled ETP1/ETP2/ETP3 by appearance order; the per-scenario fuel breakdown lives under `slx:etopsScenarios`.
  - Unnamed coordinate-only waypoints (e.g. the OFP shows just `S21 27.0 / E163 00.0` with no fix name) are emitted with a synthesised coord ident matching the navtech style (`2127S163E` for whole-degree pairs, full DMS otherwise).
- Suitability windows now emit at document-root level so they're captured for non-ETOPS flights too (RCF destinations, alternates, fuel ERA airports).
- Default output naming: `{callsign}_{flight-date}_633-2.xml` next to the source PDF (or in `--out-dir`).
- Updated `SKILL.md`: the script is now the preferred path. Layer 3 (LLM self-check) remains a Claude responsibility.

## v0.2.0 — 2026-04-27

- **No data left behind.** Massive expansion of the slx extension namespace
  (`http://feel.aero/starlog/ext`) to cover every operationally meaningful
  field carried by a modern navtech / Lido / Jeppesen OFP that the canonical
  633-2 nav-log subset does not model. Goal: round-trip an OFP PDF into XML
  without dropping any structured information the source actually carries.
- Canonical XSD: added `xs:any namespace="##other"` extension hooks to
  `FuelBlockType`, `WeightsType`, `EtopsType`, and the `FlightPlan` root
  (in addition to the existing hooks on `HeaderType` and `WaypointType`).
  Backwards-compatible — existing `examples/sample-anonymized.xml` and
  `examples/minimal.xml` still validate untouched.
- Extension namespace XSD: ~50 new typed elements organised in five groups —
  per-waypoint enrichment (magneticCourseAvg, trueCourseDirect,
  trueCourseArrival, mora, windComponent, remainingDistance, fuelFlow,
  climbDescentMode, firTransition, windAtFL); per-header enrichment
  (cfpIssueTime, captain, dispatcher, crewComposition, performanceDegradation,
  etopsDistance, etopsSpeedSchedule, fuelEraAerodrome, fuelBiasPerTonne,
  averageWindComponent, averageTemperature, nautAirMiles, tankering,
  raimStatus, previousAirport, runways, routeString, icaoEquipment, pbn,
  selcal, transponderCode, efbVersion, qrhRevision); per-fuel
  (fuelTimes, eropsFuel, extraFuel, tankeringFuel, discretionaryFuel,
  requestedFuel); per-weights (payload, dowCorrected, cargo, mail, ballast,
  passengers, estimatedBurnoff, sectorTanker, onboardOxygen); per-ETOPS
  (etopsScenarios with 1EO_DEPRESS / 2ENG_DEPRESS / 1EO_DRIFTDOWN scenario
  groups, full per-divert fuel breakdown, suitabilityWindows, speedSchedule);
  document-root sections (atcFlightPlan, operationalNotes, companyNotams,
  notams, weather, windsAloft, descentWinds, alternateWinds, alternateRoute,
  fuelBurnAdjustment, rawSection).
- New example: `~/Desktop/🌺 Aircalin/Flight/ACI501_2026-04-23_633-2.xml` —
  ~900 lines covering the full ACI501 VTBS-NWWW dispatch (CFP 68028) with
  every section the OFP carries: 60-waypoint nav log including AKDAT and 5
  FIR boundaries the v0.1.2 emission missed, full ETOPS scenario tables
  (4 ETPs × 3 scenarios with per-divert fuel breakdown), 45-row winds-aloft
  grid at FL100/150/300/350/410, descent winds, alternate winds, full
  alternate-route nav log NWWW→NFFN, METAR/TAF for 8 airports, runway
  inventory per airport, categorised airport NOTAMs, company NOTAMs, MEL/CDL
  items, VAAC volcanoes (Semeru, Lewotobi), ATC FPL message, dispatch
  comments, fuel-burn profile alternatives. Local-only — not committed.
- starLOG resource: `~/Sites/Swift/starLOG/starLOG/Resources/
  ACI501_2026-04-23_633-2.xml` updated to the v0.2 emission so the app can
  consume the richer schema.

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
