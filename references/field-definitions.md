# Field definitions

Every element in `arinc633-2-navlog.xsd`, in document order, with type, cardinality, units, and required vs optional.

## Root: `<FlightPlan>`

| Attr | Type | Req? | Notes |
|------|------|------|-------|
| `version` | string, fixed `633-2` | required | Identifies the schema variant. Reserved for future bumps (633-3, 633-4). |

Children (in order): `header`, `waypoints`, `fuel`, `weights`, `etops?`, `stepClimb?`.

---

## `<header>`

| Element | Type | Req? | Notes |
|---------|------|------|-------|
| `operator` | string | required | Operator / airline name. Anonymize for committed examples. |
| `callsign` | string | required | ATC callsign / commercial flight number (e.g. `XX001`, `ACA856`). |
| `registration` | string | required | Aircraft registration (e.g. `F-ONEO`, `X-XXXX`). |
| `aircraftType` | string | required | ICAO type designator or commercial sub-variant (`A330`, `A330-900`, `B77W`). |
| `flightDate` | `xs:date` | required | Day of departure, UTC, `YYYY-MM-DD`. |
| `adep` | `IcaoAirportType` (4 upper letters) | required | Aerodrome of departure. |
| `ades` | `IcaoAirportType` | required | Aerodrome of destination. |
| `alternates` / `alternate*` | sequence of `IcaoAirportType` | required (sequence) | Zero-or-more alternates inside the wrapper element. Destination alternates first, ERA / ETOPS alternates after. |
| `cfpNumber` | string | required | Computed flight plan number from the dispatch system. |
| `cruiseMode` | `CruiseModeType` | optional | LRC, ECO, HSC, MRC, MCT, 1LE, 2LE. See `enums.md`. |
| `costIndex` | non-negative integer | optional | FMS cost index. |
| `etopsMinutes` | positive integer | optional | ETOPS authorization in minutes (60, 90, 120, 138, 180, 207, 240, 330, 370). |
| `totalDistance` | `DistanceType` | optional | Header-level total flight distance, with `unit` attribute. Used by Layer 2 to cross-check segment-distance sum. |

---

## `<waypoints>` / `<waypoint seq="N">`

The `waypoint` sequence is **ordered** by `@seq` starting at 1 and is the spine of the nav log. The first waypoint must be the ADEP, the last the ADES; en-route synthetic points (TOC, TOD, EEP, EXP, ETP, FIR boundaries) are inserted in flight order.

| Element | Type | Req? | Notes |
|---------|------|------|-------|
| `ident` | string | required | Waypoint identifier. ICAO 4-letter for airports, 5-letter ARINC 424 fix, lat/lon strings (`14S125E`), or VOR/NDB IDs (`PNK`). |
| `kind` | `WaypointKindType` | optional | One of `ADEP`, `ADES`, `WPT` (default), `TOC`, `TOD`, `ETP`, `EEP`, `EXP`, `FIR`. |
| `airway` | string | optional | ARINC airway designator or `DCT` for direct routing. |
| `position` / `lat`, `lon` | decimals (-90..90, -180..180) | required | Decimal degrees. Southern lat negative; western lon negative. |
| `flightLevel` | `FlightLevelType` (3 digits) | required | `000` for ground / unknown, `350` for FL350. |
| `segmentDistance` | `DistanceType` | required | Distance from previous waypoint, with `unit` attribute. Use `0` for the ADEP waypoint and any zero-length staging point. |
| `wind` | `WindDirSpeedType` (`DDD/SSS`) | optional | Forecast wind aloft for the segment (true, knots). |
| `tas` | `SpeedType` | optional | True airspeed for the segment, with `unit` attribute (`kts` / `kph` / `mach`). |
| `groundSpeed` | `SpeedType` | optional | Ground speed for the segment. |
| `segmentTime` | `HhmmType` (`HHMM`) | required | Estimated segment time. |
| `cumulativeTime` | `HhmmType` | required | Estimated time from departure to this waypoint. Must be monotonic non-decreasing. |
| `fuelRemaining` | `MassType` | required | Planned fuel remaining at this waypoint. |
| `fuelUsed` | `MassType` | required | Planned fuel used since departure. |

The waypoint sequence ends with an `xs:any namespace="##other"` extension
hook, so producers MAY append foreign-namespace elements (see
*Extension fields* below) without breaking canonical validation. The header
sequence carries the same hook for future header-level enrichments.

---

## Extension fields (starLOG namespace)

These live in `http://feel.aero/starlog/ext` (conventional prefix `slx:`),
defined in `references/arinc633-2-navlog-ext-starlog.xsd`. Pure 633-2
consumers ignore them via the canonical XSD's `xs:any` extension hooks.
Producers MAY emit; consumers MAY ignore.

| Element | Type | Notes |
|---------|------|-------|
| `slx:shear` | `ShearType` (0–9) | Wind shear severity index. 0 = none, higher = more severe. Per-waypoint scalar enrichment commonly seen on dispatch OFPs (the source NAVLOG HTML's `WAYPOINTS` array carries `shr`). |
| `slx:staticAirTemperature` | `TemperatureType` | Static air temperature at the waypoint's cruise level. Required `unit` attribute (`C` is canonical; `F` accepted and converted on ingest by starLOG). |

Example, inside a `<waypoint>`:

```xml
<slx:shear>1</slx:shear>
<slx:staticAirTemperature unit="C">-47</slx:staticAirTemperature>
```

The same pattern is reserved for any future bespoke fields (e.g. position
fusion sources, IFE-derived data).

---

## `<fuel>`

All masses required. Convention: `block = trip + contingency + alternate + finalReserve + additional + taxi`. The validator enforces `tof == trip + contingency + alternate + finalReserve + additional + taxi` (i.e., for this XSD's purposes TOF includes taxi — see `LEARNING.md` for the rationale and v0.2 deferral).

| Element | Type | Notes |
|---------|------|-------|
| `trip` | `MassType` | Trip fuel, ADEP -> ADES at planned route, weights, and cruise. |
| `contingency` | `MassType` | Usually 5 % trip or 5-min holding, whichever the operator policy. |
| `alternate` | `MassType` | Fuel ADES -> first alternate at applicable mass, FL, and speed. |
| `finalReserve` | `MassType` | 30 min holding at 1500 ft AAL above alternate (turbojet). |
| `additional` | `MassType` | EROPS / decompression / contingency-add-on. |
| `taxi` | `MassType` | Taxi-out + APU. |
| `block` | `MassType` | Block fuel = sum of all six above. |

---

## `<weights>`

| Element | Type | Notes |
|---------|------|-------|
| `dow` | `MassType` | Dry operating weight. |
| `zfw` / `planned`, `max?` | `WeightFigureType` | ZFW planned + MZFW. |
| `tof` | `MassType` | Take-off fuel (here: BLOCK incl. taxi — see fuel section). |
| `tow` / `planned`, `max?` | `WeightFigureType` | Take-off weight planned + MTOW. |
| `ldw` / `planned`, `max?` | `WeightFigureType` | Landing weight planned + MLW. |

Layer 2 enforces `tow.planned == zfw.planned + tof`.

---

## `<etops minutes="N">`

Optional. Required for ETOPS-eligible flight plans.

| Element | Notes |
|---------|-------|
| `@minutes` | ETOPS authorization (e.g. `180`). |
| `entry` | EEP coordinates. Optional. |
| `exit` | EXP coordinates. Optional. |
| `etps` / `etp+` | One or more equal-time points. Each ETP has `label`, `position`, `criticalFuel`, optional `timeFromDeparture`. |

Critical fuel here is the **maximum** of the per-scenario critical fuels (1EO depress, 2 ENG depress, 1EO drift-down) for that ETP — the `<criticalFuel>` element is the binding number for the route's ETOPS clearance.

---

## `<stepClimb>`

Optional. Captures every FL change observed in the climb profile, anchored at the waypoint where it occurs. Each `<step>` has `atWaypoint`, `fromFL`, `toFL`. Entries should be in flight order.
