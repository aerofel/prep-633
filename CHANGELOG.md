# Changelog

## v0.5.1 — 2026-11-30

- **ETOPS airports in the 633-4 output.** Each `CriticalPosition` now carries one `SuitableAirport/Airport airportFunction="ETOPSSuitableAirport"/AirportICAOCode` per airport of its ETP label ("WAAA/YBCS"), before `slx:criticalFuel`. Labels that are not two ICAO codes give none. Before, a 633-4 reader had no ETOPS airport list at all.
- **`slx:etopsDistance unit="nm"`** in `slx:StarLOGExtensions` from "ETOPS : 180 MIN / 1257 NM" (it was written in the `--legacy-633-2` output only). starLOG sizes its 60-min and rule-time diversion rings from it.
- **FIR names in the 633-4 output.** An FIR boundary waypoint now has `waypointLongName` with the FIR's own name from the OFP line ("YBBB    BRISBANE OCEANIC     FIR" → `BRISBANE OCEANIC`), as airline 633-4 output does. The 633-2 `slx:firTransition/slx:name` keeps "name / region".
- **ETD and performance degradation in the 633-4 output.** `Flight@scheduledTimeOfDeparture` from "ETD : 10 0935Z" with the month and year of DATE (the same day placement as the `--json` dump), as airline 633-4 output has it; `slx:performanceDegradation` from "PERF DEG : 3.2" (both were in the `--legacy-633-2` output only). starLOG's FLT page showed "—" for both.
- `tests/golden_xml.json`: new SHA-256 for the three packs (only the lines above changed).

## v0.5.0 — 2026-11-13

- **New `--json PATH` option.** After the normal run, `scripts/prep_633.py` also writes `dump_json(plan, text)` to `PATH`: the parsed `FlightPlan` as-is (`dataclasses.asdict`) plus a top-level `derived` block for the flight briefing. Exit codes are unchanged; `--json` with `--batch` is a usage error (exit 2). The 633-4 XML is byte-identical: no dataclass field and no parser changed, every correction lives in `derived`.
- **`derived` block.** `etd_min`, `eta_min`, `tdv_min`, `etd_date` (ETA in "day minutes" counted from 00:00Z of the ETD date, so a next-day arrival is 1440 or more, also when the CFP prints the ETD day on a next-day ETA); `windows[]` (`airport, role, from, to, eta` in day minutes, role typed from the heading each `VALIDITY WINDOW` line sits under: `destination`, `alternate`, `rcf_destination`, `rcf_alternate`, `etops`, `fuel_era`; the ETOPS list repeated on the ETOPS pages is kept once); `raim` (`passed` / `failed` / `unknown`); `rcf` (figures of the `REDUCED CONTINGENCY FUEL PROCEDURE` page, or `null` when the pack has none); `alt_time_min`; `weather` (the `airport_weather` list without the empty duplicate blocks the NOTAM section produces).
- **`--out-dir` now also applies to a single input** (it was read in `--batch` mode only), so a run can write `{callsign}_{date}_633-4.xml` away from the pack.
- **First tests.** `tests/test_json_dump.py` (standard library `unittest`; run `python3 -m unittest discover -s tests -v`). `tests/golden_xml.json` holds the SHA-256 of the XML of three real packs, taken before the change; tests that need a pack are skipped when it is absent, and all outputs go to a temporary directory.

## v0.4.0 — 2026-07-12

- **Master output format is now namespaced ARINC 633-4.** `scripts/prep_633.py` emits a `<FlightPlan xmlns="http://aeec.aviation-ia.net/633" …>` document with `<M633Header versionNumber="4"/>` by default. The whole parsing layer is untouched — only the emission layer changed. New emitter (`emit_xml_v4` + `_emit_v4_*` / `_v4_*` helpers) builds, in the observed top-level order: `M633SupplementaryHeader`, `FlightInfo?`, `Remarks?` (raw FPL as an `ATC` remark), `FlightPlanHeader/RouteInformation` (CruiseProcedure + CostIndex, `VerticalProfileDescription` from step climbs, `GroundDistance`), `FuelHeader` (TripFuel/ContingencyFuel/AlternateFuels+FinalReserve/AdditionalFuels/ProtectedExtraFuels/TakeOffFuel/TaxiFuel/BlockFuel with `EstimatedWeight/Value unit="kg"` + ISO `Duration`), `WeightHeader` (DryOperatingWeight/ZeroFuelWeight/TakeoffWeight/LandingWeight + StructuralLimit), `Waypoints` (arc-second `Coordinates`, `Altitude unit="ft/100"`, `SegmentWind`, `SegmentShearRate`, `SegmentTemperature`, `TrueAirSpeed`/`GroundSpeed`, `GroundDistance`, `TimeFromPreviousWaypoint`/`CumulatedFlightTime` as ISO 8601, `CumulatedBurnOff`, `FuelOnBoard`, `Function`), `NonStandardFlightPlanningType` + `ETOPSSummary` (ETOPS) / `ContingencySavingHeader` (RCF), and a trailing `slx:StarLOGExtensions`.
- **Coordinates** are signed arc-seconds (degrees × 3600, one decimal); **durations** ISO 8601 (`PT9H17M`); legacy `WaypointKind` → 633-4 `Function`; ETOPS `ruleTime="PT03H00M"` style; `slx:criticalFuel` inside each `CriticalPosition` (the OFP text gives only critical fuel, no suitable-airport matrix).
- **`--legacy-633-2` flag** emits the previous non-namespaced `<FlightPlan version="633-2">` format unchanged for back-compat.
- **Dropped sections.** Weather, NOTAMs, winds-aloft/descent/alternate grids, suitability windows, fuel-burn alternatives, operational notes and alternate routes have no official 633-4 home yet; the master output drops them and prints a `note:` to stderr listing what was dropped. `--legacy-633-2` still captures them under the old `slx:*` catalogue.
- **Validators are format-aware.** `validators/validate.sh` runs xmllint well-formedness for 633-4 (the licensed v4 XSD is not redistributable) and keeps XSD schema validation for `--legacy-633-2` output. `validators/business-rules.py` detects the format by root namespace and validates the v4 profile against namespaced paths — six categories: ICAO codes, fuel arithmetic (`BLOCK == TRIP+CONT+ALTN+FINRES+ADD+TAXI` and `TAKEOFF == BLOCK−TAXI`, ±5 kg), `TOW == ZFW + TAKEOFF fuel` (±5 kg), monotonic `CumulatedFlightTime`, ≥ 2 waypoints, first/last waypoint match ADEP/ADES. The legacy profile is unchanged.
- **New simple-text input path.** A `.txt` reference OFP (the `GENERIC CARRIER` format used by `examples/*.txt`) is now parsed directly by `parse_simple_ofp` — no pdftotext — so the emitter can be exercised end-to-end without a real (never-committed) PDF.
- **Examples regenerated as 633-4** (`examples/minimal.xml`, `examples/sample-anonymized.xml`); the previous 633-2 versions are kept as `examples/minimal-633-2.xml` / `examples/sample-anonymized-633-2.xml`. Both `.txt` sources were regenerated to be self-consistent (per-waypoint coordinates added, `TOF = BLOCK − TAXI`, `TOW = ZFW + TOF`), which also fixed a stale fuel/weight inconsistency that had been failing the current business rules. All four example XMLs pass both validation layers.

## v0.3.1 — 2026-06-19

- **Fix: TOC/TOD no longer emit `(0,0)` coordinates.** Top-of-Climb / Top-of-Descent are computed performance points the OFP nav-log prints with timing/fuel but no `lat/lon` row, so the parser left them at the placeholder `(0.0, 0.0)` (Gulf of Guinea) — corrupting any downstream map / FMS coordinate export (and stretching map bounding boxes to include Africa). `scripts/prep_633.py` now post-processes the waypoint list before `plan.waypoints = waypoints`: any point still at `(0,0)` is interpolated onto its route leg between the bracketing real fixes using the remaining-distance (`rdst_nm`) ratio, antimeridian-safe. Segment-distance sum (Layer 2) is unaffected. Verified on ACI600 NWWW-NTAA (CFP 70905): TOC → S22 00.0/E170 57.0, TOD → S18 44.9/W151 59.0; 0 remaining `(0,0)` points; 6/6 business rules still PASS.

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
