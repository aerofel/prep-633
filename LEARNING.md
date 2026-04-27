# prep-633 — Learning Journal

A living log of discoveries, format quirks, and architectural decisions for future sessions.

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
