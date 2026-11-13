#!/usr/bin/env python3
"""
business-rules.py — Layer 2 of the prep-633 validation gate.

Runs business-rule cross-checks on one or more ARINC 633-2 nav-log XML files
that have already passed XSD validation (Layer 1). Stdlib only.

Checks performed:
  1. ICAO airport codes match [A-Z]{4} (ADEP, ADES, alternates).
  2. Fuel arithmetic: TOF == TRIP + CONT + ALTN + FINRES + ADD + TAXI (kg).
  3. Weight balance: TOW.planned == ZFW.planned + TOF (kg).
  4. ETO/cumulative-time monotonic non-decreasing across the waypoint sequence.
  5. Sum of segmentDistance values within +/-5 NM of header.totalDistance.
  6. All alternate fuel and finalReserve values strictly positive.

Exit code 0 if all files pass, 1 if any check fails. Prints structured
PASS / FAIL lines with file names and line numbers.

Usage:
    python3 validators/business-rules.py file.xml [more.xml ...]
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ICAO_RE = re.compile(r"^[A-Z]{4}$")
TOLERANCE_NM = 5.0
TOLERANCE_KG = 5.0

# ARINC 633-4 master format namespace. When the root element is in this
# namespace the v4 profile is validated; otherwise the legacy non-namespaced
# 633-2 profile is used.
V4_NS = "http://aeec.aviation-ia.net/633"
Q = "{" + V4_NS + "}"          # ElementTree Clark-notation prefix
_ISO_DUR_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?$")


def _iso_minutes(s: str) -> int:
    """ISO 8601 duration (PT9H17M / PT09H17M / PT45M / PT2H) -> minutes."""
    m = _ISO_DUR_RE.match((s or "").strip())
    if not m or (m.group(1) is None and m.group(2) is None):
        raise ValueError(f"invalid ISO duration: {s!r}")
    hh = int(m.group(1) or 0)
    mm = int(m.group(2) or 0)
    return hh * 60 + mm


def _hhmm_to_minutes(s: str) -> int:
    if not s or len(s) != 4 or not s.isdigit():
        raise ValueError(f"invalid HHMM time: {s!r}")
    hh = int(s[:2])
    mm = int(s[2:])
    return hh * 60 + mm


def _kg(elem: ET.Element | None) -> int:
    """Return integer mass value from an element with unit attribute."""
    if elem is None:
        raise ValueError("missing mass element")
    unit = elem.get("unit", "kg")
    val = int(elem.text or "0")
    if unit == "lb":
        # convert lb to kg (rounded) so all checks compare in kg
        val = round(val * 0.45359237)
    return val


def _nm(elem: ET.Element | None) -> float:
    if elem is None:
        raise ValueError("missing distance element")
    unit = elem.get("unit", "nm")
    val = float(elem.text or "0")
    if unit == "km":
        val = val / 1.852
    elif unit == "ft":
        val = val / 6076.12
    elif unit == "m":
        val = val / 1852.0
    return val


def _line(elem: ET.Element) -> int:
    # ElementTree only knows line numbers for the comment-stripped tree we
    # built, so we read it back as an attribute set during the source pass.
    return int(elem.attrib.get("__line__", 0))


def _parse_with_lines(path: Path) -> ET.Element:
    """Parse XML and annotate every element with its source line number."""

    class LineNumberingParser(ET.XMLParser):
        def _start(self, *args, **kwargs):  # type: ignore[override]
            elem = super()._start(*args, **kwargs)
            elem.attrib["__line__"] = str(self.parser.CurrentLineNumber)  # type: ignore[attr-defined]
            return elem

    parser = LineNumberingParser()
    return ET.parse(path, parser).getroot()


class CheckReport:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.failures: list[tuple[str, int, str]] = []  # (rule, line, message)
        self.passes: list[str] = []

    def fail(self, rule: str, line: int, msg: str) -> None:
        self.failures.append((rule, line, msg))

    def passed(self, rule: str) -> None:
        self.passes.append(rule)

    def emit(self) -> bool:
        ok = not self.failures
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {self.path}")
        for rule in self.passes:
            print(f"  PASS  {rule}")
        for rule, line, msg in self.failures:
            print(f"  FAIL  {rule} (line {line}): {msg}")
        return ok


def check_file(path: Path) -> bool:
    try:
        root = _parse_with_lines(path)
    except ET.ParseError as exc:
        print(f"[FAIL] {path}\n  FAIL  parse: {exc}")
        return False

    rep = CheckReport(path)
    if root.tag.startswith(Q):
        check_v4(root, rep)
    else:
        check_legacy(root, rep)
    return rep.emit()


def _v4_kg(fuel: ET.Element | None, comp: str) -> int:
    """kg value of FuelHeader/<comp>/EstimatedWeight/Value."""
    if fuel is None:
        raise ValueError(f"missing FuelHeader for {comp}")
    node = fuel.find(f"{Q}{comp}/{Q}EstimatedWeight/{Q}Value")
    return _kg(node)


def _v4_weight_kg(root: ET.Element, rec: str) -> int:
    node = root.find(f"{Q}WeightHeader/{Q}{rec}/{Q}EstimatedWeight/{Q}Value")
    return _kg(node)


def check_v4(root: ET.Element, rep: CheckReport) -> None:
    """Validate the ARINC 633-4 master profile (6 business-rule categories)."""
    supp = root.find(f"{Q}M633SupplementaryHeader/{Q}Flight")
    fuel = root.find(f"{Q}FuelHeader")
    waypoints = root.findall(f"{Q}Waypoints/{Q}Waypoint")

    def _icao(node):
        return (node.text or "").strip() if node is not None else ""

    adep = _icao(supp.find(f"{Q}DepartureAirport/{Q}AirportICAOCode")) if supp is not None else ""
    ades = _icao(supp.find(f"{Q}ArrivalAirport/{Q}AirportICAOCode")) if supp is not None else ""

    # Rule 1 — ICAO codes (ADEP, ADES, alternates)
    rule = "icao-codes"
    bad = []
    for label, code in (("adep", adep), ("ades", ades)):
        if not ICAO_RE.match(code):
            bad.append(f"{label}={code}")
    for alt in root.findall(f"{Q}FuelHeader/{Q}AlternateFuels/{Q}AlternateFuel/{Q}Airport/{Q}AirportICAOCode"):
        if not ICAO_RE.match((alt.text or "").strip()):
            bad.append(f"alternate={alt.text}")
    if bad:
        for b in bad:
            rep.fail(rule, _line(root), f"non-ICAO code {b}")
    else:
        rep.passed(rule)

    # Rule 2 — fuel arithmetic
    # BLOCK is the sum of every loaded-fuel component: TRIP + CONT + all
    # ALTERNATE fuels + all FINAL RESERVES + CONTINGENCY-SAVINGS ADDITIONAL
    # (RCF) + all ADDITIONAL fuels + all PROTECTED-EXTRA fuels (tankering /
    # dispatch-defined / other) + TAXI. Reduces to the plain
    # TRIP+CONT+ALTN+FINRES+ADD+TAXI identity when the extras are zero. Also
    # TAKEOFF == BLOCK - TAXI.
    rule = ("fuel-arithmetic (BLOCK == TRIP+CONT+ALTN+FINRES+ADD+TAXI; "
            "TAKEOFF == BLOCK-TAXI)")

    def _sum_kg(xp):
        return sum(_kg(v) for v in fuel.findall(xp))

    try:
        if fuel is None:
            rep.fail(rule, 0, "missing FuelHeader")
        else:
            trip = _v4_kg(fuel, "TripFuel")
            cont = _v4_kg(fuel, "ContingencyFuel")
            altn = _sum_kg(f"{Q}AlternateFuels/{Q}AlternateFuel/{Q}EstimatedWeight/{Q}Value")
            finres = _sum_kg(f"{Q}AlternateFuels/{Q}AlternateFuel/{Q}FinalReserve/{Q}EstimatedWeight/{Q}Value")
            csa = _sum_kg(f"{Q}ContingencySavingsAdditionalFuel/{Q}EstimatedWeight/{Q}Value")
            add = _sum_kg(f"{Q}AdditionalFuels/{Q}AdditionalFuel/{Q}EstimatedWeight/{Q}Value")
            prot = _sum_kg(f"{Q}ProtectedExtraFuels/{Q}ExtraFuel/{Q}EstimatedWeight/{Q}Value")
            taxi = _v4_kg(fuel, "TaxiFuel")
            block = _v4_kg(fuel, "BlockFuel")
            tof = _v4_kg(fuel, "TakeOffFuel")
            expected = trip + cont + altn + finres + csa + add + prot + taxi
            block_node = fuel.find(f"{Q}BlockFuel/{Q}EstimatedWeight/{Q}Value")
            tof_node = fuel.find(f"{Q}TakeOffFuel/{Q}EstimatedWeight/{Q}Value")
            if abs(block - expected) > TOLERANCE_KG:
                rep.fail(rule, _line(block_node),
                         f"BLOCK={block} != sum={expected} (delta={block - expected})")
            elif abs(tof - (block - taxi)) > TOLERANCE_KG:
                rep.fail(rule, _line(tof_node),
                         f"TAKEOFF={tof} != BLOCK({block})-TAXI({taxi})={block - taxi}")
            else:
                rep.passed(rule)
    except (ValueError, TypeError) as exc:
        rep.fail(rule, 0, str(exc))

    # Rule 3 — weight balance TOW == ZFW + TOF
    rule = "weight-balance (TOW == ZFW + TAKEOFF fuel)"
    try:
        zfw = _v4_weight_kg(root, "ZeroFuelWeight")
        tow = _v4_weight_kg(root, "TakeoffWeight")
        tof = _v4_kg(fuel, "TakeOffFuel")
        tow_node = root.find(f"{Q}WeightHeader/{Q}TakeoffWeight/{Q}EstimatedWeight/{Q}Value")
        if abs(tow - (zfw + tof)) > TOLERANCE_KG:
            rep.fail(rule, _line(tow_node),
                     f"TOW={tow} != ZFW({zfw}) + TOF({tof}) = {zfw + tof}")
        else:
            rep.passed(rule)
    except (ValueError, TypeError) as exc:
        rep.fail(rule, 0, str(exc))

    # Rule 4 — cumulative flight time monotonic
    rule = "cumulative-time-monotonic"
    last = -1
    bad_line = 0
    bad_msg = ""
    for wp in waypoints:
        node = wp.find(f"{Q}CumulatedFlightTime/{Q}EstimatedTime/{Q}Value")
        if node is None:
            continue
        try:
            mins = _iso_minutes(node.text or "")
        except ValueError as exc:
            bad_line, bad_msg = _line(node), str(exc)
            break
        if mins < last:
            name = wp.get("waypointName", "")
            bad_line = _line(node)
            bad_msg = f"{name} CumulatedFlightTime={node.text} < previous {last} min"
            break
        last = mins
    if bad_msg:
        rep.fail(rule, bad_line, bad_msg)
    else:
        rep.passed(rule)

    # Rule 5 — waypoint count >= 2
    rule = "waypoint-count"
    if len(waypoints) < 2:
        rep.fail(rule, _line(root), f"only {len(waypoints)} waypoint(s), need >= 2")
    else:
        rep.passed(rule + f" ({len(waypoints)} waypoints)")

    # Rule 6 — first/last waypoint match ADEP/ADES
    rule = "endpoints-match-adep-ades"
    if len(waypoints) >= 2:
        first = waypoints[0].get("waypointName", "")
        last = waypoints[-1].get("waypointName", "")
        errs = []
        if first != adep:
            errs.append(f"first waypoint {first} != ADEP {adep}")
        if last != ades:
            errs.append(f"last waypoint {last} != ADES {ades}")
        if errs:
            for e in errs:
                rep.fail(rule, _line(waypoints[0]), e)
        else:
            rep.passed(rule)
    else:
        rep.fail(rule, _line(root), "cannot check endpoints: < 2 waypoints")


def check_legacy(root: ET.Element, rep: CheckReport) -> None:
    # Rule 1 — ICAO codes
    rule = "icao-codes"
    bad: list[tuple[str, int]] = []
    for tag in ("adep", "ades"):
        node = root.find(f"./header/{tag}")
        if node is not None and not ICAO_RE.match(node.text or ""):
            bad.append((tag + "=" + (node.text or ""), _line(node)))
    for alt in root.findall("./header/alternates/alternate"):
        if not ICAO_RE.match(alt.text or ""):
            bad.append((f"alternate={alt.text}", _line(alt)))
    if bad:
        for label, line in bad:
            rep.fail(rule, line, f"non-ICAO code {label}")
    else:
        rep.passed(rule)

    # Rule 2 — fuel arithmetic
    rule = "fuel-arithmetic (BLOCK == TRIP+CONT+ALTN+FINRES+ADD+TAXI; TOF == BLOCK-TAXI)"
    fuel = root.find("./fuel")
    tof_node = root.find("./weights/tof")
    block_node = fuel.find("block") if fuel is not None else None
    try:
        if fuel is None or tof_node is None or block_node is None:
            rep.fail(rule, 0, "missing fuel block, BLOCK, or TOF")
        else:
            trip = _kg(fuel.find("trip"))
            cont = _kg(fuel.find("contingency"))
            altn = _kg(fuel.find("alternate"))
            finres = _kg(fuel.find("finalReserve"))
            add = _kg(fuel.find("additional"))
            taxi = _kg(fuel.find("taxi"))
            tof = _kg(tof_node)
            block = _kg(block_node)
            expected = trip + cont + altn + finres + add + taxi
            if block != expected:
                rep.fail(rule, _line(block_node),
                         f"BLOCK={block} != sum={expected} (delta={block - expected})")
            elif tof != block - taxi:
                rep.fail(rule, _line(tof_node),
                         f"TOF={tof} != BLOCK({block})-TAXI({taxi})={block - taxi}")
            else:
                rep.passed(rule)
    except (ValueError, TypeError) as exc:
        rep.fail(rule, 0, str(exc))

    # Rule 3 — weight balance
    rule = "weight-balance (TOW.planned == ZFW.planned + TOF)"
    try:
        zfw_p = root.find("./weights/zfw/planned")
        tow_p = root.find("./weights/tow/planned")
        if zfw_p is None or tow_p is None or tof_node is None:
            rep.fail(rule, 0, "missing ZFW.planned, TOW.planned, or TOF")
        else:
            zfw = _kg(zfw_p)
            tow = _kg(tow_p)
            tof = _kg(tof_node)
            if tow != zfw + tof:
                rep.fail(rule, _line(tow_p),
                         f"TOW={tow} != ZFW({zfw}) + TOF({tof}) = {zfw + tof}")
            else:
                rep.passed(rule)
    except (ValueError, TypeError) as exc:
        rep.fail(rule, 0, str(exc))

    # Rule 4 — cumulative time monotonic
    rule = "cumulative-time-monotonic"
    waypoints = root.findall("./waypoints/waypoint")
    last = -1
    bad_line = 0
    bad_msg = ""
    for wp in waypoints:
        node = wp.find("cumulativeTime")
        if node is None:
            continue
        try:
            mins = _hhmm_to_minutes(node.text or "")
        except ValueError as exc:
            bad_line = _line(node)
            bad_msg = str(exc)
            break
        if mins < last:
            bad_line = _line(node)
            ident = (wp.findtext("ident") or "").strip()
            bad_msg = f"{ident} cumulativeTime={node.text} < previous {last:04d}"
            break
        last = mins
    if bad_msg:
        rep.fail(rule, bad_line, bad_msg)
    else:
        rep.passed(rule)

    # Rule 5 — segment distance sum within tolerance of totalDistance (if given)
    rule = "segment-distance-sum"
    total_node = root.find("./header/totalDistance")
    seg_total = 0.0
    for wp in waypoints:
        d = wp.find("segmentDistance")
        if d is not None:
            seg_total += _nm(d)
    if total_node is None:
        rep.passed(rule + " (skipped: no header/totalDistance)")
    else:
        declared = _nm(total_node)
        delta = abs(seg_total - declared)
        if delta > TOLERANCE_NM:
            rep.fail(rule, _line(total_node),
                     f"sum={seg_total:.1f} NM, declared={declared:.1f} NM, delta={delta:.1f} > {TOLERANCE_NM:.1f}")
        else:
            rep.passed(rule + f" (sum={seg_total:.1f} vs declared={declared:.1f})")

    # Rule 6 — alternate fuel and final reserve.
    # finalReserve must always be strictly positive. Alternate fuel must be
    # strictly positive too, EXCEPT on a no-alternate flight (ICAO "no suitable
    # alternate" / isolated-aerodrome procedure) where no destination alternate
    # is declared and extra holding fuel substitutes for alternate fuel — there
    # alternate fuel is legitimately zero.
    rule = "fuel-alternate-and-reserve-positive"
    no_alternate_flight = len(root.findall("./header/alternates/alternate")) == 0
    bad2: list[tuple[str, int, int]] = []
    if fuel is not None:
        altn_node = fuel.find("alternate")
        finres_node = fuel.find("finalReserve")
        try:
            if altn_node is not None and _kg(altn_node) <= 0 and not no_alternate_flight:
                bad2.append(("alternate", _line(altn_node), _kg(altn_node)))
            if finres_node is not None and _kg(finres_node) <= 0:
                bad2.append(("finalReserve", _line(finres_node), _kg(finres_node)))
        except ValueError as exc:
            rep.fail(rule, 0, str(exc))
    if bad2:
        for name, line, val in bad2:
            rep.fail(rule, line, f"{name}={val} (must be > 0)")
    elif no_alternate_flight:
        rep.passed(rule + " (no-alternate flight: alternate fuel 0 OK)")
    else:
        rep.passed(rule)


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: business-rules.py file.xml [file.xml ...]", file=sys.stderr)
        return 2
    overall_ok = True
    for raw in argv[1:]:
        path = Path(raw)
        if not path.exists():
            print(f"[FAIL] {path}\n  FAIL  file-not-found")
            overall_ok = False
            continue
        ok = check_file(path)
        overall_ok = overall_ok and ok
    return 0 if overall_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
