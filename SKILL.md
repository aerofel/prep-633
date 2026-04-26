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
- **XSD:** `references/arinc633-2-navlog.xsd`
- **Reference docs:** `references/field-definitions.md`, `references/icao-2012-fpl-mapping.md`, `references/enums.md`
- **Examples:** `examples/minimal.xml`, `examples/sample-anonymized.xml`, `examples/sample-anonymized.txt`
- **Validators:** `validators/validate.sh`, `validators/business-rules.py`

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

- **Few-shot reference**: open `examples/sample-anonymized.txt` (the synthetic OFP input) and `examples/sample-anonymized.xml` (the matching output) when in doubt about shape, ordering, or unit attributes.
- **Minimal smoke test**: `examples/minimal.xml` shows the smallest valid document — useful as a template when the source OFP is unusually sparse (positioning flight, ferry leg, etc.).
- **Units**: every `<segmentDistance>`, `<tas>`, `<groundSpeed>`, and mass element carries an explicit `unit="..."` attribute. The validator normalises kg/lb and nm/km/ft/m to canonical kg and NM before comparison; emit whichever unit the OFP uses, but be consistent within one document.
- **Time format**: `HHMM` (no separator) for `<segmentTime>` / `<cumulativeTime>` / ETP `<timeFromDeparture>`. `HH:MM` is reserved for human-facing journey-log clock points (block out / takeoff etc., not in this XSD subset).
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
