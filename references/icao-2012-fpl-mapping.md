# ICAO 2012 FPL field -> ARINC 633-2 element mapping

Mapping between the ICAO 2012 Doc 4444 / Amendment 1 flight plan fields and the elements of `arinc633-2-navlog.xsd`. Use this when an OFP appendix lists the ICAO FPL alongside the dispatch summary — it tells you where each FPL atom should land in the XML.

| ICAO FPL Item | Sub-field | 633-2 element |
|---------------|-----------|---------------|
| Item 7 | Aircraft identification | `header/callsign` |
| Item 8 | Flight rules + type of flight | not modelled in this XSD subset (out-of-scope; see notes) |
| Item 9 | Number of aircraft | not modelled (always 1 for OFPs) |
| Item 9 | Type of aircraft | `header/aircraftType` |
| Item 9 | Wake turbulence category | not modelled (derived from type) |
| Item 10a | Equipment / capabilities (COM/NAV/APP) | not modelled in v0.1 — candidate for v0.2 in `header/equipment` |
| Item 10b | Surveillance equipment (transponder + ADS) | not modelled in v0.1 |
| Item 13 | Departure aerodrome | `header/adep` |
| Item 13 | Time of departure (EOBT) | use `header/flightDate` + departure clock from journey log; not modelled as a dedicated element in v0.1 |
| Item 15a | Cruising speed | per-waypoint `tas` (segment-level); first cruise-segment value approximates Item 15a |
| Item 15b | Requested cruising level | first non-climb `flightLevel` in `waypoints` |
| Item 15c | Route | derived from the `waypoints` sequence (ident + airway) |
| Item 16 | Destination aerodrome | `header/ades` |
| Item 16 | Total EET | last `waypoint/cumulativeTime` |
| Item 16 | Alternates | `header/alternates/alternate*` |
| Item 18 | Other information | not modelled atomically; free-form info goes in dispatch notes (out-of-scope here) |
| Item 18 PBN/ | PBN equipment codes (e.g. A1, B1, C2, D2, L1, O2, S1, T1) | not modelled in v0.1; `enums.md` lists the codes |
| Item 18 DOF/ | Date of flight | `header/flightDate` |
| Item 18 REG/ | Registration | `header/registration` |
| Item 18 SEL/ | SELCAL | not modelled |
| Item 18 OPR/ | Operator designator | `header/operator` |
| Item 18 PER/ | Performance category | not modelled |
| Item 18 RIF/ | Re-clearance in-flight | not modelled |
| Item 18 RFP/ | Replacement flight plan number | not modelled |
| Item 18 RVR/ | Min RVR | not modelled |
| Item 19 | Supplementary (fuel endurance, persons on board, ELT, survival, dinghies, aircraft colour, remarks, pilot-in-command) | not modelled atomically; `fuel/block` covers endurance implicitly |

## Notes

- The XSD focuses on the **nav-log** subset that an EFB needs to render the route, monitor fuel and ETOPS, and reconcile planned vs actual. ICAO FPL items 8 / 10 / 18 / 19 are largely *administrative* — they flow over ATC channels but rarely change in flight. They can be added in `header/equipment` and `header/supplementary` as a v0.2 extension without breaking existing instances.
- ARINC 633-2 specifically aligned with the post-2012 ICAO FPL format: equipment codes, PBN sub-codes, surveillance fields. When that extension lands, `enums.md` already lists the canonical PBN code set.
- For real OFPs, the dispatch summary on page 2 carries everything in this table — the ICAO FPL itself appears at the back of the CFP and is mostly a confirmation, not the primary source.
