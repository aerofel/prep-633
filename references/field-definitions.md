# Field definitions

> **Formats.** The **default output is ARINC 633-4** (namespaced master format,
> summarised in the next section). The rest of this document describes the
> **legacy non-namespaced 633-2 dialect** emitted with `--legacy-633-2`; its
> element/attribute names are unrelated to the 633-4 names.

## ARINC 633-4 master format (default)

Root `<FlightPlan>` in namespace `http://aeec.aviation-ia.net/633`, carrying
`computedTime`, `flightPlanId` and `category="normal"`, with a first child
`<M633Header versionNumber="4" timestamp="…"/>`. Top-level children, in the
observed emission order:

| Section | Holds |
|---------|-------|
| `M633SupplementaryHeader` | `Flight` (`flightOriginDate`) → `FlightIdentification/FlightIdentifier` (callsign), `DepartureAirport`/`ArrivalAirport` (`AirportICAOCode`); `Aircraft` (`aircraftRegistration`) → `AircraftModel/AircraftICAOType`. |
| `FlightInfo` *(opt)* | `captain`, `sELCAL`, `aTCCallsign` attributes — emitted only when known. |
| `Remarks` *(opt)* | `Remark remarkType="ATC"` → `Paragraph/Text` carrying the raw filed FPL. |
| `FlightPlanHeader` | `RouteInformation` → `CruiseProcedure procedure="…"` (+ `CostIndex/Value`), `VerticalProfileDescription` (from step climbs), `GroundDistance/Value unit="NM"`. |
| `FuelHeader` | `TripFuel`, `ContingencyFuel`, `AlternateFuels/AlternateFuel` (+ `Airport`, `FinalReserve`, `Sequence`), `AdditionalFuels/AdditionalFuel reason="additional"`, `ProtectedExtraFuels/ExtraFuel reason="EconomicTankering\|DispatchDefined\|Other"`, `TakeOffFuel`, `TaxiFuel`, `BlockFuel`. Each component: `EstimatedWeight/Value unit="kg"` + optional `Duration/Value` (ISO 8601). |
| `WeightHeader` | `DryOperatingWeight`, `ZeroFuelWeight`, `TakeoffWeight`, `LandingWeight` — each `EstimatedWeight/Value unit="kg"` + optional `StructuralLimit`/`OperationalLimit`. |
| `Waypoints/Waypoint` | attrs `waypointName`, `waypointId`, `sequenceId`; children `Coordinates latitude/longitude` (**signed arc-seconds**, degrees × 3600, one decimal), `Airway`, `Altitude/EstimatedAltitude/Value unit="ft/100"`, `SegmentWind` (`Direction`/`Speed`), `SegmentShearRate?`, `SegmentTemperature?`, `TrueAirSpeed?`, `GroundSpeed?`, `GroundDistance`, `TimeFromPreviousWaypoint`, `CumulatedFlightTime`, `CumulatedBurnOff`, `FuelOnBoard`, `Function`. |
| `NonStandardFlightPlanningType` *(opt)* | `<ETOPS>true</ETOPS>` and/or `<ContingencySaving>reclearance</ContingencySaving>`. |
| `ETOPSSummary` *(ETOPS)* | `ruleTime="PT03H00M"`; `CriticalPositions/CriticalPosition` → `PositionName`, `Coordinates`, `CriticalTime`, and `slx:criticalFuel` (only critical fuel survives the OFP text). |
| `ContingencySavingHeader` *(RCF)* | `DecisionPoint` → `Name`, `ContingencySavingAirport/AirportICAOCode`. |
| `slx:StarLOGExtensions` | trailing container (namespace `http://feel.aero/starlog/ext`) for values with no official slot: `slx:operatorName`, `slx:eropsFuel`, `slx:requestedFuel`, `slx:fuelBiasPerTonne`. |

`Function` maps from the legacy waypoint kind: `ADEP→DepartureAirport`,
`ADES→ArrivalAirport`, `TOC→TopOfClimb`, `TOD→TopOfDescent`,
`ETP→EqualTimePoint`, `EEP→ETOPSEntry`, `EXP→ETOPSExit`,
`FIR→AirspaceBoundary`, `WPT→Enroute`. Durations are ISO 8601 (`PT9H17M`),
`legacy HHMM 0917 → PT09H17M`. The full field-by-field brief and the empirical
corpus are documented in starLOG's `docs/arinc633-4-master-format.md`.

---

## Legacy 633-2 dialect (`--legacy-633-2`)

The remainder of this document describes the legacy non-namespaced format.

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
consumers ignore them via the canonical XSD's `xs:any` extension hooks
on `FlightPlan` (root), `header`, `waypoint`, `fuel`, `weights`, and
`etops`. Producers MAY emit; consumers MAY ignore.

v0.2 expansion: the slx namespace now covers every operationally
meaningful field a modern navtech / Lido / Jeppesen OFP carries that the
canonical 633-2 subset does not model. Goal: round-trip an OFP into XML
without dropping any structured information the source actually carries.

### Per-waypoint enrichment (inside `<waypoint>`)

| Element | Type | Notes |
|---------|------|-------|
| `slx:shear` | `ShearType` (0–9) | Wind shear severity index. 0 = none, higher = more severe. |
| `slx:staticAirTemperature` | `TemperatureType` | Static air temperature at the waypoint's cruise level. Required `unit` attribute (`C` canonical; `F` accepted). |
| `slx:magneticCourseAvg` | `DegreeType` (0..359) | Average magnetic course over the segment. Maps to OFP "AMC" column. |
| `slx:trueCourseDirect` | `DegreeType` | True course over the segment. Maps to OFP "TCD" column. |
| `slx:trueCourseArrival` | `DegreeType` | True course at the waypoint (track angle of arrival). Maps to OFP "TCA" column. |
| `slx:mora` | non-neg integer + `unit="ft"` | Minimum Off-Route Altitude / Grid MORA over the segment. |
| `slx:windComponent` | signed integer (kt) | Wind component along track. Positive = tailwind, negative = headwind. Maps to OFP "COMP" column. |
| `slx:remainingDistance` | `DistanceType` | Remaining distance to destination from this waypoint. Maps to OFP "RDST" column. |
| `slx:fuelFlow` | non-neg integer + `unit="kg"` + optional `period="hour"` | Total fuel flow at the waypoint (mass per hour, all engines). |
| `slx:climbDescentMode` | enum CLB/CRZ/DSC | CLB / CRZ / DSC marker at the segment. Maps to OFP FLT/CTM column. |
| `slx:firTransition` | wrapper { ident, name? } | Marks waypoint as FIR/UIR boundary entry. Pair with canonical `<kind>FIR</kind>` for backwards-compatible signalling. |
| `slx:windAtFL` | `WindAtFlType` (repeatable) | Wind/temperature at one flight level. Prefer the document-root `slx:windsAloft` table when the OFP publishes a full grid. |

### Per-header enrichment (inside `<header>`)

`slx:cfpIssueTime` (xs:dateTime), `slx:captain`, `slx:dispatcher`,
`slx:crewComposition` (cockpit/cabin attributes), `slx:performanceDegradation`
(percent), `slx:etopsDistance` (nm — the distance equivalent of
`header/etopsMinutes` for the operator's cruise schedule), `slx:etopsSpeedSchedule`
(oneEngine/twoEngine/raw), `slx:fuelEraAerodrome` (ICAO of the en-route
fuel ERA — distinct from a destination alternate), `slx:fuelBiasPerTonne`
(increase/decrease per tonne TOW delta), `slx:averageWindComponent`,
`slx:averageTemperature`, `slx:nautAirMiles`, `slx:tankering` (enabled
+ optional quantity), `slx:raimStatus` (PASSED/FAILED/VALIDATE/N/A),
`slx:previousAirport`, `slx:runways` (departure/arrival), `slx:routeString`
(compact ATS route line), `slx:icaoEquipment` (comNavApr/surveillance/raw),
`slx:pbn`, `slx:selcal`, `slx:transponderCode`, `slx:efbVersion`,
`slx:qrhRevision` (fleet + date, repeatable).

### Per-fuel enrichment (inside `<fuel>`)

`slx:fuelTimes` (per-category time-equivalents in HH:MM matching the OFP
E.TME column), `slx:eropsFuel`, `slx:extraFuel`, `slx:tankeringFuel`,
`slx:discretionaryFuel`, `slx:requestedFuel`.

### Per-weights enrichment (inside `<weights>`)

`slx:payload`, `slx:dowCorrected`, `slx:cargo` (weight + categoryCodes),
`slx:mail`, `slx:ballast`, `slx:passengers` (business/premium/economy/total
attributes), `slx:estimatedBurnoff`, `slx:sectorTanker`, `slx:onboardOxygen`.

### Per-ETOPS enrichment (inside `<etops>`)

`slx:etopsSpeedSchedule`, `slx:etopsScenarios` (groups by ETP label,
each carrying multiple `slx:scenario` records — one per critical
scenario kind: 1EO_DEPRESS, 2ENG_DEPRESS, 1EO_DRIFTDOWN, ALL_ENG, OTHER),
`slx:suitabilityWindows` (per-airport from/to/eta windows for ETOPS,
DESTINATION, ALTERNATE, FUEL_ERA roles).

Each `slx:scenario` carries kind, airframe, position (the ETP for that
scenario — drift-down may differ from depress), distance/time from
departure, estimated fuel over/remaining, divert time/speed/FL/temperature,
weight over the ETP, criticalFuel (binding number), and one or two
`slx:bindingDivert` records — one per divert candidate flanking the ETP
— with great-circle / cruise distance, average wind component / temperature,
GMORA, weight at alternate, and a typed fuel breakdown
(cruiseAndDescent / holding / iap / apu / iceEffect / uncertainty / total).

### Document-root sections (siblings of `<stepClimb>`)

| Element | Purpose |
|---------|---------|
| `slx:atcFlightPlan` | Filed ICAO Doc 4444 Item 18 ATS flight plan message. Stored verbatim in `<raw>` plus parsed callsign / flightRules / aircraftType / adep / ades / dof / firEets / rmk. |
| `slx:operationalNotes` | Free-text + structured operational annotations: dispatchComments, specifications (key/value list), melItems (ATA + description + optional category), vaacAdvisories (volcano + topFL + distanceFromRoute), sigmetStatus, airmetStatus, pirepStatus, nanusStatus, restAreaStatus, restrictedAreas, routeConstruction. |
| `slx:companyNotams` | Operator-issued company NOTAMs categorised by CATEGORY/IDENT/operational/issued/validFrom/validTo/text. |
| `slx:notams` | Per-airport NOTAM digest. Each `slx:airportNotams` has the airport ICAO and zero or more `slx:notam` (ident, category, validity, text). |
| `slx:weather` | Per-airport METAR/TAF + runway inventory (with lengths) + role (DEPARTURE/ARRIVAL/ALTERNATE/ETOPS/ENROUTE/FUEL_ERA/OTHER). Document-level `slx:sigmet`, `slx:airmet`, `slx:pirep` lists. |
| `slx:windsAloft` | En-route wind aloft grid: per waypoint, wind/temperature at multiple FLs (typical FL100/150/300/350/410). |
| `slx:descentWinds` | Descent wind grid: per arrival fix, wind/temp at descent levels (typical FL250/150/050). |
| `slx:alternateWinds` | Alternate-route wind grid: per alternate-route waypoint, wind/temp at multiple FLs. |
| `slx:alternateRoute` | Full nav log to a destination alternate: alternateAirport, totalDistance, cruiseFL, windComponent, fuel, time, routeString, plus an embedded waypoint sequence with the same fields as the canonical waypoint plus optional slx enrichments. |
| `slx:fuelBurnAdjustment` | Profile alternatives (PLAN, M1, M2, ...) with topOfClimbFL, highestFL, trip, ete, cost, profileTag — the OFP's fuel-burn-vs-FL-profile cost table. |
| `slx:rawSection` | Last-resort container for anything not yet typed. Carries heading + verbatim text, optional page attribute. Producers should prefer typed elements. |

### Example (waypoint with full enrichment)

```xml
<waypoint seq="6">
  <ident>SIRAT</ident><kind>WPT</kind><airway>M904</airway>
  <position><lat>10.580</lat><lon>101.612</lon></position>
  <flightLevel>350</flightLevel>
  <segmentDistance unit="nm">94</segmentDistance>
  <wind>048/013</wind>
  <tas unit="kts">488</tas>
  <groundSpeed unit="kts">492</groundSpeed>
  <segmentTime>0012</segmentTime>
  <cumulativeTime>0030</cumulativeTime>
  <fuelRemaining unit="kg">61300</fuelRemaining>
  <fuelUsed unit="kg">5900</fuelUsed>
  <slx:shear>1</slx:shear>
  <slx:staticAirTemperature unit="C">-43</slx:staticAirTemperature>
  <slx:magneticCourseAvg>164</slx:magneticCourseAvg>
  <slx:trueCourseDirect>164</slx:trueCourseDirect>
  <slx:trueCourseArrival>164</slx:trueCourseArrival>
  <slx:mora unit="ft">4700</slx:mora>
  <slx:windComponent>5</slx:windComponent>
  <slx:remainingDistance unit="nm">4485</slx:remainingDistance>
  <slx:climbDescentMode>CRZ</slx:climbDescentMode>
</waypoint>
```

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
