# prep-633 — Learning Journal

A living log of discoveries, format quirks, and architectural decisions for future sessions.

## 2026-11-13 — `--json` dump: fixes go in `derived`, never in the parser

- **The XML must stay byte-identical**, so `dump_json` leaves the dataclasses alone and re-reads the pack text for everything the parser gets wrong. `tests/golden_xml.json` (SHA-256 of three real packs) guards it.
- **`parse_suitability` mis-types windows.** Under `SUITABILITY DEST & ALT :` both lines become `DESTINATION`, and so do the two RCF lines. On ETOPS packs the list is printed a second time under `EARLIEST/LATEST ARRIVAL TIME FOR ETOPS ADEQUATE/SUITABLE AIRPORTS`, where it inherits the last role (`FUEL_ERA`). Use `derived.windows`.
- **`header.raim_status` is the first word of the dispatcher's remark** (`VALIDATION`, `N.T.R`, `NIL`, `WS:323:RAIM`), because the `RAIM : * ...` line overwrites the page-2 result. The reliable line is `RAIM VALIDATION PASSED|FAILED`.
- **`airport_weather` holds every airport twice**: the NOTAM section repeats the `DEPARTURE:/ARRIVAL:/OTHER:` headers. The second block has no report, except the last one, which can swallow the header of the minima sheet (`TAF   METAR   MINIMUM JEPPESEN ...`) as a TAF.
- **The ETA day of month is not reliable.** One CFP prints `ETD : 20 1520Z  ETA : 20 0014Z` for a next-day arrival. Rule: ETA = first occurrence at or after ETD. On all 33 archive packs `ETA − ETD − TDV` is exactly 20 min.
- **`--out-dir` was ignored for a single input**, so a test run would have written the XML next to the pack. It now applies to both modes.
- **RCF page shape is stable** over 11 packs (decision point of 3 or 5 letters, `ETE` as `HH.MM`, minimum required fuel time as `HH:MM`).

## 2026-07-12 — Master output switched to namespaced ARINC 633-4

Reworked the emission layer so the default output is namespaced 633-4 (`emit_xml_v4`), matching the production Navtech reference corpus (`starLOG/…/Tests/…/Resources/V4_*.xml`) element-for-element. The parser is untouched; `emit_xml` (633-2) is preserved behind `--legacy-633-2`.

- **Mirror the reference casing/units exactly.** The v4 vocabulary is picky and easy to get subtly wrong: `FlightInfo` attributes are `captain` / `sELCAL` / `aTCCallsign` (odd camelCase); coordinates are signed **arc-seconds** (`latitude="45600.0"` = 13.6667° × 3600), one decimal; altitudes `unit="ft/100"`; durations ISO 8601; fuel/weights `EstimatedWeight/Value unit="kg"`; ETOPS `ruleTime="PT03H00M"` (padded). I padded *all* emitted durations to `PT%02dH%02dM` — the reference mixes padded and unpadded, and the Swift decoder accepts both, so padding is the deterministic choice.
- **`slx:criticalFuel` lives inside each `CriticalPosition`.** An OFP's ETOPS text only publishes the binding critical fuel per ETP, not the full two-suitable-airport matrix the vendor files carry, so we emit `PositionName` + `Coordinates` + `CriticalTime` + `slx:criticalFuel` and never fabricate a `SuitableAirport`.
- **The v4 business rules deliberately drop the segment-distance-sum check** that the legacy profile has. That freed the examples from needing a waypoint set whose segments sum to the declared total.
- **The committed `examples/sample-anonymized.txt` was internally inconsistent** and had never actually been machine-parsed (the script only read navtech PDFs): 35 waypoints whose segments summed to 3963 NM against a declared 4679, no coordinates, and `TOF = BLOCK` (violating the post-2026-06-03 `TOF = BLOCK − TAXI` rule — the legacy example XMLs had been silently failing Layer 2). Fixed by regenerating both `.txt` files from the rich legacy XML: added a per-waypoint coordinate column, recomputed `TOF/TOW/LDW` to the liftoff convention, and added a small `parse_simple_ofp` so the skill can run end-to-end on the `.txt` without a real PDF. All four example XMLs (two 633-4, two legacy) now pass both layers, and CI (`validators/*.py examples/*.xml`) is green.
- **CI validates every `examples/*.xml`.** Any preserved legacy sample must therefore still pass — regenerate it with `--legacy-633-2`, don't ship the stale hand-authored bytes.

## 2026-06-03 — TOF/TOW/LDW flipped to source-faithful (resolves v0.2 deferral)

The old convention forced `TOF = block (incl taxi)` and recomputed `TOW = ZFW + block`, which made `<tow>`/`<ldw>` print **+TAXI kg** above the OFP's own E.WT block (e.g. ACI501 LFPG-VTBS: XML TOW 234264 vs OFP 233864, a +400 kg = taxi offset). That mismatch fails a strict Layer-3 reconcile against the source.

Flipped to **source-faithful**: keep the OFP page-6 figures verbatim — `TOF = T/O FUEL = block − taxi`, plus the printed `TOW` and `LAW`. Changes:
- `scripts/prep_633.py::_emit_weights` no longer overrides the parsed values; it only computes a fallback when the OFP omitted a field.
- `validators/business-rules.py` Rule 2 now checks `BLOCK == TRIP+CONT+ALTN+FINRES+ADD+TAXI` **and** `TOF == BLOCK − TAXI` (was `TOF == sum`). Rule 3 (`TOW == ZFW + TOF`) is unchanged and now reconciles with the OFP's printed TOW.
- `references/field-definitions.md` lines 184/204 still describe the *old* convention — update on next pass.

Net: `<block>` (= FOB/ramp) is unchanged; `<tof>`/`<tow>`/`<ldw>` now match the OFP exactly. Re-verified end-to-end on ACI501 (12/12 archive flights should be re-run to confirm none relied on the old inflated TOW).

## 2026-04-27 — v0.3 — script-driven pipeline, batch-validated against Aircalin's archive

Built `scripts/prep_633.py`: stdlib-only Python that takes a navtech CFP PDF, runs pdftotext, parses every operationally meaningful section into typed dataclasses, emits the v0.2 XML, then runs Layer 1 (xmllint) + Layer 2 (business-rules.py). Verified on all 12 navtech CFPs in the operator's local archive (Bangkok / Singapore / Auckland / Paris / Noumea rotations). 12/12 pass.

Lessons that the parser had to absorb — the OFP format is "consistent within an operator" but has variations the LLM-driven path glossed over:

- **Three NOTAM-section formats coexist in the same operator's fleet.** Single-asterisk per NOTAM (`* A1253/26 …`) is what most regional flights use. The VTBS-LFPG and LFPG-VTBS rotations use triple-asterisk-prefixed airport blocks (`*** LFPG:`). The short-haul ACI740/741 NWWW-WSSS rotation puts the airport ICAO and the first NOTAM ID on the same line (`NWWW: A96/26 REVIEW A1441/25`). Don't pin the parser to one shape.

- **RCF (re-clear) flights are common on long-haul.** ACI500 VTBS-LFPG and ACI501 LFPG-VTBS publish a `DEST 2 (RCF)` line plus a `DEST 2 ALTN` line on page 2, then `SUITABILITY DEST 2 & DEST 2 ALT :` validity windows. Both go into the canonical `<alternates>` list and into `slx:suitabilityWindows` with role `DESTINATION`. The XSD doesn't model an RCF role explicitly — that's an acceptable v0.x simplification.

- **Fuel category bookkeeping has TWO live conventions.** OFP convention: `BLOCK = TRIP + CONT + ALTN + FINRES + ADD + EROPS + EXTRA + TANKERING + TAXI`, and OFP "T/O FUEL" = `BLOCK − TAXI`. Skill convention (per the canonical XSD): `TOF = TRIP + CONT + ALTN + FINRES + ADDITIONAL + TAXI` where `ADDITIONAL` absorbs `EROPS + EXTRA + TANKERING`. The script folds those three into the canonical `additional` so the layer-2 fuel-arithmetic invariant holds, and re-emits the broken-out values under `slx:eropsFuel / slx:extraFuel / slx:tankeringFuel` so consumers can recover the original split. TOW.planned is recomputed as `ZFW + TOF` (i.e. lift-off weight at the gate, including taxi); LDW.planned as `TOW − TRIP`.

- **Page-break stripping must drop the trailing blank too.** When pdftotext renders a navtech CFP, the page footer line is followed by a blank line and the next page's header. Removing only the footer/header leaves a stray blank between the lat row and the lon row of any waypoint block straddling pages — and the parser silently drops the waypoint. UPLAM was the canary on the ACI501 sample (lat row on page 9, lon row on page 10).

- **There is exactly one "synthetic SID turn" right after every ADEP.** The OFP renders the first turn-after-takeoff as a lat/lon-only row with no name above it. It's a polyline vertex of the published SID, not an operationally meaningful waypoint. Dropping it cleanly (no name → don't emit) is the right move; the segment-distance sum reconciles within ±5 NM tolerance after dropping a 2 NM segment.

- **ETP rows duplicate by scenario.** At each ETP position the OFP emits one row per critical scenario (1EO_DEPRESS, 2ENG_DEPRESS, 1EO_DRIFTDOWN), all sharing the same lat/lon. Collapse to a single waypoint labelled ETP1 / ETP2 / ETP3 by appearance order. The per-scenario fuel breakdown lives under `slx:etopsScenarios`. The drift-down ETP can be at a slightly different lat/lon from the depress ETP (drift-down is slower → upstream of depress) — keep both as distinct waypoints.

- **Coordinate-only waypoints need synthesised idents.** Some entries in the nav log show just `S21 27.0 / E163 00.0` with no fix name — they are airway-vertex points the operator uses without a published five-letter ARINC 424 ident. Emit them with a navtech-style coord ident: whole-degree pairs become `21S163E`, others use the full DMS form `2127S16300E`.

- **Layer 3 (LLM self-check) stays a Claude responsibility even with the script.** The script is deterministic on numeric tables but cannot judge whether the dispatcher's free-text comments make sense for the route, whether the MEL items affect the planned profile, or whether a NOTAM about a closed runway invalidates the filed approach. Read the source PDF and the emitted XML side by side before delivering.

## 2026-04-27 — v0.2 "no data left behind" — extension namespace as the design pattern

The canonical 633-2 subset captures ~30 % of what a real navtech / Lido / Jeppesen OFP actually publishes. The remaining ~70 % is structurally rich: per-waypoint AMC/TCD/TCA/MORA/COMP/RDST, FIR transitions, full winds-aloft grid (5+ flight levels per fix), per-ETP scenario fuel breakdowns (1EO_DEPRESS / 2ENG_DEPRESS / 1EO_DRIFTDOWN with per-divert cruise/holding/IAP/APU/ice/uncertainty/total split), suitability windows, METAR/TAF/runway inventory per airport, categorised NOTAMs, MEL/CDL items, VAAC volcanoes, ATC FPL message, dispatch comments, fuel-profile alternatives, ICAO Item 18 codes (PBN, SELCAL, transponder), and a full alternate-route nav log.

**The extension namespace pattern is the right answer.** v0.1.2 already established `slx:shear` and `slx:staticAirTemperature` per-waypoint as a clean precedent; v0.2 extends that pattern across the entire OFP surface. Key design choices:

- **Hooks at every container level.** The canonical XSD now carries `xs:any namespace="##other"` on `FlightPlan`, `header`, `waypoint`, `fuel`, `weights`, and `etops`. Producers can attach typed slx:* elements at any of those points without breaking strict 633-2 consumers.
- **Typed, not free-text.** Every new element has a typed restriction (DegreeType 0..359, WindComponentType signed kt, ClimbDescentModeType enum, EtopsScenarioKindType enum, MORA in feet, Mass / Distance / Speed with unit attributes). The single exception is dispatch free-text annotations (slx:dispatchComments, slx:routeConstruction, NOTAM bodies) which are inherently prose. `slx:rawSection` is a last-resort container for anything not yet modelled — but every OFP field on the ACI501 reference now has a typed home.
- **One XML, two readers.** Strict 633-2 consumers see the canonical spine and ignore everything else. starLOG and any partner that opts in via `xmlns:slx="..."` gets the full picture. No fork, no parallel formats.
- **Internal type refs in the slx XSD must use the slx: prefix.** Since the slx XSD has a targetNamespace, references like `type="MassUnitType"` fail to compile — must be `type="slx:MassUnitType"`. xmllint catches this; first-time mistake when adding more types.
- **Multi-schema validation deferred.** xmllint --schema only takes one XSD. Strict per-namespace validation of slx:* against `arinc633-2-navlog-ext-starlog.xsd` requires Saxon or libxml2's catalog resolver. The shell wrapper still runs only the canonical XSD; v1.x may add a second pass. The slx XSD is parseable today (xmllint --noout succeeds), so the contract is enforceable at build time.
- **AKDAT and FIR boundaries.** v0.1.2's emission silently dropped one mid-route waypoint (AKDAT) and 5 FIR boundary annotations. v0.2 includes them. Lesson: when distilling a reference flight, read the OFP's per-waypoint table column-by-column, not just the cruise checkpoints. Use `kind=FIR` on the boundary entry plus a `slx:firTransition` child for the FIR ICAO + name.
- **TOF convention still deferred.** v0.2 keeps the v0.1 fuel arithmetic (TOF = TRIP+CONT+ALTN+FINRES+ADD+TAXI, i.e. TOF = block including taxi). The OFP's actual T/O FUEL = block - taxi (= 66792 kg for ACI501). Recoverable; not adding a duplicate slx:takeoffFuel to keep the canonical block authoritative.

## 2026-04-27 — Custom fields belong in a side namespace

Added SHR/SAT to the canonical XSD in v0.1.1. User pushed back: pure
633-2 means pure 633-2; custom fields go in their own namespace.
Refactored in v0.1.2 using xs:any processContents="lax" on
WaypointType + HeaderType, plus a sibling XSD targeting
http://feel.aero/starlog/ext. Any future bespoke fields (e.g. position
fusion sources, IFE-derived data) follow the same pattern.

## 2026-04-27 — Adding shear + SAT (v0.1.1)

- v0.1.0 scoped the navlog subset by walking the Jeppesen `FpResponse*` checkpoint shape and our reference NAVLOG HTML — but the `WAYPOINTS` JS array in the HTML contains `shr` and `sat` columns that we read past without modelling. The user noticed the gap when the iOS app rendered cruise rows missing the shear and SAT cells. Lesson: when distilling a subset, enumerate every column of the source-of-truth fixture, not just the ones a generic IFE/EFB would care about.
- Both fields are modelled as optional. `shear` is a single non-negative integer 0–9 (matches the source HTML's coded range; pilots' eyeball "scale" rather than a physical dimensionless number). `staticAirTemperature` carries an explicit `unit` attribute (`C`/`F`) — Celsius is canonical, but US carriers occasionally publish in Fahrenheit, and refusing to round-trip would be hostile.
- Anchored the new elements between `cumulativeTime` and `fuelRemaining`. That position keeps the per-waypoint scalar block contiguous and matches the visual order in the NAVLOG HTML's `<thead>`.
- Layer 2 (business-rules.py) needed no edits: shear and SAT are advisory and have no arithmetic invariants we'd cross-check against.

## 2026-04-26 — Bootstrap

- Genesis: brainstorm conversation Apr 22-25 settled on Jeppesen's publicly documented Electronic Flight Folder XSD as the structural lineage for `references/arinc633-2-navlog.xsd`. The official ARINC 633-2 XSD from SAE-ITC is paywalled (~$400) and not redistributable; Jeppesen's schema embeds 633-1 / 633-2 payloads and exposes the underlying common types (checkpoints, segments, airports, ETPs) under a clear license. The skill ships a clean-room subset modelled on the *semantics* — not a redistribution of the Jeppesen file.
- Anonymization-first commit policy: real OFPs (PDF or text) live only under `test-fixtures/` (gitignored). `scripts/anonymize.py` is a configurable string-replace stub for v0.1; v1.1 will add automated PII / operator-watermark detection. Manual review of the diff is mandatory before any sample lands in `examples/`.
- Three-layer validation gate is the contract: XSD (xmllint) -> Python business rules -> LLM self-check. Layer 2 catches the failure mode where Layer 1 is satisfied but the data is operationally wrong (mis-read CFP value, transposed digits in fuel, wrong sign on coordinates). Layer 3 is the last line of defence against the LLM emitting plausible-looking but ungrounded XML.
- Decision: the XSD includes an optional `header/totalDistance` element so Layer 2 can sanity-check the segment-distance sum. Without it, the rule is tautological. ±5 NM tolerance is the same threshold the brainstorm settled on.
- libxml2's xmllint rejects XML comments containing `--`. The XSD's section dividers had to use single-hyphen delimiters in comment bodies (the `-->` close itself is fine).
- Fuel arithmetic convention from the plan: `TOF = TRIP + CONT + ALTN + FINRES + ADD + TAXI`. This treats TOF as block fuel including taxi, which differs from the dispatch-floor convention where `BLOCK = TOF + TAXI` (so `TOF = BLOCK - TAXI`). The plan's convention is what Layer 2 enforces; both `examples/*.xml` were adjusted to match. If a future OFP format follows the dispatch-floor convention, we either (a) extend Layer 2 to accept either definition, or (b) normalise during ingestion. Decision deferred to v0.2.
