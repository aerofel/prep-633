# Enumerations and code sets

Canonical enumerations used in `arinc633-2-navlog.xsd` plus the ICAO 2012 PBN equipment codes that v0.2 will surface.

## Cruise modes (`CruiseModeType`)

| Code | Meaning |
|------|---------|
| `LRC` | Long Range Cruise. Mach for 99 % of best specific air range. |
| `ECO` | Economy. Cost-index driven; mix of fuel and time cost. |
| `HSC` | High Speed Cruise. Above LRC; trades fuel for time. |
| `MRC` | Maximum Range Cruise. Mach for 100 % of best SAR. |
| `MCT` | Maximum Continuous Thrust. Used for engine-out level-off planning. |
| `1LE` | One-engine-out cruise (long-range mode at LRC equivalent). |
| `2LE` | Two-engines-out cruise (extreme contingency, four-engine types). |

## Distance units (`DistanceUnitType`)

| Code | Meaning |
|------|---------|
| `nm` | Nautical miles. Default for en-route distances. |
| `km` | Kilometres. |
| `ft` | Feet. Used for altitudes when expressed as length, runway lengths. |
| `m` | Metres. |

## Altitude / height (informational — XSD uses `flightLevel` for routing)

| Code | Meaning |
|------|---------|
| `ft` | Feet (AAL, AGL, MSL). |
| `m` | Metres. |
| `fl` | Flight level (hundreds of feet, standard pressure). |
| `mb` | Millibar / hectopascal — used for QNH-style transitions. |

## Speed units (`SpeedUnitType`)

| Code | Meaning |
|------|---------|
| `kts` | Knots (KTAS, KIAS, KCAS, KGS depending on context). |
| `kph` | Kilometres per hour. |
| `mach` | Mach number, decimal (e.g. 0.82). |

## Pressure units (informational)

| Code | Meaning |
|------|---------|
| `mb` | Millibar / hectopascal. |
| `inhg` | Inches of mercury. |

## Mass units (`MassUnitType`)

| Code | Meaning |
|------|---------|
| `kg` | Kilogrammes. Default. |
| `lb` | Pounds. Layer 2 normalises to kg before arithmetic checks. |

## Waypoint kind (`WaypointKindType`)

| Code | Meaning |
|------|---------|
| `ADEP` | Aerodrome of departure. First waypoint. |
| `ADES` | Aerodrome of destination. Last waypoint. |
| `WPT` | En-route waypoint (default). |
| `TOC` | Top of climb. |
| `TOD` | Top of descent. |
| `ETP` | Equal-time point (ETOPS). |
| `EEP` | ETOPS entry point. |
| `EXP` | ETOPS exit point. |
| `FIR` | FIR boundary crossing. |

## ETOPS authorisation (`header/etopsMinutes`)

Common values: `60`, `90`, `120`, `138`, `180`, `207`, `240`, `330`, `370`. Operators flying twin-engined ETOPS routinely target 180 (long-haul Pacific / Indian Ocean) or 207 (parts of the Pacific) or 240 / 330 / 370 (specific dispatch approvals).

## ICAO 2012 PBN equipment codes (Item 18 PBN/...)

For future inclusion under `header/equipment` (v0.2). These are the canonical codes from ICAO Doc 4444 Appendix 2 / PBN Manual Doc 9613.

### A — RNAV 10 (RNP 10)

| Code | Capability |
|------|-----------|
| `A1` | RNAV 10 (RNP 10) |

(Historical: `A2` was used in early drafts; current Doc 4444 uses `A1` only.)

### B — RNAV 5

| Code | Capability |
|------|-----------|
| `B1` | RNAV 5 — all permitted sensors |
| `B2` | RNAV 5 — GNSS |
| `B3` | RNAV 5 — DME/DME |
| `B4` | RNAV 5 — VOR/DME |
| `B5` | RNAV 5 — INS or IRS |
| `B6` | RNAV 5 — LORAN-C |

### C — RNAV 2

| Code | Capability |
|------|-----------|
| `C1` | RNAV 2 — all permitted sensors |
| `C2` | RNAV 2 — GNSS |
| `C3` | RNAV 2 — DME/DME |
| `C4` | RNAV 2 — DME/DME/IRU |

### D — RNAV 1

| Code | Capability |
|------|-----------|
| `D1` | RNAV 1 — all permitted sensors |
| `D2` | RNAV 1 — GNSS |
| `D3` | RNAV 1 — DME/DME |
| `D4` | RNAV 1 — DME/DME/IRU |

### L — RNP 4

| Code | Capability |
|------|-----------|
| `L1` | RNP 4 |

### O — Basic RNP 1

| Code | Capability |
|------|-----------|
| `O1` | Basic RNP 1 — all permitted sensors |
| `O2` | Basic RNP 1 — GNSS |
| `O3` | Basic RNP 1 — DME/DME |
| `O4` | Basic RNP 1 — DME/DME/IRU |

### S — RNP APCH

| Code | Capability |
|------|-----------|
| `S1` | RNP APCH |
| `S2` | RNP APCH with BARO-VNAV |

### T — RNP AR APCH

| Code | Capability |
|------|-----------|
| `T1` | RNP AR APCH with RF (radius-to-fix) |
| `T2` | RNP AR APCH without RF |
