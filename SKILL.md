---
name: prep-633
description: Use when user provides an OFP (PDF or text) and asks for ARINC 633-2 XML, says "prep 633", "convert OFP", "make a flight plan XML", or wants to feed a flight plan to starLOG / a 633-aware EFB. Produces XML conforming to the publicly documented ARINC 633-2 flight plan structure (via Jeppesen Electronic Flight Folder XSD lineage). Validates with xmllint + business-rule cross-checks before returning. Refuses on unreadable PDFs or missing critical fields rather than silently emitting partial XML.
user_invocable: true
---

# prep-633 — OFP to ARINC 633-2 nav-log XML

Convert a real-world Operational Flight Plan (OFP) — supplied as a PDF, plain text, or pasted block — into a validated ARINC 633-2 nav-log XML document. The output is suitable for ingestion by `starLOG` or any other EFB component that reads 633-2.

## When to trigger

Activate this skill when the user:

- Supplies a navtech / Jeppesen / Lido / SITA OFP (PDF or text) and asks for "the XML", "633-2", "prep 633", "convert OFP", or "make a flight plan XML".
- Mentions feeding a flight plan to `starLOG` or a 633-aware EFB.
- Drops a file matching `*.ofp`, `*-OFP.pdf`, `ACI-*.pdf`, `LIDO-*.txt`, etc., and says "convert" or "prep".

## Paths

- **Skill root:** `~/.claude/skills/prep-633/` (symlinked to `~/Sites/Skills/prep-633/`)
- **Extractor (preferred):** `scripts/prep_633.py` — deterministic Python parser for navtech CFPs (Aircalin / Air Caledonie International). End-to-end pipeline: PDF → pdftotext → section parser → XML → xmllint + business-rules.
- **XSD:** `references/arinc633-2-navlog.xsd`, `references/arinc633-2-navlog-ext-starlog.xsd`
- **Reference docs:** `references/field-definitions.md`, `references/icao-2012-fpl-mapping.md`, `references/enums.md`
- **Examples:** `examples/minimal.xml`, `examples/sample-anonymized.xml`, `examples/sample-anonymized.txt`
- **Validators:** `validators/validate.sh`, `validators/business-rules.py`

## Preferred path: run the script

If the OFP is in the Aircalin navtech format, prefer the script — it parses every section deterministically (no LLM transcription) and is the same code path used to ingest the operator's archive of past OFPs.

```sh
# Single OFP, output next to the PDF as {callsign}_{YYYY-MM-DD}_633-2.xml
python3 scripts/prep_633.py path/to/ACI-NNNN-YYYY-MM-DD-HHMM-XXXX.pdf

# Batch: every navtech-format PDF in a directory
python3 scripts/prep_633.py --batch path/to/Archive/

# Override output location
python3 scripts/prep_633.py path/to.pdf --out /tmp/test.xml
```

The script runs Layer 1 (xmllint) and Layer 2 (business-rules.py) automatically and exits non-zero on failure. Layer 3 (LLM self-check) remains a Claude responsibility — open the source PDF and the emitted XML side by side, walk through the header/route/fuel/weights/ETOPS/step-climb sections, and confirm every value reconciles before delivering. The script never invents numbers; if a critical field is unparseable it raises `OfpParseError` and refuses to write XML.

The script handles all the navtech format variations seen in production: single-asterisk per-NOTAM (`* A1253/26 …`), triple-asterisk-prefixed airport blocks (`*** LFPG:`), inline ICAO+NOTAM-on-same-line (`NWWW: A96/26 …`), RCF (re-clear) flights with `DEST 2 (RCF)` second-destination plus `DEST 2 ALTN`, `EROPS/EXTRA/TANKERING` fuel categories that fold into canonical "additional", and multi-page waypoint blocks where the lat row sits on one page and the lon row on the next.

## Three-layer validation gate

Output must pass all three layers in order. Never return partial XML or skip a layer.

### Layer 1 — XSD schema (xmllint)

```sh
validators/validate.sh path/to/output.xml
```

Wraps `xmllint --schema references/arinc633-2-navlog.xsd --noout`. If it fails:

1. Read the error (line number, expected element, actual content).
2. Fix the XML (do **not** edit the XSD).
3. Retry. Maximum **3 retries**, then surface a structured failure to the user.

### Layer 2 — Business rules (Python)

```sh
python3 validators/business-rules.py path/to/output.xml
```

Checks (stdlib only):

- ICAO codes match `[A-Z]{4}` for ADEP / ADES / alternates.
- `TOF == TRIP + CONT + ALTN + FINRES + ADD + TAXI` (kg, after unit normalisation).
- `TOW.planned == ZFW.planned + TOF`.
- `cumulativeTime` monotonic non-decreasing across the waypoint sequence.
- Sum of `segmentDistance` within ±5 NM of `header/totalDistance`.
- `alternate` fuel and `finalReserve` strictly positive.

A failure here is *not* a schema problem — it is a data quality problem (mis-read OFP value, transcription error). Re-extract the offending field from the source OFP and re-emit. Do not paper over with arbitrary tweaks.

### Layer 3 — LLM self-check

Before delivering the XML, re-read the source OFP and the emitted XML side-by-side and walk through:

- Header — operator / callsign / registration / aircraft type / date / ADEP / ADES / alternates / CFP number all match the source.
- Route — every waypoint identifier in the OFP appears in `<waypoints>`, in order, with the right airway and FL.
- Fuel — TRIP / CONT / ALTN / FINRES / ADD / TAXI / BLOCK each match the OFP fuel summary lines.
- Weights — DOW / ZFW / TOF / TOW / LDW each match, with planned and max where applicable.
- ETOPS — minutes match; ETPs have correct labels, positions, critical fuel, time-from-departure.
- Step climb — each step in the OFP profile is captured.

If anything diverges, fix and re-run Layers 1+2.

## Refusal conditions

Refuse to emit XML — return a structured explanation instead — when any of these are true:

- The PDF is unreadable (encrypted, image-only without OCR, corrupted).
- Callsign is missing or ambiguous.
- ADEP, ADES, or the route waypoint table is missing or truncated.
- The fuel summary block cannot be located.
- Weights (DOW/ZFW/TOF/TOW) are absent.

Never invent a value to satisfy the schema. Better to refuse and ask than to emit XML that *looks* valid but is operationally wrong.

## Authoring tips

- **No data left behind.** Every operationally meaningful field the source OFP carries has a typed home in v0.2 — pure 633-2 elements for the spine, slx:* extension elements (`http://feel.aero/starlog/ext`) for everything else. Aim for round-trip completeness: if the OFP publishes it, the XML should carry it. See `references/arinc633-2-navlog-ext-starlog.xsd` for the full extension catalogue.
- **Extension hook map.** The canonical XSD carries `xs:any namespace="##other" processContents="lax"` on `FlightPlan` (root), `header`, `waypoint`, `fuel`, `weights`, and `etops`. Producers attach slx:* elements at any of those points; pure 633-2 consumers ignore them.
- **Typed > free-text.** Prefer the typed slx element (`slx:mora`, `slx:windComponent`, `slx:performanceDegradation`, etc.) over stuffing OFP data into prose. Reserve free-text for genuinely unstructured material: dispatch comments, NOTAM bodies, raw FPL message. Use `slx:rawSection` only when no typed element fits — and consider whether it's time to extend the slx XSD instead.
- **Per-waypoint enrichment to capture.** For every waypoint the OFP nav-log table gives you: AMC (avg mag course → `slx:magneticCourseAvg`), TCD (true course direct → `slx:trueCourseDirect`), TCA (true course arrival → `slx:trueCourseArrival`), MORA in feet (→ `slx:mora unit="ft"`), wind component signed (P=tail M=head → `slx:windComponent`), remaining distance (→ `slx:remainingDistance`), CLB/CRZ/DSC marker (→ `slx:climbDescentMode`). FIR boundary lines map to `<kind>FIR</kind>` plus a `slx:firTransition` child carrying the FIR ICAO + name.
- **ETOPS scenarios.** Typical OFP publishes 3 critical scenarios per ETP (1EO_DEPRESS, 2ENG_DEPRESS, 1EO_DRIFTDOWN) with per-divert fuel split (cruise+descent / holding / IAP / APU / ice / uncertainty / total). Capture them all under `slx:etopsScenarios` — referencing each ETP by its label. The drift-down ETP is often at a slightly different position from the depress ETP because drift-down speed is slower; record it on its own scenario record.
- **Few-shot references.** `examples/sample-anonymized.txt` + `examples/sample-anonymized.xml` for the canonical-only shape. The local-only ACI501 emission at `~/Desktop/🌺 Aircalin/Flight/ACI501_2026-04-23_633-2.xml` for the full v0.2 shape including every slx:* section.
- **Minimal smoke test**: `examples/minimal.xml` shows the smallest valid document — useful as a template when the source OFP is unusually sparse (positioning flight, ferry leg, etc.).
- **Units**: every `<segmentDistance>`, `<tas>`, `<groundSpeed>`, mass, and slx:mora / slx:remainingDistance / slx:windComponent / slx:nautAirMiles element carries an explicit `unit="..."` attribute (slx:windComponent is unit-less knots by definition, no attribute needed). The validator normalises kg/lb and nm/km/ft/m to canonical kg and NM before comparison.
- **Time format**: `HHMM` (no separator) for `<segmentTime>` / `<cumulativeTime>` / ETP `<timeFromDeparture>`. `HH:MM` (`slx:HhColonMmType`) is used for ETP scenario times, suitability windows, fuel-burn ETE, and fuel times — anything that maps to a block-of-time clock display.
- **Coordinates**: decimal degrees. Southern lat = negative. Western lon = negative.
- **Step climb**: list every FL change observed in the climb profile, anchored at the waypoint where it occurs.

## Anonymization (when committing samples)

Real OFPs stay local — see `test-fixtures/README.md`. Before any contribution to `examples/` lands in git:

```sh
python3 scripts/anonymize.py path/to/real.xml path/to/anonymized.xml
```

Strips real callsigns, registrations, operator names, CFP numbers. v1.1 will add automated PII detection; v0.1 is a configurable string-replace stub — review the diff manually.

## Output naming

When delivering, save to a sibling of the input PDF (or the user's pwd if pasted text), with a name following `{flightCallsign}_{YYYY-MM-DD}_633-2.xml` (or `_633-2_v{N}.xml` if iterating).

## Quick checklist before returning

- [ ] Layer 1 (xmllint) passes.
- [ ] Layer 2 (business-rules.py) passes.
- [ ] Layer 3 (LLM self-check vs source) — every field reconciled.
- [ ] No real-world OFP content remains in any committed example (anonymization gate).
- [ ] XML opens cleanly in a text editor (no stray BOM, no unescaped `&`).
