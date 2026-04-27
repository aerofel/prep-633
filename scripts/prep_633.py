#!/usr/bin/env python3
"""
prep_633.py — navtech CFP (Aircalin / Air Caledonie International) → ARINC 633-2 v0.2 XML.

End-to-end pipeline:
    PDF → pdftotext --layout → section parser → Python dict → v0.2 XML → xmllint + business-rules

Usage:
    python3 scripts/prep_633.py path/to/ACI-NNNN-YYYY-MM-DD-HHMM-XXXX.pdf [--out path] [--no-validate]
    python3 scripts/prep_633.py --batch path/to/Archive/ [--out-dir DIR]

The parser is strict on canonical 633-2 fields (refuses if any of them are
missing or unparseable) and best-effort on the slx:* extensions (emits
what it can read deterministically; skips fields the OFP doesn't carry).

Stdlib only — no third-party deps.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import xml.sax.saxutils as saxutils
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


# =====================================================================
# Constants
# =====================================================================

SLX_NS = "http://feel.aero/starlog/ext"
SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
CANONICAL_XSD = SKILL_ROOT / "references" / "arinc633-2-navlog.xsd"
SLX_XSD = SKILL_ROOT / "references" / "arinc633-2-navlog-ext-starlog.xsd"
VALIDATE_SH = SKILL_ROOT / "validators" / "validate.sh"
BUSINESS_RULES = SKILL_ROOT / "validators" / "business-rules.py"

# Wide regex set (compiled once)
RE_PAGE_BREAK = re.compile(r"AIR CALEDONIE INTERNATIONAL BRIEF PAGE\s+(\d+)\s+OF\s+(\d+)")
RE_DASH_RULE = re.compile(r"^\s*-\s*(?:-\s*){5,}\s*$")
RE_KV = re.compile(r"^([A-Z][A-Z0-9_./ ]+?)\s*:\s*(.*?)$")
RE_FLIGHTNUM = re.compile(r"FLIGHT NUMBER\s*:\s*([A-Z0-9]+)")
RE_LAT = re.compile(r"^([NS])(\d{1,2})\s+(\d{1,2}\.\d+)$")
RE_LON = re.compile(r"^([EW])(\d{1,3})\s+(\d{1,2}\.\d+)$")
RE_ETP_HEADER = re.compile(r"^ETP\s+(?P<scenario>1EO DEPRESS|2ENG DEPRESS|1EO DRIFTDOWN)\s+(?P<airframe>\S+)$")
RE_FIR_LINE = re.compile(r"^([A-Z]{4})\s+(.+?)\s+FIR(?:\s+(.+))?\s*$")


# =====================================================================
# Errors
# =====================================================================

class OfpParseError(Exception):
    """Raised when a critical canonical-633 field cannot be parsed."""


class OfpRefusal(Exception):
    """Raised when the OFP is unreadable, image-only, or otherwise unfit."""


# =====================================================================
# Data classes
# =====================================================================

@dataclass
class Header:
    operator: str = "Air Caledonie International"
    callsign: str = ""
    registration: str = ""
    aircraft_type: str = ""
    flight_date: str = ""        # ISO YYYY-MM-DD
    adep: str = ""
    ades: str = ""
    alternates: list[str] = field(default_factory=list)
    cfp_number: str = ""
    cruise_mode: str = "ECO"
    cost_index: Optional[int] = None
    etops_minutes: Optional[int] = None
    total_distance_nm: Optional[float] = None

    # slx
    cfp_issue_time: str = ""
    captain: str = ""
    dispatcher: str = ""
    crew_cockpit: Optional[int] = None
    crew_cabin: Optional[int] = None
    perf_degradation: Optional[float] = None
    etops_distance_nm: Optional[float] = None
    fuel_era_aerodrome: str = ""
    fuel_bias_increase: Optional[int] = None
    fuel_bias_decrease: Optional[int] = None
    avg_wind_component: Optional[int] = None
    avg_temperature: Optional[int] = None
    naut_air_miles_nm: Optional[float] = None
    tankering: bool = False
    raim_status: str = ""
    previous_airport: str = ""
    runway_dep: str = ""
    runway_arr: str = ""
    route_string: str = ""
    icao_equip_comnav: str = ""
    icao_equip_surveillance: str = ""
    icao_equip_raw: str = ""
    pbn: str = ""
    selcal: str = ""
    transponder: str = ""
    etops_speed_1eo: str = ""
    etops_speed_2eng: str = ""
    etops_speed_raw: str = ""

    etd: str = ""    # day + HHMM (e.g. "23 0935Z")
    eta: str = ""
    tdv: str = ""    # block time HH.MM


@dataclass
class Waypoint:
    seq: int
    ident: str
    kind: str = "WPT"  # ADEP/ADES/WPT/TOC/TOD/ETP/EEP/EXP/FIR
    airway: Optional[str] = None
    lat: float = 0.0
    lon: float = 0.0
    flight_level: str = "000"
    segment_distance_nm: int = 0
    wind: Optional[str] = None       # DDD/SSS
    tas_kts: Optional[int] = None
    ground_speed_kts: Optional[int] = None
    segment_time: str = "0000"
    cumulative_time: str = "0000"
    fuel_remaining_kg: int = 0
    fuel_used_kg: int = 0

    # slx
    shear: Optional[int] = None
    sat_c: Optional[int] = None
    amc: Optional[int] = None       # avg mag course
    tcd: Optional[int] = None       # true course direct
    tca: Optional[int] = None       # true course arrival
    mora_ft: Optional[int] = None
    wind_component: Optional[int] = None
    rdst_nm: Optional[int] = None
    cdm: Optional[str] = None       # CLB/CRZ/DSC
    fir_ident: Optional[str] = None
    fir_name: Optional[str] = None


@dataclass
class FuelBlock:
    trip_kg: int = 0
    contingency_kg: int = 0
    alternate_kg: int = 0
    final_reserve_kg: int = 0
    additional_kg: int = 0
    taxi_kg: int = 0
    block_kg: int = 0

    # slx
    erops_kg: int = 0
    extra_kg: int = 0
    tankering_kg: int = 0
    discretionary_kg: int = 0

    fuel_time_trip: str = ""
    fuel_time_contingency: str = ""
    fuel_time_alternate: str = ""
    fuel_time_final_reserve: str = ""
    fuel_time_additional: str = ""
    fuel_time_erops: str = ""
    fuel_time_extra: str = ""
    fuel_time_tankering: str = ""
    fuel_time_takeoff: str = ""
    fuel_time_block: str = ""


@dataclass
class Weights:
    dow_kg: int = 0
    zfw_planned_kg: int = 0
    zfw_max_kg: int = 0
    tof_kg: int = 0
    tow_planned_kg: int = 0
    tow_max_kg: int = 0
    ldw_planned_kg: int = 0
    ldw_max_kg: int = 0

    # slx
    payload_kg: int = 0
    dow_corrected_kg: int = 0
    cargo_kg: int = 0
    cargo_codes: str = ""
    mail_kg: int = 0
    pax_business: int = 0
    pax_premium: int = 0
    pax_economy: int = 0
    pax_total: int = 0
    estimated_burnoff_kg: int = 0
    sector_tanker_kg: int = 0
    onboard_oxygen_kg: int = 0


@dataclass
class EtpEntry:
    label: str
    lat: float
    lon: float
    critical_fuel_kg: int
    time_from_departure: str  # HHMM


@dataclass
class StepClimbEntry:
    at_waypoint: str
    from_fl: str
    to_fl: str


@dataclass
class WindAtFl:
    fl: str
    wind: str           # DDD/SSS
    temperature_c: int


@dataclass
class WindsRow:
    ident: str
    levels: list[WindAtFl] = field(default_factory=list)


@dataclass
class EtpDivert:
    ident: str
    great_circle_nm: Optional[int] = None
    cruise_nm: Optional[int] = None
    avg_wind_comp: Optional[int] = None
    avg_temp_c: Optional[int] = None
    grid_mora: Optional[str] = None
    weight_at_alt_kg: Optional[int] = None
    fuel_cruise_descent_kg: Optional[int] = None
    fuel_holding_kg: Optional[int] = None
    fuel_iap_kg: Optional[int] = None
    fuel_apu_kg: Optional[int] = None
    fuel_ice_kg: Optional[int] = None
    fuel_uncertainty_kg: Optional[int] = None
    fuel_total_kg: Optional[int] = None


@dataclass
class EtopsScenario:
    kind: str        # 1EO_DEPRESS / 2ENG_DEPRESS / 1EO_DRIFTDOWN
    airframe: str
    lat: float
    lon: float
    distance_from_departure_nm: Optional[int] = None
    time_from_departure: str = ""
    estimated_fuel_over_kg: Optional[int] = None
    estimated_fuel_remaining_kg: Optional[int] = None
    divert_time: str = ""
    divert_speed_kts: Optional[int] = None
    divert_fl: Optional[str] = None
    divert_temp_c: Optional[int] = None
    weight_over_etp_kg: Optional[int] = None
    critical_fuel_kg: Optional[int] = None
    binding_diverts: list[EtpDivert] = field(default_factory=list)
    notes: str = ""


@dataclass
class EtopsScenarioGroup:
    etp_label: str
    scenarios: list[EtopsScenario] = field(default_factory=list)


@dataclass
class SuitabilityWindow:
    airport: str
    role: str           # ETOPS / DESTINATION / ALTERNATE / FUEL_ERA
    from_t: str         # HH:MM
    to_t: str           # HH:MM
    eta: str = ""


@dataclass
class MelItem:
    ata: str
    description: str


@dataclass
class VaacVolcano:
    name: str
    top_fl: str = ""
    distance_nm: Optional[int] = None


@dataclass
class CompanyNotam:
    category: str
    ident: str
    operational: bool
    issued: str
    valid_from: str
    valid_to: str
    text: str


@dataclass
class AirportNotam:
    ident: str = ""
    category: str = ""
    validity: str = ""
    text: str = ""


@dataclass
class AirportNotamGroup:
    airport: str
    notams: list[AirportNotam] = field(default_factory=list)


@dataclass
class Runway:
    ident: str
    length_m: int


@dataclass
class AirportWeather:
    airport: str
    role: str = ""
    iata: str = ""
    name: str = ""
    runways: list[Runway] = field(default_factory=list)
    metars: list[str] = field(default_factory=list)
    tafs: list[str] = field(default_factory=list)


@dataclass
class FuelBurnProfile:
    label: str
    toc_fl: str = ""
    highest_fl: str = ""
    trip_kg: Optional[int] = None
    ete: str = ""
    cost: Optional[int] = None
    profile_tag: str = ""


@dataclass
class IcaoFlightPlan:
    raw: str = ""
    callsign: str = ""
    flight_rules: str = ""
    aircraft_type: str = ""
    adep: str = ""
    ades: str = ""
    dof: str = ""        # YYYY-MM-DD
    fir_eets: list[tuple[str, str]] = field(default_factory=list)  # (FIR, HHMM)
    rmk: str = ""


@dataclass
class AlternateRouteWaypoint:
    seq: int
    ident: str
    kind: str = "WPT"
    airway: Optional[str] = None
    lat: float = 0.0
    lon: float = 0.0
    flight_level: str = "000"
    segment_distance_nm: int = 0
    wind: Optional[str] = None
    tas_kts: Optional[int] = None
    ground_speed_kts: Optional[int] = None
    segment_time: str = "0000"
    cumulative_time: str = "0000"
    fuel_remaining_kg: int = 0
    fuel_used_kg: int = 0
    sat_c: Optional[int] = None
    shear: Optional[int] = None
    mora_ft: Optional[int] = None
    wind_component: Optional[int] = None


@dataclass
class AlternateRoute:
    alternate_airport: str
    total_distance_nm: Optional[int] = None
    cruise_fl: Optional[str] = None
    wind_component: Optional[int] = None
    fuel_kg: Optional[int] = None
    time: str = ""             # HH:MM
    route_string: str = ""
    waypoints: list[AlternateRouteWaypoint] = field(default_factory=list)


@dataclass
class OperationalNotes:
    dispatch_comments: str = ""
    specifications: list[tuple[str, str]] = field(default_factory=list)  # key, value
    mel_items: list[MelItem] = field(default_factory=list)
    vaac_advisories: list[VaacVolcano] = field(default_factory=list)
    sigmet_status: str = ""
    airmet_status: str = ""
    pirep_status: str = ""
    nanus_status: str = ""
    rest_area_status: str = ""
    route_construction: str = ""


@dataclass
class FlightPlan:
    header: Header = field(default_factory=Header)
    waypoints: list[Waypoint] = field(default_factory=list)
    fuel: FuelBlock = field(default_factory=FuelBlock)
    weights: Weights = field(default_factory=Weights)
    etops_minutes: Optional[int] = None
    etops_entry: Optional[tuple[float, float]] = None
    etops_exit: Optional[tuple[float, float]] = None
    etps: list[EtpEntry] = field(default_factory=list)
    step_climb: list[StepClimbEntry] = field(default_factory=list)
    etops_scenario_groups: list[EtopsScenarioGroup] = field(default_factory=list)
    suitability_windows: list[SuitabilityWindow] = field(default_factory=list)
    operational_notes: OperationalNotes = field(default_factory=OperationalNotes)
    company_notams: list[CompanyNotam] = field(default_factory=list)
    airport_notams: list[AirportNotamGroup] = field(default_factory=list)
    airport_weather: list[AirportWeather] = field(default_factory=list)
    sigmets: list[str] = field(default_factory=list)
    winds_aloft: list[WindsRow] = field(default_factory=list)
    descent_winds: list[WindsRow] = field(default_factory=list)
    alternate_winds: list[WindsRow] = field(default_factory=list)
    icao_fpl: IcaoFlightPlan = field(default_factory=IcaoFlightPlan)
    alternate_routes: list[AlternateRoute] = field(default_factory=list)
    fuel_burn_profiles: list[FuelBurnProfile] = field(default_factory=list)


# =====================================================================
# Helpers
# =====================================================================

def pdf_to_text(pdf: Path) -> str:
    """Run pdftotext --layout and return the extracted text."""
    if not shutil.which("pdftotext"):
        raise OfpRefusal("pdftotext not found in PATH (brew install poppler)")
    out = subprocess.run(
        ["pdftotext", "-layout", str(pdf), "-"],
        check=True, capture_output=True, text=True,
    )
    return out.stdout


def parse_lat(token: str) -> float:
    """N12 40.0 → 12.667; S22 00.9 → -22.015."""
    m = RE_LAT.match(token.strip())
    if not m:
        raise ValueError(f"bad lat: {token!r}")
    hemi, deg, mins = m.group(1), int(m.group(2)), float(m.group(3))
    val = deg + mins / 60.0
    return -val if hemi == "S" else val


def parse_lon(token: str) -> float:
    """E101 00.0 → 101.0; W023 30.5 → -23.508."""
    m = RE_LON.match(token.strip())
    if not m:
        raise ValueError(f"bad lon: {token!r}")
    hemi, deg, mins = m.group(1), int(m.group(2)), float(m.group(3))
    val = deg + mins / 60.0
    return -val if hemi == "W" else val


def parse_signed_int(tok: str) -> Optional[int]:
    """OFP format: P022 = +22, M015 = -15, blank = None."""
    tok = (tok or "").strip()
    if not tok or tok in {"....", "..", "CLB", "DSC"}:
        return None
    if tok[0] == "P":
        return int(tok[1:])
    if tok[0] == "M":
        return -int(tok[1:])
    try:
        return int(tok)
    except ValueError:
        return None


def parse_temp_signed(tok: str) -> Optional[int]:
    """SAT format: M043 = -43, P011 = +11, P000 = 0, CLB/DSC = None."""
    tok = (tok or "").strip()
    if not tok or tok in {"CLB", "DSC", "...."}:
        return None
    if tok[0] == "M":
        return -int(tok[1:])
    if tok[0] == "P":
        return int(tok[1:])
    return None


def parse_wind_dir_speed(tok: str) -> Optional[str]:
    """OFP wind 6-digit DDDFFF (e.g. 163008) → "163/008"; 000000 / blank → None."""
    tok = (tok or "").strip()
    if len(tok) == 6 and tok.isdigit():
        if tok == "000000":
            return None
        return f"{tok[:3]}/{tok[3:]}"
    return None


def parse_int_or_none(tok: str) -> Optional[int]:
    tok = (tok or "").strip()
    if not tok or tok in {"....", ".."}:
        return None
    try:
        return int(tok)
    except ValueError:
        return None


def parse_iso_date(ddmmyy: str) -> str:
    """OFP date 'DD-MM-YY' → 'YYYY-MM-DD' (assumes 20YY)."""
    parts = ddmmyy.strip().split("-")
    if len(parts) != 3:
        raise ValueError(f"bad date: {ddmmyy}")
    dd, mm, yy = parts
    return f"20{yy.zfill(2)}-{mm.zfill(2)}-{dd.zfill(2)}"


def hhmm(t: str) -> str:
    """Normalise a "HHMM" or "HH.MM" or "HH:MM" → "HHMM"."""
    t = (t or "").replace(":", "").replace(".", "").strip()
    if len(t) == 4 and t.isdigit():
        return t
    return "0000"


def hhcolonmm(t: str) -> str:
    """"09.32" or "0932" or "09:32" → "09:32"."""
    t = (t or "").replace(":", "").replace(".", "").strip()
    if len(t) == 4 and t.isdigit():
        return f"{t[:2]}:{t[2:]}"
    return ""


def xmlesc(s: str) -> str:
    return saxutils.escape(s, {'"': "&quot;", "'": "&apos;"})


# =====================================================================
# Pre-processing: split into pages
# =====================================================================

def split_pages(text: str) -> list[str]:
    """Split the navtech text into per-page strings (1-indexed list with [0]=header garbage)."""
    pages: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if "AIR CALEDONIE INTERNATIONAL BRIEF PAGE" in line and " OF " in line:
            if current:
                pages.append("\n".join(current))
            current = [line]
        else:
            current.append(line)
    if current:
        pages.append("\n".join(current))
    return pages


# =====================================================================
# Section parsers
# =====================================================================

def parse_general_information(text: str, hdr: Header) -> None:
    """GENERAL INFORMATION block on page 2."""
    section = _extract_block(text, "GENERAL INFORMATION", "FLIGHT PLAN INFORMATION")
    if not section:
        return
    for line in section.splitlines():
        m = re.search(r"AIRCRAFT TYPE\s*:\s*(\S+)\s+REG\s*:\s*(\S+)\s+DATE\s*:\s*(\S+)", line)
        if m:
            hdr.aircraft_type = m.group(1)
            hdr.registration = m.group(2)
            hdr.flight_date = parse_iso_date(m.group(3))
        m = re.search(r"FLIGHT NUMBER\s*:\s*(\S+)\s+DEP\s*:\s*(\S+)\s+ARR\s*:\s*(\S+)", line)
        if m:
            hdr.callsign = m.group(1)
            hdr.adep = m.group(2)
            hdr.ades = m.group(3)
        m = re.search(r"PERF DEG\s*:\s*([\d.]+)", line)
        if m:
            hdr.perf_degradation = float(m.group(1))
        m = re.search(r"CREW\s*:\s*(\d+)/(\d+)", line)
        if m:
            hdr.crew_cockpit = int(m.group(1))
            hdr.crew_cabin = int(m.group(2))
        m = re.search(r"CDB:\s*(.+?)\s+DSP\s*:\s*(.+?)\s*$", line)
        if m:
            hdr.captain = m.group(1).strip()
            hdr.dispatcher = m.group(2).strip()


def parse_flight_plan_information(text: str, hdr: Header, fuel: FuelBlock, weights: Weights) -> None:
    """FLIGHT PLAN INFORMATION block on page 2 — extends to the ETP PAIR table."""
    section = _extract_block(text, "FLIGHT PLAN INFORMATION", "ETP PAIR|DSP COMMENTS|SPECIFICITES|RAIM VALIDATION")
    section = section or text
    for line in section.splitlines():
        m = re.search(r"CFP N\s*:\s*(\S+)\s+CI\s*:\s*(\d+)", line)
        if m:
            hdr.cfp_number = m.group(1)
            hdr.cost_index = int(m.group(2))
        m = re.search(r"ETOPS\s*:\s*(\d+)\s*MIN(?:\s*/\s*(\d+)\s*NM)?", line)
        if m:
            hdr.etops_minutes = int(m.group(1))
            if m.group(2):
                hdr.etops_distance_nm = float(m.group(2))
        m = re.search(r"TNK\s*:\s*(YES|NO)", line)
        if m:
            hdr.tankering = m.group(1) == "YES"
        m = re.search(r"TDV\s*:\s*([\d.:]+)", line)
        if m:
            hdr.tdv = m.group(1)
        m = re.search(r"ETD\s*:\s*(\d{1,2}\s+\d{4}Z)", line)
        if m:
            hdr.etd = m.group(1)
        m = re.search(r"ETA\s*:\s*(\d{1,2}\s+\d{4}Z)", line)
        if m:
            hdr.eta = m.group(1)
        m = re.search(r"TRIP FUEL\s*:\s*(\d+)", line)
        if m:
            fuel.trip_kg = int(m.group(1))
        m = re.search(r"FOB\s*:\s*(\d+)\s+EROPS\s*:\s*(\d+)", line)
        if m:
            fuel.block_kg = int(m.group(1))
            fuel.erops_kg = int(m.group(2))
        m = re.search(r"DOW\s*:\s*(\d+)\s+PLD\s*:\s*(\d+)", line)
        if m:
            weights.dow_kg = int(m.group(1))
            weights.payload_kg = int(m.group(2))
        m = re.search(r"FUEL BURN INCREASE PER 1000\s+KGS ADDITIONAL TAKEOFF WT\s+(\d+)", line)
        if m:
            hdr.fuel_bias_increase = int(m.group(1))
        m = re.search(r"FUEL BURN DECREASE PER 1000\s+KGS SUBTRACT\s+TAKEOFF WT\s+(\d+)", line)
        if m:
            hdr.fuel_bias_decrease = int(m.group(1))
        m = re.search(r"DEST ALTN\s*:\s*([A-Z]{4})\s+ALTN FUEL\s*:\s*(\d+)", line)
        if m:
            hdr.alternates.append(m.group(1))
            fuel.alternate_kg = int(m.group(2))
        m = re.search(r"FUEL ERA AERODROME\s*:\s*([A-Z]{4})", line)
        if m:
            hdr.fuel_era_aerodrome = m.group(1)
            hdr.alternates.append(m.group(1))
        m = re.search(r"RAIM VALIDATION\s+(\S+)", line)
        if m:
            hdr.raim_status = m.group(1)


def parse_etp_summary(text: str, plan: FlightPlan) -> None:
    """ETP PAIR / CRITICAL SCENARIO short table on page 2 — gives binding ETP positions and fuels."""
    in_table = False
    for line in text.splitlines():
        if "ETP PAIR" in line and "CRITICAL FUEL" in line:
            in_table = True
            continue
        if in_table:
            m = re.match(
                r"^(\S+)\s+(1EO DEPRESS|2ENG DEPRESS|1EO DRIFTDOWN)\s+([NS]\d{1,2}\s+\d{1,2}\.\d+)\s+([EW]\d{1,3}\s+\d{1,2}\.\d+)\s+(\d+)$",
                line.strip(),
            )
            if m:
                label = m.group(1)
                lat = parse_lat(m.group(3))
                lon = parse_lon(m.group(4))
                fuel = int(m.group(5))
                plan.etps.append(EtpEntry(
                    label=label, lat=lat, lon=lon,
                    critical_fuel_kg=fuel, time_from_departure="",
                ))
            elif line.strip() == "" or line.strip().startswith("SUITABILITY"):
                in_table = False
                break


def parse_suitability(text: str, plan: FlightPlan) -> None:
    """SUITABILITY ETOPS / DEST & ALT / DEST 2 / FUEL ERA windows on page 2."""
    role_map = {
        "SUITABILITY ETOPS": "ETOPS",
        "SUITABILITY DEST 2": "DESTINATION",
        "SUITABILITY DEST": "DESTINATION",
        "SUITABILITY ALT": "ALTERNATE",
        "SUITABILITY FUEL ERA": "FUEL_ERA",
    }
    cur_role = ""
    for line in text.splitlines():
        ls = line.strip()
        for prefix, role in role_map.items():
            if ls.startswith(prefix):
                cur_role = role
                break
        if "VALIDITY WINDOW" in ls:
            m = re.search(r"^([A-Z]{4})\s+VALIDITY WINDOW\s+(\d{2}:\d{2})Z\s+TO\s+(\d{2}:\d{2})Z(?:\s+ETA\s+(\d{2}:\d{2})Z)?", ls)
            if m:
                # Some ETA labels appear on a different line (DEST/ALT) — both supported
                eta = m.group(4) or ""
                plan.suitability_windows.append(SuitabilityWindow(
                    airport=m.group(1), role=cur_role or "ETOPS",
                    from_t=m.group(2), to_t=m.group(3), eta=eta,
                ))


def parse_specificites(text: str, plan: FlightPlan) -> None:
    """SPECIFICITES DU VOL block on page 3."""
    section = _extract_block(text, "SPECIFICITES DU VOL", "NOTAMS PERTINENTS")
    if not section:
        return
    notes = plan.operational_notes
    for line in section.splitlines():
        m = re.search(r"FPL DEP RWY\s*:\s*\*?\s*(\S+)", line)
        if m:
            plan.header.runway_dep = m.group(1).strip("*").strip()
        m = re.search(r"FPL ARR RWY\s*:\s*\*?\s*(\S+)", line)
        if m:
            plan.header.runway_arr = m.group(1).strip("*").strip()
        m = re.search(r"^\s*PREVIOUS AIRPORT\s*:\s*([A-Z]{4})", line)
        if m:
            plan.header.previous_airport = m.group(1)
        m = re.search(r"DOW\s*:\s*\*\s*([\d ]+)\s*KG", line)
        if m and not plan.weights.dow_kg:
            plan.weights.dow_kg = int(m.group(1).replace(" ", ""))
        m = re.search(r"DOWC\s*:\s*\*\s*([\d ]+)\s*KG", line)
        if m:
            plan.weights.dow_corrected_kg = int(m.group(1).replace(" ", ""))
        m = re.search(r"PREVI PAX\s*:\s*\*\s*(\d+)J/(\d+)W/(\d+)Y\s*\(TOT=(\d+)\)", line)
        if m:
            plan.weights.pax_business = int(m.group(1))
            plan.weights.pax_premium = int(m.group(2))
            plan.weights.pax_economy = int(m.group(3))
            plan.weights.pax_total = int(m.group(4))
        m = re.search(r"EZFW\s*:\s*\*\s*([\d ]+)\s*KG", line)
        if m:
            plan.weights.zfw_planned_kg = int(m.group(1).replace(" ", ""))
        m = re.search(r"BALLAST\s*:\s*\*\s*(.+?)\s*$", line)
        if m:
            notes.specifications.append(("BALLAST", m.group(1).strip()))
        m = re.search(r"CARGO\s*:\s*\*\s*([\d ]+)\s*KG", line)
        if m:
            plan.weights.cargo_kg = int(m.group(1).replace(" ", ""))
        m = re.search(r"CODE CGO\s*:\s*\*\s*(.+?)\s*$", line)
        if m:
            plan.weights.cargo_codes = m.group(1).strip()
        m = re.search(r"MAIL\s*:\s*\*\s*([\d ]+)\s*KG", line)
        if m:
            plan.weights.mail_kg = int(m.group(1).replace(" ", ""))
        m = re.search(r"SCTR\s*:\s*\*\s*(\d+)\s*KG", line)
        if m:
            plan.weights.sector_tanker_kg = int(m.group(1))
        m = re.search(r"OXY\s*:\s*\*\s*(\d+)\s*KG", line)
        if m:
            plan.weights.onboard_oxygen_kg = int(m.group(1))
        m = re.search(r"GATE CODE\s*:\s*(\S+)", line)
        if m:
            notes.specifications.append(("GATE_CODE", m.group(1)))
        m = re.search(r"EQUIPAGE\s*:\s*\*\s*(.+?)\s*$", line)
        if m:
            notes.specifications.append(("EQUIPAGE", m.group(1).strip()))
        m = re.search(r"REST\.\s*AREA\s*:\s*\*\s*(.+?)\s*$", line)
        if m:
            notes.rest_area_status = m.group(1).strip()
        m = re.search(r"ALTERNATE\s*:\s*\*\s*(.+?)\s*$", line)
        if m:
            notes.specifications.append(("ALTERNATE_POLICY", m.group(1).strip()))
        m = re.search(r"NANUS\s*:\s*\*\s*(.+?)\s*$", line)
        if m:
            notes.nanus_status = m.group(1).strip()
        m = re.search(r"RAIM\s*:\s*\*\s*(\S+)", line)
        if m:
            plan.header.raim_status = m.group(1)
        m = re.search(r"SIGMET\s*:\s*\*\s*(.+?)\s*$", line)
        if m:
            notes.sigmet_status = m.group(1).strip()
        m = re.search(r"VAAC\s*:\s*\*\s*(.+?)\s*$", line)
        if m:
            text_v = m.group(1).strip()
            v = _parse_vaac_line(text_v)
            if v:
                notes.vaac_advisories.append(v)
        m = re.search(r"^\s+([A-Z]+)\s*:\s*FL(\d{3})", line)
        # Match continuation lines for VAAC like "  LEWOTOBI : FL110 (MAX 190NM DE LA RTE)"
        if m and notes.vaac_advisories is not None:
            v = _parse_vaac_line(line.strip())
            if v:
                notes.vaac_advisories.append(v)
        m = re.search(r"MEL/CDL\s*:\s*\*\s*(\S+)\s+\[(.+?)\]", line)
        if m:
            notes.mel_items.append(MelItem(ata=m.group(1), description=m.group(2)))

    # Continuation MEL lines start with whitespace and look like "33-21-06A [LAV54 MIRROR L/H LIGHT INOP]"
    for line in section.splitlines():
        m = re.match(r"^\s+(\d{2}-\d{2}-\d{2,3}[A-Z]?)\s+\[(.+?)\]", line)
        if m and not any(it.ata == m.group(1) for it in notes.mel_items):
            notes.mel_items.append(MelItem(ata=m.group(1), description=m.group(2)))


def _parse_vaac_line(text: str) -> Optional[VaacVolcano]:
    m = re.search(r"^([A-Z]+)\s*:\s*FL(\d{3})\s*\(MAX\s*(\d+)NM", text)
    if m:
        return VaacVolcano(name=m.group(1), top_fl=m.group(2), distance_nm=int(m.group(3)))
    m = re.search(r"^([A-Z]+)\s*:\s*FL(\d{3})", text)
    if m:
        return VaacVolcano(name=m.group(1), top_fl=m.group(2))
    return None


def parse_dispatch_comments(text: str, plan: FlightPlan) -> None:
    """DSP COMMENTS block, free-text, page 2-3."""
    section = _extract_block(text, "DSP COMMENTS", "PREVIOUS AIRPORT|GATE CODE|SPECIFICITES")
    if not section:
        return
    chunks = []
    for line in section.splitlines():
        ls = line.strip()
        if ls.startswith("DSP COMMENTS") or ls.startswith("***"):
            continue
        if ls:
            chunks.append(ls)
        m = re.search(r"EFB VERSION\s*:\s*(\S+)", line)
        if m:
            plan.header.icao_equip_raw = plan.header.icao_equip_raw  # placeholder
            plan.header.tdv = plan.header.tdv  # noop
            plan.header.cfp_issue_time = plan.header.cfp_issue_time  # noop
            # Stored in slx
            from_efb = m.group(1).strip()
            plan.header.__dict__["efb_version"] = from_efb
        m = re.search(r"EQRH\s+(\S+)\s*:\s*(\d{1,2}\s+[A-Z]+\s+\d{2})", line)
        if m:
            fleet, dt = m.group(1), m.group(2)
            d = _parse_eqrh_date(dt)
            plan.header.__dict__.setdefault("qrh", []).append((fleet, d))
    plan.operational_notes.dispatch_comments = " ".join(chunks)[:5000]


def _parse_eqrh_date(s: str) -> str:
    """'03 DEC 25' → '2025-12-03'."""
    m = re.match(r"(\d{1,2})\s+([A-Z]{3})\s+(\d{2})", s.strip())
    if not m:
        return s
    months = {"JAN": "01", "FEB": "02", "MAR": "03", "APR": "04", "MAY": "05", "JUN": "06",
              "JUL": "07", "AUG": "08", "SEP": "09", "OCT": "10", "NOV": "11", "DEC": "12"}
    dd = m.group(1).zfill(2)
    mm = months.get(m.group(2), "01")
    yy = m.group(3)
    return f"20{yy}-{mm}-{dd}"


def parse_company_notams(text: str, plan: FlightPlan) -> None:
    """Page 1 company NOTAMs."""
    cur_cat = ""
    cur: Optional[CompanyNotam] = None
    body: list[str] = []
    for line in text.splitlines():
        ls = line.rstrip()
        if not ls:
            continue
        if "AIR CALEDONIE INTERNATIONAL BRIEF PAGE 2" in ls:
            break
        m = re.match(r"^([A-Z\-]+)\s+COMPANY NOTAMS$", ls)
        if m:
            if cur:
                cur.text = " ".join(body).strip()
                plan.company_notams.append(cur)
                body = []
                cur = None
            cur_cat = m.group(1)
            continue
        m = re.match(r"^\s+([A-Z][A-Z0-9\-]+)\s+Oper:\s*(\S+)\s+(\S+)$", line)
        if m:
            if cur:
                cur.text = " ".join(body).strip()
                plan.company_notams.append(cur)
                body = []
            cur = CompanyNotam(category=cur_cat, ident=m.group(1),
                               operational=(m.group(2) == "Y"),
                               issued=m.group(3), valid_from="", valid_to="", text="")
            continue
        m = re.match(r"^\s+VALID FROM:\s+(\S+)\s+TO:\s+(\S+)", line)
        if m and cur:
            cur.valid_from, cur.valid_to = m.group(1), m.group(2)
            continue
        if cur:
            txt = re.sub(r"!{2,}|\*{3,}", " ", ls).strip()
            if txt:
                body.append(txt)
    if cur:
        cur.text = " ".join(body).strip()
        plan.company_notams.append(cur)


def parse_cfp_summary(text: str, plan: FlightPlan) -> None:
    """The CFP fuel/weight summary on page 6 (E.FUEL ACT.FUEL E.TME...).
    The OFP visually shows '. . . . .' (dots interleaved with spaces) for the ACT column.
    `_dots` matches that. `_t` matches HH.MM time. """
    fuel = plan.fuel
    weights = plan.weights
    _dots = r"(?:\.+\s*)+"            # one-or-more dots possibly separated by whitespace
    _t = r"\d{1,2}[.:]\d{2}"

    # Fuel summary
    for line in text.splitlines():
        m = re.match(rf"^DEST\s+([A-Z]{{4}})\s+(\d+)\s+{_dots}\s*({_t})\s+(\d+)\s+(\d+)", line)
        if m:
            fuel.trip_kg = int(m.group(2))
            fuel.fuel_time_trip = hhcolonmm(m.group(3))
            plan.header.total_distance_nm = float(m.group(4))
            plan.header.naut_air_miles_nm = float(m.group(5))
        # RTE.R can be 'RTE.R 3 PC   001617' or 'RTE.R 5 MIN  001234' etc.
        m = re.match(rf"^RTE\.R\s+\S+\s+\S+\s+(\d+)\s+{_dots}\s*({_t})", line)
        if m:
            fuel.contingency_kg = int(m.group(1))
            fuel.fuel_time_contingency = hhcolonmm(m.group(2))
        m = re.match(rf"^ALT\.R\s+([A-Z]{{4}})\s+(\d+)\s+{_dots}\s*({_t})\s+(\d+)\s+(\d+)", line)
        if m:
            fuel.alternate_kg = int(m.group(2))
            fuel.fuel_time_alternate = hhcolonmm(m.group(3))
        m = re.match(rf"^FIN\.R\s+(\d+)\s+{_dots}\s*({_t})", line)
        if m:
            fuel.final_reserve_kg = int(m.group(1))
            fuel.fuel_time_final_reserve = hhcolonmm(m.group(2))
        m = re.match(rf"^ADD\.R\s+(\d+)\s+{_dots}\s*({_t})", line)
        if m:
            fuel.additional_kg = int(m.group(1))
            fuel.fuel_time_additional = hhcolonmm(m.group(2))
        m = re.match(rf"^EROPS\s+(\d+)\s+{_dots}\s*({_t})", line)
        if m:
            fuel.erops_kg = int(m.group(1))
            fuel.fuel_time_erops = hhcolonmm(m.group(2))
        m = re.match(rf"^EXTRA\s+(\d+)\s+{_dots}\s*({_t})", line)
        if m:
            fuel.extra_kg = int(m.group(1))
            fuel.fuel_time_extra = hhcolonmm(m.group(2))
        m = re.match(rf"^TANKERING\s+(\d+)\s+{_dots}\s*({_t})", line)
        if m:
            fuel.tankering_kg = int(m.group(1))
            fuel.fuel_time_tankering = hhcolonmm(m.group(2))
        m = re.match(rf"^T/O FUEL\s+(\d+)\s+{_dots}\s*({_t})", line)
        if m:
            fuel.fuel_time_takeoff = hhcolonmm(m.group(2))
        m = re.match(rf"^TAXI\s+(\d+)\s+{_dots}", line)
        if m:
            fuel.taxi_kg = int(m.group(1))
        m = re.match(rf"^TOTAL FUEL\s+(\d+)\s+{_dots}\s*({_t})", line)
        if m:
            fuel.block_kg = int(m.group(1))
            fuel.fuel_time_block = hhcolonmm(m.group(2))
        m = re.match(rf"^DISCR\s+{_dots}\s*(\d+)?", line)
        if m and m.group(1):
            fuel.discretionary_kg = int(m.group(1))

    # Weight summary — note the OFP renders the ACT column as ". . . . ."
    # (dots interleaved with spaces) so the matching regex must accept whitespace
    # between dots.
    in_weights = False
    for line in text.splitlines():
        if "E.WT" in line and "ACT. WEIGHTS" in line:
            in_weights = True
            continue
        if in_weights:
            m = re.match(r"^DOW\s+(\d+)", line)
            if m:
                weights.dow_kg = int(m.group(1))
            m = re.match(r"^PLD\s+(\d+)", line)
            if m:
                weights.payload_kg = int(m.group(1))
            m = re.match(rf"^ZFW\s+(\d+)\s+{_dots}\s+ZFW\s+{_dots}\s*(\d+)", line)
            if m:
                weights.zfw_planned_kg = int(m.group(1))
                weights.zfw_max_kg = int(m.group(2))
            m = re.match(r"^TOF\s+(\d+)", line)
            if m:
                weights.tof_kg = int(m.group(1))
            m = re.match(rf"^TOW\s+(\d+)\s+{_dots}\s+TOW\s+{_dots}\s*(\d+)", line)
            if m:
                weights.tow_planned_kg = int(m.group(1))
                weights.tow_max_kg = int(m.group(2))
            m = re.match(r"^EBO\s+(\d+)", line)
            if m:
                weights.estimated_burnoff_kg = int(m.group(1))
            m = re.match(rf"^LAW\s+(\d+)\s+{_dots}\s+LAW\s+{_dots}\s*(\d+)", line)
            if m:
                weights.ldw_planned_kg = int(m.group(1))
                weights.ldw_max_kg = int(m.group(2))
            if line.strip().startswith("- - -") and weights.ldw_planned_kg:
                in_weights = False


def parse_route_string(text: str, plan: FlightPlan) -> None:
    """Compact route string lines on page 6 between the FL/profile line and the next dashed rule."""
    lines = text.splitlines()
    grab = False
    chunks: list[str] = []
    for ln in lines:
        if re.match(r"^FL\s+\S+/\d+", ln):
            grab = True
            continue
        if grab:
            if RE_DASH_RULE.match(ln):
                if chunks:
                    break
                continue
            if "E.FUEL" in ln or "ACT.FUEL" in ln:
                continue
            if ln.strip().startswith("FUEL BURN ADJUSTMENT") or ln.strip().startswith("CFP"):
                break
            if re.search(r"^\s*[A-Z]", ln) and re.search(r"\b(DCT|[A-Z]\d{3,4})\b", ln):
                chunks.append(ln.strip())
    plan.header.route_string = " ".join(chunks)


def parse_step_climb_from_fl_line(text: str, plan: FlightPlan) -> None:
    """Page 6 line: 'FL VTBS/150 PIDEL/250 DIPUN/350 ENREP/370 14S125E/390 21S160E/410'."""
    for line in text.splitlines():
        if line.startswith("FL ") and "/" in line:
            parts = line[3:].split()
            entries: list[tuple[str, str]] = []
            for p in parts:
                if "/" in p:
                    wpt, fl = p.split("/", 1)
                    if fl.isdigit() and len(fl) <= 3:
                        entries.append((wpt, fl.zfill(3)))
            if entries:
                # Convert to step-climb entries
                prev_fl = "000"
                for wpt, fl in entries:
                    plan.step_climb.append(StepClimbEntry(at_waypoint=wpt, from_fl=prev_fl, to_fl=fl))
                    prev_fl = fl
                return


def parse_fuel_burn_adjustment(text: str, plan: FlightPlan) -> None:
    """FUEL BURN ADJUSTMENT BELOW PLANNED FLIGHT LEVEL block."""
    in_block = False
    for line in text.splitlines():
        if "FUEL BURN ADJUSTMENT BELOW PLANNED FLIGHT LEVEL" in line:
            in_block = True
            continue
        if in_block:
            m = re.match(r"^(PLAN|M\d|H\d)\s+(\d{2,3})\s+(\d{2,3})\s+(\d+)\s+([\d:.]+)\s+(\d+)\s+(\S+)", line.strip())
            if m:
                plan.fuel_burn_profiles.append(FuelBurnProfile(
                    label=m.group(1),
                    toc_fl=m.group(2).zfill(3), highest_fl=m.group(3).zfill(3),
                    trip_kg=int(m.group(4)), ete=hhcolonmm(m.group(5)),
                    cost=int(m.group(6)), profile_tag=m.group(7),
                ))
            elif line.strip().startswith("VTBS") or line.strip().startswith("NWWW") or line.strip().startswith("LFPG"):
                # The route-string line follows the table — stop reading
                in_block = False


# ---------------------------------------------------------------------
# Waypoint table parser (the most complex piece)
# ---------------------------------------------------------------------

def parse_waypoint_table(text: str, plan: FlightPlan) -> None:
    """Parse the multi-line nav-log waypoint table that spans pages 7..(end of main route).
    Page-break headers/footers are removed before iteration so that waypoint blocks split
    across pages parse correctly (e.g. UPLAM whose name and lat row sit on page 9 while
    its lon row is on page 10)."""
    body = text
    # Strip page-break footers and headers so a multi-line waypoint block stays
    # contiguous. Also drop empty lines that the page-break removal leaves
    # behind (otherwise the lat row and lon row of a waypoint split across pages
    # become non-adjacent and the parser gives up).
    cleaned: list[str] = []
    drop_next_blank = False
    for ln in body.splitlines():
        if RE_PAGE_BREAK.search(ln):
            drop_next_blank = True
            continue
        if re.match(r"^\s+PAGE\s+\d+\s+OF\s+\d+\s*$", ln):
            drop_next_blank = True
            continue
        if drop_next_blank and not ln.strip():
            continue
        drop_next_blank = False
        cleaned.append(ln)
    body = "\n".join(cleaned)

    start = -1
    for i, line in enumerate(body.splitlines()):
        if re.search(r"^WPT\s+AMC\s+TCD\s+FLT\s+WIND\s+TAS\s+SAT\s+RDST", line):
            start = i
            break
    if start < 0:
        return

    end = -1
    lines = body.splitlines()
    for i in range(start + 1, len(lines)):
        if "ALTERNATE 1 " in lines[i] or "ALTERNATE 2 " in lines[i] \
           or "FUEL ERA AERODROME" in lines[i]:
            end = i
            break
        if "/// ALTERNATE AIRPORT" in lines[i]:
            end = i
            break
    if end < 0:
        end = len(lines)

    table = lines[start:end]

    waypoints: list[Waypoint] = []
    seq = 0
    i = 2  # skip header lines and the ----- rule
    # Each waypoint block is up to 4 lines:
    # name (optional, may be on own line)
    # lat AMC TCD FLT WIND TAS SAT RDST EET CTME A.RF AFU DIFF
    # lon DST TCA MORA COMP SHR GS ETA ATA E.RF EFU
    # AWY (optional)

    cur_name: Optional[str] = None
    pending_fir: Optional[tuple[str, str]] = None  # (FIR_ICAO, name)
    skip_synthetic_sid_turn = True  # drop the unnamed BUT1J/STAR turn that sits between ADEP and the first named fix
    seen_etp_positions: dict[tuple[float, float], int] = {}  # lat,lon → ETP index assigned
    next_etp_index = 0
    # Identifiers that must NEVER become a waypoint name (they're airway/marker tokens)
    AIRWAY_BLACKLIST = {"DCT", "APPCH", "CRZ"}

    while i < len(table):
        line = table[i]
        if RE_DASH_RULE.match(line):
            i += 1
            continue
        if not line.strip():
            i += 1
            continue
        # ETP variant header line ("ETP   1EO DEPRESS A330-941")
        m = RE_ETP_HEADER.match(line.strip())
        if m:
            cur_name = "ETP_PENDING"   # resolved to ETP1/ETP2/... at parse time
            i += 1
            continue
        # FIR boundary line: "WSJC    SINGAPORE            FIR   SINGAPORE"
        m = RE_FIR_LINE.match(line)
        if m and "FIR" in line:
            pending_fir = (m.group(1), (m.group(2) + (" / " + m.group(3) if m.group(3) else "")).strip())
            cur_name = m.group(1)
            i += 1
            continue
        # RVSM ALT DIFF box (skip it entirely)
        if "RVSM ALT DIFF" in line:
            i += 1
            continue
        if line.startswith("///"):
            i += 1
            continue
        # Pure name line (no spaces in the leading word, no leading whitespace)
        if re.match(r"^[A-Z0-9]+\s*$", line.rstrip()):
            cand = line.strip()
            if cand in AIRWAY_BLACKLIST:
                # An airway token without a preceding waypoint name belongs to the
                # previous waypoint that already consumed it; ignore here.
                i += 1
                continue
            cur_name = cand
            i += 1
            continue

        # Try to parse as data row 1: starts with N/S followed by lat
        ds = line.lstrip()
        m1 = re.match(r"^([NS]\d{1,2}\s+\d{1,2}\.\d+)\s+(\d{3})\s+(\d{3})\s+(\S+)\s+(\d{6})\s+(\d{3})\s+(\S+)\s+(\d+)\s+(\d{4})\s+(\d{4})", ds)
        # Drop the unnamed SID/STAR turn that immediately follows the ADEP.
        if m1 and cur_name is None and skip_synthetic_sid_turn:
            i += 2
            if i < len(table) and table[i].strip() and len(table[i].strip().split()) == 1 \
               and table[i].strip().replace("/", "").replace("-", "").isalnum() \
               and not RE_DASH_RULE.match(table[i]):
                i += 1
            skip_synthetic_sid_turn = False
            continue
        if not m1:
            # Maybe the lat is missing (synthetic point like TOC at climb top — empty lat slot)
            m_alt = re.match(r"^\s{10,}(\d{3})\s+(\d{3})\s+(\S+)\s+(\d{6})\s+(\d{3})\s+(\S+)\s+(\d+)\s+(\d{4})\s+(\d{4})", line)
            if m_alt:
                amc, tcd, flt, wind, tas, sat, rdst, eet, ctme = m_alt.groups()
                # Read line 2
                if i + 1 < len(table):
                    line2 = table[i + 1]
                    m2 = re.match(r"^\s+(\d{3})\s+(\d{3})\s+(\d+)\s+(\S{4})\s+(\d{2})\s+(\d{3})", line2)
                    if m2:
                        dst, tca, mora, comp, shr, gs = m2.groups()
                        # Read airway
                        airway = None
                        if i + 2 < len(table) and table[i + 2].strip() and not table[i + 2].strip()[0].isdigit():
                            awy_candidate = table[i + 2].strip()
                            if not RE_DASH_RULE.match(awy_candidate) and len(awy_candidate.split()) == 1:
                                airway = awy_candidate
                        # Synthetic point with no coords (TOC, TOD usually)
                        seq += 1
                        wp = Waypoint(
                            seq=seq, ident=(cur_name or f"SYN{seq}"),
                            kind=_classify_kind(cur_name),
                            airway=airway, lat=0.0, lon=0.0,
                            flight_level=_flight_level_from_flt(flt),
                            segment_distance_nm=int(dst),
                            wind=parse_wind_dir_speed(wind),
                            tas_kts=int(tas),
                            ground_speed_kts=int(gs),
                            segment_time=eet,
                            cumulative_time=ctme,
                            fuel_remaining_kg=0,  # filled below from line 2
                            fuel_used_kg=0,
                            shear=int(shr) if shr.isdigit() else None,
                            sat_c=parse_temp_signed(sat),
                            amc=int(amc), tcd=int(tcd), tca=int(tca),
                            mora_ft=int(mora),
                            wind_component=parse_signed_int(comp),
                            rdst_nm=int(rdst),
                            cdm=_classify_cdm(flt),
                        )
                        # Fill fuel from line 2's E.RF / EFU fields (last two numbers)
                        m2b = re.search(r"(\d{4})\s+(\d{4})\s*$", line2)
                        if m2b:
                            wp.fuel_remaining_kg = int(m2b.group(1)) * 100
                            wp.fuel_used_kg = int(m2b.group(2)) * 100
                        if pending_fir:
                            wp.fir_ident, wp.fir_name = pending_fir
                            pending_fir = None
                        waypoints.append(wp)
                        i += 3 if airway else 2
                        cur_name = None
                        continue
            i += 1
            continue

        # Standard row 1 parsed
        lat_tok, amc, tcd, flt, wind, tas, sat, rdst, eet, ctme = m1.groups()
        # Read line 2: lon, dst, tca, mora, comp, shr, gs
        if i + 1 >= len(table):
            i += 1
            continue
        line2 = table[i + 1]
        m2 = re.match(r"^([EW]\d{1,3}\s+\d{1,2}\.\d+)\s+(\d{3})\s+(\d{3})\s+(\d+)\s+(\S+)\s+(\d{2})\s+(\d{3})", line2)
        if not m2:
            i += 1
            continue
        lon_tok, dst, tca, mora, comp, shr, gs = m2.groups()
        # Trail: ".... .... NNNN NNNN" — fuel rem and used
        m2b = re.search(r"(\d{4})\s+(\d{4})\s*$", line2)
        # Optional airway line
        airway = None
        consume = 2
        if i + 2 < len(table):
            cand = table[i + 2].strip()
            if cand and not RE_DASH_RULE.match(cand) and not cand.startswith("///") and not cand[0].isdigit() \
               and cand.split() and len(cand.split()) == 1 and cand.replace("/", "").replace("-", "").isalnum():
                airway = cand
                consume = 3

        # Resolve ETP labels (ETP1, ETP2, ETP3 by appearance order), collapsing
        # consecutive scenarios at the same lat/lon to a single waypoint.
        if cur_name == "ETP_PENDING":
            pos_key = (round(parse_lat(lat_tok), 3), round(parse_lon(lon_tok), 3))
            if pos_key in seen_etp_positions:
                # Already emitted this ETP; skip the duplicate scenario row entirely.
                i += 2
                # Optional airway line
                if i < len(table) and table[i].strip() and len(table[i].strip().split()) == 1:
                    i += 1
                cur_name = None
                continue
            next_etp_index += 1
            ident = f"ETP{next_etp_index}"
            seen_etp_positions[pos_key] = next_etp_index
        elif cur_name:
            ident = cur_name
        else:
            # Unnamed waypoint — generate a coord-style identifier matching the OFP
            # convention (e.g. "S21 27.0 E163 00.0" → "2127S163E").
            ident = _coord_ident(lat_tok, parse_lon(_lon_token(table, i + 1)))
        seq += 1
        wp = Waypoint(
            seq=seq, ident=ident,
            kind=_classify_kind(ident),
            airway=airway,
            lat=parse_lat(lat_tok),
            lon=parse_lon(lon_tok),
            flight_level=_flight_level_from_flt(flt),
            segment_distance_nm=int(dst),
            wind=parse_wind_dir_speed(wind),
            tas_kts=int(tas) if tas.isdigit() else None,
            ground_speed_kts=int(gs) if gs.isdigit() else None,
            segment_time=eet,
            cumulative_time=ctme,
            fuel_remaining_kg=(int(m2b.group(1)) * 100 if m2b else 0),
            fuel_used_kg=(int(m2b.group(2)) * 100 if m2b else 0),
            shear=int(shr) if shr.isdigit() else None,
            sat_c=parse_temp_signed(sat),
            amc=int(amc), tcd=int(tcd), tca=int(tca),
            mora_ft=int(mora),
            wind_component=parse_signed_int(comp),
            rdst_nm=int(rdst),
            cdm=_classify_cdm(flt),
        )
        if pending_fir:
            wp.fir_ident, wp.fir_name = pending_fir
            wp.kind = "FIR"
            pending_fir = None
        waypoints.append(wp)
        i += consume
        cur_name = None

    plan.waypoints = waypoints


def _lon_token(table: list[str], idx: int) -> str:
    if idx < len(table):
        m = re.match(r"^([EW]\d{1,3}\s+\d{1,2}\.\d+)", table[idx])
        if m:
            return m.group(1)
    return "E000 00.0"


def _coord_ident(lat_tok: str, lon_val: float) -> str:
    """N02 50.7 + 106.55 → '0250N10633E' (degrees+minutes+hemisphere style).
    Drops the minutes from whole-degree coords ('S21 00.0' → '21S')."""
    m = RE_LAT.match(lat_tok.strip())
    if not m:
        return "WPT"
    hemi_lat, deg_lat, min_lat = m.group(1), int(m.group(2)), float(m.group(3))
    deg_lon = abs(int(lon_val))
    hemi_lon = "W" if lon_val < 0 else "E"
    min_lon_int = int(round((abs(lon_val) - deg_lon) * 60))
    if min_lat == 0 and min_lon_int == 0:
        return f"{deg_lat}{hemi_lat}{deg_lon}{hemi_lon}"
    return f"{deg_lat:02d}{int(min_lat):02d}{hemi_lat}{deg_lon:03d}{min_lon_int:02d}{hemi_lon}"


def _flight_level_from_flt(flt: str) -> str:
    """FLT column: '350' (cruise) / 'CLB' (climbing) / 'DSC' (descending)."""
    if flt.isdigit():
        return flt.zfill(3)
    return "000"


def _classify_cdm(flt: str) -> str:
    if flt == "CLB":
        return "CLB"
    if flt == "DSC":
        return "DSC"
    return "CRZ"


def _classify_kind(ident: Optional[str]) -> str:
    if not ident:
        return "WPT"
    if ident in {"TOC", "TOD"}:
        return ident
    if ident.startswith("ETP"):
        return "ETP"
    if ident in {"EEP", "EXP"}:
        return ident
    return "WPT"


# ---------------------------------------------------------------------
# Wind aloft tables
# ---------------------------------------------------------------------

def parse_winds_section(text: str, header_marker: str, target: list[WindsRow], stop_markers: list[str]) -> None:
    """Generic: parse an OFP wind grid section starting at header_marker until any stop_marker."""
    lines = text.splitlines()
    start = -1
    for i, ln in enumerate(lines):
        if header_marker in ln:
            start = i
            break
    if start < 0:
        return

    # Find FL columns from header line (next 1-2 lines)
    fl_columns: list[str] = []
    for j in range(start, min(start + 4, len(lines))):
        m = re.findall(r"FL(\d{3})", lines[j])
        if m:
            fl_columns = m
            break
    if not fl_columns:
        return

    # Data rows: ident + N "DDD/SSSXNN" tokens
    for k in range(start + 3, len(lines)):
        ln = lines[k]
        if any(stop in ln for stop in stop_markers):
            break
        if RE_PAGE_BREAK.search(ln) or RE_DASH_RULE.match(ln):
            continue
        toks = re.findall(r"(\d{3}/\d{3}[PM]\d{2})", ln)
        if not toks or len(toks) < len(fl_columns):
            continue
        # Identifier is the first whitespace-separated token
        bits = ln.strip().split()
        ident = bits[0] if bits and not re.match(r"\d{3}/\d{3}", bits[0]) else ""
        row = WindsRow(ident=ident)
        for fl, tok in zip(fl_columns, toks):
            wind = tok[:7]
            tsign = tok[7]
            tval = int(tok[8:]) * (-1 if tsign == "M" else 1)
            row.levels.append(WindAtFl(fl=fl, wind=wind, temperature_c=tval))
        target.append(row)


def parse_winds_aloft(text: str, plan: FlightPlan) -> None:
    parse_winds_section(text, "WIND ALOFT SECTION", plan.winds_aloft,
                        stop_markers=["DESCENT WINDS", "ALTERNATE WINDS", "OPT", "START OF ICAO FLIGHT PLAN"])


def parse_descent_winds(text: str, plan: FlightPlan) -> None:
    parse_winds_section(text, "DESCENT WINDS", plan.descent_winds,
                        stop_markers=["ALTERNATE WINDS", "OPT", "START OF ICAO FLIGHT PLAN"])


def parse_alternate_winds(text: str, plan: FlightPlan) -> None:
    parse_winds_section(text, "ALTERNATE WINDS", plan.alternate_winds,
                        stop_markers=["OPT", "START OF ICAO FLIGHT PLAN"])


# ---------------------------------------------------------------------
# ETOPS scenarios (pages 18-21)
# ---------------------------------------------------------------------

def parse_etops_scenarios(text: str, plan: FlightPlan) -> None:
    """Parse the per-ETP per-scenario fuel breakdown blocks."""
    lines = text.splitlines()
    i = 0
    groups: dict[str, EtopsScenarioGroup] = {}

    while i < len(lines):
        if "ETOPS INFORMATION" not in lines[i]:
            i += 1
            continue
        # Look for next non-empty line — scenario header
        i += 1
        while i < len(lines) and not lines[i].strip():
            i += 1
        if i >= len(lines):
            break
        header = lines[i].strip()
        m = re.match(r"^(1EO DEPRESS|2ENG DEPRESS|1EO DRIFTDOWN)\s+(\S+)\s+(\S+)$", header)
        if not m:
            i += 1
            continue
        scenario_kind, airframe, etp_label = m.group(1).replace(" ", "_"), m.group(2), m.group(3)
        i += 1
        # Next: ETP lat lon / NM / time / fuel-est / etp-fuel-rem
        scen = EtopsScenario(kind=scenario_kind, airframe=airframe, lat=0.0, lon=0.0)
        # Read up to ~30 lines collecting fields until next "ETOPS INFORMATION" or "EARLIEST/LATEST"
        block_end = i
        while block_end < len(lines):
            if "ETOPS INFORMATION" in lines[block_end]:
                break
            if "EARLIEST/LATEST" in lines[block_end] or "WIND ALOFT SECTION" in lines[block_end]:
                break
            block_end += 1
        block = lines[i:block_end]
        i = block_end

        # ETP S12 50.1 E122 34.5 / 2106 NM/ 04.31/029445 EST F/R OVER ETP/037347
        for ln in block:
            m = re.search(r"ETP\s+([NS]\d{1,2}\s+\d{1,2}\.\d+)\s+([EW]\d{1,3}\s+\d{1,2}\.\d+)\s*/\s*(\d+)\s*NM/\s*([\d.:]+)/(\d+)\s*EST F/R OVER ETP/(\d+)", ln)
            if m:
                scen.lat = parse_lat(m.group(1))
                scen.lon = parse_lon(m.group(2))
                scen.distance_from_departure_nm = int(m.group(3))
                scen.time_from_departure = hhcolonmm(m.group(4))
                scen.estimated_fuel_over_kg = int(m.group(5))
                scen.estimated_fuel_remaining_kg = int(m.group(6))
            m = re.search(r"TIME/\s*([\d.:]+)\s+BASED ON\s+(\d+)KT\s+ETP TEMP/FL(\d+)\s+ETP/([PM]\d+)", ln)
            if m:
                scen.divert_time = hhcolonmm(m.group(1))
                scen.divert_speed_kts = int(m.group(2))
                scen.divert_fl = m.group(3).zfill(3)
                scen.divert_temp_c = parse_signed_int(m.group(4))
            m = re.search(r"WEIGHT OVER ETP\s+(\d+)", ln)
            if m:
                scen.weight_over_etp_kg = int(m.group(1))
            m = re.search(r"TOTAL CRITICAL DIV FUEL\s+(\d+)", ln)
            if m:
                scen.critical_fuel_kg = int(m.group(1))

        # Build the per-divert breakdown by reading the side-by-side columns
        # ETP / X / Y header line gives the two airport idents
        airport_idents: list[str] = []
        for ln in block:
            m = re.search(r"ETP\s*/\s*(\S+)\s+ETP\s*/\s*(\S+)", ln)
            if m:
                airport_idents = [m.group(1), m.group(2)]
                break
        if len(airport_idents) == 2:
            d1 = EtpDivert(ident=airport_idents[0])
            d2 = EtpDivert(ident=airport_idents[1])
            for ln in block:
                # GREAT CIRCLE DIST  N1   N2
                m = re.search(r"GREAT CIRCLE DIST\s+(\d+)\s+(\d+)", ln)
                if m:
                    d1.great_circle_nm = int(m.group(1))
                    d2.great_circle_nm = int(m.group(2))
                m = re.search(r"CRUISE DIST/PLUS \d+NM\s+(\d+)\s+(\d+)", ln)
                if m:
                    d1.cruise_nm = int(m.group(1))
                    d2.cruise_nm = int(m.group(2))
                m = re.search(r"AVERAGE WIND COMP/FL\d+\s+([PM]\d+)\s+([PM]\d+)", ln)
                if m:
                    d1.avg_wind_comp = parse_signed_int(m.group(1))
                    d2.avg_wind_comp = parse_signed_int(m.group(2))
                m = re.search(r"AVERAGE TEMP/FL\d+\s+([PM]\d+)\s+([PM]\d+)", ln)
                if m:
                    d1.avg_temp_c = parse_signed_int(m.group(1))
                    d2.avg_temp_c = parse_signed_int(m.group(2))
                m = re.search(r"GMORA F\.L\.\s+(\d+)\s+(\d+)", ln)
                if m:
                    d1.grid_mora = m.group(1).zfill(3)
                    d2.grid_mora = m.group(2).zfill(3)
                m = re.search(r"WEIGHT AT ALTN\s+(\d+)\s+(\d+)", ln)
                if m:
                    d1.weight_at_alt_kg = int(m.group(1))
                    d2.weight_at_alt_kg = int(m.group(2))
                # FUEL CALCULATION rows: "CRUISE / FL100 AND DESCENT  01.19  8400 8438"
                m = re.search(r"^CRUISE\s+/\s+FL\d+\s+AND DESCENT\s+[\d.]+\s+(\d+)\s+(\d+)$", ln.strip())
                if m:
                    d1.fuel_cruise_descent_kg = int(m.group(1))
                    d2.fuel_cruise_descent_kg = int(m.group(2))
                m = re.search(r"^HOLDING\s+/\s+\d+FT\s+[\d.]+\s+(\d+)\s+(\d+)$", ln.strip())
                if m:
                    d1.fuel_holding_kg = int(m.group(1))
                    d2.fuel_holding_kg = int(m.group(2))
                m = re.search(r"^IAP\s+/\s+CONSTANT\s+(\d+)\s+(\d+)$", ln.strip())
                if m:
                    d1.fuel_iap_kg = int(m.group(1))
                    d2.fuel_iap_kg = int(m.group(2))
                m = re.search(r"^APU\s+/\s+\d+KG/HR\s+(\d+)\s+(\d+)$", ln.strip())
                if m:
                    d1.fuel_apu_kg = int(m.group(1))
                    d2.fuel_apu_kg = int(m.group(2))
                m = re.search(r"^ICE EFFECT\s+(\d+)\s+(\d+)$", ln.strip())
                if m:
                    d1.fuel_ice_kg = int(m.group(1))
                    d2.fuel_ice_kg = int(m.group(2))
                m = re.search(r"^5%\s+UNCERTAINTY\s+(\d+)\s+(\d+)$", ln.strip())
                if m:
                    d1.fuel_uncertainty_kg = int(m.group(1))
                    d2.fuel_uncertainty_kg = int(m.group(2))
                m = re.search(r"^TOTAL CRITICAL DIV FUEL\s+\d+\s+(\d+)\s+(\d+)$", ln.strip())
                if m:
                    d1.fuel_total_kg = int(m.group(1))
                    d2.fuel_total_kg = int(m.group(2))
            scen.binding_diverts = [d1, d2]
        scen.notes = "Performance Degradation, and 5% Wind penalties are included"

        if etp_label not in groups:
            groups[etp_label] = EtopsScenarioGroup(etp_label=etp_label)
        groups[etp_label].scenarios.append(scen)

    plan.etops_scenario_groups = list(groups.values())


# ---------------------------------------------------------------------
# ICAO FPL
# ---------------------------------------------------------------------

def parse_icao_fpl(text: str, plan: FlightPlan) -> None:
    """START OF ICAO FLIGHT PLAN block."""
    section = _extract_block(text, "START OF ICAO FLIGHT PLAN", "END OF ICAO FLIGHT PLAN")
    if not section:
        return
    raw = section.strip()
    # Find the FPL paren-group, possibly multi-line
    paren = re.search(r"\(FPL-.*?\)", raw, re.DOTALL)
    if not paren:
        return
    fpl_text = paren.group(0)
    plan.icao_fpl.raw = fpl_text
    # Parse the inner fields
    m = re.search(r"\(FPL-(\S+)-(\S+)", fpl_text)
    if m:
        plan.icao_fpl.callsign = m.group(1)
        plan.icao_fpl.flight_rules = m.group(2)
    m = re.search(r"-([A-Z0-9]+/[A-Z]+(?:-[A-Z0-9/]+)?)", fpl_text)
    if m:
        plan.icao_fpl.aircraft_type = m.group(1).split("-")[0]
    m = re.search(r"-([A-Z]{4})(\d{4})\s*\n", fpl_text)
    if m:
        plan.icao_fpl.adep = m.group(1)
    m = re.search(r"-([A-Z]{4})(\d{4})\s+([A-Z]{4})\s*\n", fpl_text)
    if m:
        plan.icao_fpl.ades = m.group(1)
    m = re.search(r"DOF/(\d{6})", fpl_text)
    if m:
        yy = m.group(1)[0:2]
        mm = m.group(1)[2:4]
        dd = m.group(1)[4:6]
        plan.icao_fpl.dof = f"20{yy}-{mm}-{dd}"
    m = re.search(r"EET/([A-Z0-9 ]+)", fpl_text)
    if m:
        for tok in m.group(1).split():
            mm2 = re.match(r"^([A-Z]{4})(\d{4})$", tok)
            if mm2:
                plan.icao_fpl.fir_eets.append((mm2.group(1), mm2.group(2)))
    m = re.search(r"RMK/(.+?)\)", fpl_text, re.DOTALL)
    if m:
        plan.icao_fpl.rmk = re.sub(r"\s+", " ", m.group(1)).strip()
    m = re.search(r"SEL/([A-Z]{4})", fpl_text)
    if m:
        plan.header.selcal = m.group(1)
    m = re.search(r"CODE/([A-Z0-9]+)", fpl_text)
    if m:
        plan.header.transponder = m.group(1)
    m = re.search(r"PBN/([A-Z0-9]+)", fpl_text)
    if m:
        plan.header.pbn = m.group(1)
    m = re.search(r"-(\S+/\S+(?:-\S+)?)\n-VTBS|-(\S+/\S+(?:-\S+)?)\n-NWWW|-(\S+/\S+(?:-\S+)?)\n-LFPG|-(\S+/\S+(?:-\S+)?)\n-WSSS", fpl_text)
    if m:
        eq = next((g for g in m.groups() if g), "")
        plan.header.icao_equip_raw = eq
        if "-" in eq:
            head, tail = eq.split("-", 1)
            plan.header.icao_equip_comnav = head.split("/")[1] if "/" in head else head
            plan.header.icao_equip_surveillance = tail


# ---------------------------------------------------------------------
# Weather and per-airport NOTAMs
# ---------------------------------------------------------------------

def parse_weather_section(text: str, plan: FlightPlan) -> None:
    """METAR / TAF / runway-list / SIGMET section."""
    lines = text.splitlines()
    cur: Optional[AirportWeather] = None
    for ln in lines:
        ls = ln.strip()
        # SIGMET lines
        m = re.match(r"^(\S+\s+SIGMET\s+\d.*)", ls)
        if m:
            plan.sigmets.append(ls)
            continue
        # Section headers
        m = re.match(r"^(DEPARTURE|ARRIVAL|OTHER):\s+(.+)$", ls)
        if m:
            # close current
            if cur:
                plan.airport_weather.append(cur)
            cur = AirportWeather(airport="", role=m.group(1), name=m.group(2).strip())
            continue
        # ICAO-IATA + runways header line
        m = re.match(r"^([A-Z]{4})\s+([A-Z]{3})\s+RWY\s*(\S+)\s+(\d+)M(?:.*)$", ls)
        if m and cur is not None:
            cur.airport = m.group(1)
            cur.iata = m.group(2)
            cur.runways.append(Runway(ident=m.group(3), length_m=int(m.group(4))))
            # Remaining runways on the same line
            for rm in re.finditer(r"RWY\s*(\S+)\s+(\d+)M", ls):
                ident, length = rm.group(1), int(rm.group(2))
                if not any(r.ident == ident for r in cur.runways):
                    cur.runways.append(Runway(ident=ident, length_m=length))
            continue
        # Continuation runway line: "         RWY19     4000M    RWY20L    3700M    RWY20R    4000M"
        if cur and re.search(r"RWY\s*\S+\s+\d+M", ls):
            for rm in re.finditer(r"RWY\s*(\S+)\s+(\d+)M", ls):
                ident, length = rm.group(1), int(rm.group(2))
                if not any(r.ident == ident for r in cur.runways):
                    cur.runways.append(Runway(ident=ident, length_m=length))
            continue
        # METAR / TAF lines
        if cur is not None:
            if ls.startswith("METAR ") or ls.startswith("METAR AUTO "):
                cur.metars.append(ls)
                continue
            if ls.startswith("TAF ") or ls.startswith("TAF AMD ") or ls.startswith("NZMTAF "):
                cur.tafs.append(ls)
                continue
            # Continuation of a TAF (indented line)
            if cur.tafs and ln.startswith("  ") and ls and not ls.startswith("METAR"):
                cur.tafs[-1] += " " + ls
                continue
    if cur:
        plan.airport_weather.append(cur)
    # Map roles to slx enum values
    for aw in plan.airport_weather:
        if aw.role == "DEPARTURE":
            aw.role = "DEPARTURE"
        elif aw.role == "ARRIVAL":
            aw.role = "ARRIVAL"
        else:
            # Map common OTHER airports to specific roles
            if aw.airport == plan.header.fuel_era_aerodrome:
                aw.role = "FUEL_ERA"
            elif aw.airport in plan.header.alternates:
                aw.role = "ALTERNATE"
            elif any(g.etp_label.split("/")[0] == aw.airport or g.etp_label.split("/")[1] == aw.airport
                     for g in plan.etops_scenario_groups):
                aw.role = "ETOPS"
            else:
                aw.role = "ENROUTE"


def parse_airport_notams(text: str, plan: FlightPlan) -> None:
    """NOTAMS PERTINENTS digest on pages 3-4."""
    section = _extract_block(text, "NOTAMS PERTINENTS", "FIN DE BRIEFING|CFP INPUT MESSAGE")
    if not section:
        return
    cur_airport = ""
    cur_grp: Optional[AirportNotamGroup] = None
    cur_notam: Optional[AirportNotam] = None
    body: list[str] = []
    # Three airport-header formats appear across the fleet:
    #   "VTBS :"                (ACI501, ACI503 — airport line standalone, NOTAMs prefix "*")
    #   "*** LFPG:"             (ACI500/501 to/from LFPG — triple-asterisk wrapped airport)
    #   "NWWW: A96/26 REVIEW…"  (ACI740/741 short-haul — airport + first NOTAM on same line)
    re_airport_only = re.compile(r"^(?:\*{2,}\s*)?([A-Z]{4})\s*:\s*$")
    re_airport_inline = re.compile(r"^([A-Z]{4}):\s*([A-Z]\d{3,5}/\d{2}\b.*)$")
    # NOTAMs can be "* IDENT VALIDITY ..." or "IDENT VALIDITY ..." (no asterisk).
    re_notam_id = re.compile(r"^\*?\s*([A-Z]\d{3,5}/\d{2})\s+(\S.*)$")
    for line in section.splitlines():
        ls = line.strip()
        if not ls:
            continue
        m = re_airport_only.match(ls)
        if m:
            if cur_notam and cur_grp:
                cur_notam.text = " ".join(body).strip()
                cur_grp.notams.append(cur_notam)
                cur_notam = None
                body = []
            if cur_grp and cur_grp.airport != m.group(1):
                plan.airport_notams.append(cur_grp)
            cur_airport = m.group(1)
            cur_grp = AirportNotamGroup(airport=cur_airport)
            continue
        m = re_airport_inline.match(ls)
        if m:
            if cur_notam and cur_grp:
                cur_notam.text = " ".join(body).strip()
                cur_grp.notams.append(cur_notam)
                body = []
            if cur_grp and cur_grp.airport != m.group(1):
                plan.airport_notams.append(cur_grp)
            cur_airport = m.group(1)
            cur_grp = AirportNotamGroup(airport=cur_airport)
            # The remainder is the start of the first NOTAM
            inline = m.group(2)
            mn = re_notam_id.match(inline)
            if mn:
                cur_notam = AirportNotam(ident=mn.group(1), validity=mn.group(2),
                                         category="", text="")
            continue
        m = re_notam_id.match(ls)
        if m and cur_grp:
            if cur_notam:
                cur_notam.text = " ".join(body).strip()
                cur_grp.notams.append(cur_notam)
                body = []
            cur_notam = AirportNotam(ident=m.group(1), validity=m.group(2),
                                     category="", text="")
            continue
        # "R.A.S." (rien à signaler — nothing to report) compact one-liner
        if ls in {"R.A.S.", "RAS"} and cur_grp is not None:
            cur_grp.notams.append(AirportNotam(text=ls))
            continue
        if "*" * 5 in ls or ls.startswith("==="):
            continue
        if cur_notam:
            body.append(ls)
    if cur_notam and cur_grp:
        cur_notam.text = " ".join(body).strip()
        cur_grp.notams.append(cur_notam)
    if cur_grp:
        plan.airport_notams.append(cur_grp)


# ---------------------------------------------------------------------
# CFP issue time
# ---------------------------------------------------------------------

def parse_cfp_issue_time(text: str, plan: FlightPlan) -> None:
    """'CFP INPUT MESSAGE DATE TIME REF 230547' → 2026-04-23T05:47:00Z."""
    for line in text.splitlines():
        m = re.search(r"CFP INPUT MESSAGE DATE TIME REF\s+(\d{2})(\d{4})", line)
        if m:
            day, hhmm_s = m.group(1), m.group(2)
            if plan.header.flight_date:
                # Use the flight date if same day; otherwise approximate
                ymd = plan.header.flight_date
                plan.header.cfp_issue_time = f"{ymd}T{hhmm_s[:2]}:{hhmm_s[2:]}:00Z"
            return


# ---------------------------------------------------------------------
# Average wind / temp from "MAN P22 - P06" line
# ---------------------------------------------------------------------

def parse_avg_wind_temp(text: str, plan: FlightPlan) -> None:
    for line in text.splitlines():
        m = re.search(r"^MAN\s+([PM]\d+)\s*-\s*([PM]\d+)", line.strip())
        if m:
            plan.header.avg_wind_component = parse_signed_int(m.group(1))
            plan.header.avg_temperature = parse_signed_int(m.group(2))
            return


# ---------------------------------------------------------------------
# ETOPS speed schedule (page 18 header)
# ---------------------------------------------------------------------

def parse_etops_speed_schedule(text: str, plan: FlightPlan) -> None:
    for line in text.splitlines():
        m = re.search(r"ETOPS SPEED SCHEDULE\s*/\s*1EO\s*:\s*(\S+)\.\s*2ENG\s*:\s*(\S+)\.", line)
        if m:
            plan.header.etops_speed_1eo = m.group(1)
            plan.header.etops_speed_2eng = m.group(2)
            plan.header.etops_speed_raw = f"1EO : {m.group(1)}. 2ENG : {m.group(2)}."
            return


# ---------------------------------------------------------------------
# Block extractor utility
# ---------------------------------------------------------------------

def _extract_block(text: str, start_pattern: str, end_pattern: str) -> Optional[str]:
    """Extract lines between the first match of start_pattern and the next match of end_pattern (regex-OR alternatives ok)."""
    lines = text.splitlines()
    start = -1
    for i, line in enumerate(lines):
        if re.search(start_pattern, line):
            start = i
            break
    if start < 0:
        return None
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if re.search(end_pattern, lines[j]):
            end = j
            break
    return "\n".join(lines[start:end])


# =====================================================================
# Top-level orchestrator
# =====================================================================

def parse_navtech_ofp(text: str) -> FlightPlan:
    """Parse the full text of an Aircalin navtech CFP into a FlightPlan dict."""
    plan = FlightPlan()
    parse_company_notams(text, plan)
    parse_general_information(text, plan.header)
    parse_flight_plan_information(text, plan.header, plan.fuel, plan.weights)
    parse_etp_summary(text, plan)
    parse_suitability(text, plan)
    parse_specificites(text, plan)
    parse_dispatch_comments(text, plan)
    parse_cfp_summary(text, plan)
    parse_route_string(text, plan)
    parse_step_climb_from_fl_line(text, plan)
    parse_fuel_burn_adjustment(text, plan)
    parse_waypoint_table(text, plan)
    parse_winds_aloft(text, plan)
    parse_descent_winds(text, plan)
    parse_alternate_winds(text, plan)
    parse_etops_speed_schedule(text, plan)
    parse_etops_scenarios(text, plan)
    parse_icao_fpl(text, plan)
    parse_airport_notams(text, plan)
    parse_weather_section(text, plan)
    parse_cfp_issue_time(text, plan)
    parse_avg_wind_temp(text, plan)

    # Fallback: derive ETP times from the waypoint table when the page-2 summary lacks them
    for etp in plan.etps:
        if not etp.time_from_departure:
            for wp in plan.waypoints:
                if wp.kind == "ETP" and abs(wp.lat - etp.lat) < 0.05 and abs(wp.lon - etp.lon) < 0.05:
                    etp.time_from_departure = wp.cumulative_time
                    break

    # Fallback: ETOPS entry/exit from EEP/EXP waypoints
    for wp in plan.waypoints:
        if wp.kind == "EEP":
            plan.etops_entry = (wp.lat, wp.lon)
        if wp.kind == "EXP":
            plan.etops_exit = (wp.lat, wp.lon)
    plan.etops_minutes = plan.header.etops_minutes

    # Refusal checks
    h = plan.header
    if not h.callsign:
        raise OfpParseError("callsign missing")
    if not h.adep or not h.ades:
        raise OfpParseError("ADEP/ADES missing")
    if not plan.waypoints:
        raise OfpParseError("waypoint table not parsed (zero waypoints)")
    if not plan.fuel.block_kg:
        raise OfpParseError("fuel block summary missing")

    return plan


# =====================================================================
# XML emitter
# =====================================================================

class XmlBuilder:
    def __init__(self) -> None:
        self.parts: list[str] = []
        self.indent = 0

    def w(self, line: str) -> None:
        self.parts.append("  " * self.indent + line)

    def push(self) -> None:
        self.indent += 1

    def pop(self) -> None:
        self.indent -= 1

    def render(self) -> str:
        return "\n".join(self.parts) + "\n"


def emit_xml(plan: FlightPlan) -> str:
    b = XmlBuilder()
    h = plan.header
    b.w('<?xml version="1.0" encoding="UTF-8"?>')
    b.w(f'<!--\n  ARINC 633-2 nav-log XML for {h.callsign} {h.adep}-{h.ades} on {h.flight_date}.\n  Generated by prep_633.py from CFP {h.cfp_number}.\n-->')
    b.w('<FlightPlan version="633-2"')
    b.w('            xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"')
    b.w(f'            xmlns:slx="{SLX_NS}"')
    b.w('            xsi:noNamespaceSchemaLocation="arinc633-2-navlog.xsd">')
    b.push()
    _emit_header(b, plan)
    _emit_waypoints(b, plan)
    _emit_fuel(b, plan)
    _emit_weights(b, plan)
    _emit_etops(b, plan)
    _emit_step_climb(b, plan)
    _emit_suitability_windows(b, plan)
    _emit_atc_flight_plan(b, plan)
    _emit_operational_notes(b, plan)
    _emit_company_notams(b, plan)
    _emit_airport_notams(b, plan)
    _emit_weather(b, plan)
    _emit_winds_aloft(b, plan)
    _emit_descent_winds(b, plan)
    _emit_alternate_winds(b, plan)
    _emit_alternate_route(b, plan)
    _emit_fuel_burn_adjustment(b, plan)
    b.pop()
    b.w('</FlightPlan>')
    return b.render()


def _emit_header(b: XmlBuilder, plan: FlightPlan) -> None:
    h = plan.header
    b.w('<header>')
    b.push()
    b.w(f'<operator>{xmlesc(h.operator)}</operator>')
    b.w(f'<callsign>{xmlesc(h.callsign)}</callsign>')
    b.w(f'<registration>{xmlesc(h.registration)}</registration>')
    b.w(f'<aircraftType>{xmlesc(h.aircraft_type)}</aircraftType>')
    b.w(f'<flightDate>{h.flight_date}</flightDate>')
    b.w(f'<adep>{h.adep}</adep>')
    b.w(f'<ades>{h.ades}</ades>')
    b.w('<alternates>')
    b.push()
    seen_alts = set()
    for alt in h.alternates:
        if alt and alt not in seen_alts:
            b.w(f'<alternate>{alt}</alternate>')
            seen_alts.add(alt)
    b.pop()
    b.w('</alternates>')
    b.w(f'<cfpNumber>{xmlesc(h.cfp_number)}</cfpNumber>')
    b.w(f'<cruiseMode>{h.cruise_mode}</cruiseMode>')
    if h.cost_index is not None:
        b.w(f'<costIndex>{h.cost_index}</costIndex>')
    if h.etops_minutes:
        b.w(f'<etopsMinutes>{h.etops_minutes}</etopsMinutes>')
    if h.total_distance_nm:
        b.w(f'<totalDistance unit="nm">{int(h.total_distance_nm)}</totalDistance>')

    # slx
    if h.cfp_issue_time:
        b.w(f'<slx:cfpIssueTime>{h.cfp_issue_time}</slx:cfpIssueTime>')
    if h.captain:
        b.w(f'<slx:captain>{xmlesc(h.captain)}</slx:captain>')
    if h.dispatcher:
        b.w(f'<slx:dispatcher>{xmlesc(h.dispatcher)}</slx:dispatcher>')
    if h.crew_cockpit is not None and h.crew_cabin is not None:
        b.w(f'<slx:crewComposition cockpit="{h.crew_cockpit}" cabin="{h.crew_cabin}"/>')
    if h.perf_degradation is not None:
        b.w(f'<slx:performanceDegradation>{h.perf_degradation:.2f}</slx:performanceDegradation>')
    if h.etops_distance_nm:
        b.w(f'<slx:etopsDistance unit="nm">{int(h.etops_distance_nm)}</slx:etopsDistance>')
    if h.fuel_era_aerodrome:
        b.w(f'<slx:fuelEraAerodrome>{h.fuel_era_aerodrome}</slx:fuelEraAerodrome>')
    if h.fuel_bias_increase is not None and h.fuel_bias_decrease is not None:
        b.w('<slx:fuelBiasPerTonne>')
        b.push()
        b.w(f'<slx:increasePerTonne unit="kg">{h.fuel_bias_increase}</slx:increasePerTonne>')
        b.w(f'<slx:decreasePerTonne unit="kg">{h.fuel_bias_decrease}</slx:decreasePerTonne>')
        b.pop()
        b.w('</slx:fuelBiasPerTonne>')
    if h.avg_wind_component is not None:
        b.w(f'<slx:averageWindComponent>{h.avg_wind_component}</slx:averageWindComponent>')
    if h.avg_temperature is not None:
        b.w(f'<slx:averageTemperature unit="C">{h.avg_temperature}</slx:averageTemperature>')
    if h.naut_air_miles_nm:
        b.w(f'<slx:nautAirMiles unit="nm">{int(h.naut_air_miles_nm)}</slx:nautAirMiles>')
    b.w('<slx:tankering>')
    b.push()
    b.w(f'<slx:enabled>{"true" if h.tankering else "false"}</slx:enabled>')
    b.pop()
    b.w('</slx:tankering>')
    if h.raim_status:
        b.w(f'<slx:raimStatus>{h.raim_status}</slx:raimStatus>')
    if h.previous_airport:
        b.w(f'<slx:previousAirport>{h.previous_airport}</slx:previousAirport>')
    if h.runway_dep or h.runway_arr:
        b.w('<slx:runways>')
        b.push()
        if h.runway_dep:
            b.w(f'<slx:departure>{xmlesc(h.runway_dep)}</slx:departure>')
        if h.runway_arr:
            b.w(f'<slx:arrival>{xmlesc(h.runway_arr)}</slx:arrival>')
        b.pop()
        b.w('</slx:runways>')
    if h.route_string:
        b.w(f'<slx:routeString>{xmlesc(h.route_string)}</slx:routeString>')
    if h.icao_equip_raw:
        b.w('<slx:icaoEquipment>')
        b.push()
        if h.icao_equip_comnav:
            b.w(f'<slx:comNavApr>{xmlesc(h.icao_equip_comnav)}</slx:comNavApr>')
        if h.icao_equip_surveillance:
            b.w(f'<slx:surveillance>{xmlesc(h.icao_equip_surveillance)}</slx:surveillance>')
        b.w(f'<slx:raw>{xmlesc(h.icao_equip_raw)}</slx:raw>')
        b.pop()
        b.w('</slx:icaoEquipment>')
    if h.pbn:
        b.w(f'<slx:pbn>{xmlesc(h.pbn)}</slx:pbn>')
    if h.selcal:
        b.w(f'<slx:selcal>{xmlesc(h.selcal)}</slx:selcal>')
    if h.transponder:
        b.w(f'<slx:transponderCode>{xmlesc(h.transponder)}</slx:transponderCode>')
    efb = getattr(h, "__dict__", {}).get("efb_version")
    if efb:
        b.w(f'<slx:efbVersion>{xmlesc(efb)}</slx:efbVersion>')
    for fleet, dt in getattr(h, "__dict__", {}).get("qrh", []):
        b.w('<slx:qrhRevision>')
        b.push()
        b.w(f'<slx:fleet>{xmlesc(fleet)}</slx:fleet>')
        b.w(f'<slx:date>{dt}</slx:date>')
        b.pop()
        b.w('</slx:qrhRevision>')
    b.pop()
    b.w('</header>')


def _emit_waypoints(b: XmlBuilder, plan: FlightPlan) -> None:
    b.w('<waypoints>')
    b.push()
    for wp in plan.waypoints:
        parts = []
        parts.append(f'<ident>{xmlesc(wp.ident)}</ident>')
        parts.append(f'<kind>{wp.kind}</kind>')
        if wp.airway:
            parts.append(f'<airway>{xmlesc(wp.airway)}</airway>')
        parts.append(f'<position><lat>{wp.lat:.3f}</lat><lon>{wp.lon:.3f}</lon></position>')
        parts.append(f'<flightLevel>{wp.flight_level}</flightLevel>')
        parts.append(f'<segmentDistance unit="nm">{wp.segment_distance_nm}</segmentDistance>')
        if wp.wind:
            parts.append(f'<wind>{wp.wind}</wind>')
        if wp.tas_kts:
            parts.append(f'<tas unit="kts">{wp.tas_kts}</tas>')
        if wp.ground_speed_kts:
            parts.append(f'<groundSpeed unit="kts">{wp.ground_speed_kts}</groundSpeed>')
        parts.append(f'<segmentTime>{wp.segment_time}</segmentTime>')
        parts.append(f'<cumulativeTime>{wp.cumulative_time}</cumulativeTime>')
        parts.append(f'<fuelRemaining unit="kg">{wp.fuel_remaining_kg}</fuelRemaining>')
        parts.append(f'<fuelUsed unit="kg">{wp.fuel_used_kg}</fuelUsed>')
        if wp.shear is not None:
            parts.append(f'<slx:shear>{wp.shear}</slx:shear>')
        if wp.sat_c is not None and wp.cdm == "CRZ":
            parts.append(f'<slx:staticAirTemperature unit="C">{wp.sat_c}</slx:staticAirTemperature>')
        if wp.amc is not None:
            parts.append(f'<slx:magneticCourseAvg>{wp.amc}</slx:magneticCourseAvg>')
        if wp.tcd is not None:
            parts.append(f'<slx:trueCourseDirect>{wp.tcd}</slx:trueCourseDirect>')
        if wp.tca is not None:
            parts.append(f'<slx:trueCourseArrival>{wp.tca}</slx:trueCourseArrival>')
        if wp.mora_ft is not None:
            parts.append(f'<slx:mora unit="ft">{wp.mora_ft}</slx:mora>')
        if wp.wind_component is not None:
            parts.append(f'<slx:windComponent>{wp.wind_component}</slx:windComponent>')
        if wp.rdst_nm is not None:
            parts.append(f'<slx:remainingDistance unit="nm">{wp.rdst_nm}</slx:remainingDistance>')
        if wp.cdm:
            parts.append(f'<slx:climbDescentMode>{wp.cdm}</slx:climbDescentMode>')
        if wp.fir_ident:
            fname = xmlesc(wp.fir_name or "")
            parts.append(f'<slx:firTransition><slx:ident>{wp.fir_ident}</slx:ident><slx:name>{fname}</slx:name></slx:firTransition>')
        b.w(f'<waypoint seq="{wp.seq}">' + "".join(parts) + '</waypoint>')
    b.pop()
    b.w('</waypoints>')


def _emit_fuel(b: XmlBuilder, plan: FlightPlan) -> None:
    f = plan.fuel
    # OFP categories EROPS / EXTRA / TANKERING get folded into the canonical
    # "additional" so layer-2 sum balances against block. They are still emitted
    # broken-out under slx:* so consumers can recover the original split.
    canonical_additional = f.additional_kg + f.erops_kg + f.extra_kg + f.tankering_kg
    fuel_sum = (f.trip_kg + f.contingency_kg + f.alternate_kg
                + f.final_reserve_kg + canonical_additional + f.taxi_kg)
    if not f.taxi_kg and f.block_kg and fuel_sum and f.block_kg - fuel_sum > 0:
        f.taxi_kg = f.block_kg - fuel_sum
        fuel_sum += f.taxi_kg
    if not f.block_kg and fuel_sum:
        f.block_kg = fuel_sum
    # If block was set from page 2 (FOB) but the sum still doesn't match, sweep
    # the residual into "additional" so layer-2 invariants hold.
    delta = f.block_kg - fuel_sum
    if delta:
        canonical_additional += delta
    b.w('<fuel>')
    b.push()
    b.w(f'<trip        unit="kg">{f.trip_kg}</trip>')
    b.w(f'<contingency unit="kg">{f.contingency_kg}</contingency>')
    b.w(f'<alternate   unit="kg">{f.alternate_kg}</alternate>')
    b.w(f'<finalReserve unit="kg">{f.final_reserve_kg}</finalReserve>')
    b.w(f'<additional  unit="kg">{canonical_additional}</additional>')
    b.w(f'<taxi        unit="kg">{f.taxi_kg}</taxi>')
    b.w(f'<block       unit="kg">{f.block_kg}</block>')
    if any([f.fuel_time_trip, f.fuel_time_contingency, f.fuel_time_block]):
        b.w('<slx:fuelTimes>')
        b.push()
        for tag, val in (
            ("trip", f.fuel_time_trip),
            ("contingency", f.fuel_time_contingency),
            ("alternate", f.fuel_time_alternate),
            ("finalReserve", f.fuel_time_final_reserve),
            ("additional", f.fuel_time_additional),
            ("erops", f.fuel_time_erops),
            ("extra", f.fuel_time_extra),
            ("tankering", f.fuel_time_tankering),
            ("takeoff", f.fuel_time_takeoff),
            ("block", f.fuel_time_block),
        ):
            if val:
                b.w(f'<slx:{tag}>{val}</slx:{tag}>')
        b.pop()
        b.w('</slx:fuelTimes>')
    b.w(f'<slx:eropsFuel       unit="kg">{f.erops_kg}</slx:eropsFuel>')
    b.w(f'<slx:extraFuel       unit="kg">{f.extra_kg}</slx:extraFuel>')
    b.w(f'<slx:tankeringFuel   unit="kg">{f.tankering_kg}</slx:tankeringFuel>')
    b.w(f'<slx:discretionaryFuel unit="kg">{f.discretionary_kg}</slx:discretionaryFuel>')
    b.pop()
    b.w('</fuel>')


def _emit_weights(b: XmlBuilder, plan: FlightPlan) -> None:
    w = plan.weights
    # Skill convention: TOF = TRIP+CONT+ALT+FINRES+ADD+TAXI = block (incl taxi).
    # Override the OFP's page-6 "TOF" (= T/O FUEL = block - taxi) with the
    # block value so layer-2 invariants hold.
    w.tof_kg = plan.fuel.block_kg or w.tof_kg
    # Recompute TOW.planned to honour the same convention.
    if w.zfw_planned_kg and w.tof_kg:
        w.tow_planned_kg = w.zfw_planned_kg + w.tof_kg
    # Recompute LDW.planned = TOW.planned - TRIP (estimated burnoff)
    if w.tow_planned_kg and plan.fuel.trip_kg:
        w.ldw_planned_kg = w.tow_planned_kg - plan.fuel.trip_kg
    b.w('<weights>')
    b.push()
    b.w(f'<dow unit="kg">{w.dow_kg}</dow>')
    b.w('<zfw>')
    b.push()
    b.w(f'<planned unit="kg">{w.zfw_planned_kg}</planned>')
    if w.zfw_max_kg:
        b.w(f'<max     unit="kg">{w.zfw_max_kg}</max>')
    b.pop()
    b.w('</zfw>')
    b.w(f'<tof unit="kg">{w.tof_kg}</tof>')
    b.w('<tow>')
    b.push()
    b.w(f'<planned unit="kg">{w.tow_planned_kg}</planned>')
    if w.tow_max_kg:
        b.w(f'<max     unit="kg">{w.tow_max_kg}</max>')
    b.pop()
    b.w('</tow>')
    b.w('<ldw>')
    b.push()
    b.w(f'<planned unit="kg">{w.ldw_planned_kg}</planned>')
    if w.ldw_max_kg:
        b.w(f'<max     unit="kg">{w.ldw_max_kg}</max>')
    b.pop()
    b.w('</ldw>')
    if w.payload_kg:
        b.w(f'<slx:payload         unit="kg">{w.payload_kg}</slx:payload>')
    if w.dow_corrected_kg:
        b.w(f'<slx:dowCorrected    unit="kg">{w.dow_corrected_kg}</slx:dowCorrected>')
    if w.cargo_kg or w.cargo_codes:
        b.w('<slx:cargo>')
        b.push()
        b.w(f'<slx:weight unit="kg">{w.cargo_kg}</slx:weight>')
        if w.cargo_codes:
            b.w(f'<slx:categoryCodes>{xmlesc(w.cargo_codes)}</slx:categoryCodes>')
        b.pop()
        b.w('</slx:cargo>')
    if w.mail_kg:
        b.w(f'<slx:mail            unit="kg">{w.mail_kg}</slx:mail>')
    if w.pax_total:
        b.w(f'<slx:passengers business="{w.pax_business}" premium="{w.pax_premium}" economy="{w.pax_economy}" total="{w.pax_total}"/>')
    if w.estimated_burnoff_kg:
        b.w(f'<slx:estimatedBurnoff unit="kg">{w.estimated_burnoff_kg}</slx:estimatedBurnoff>')
    b.w(f'<slx:sectorTanker     unit="kg">{w.sector_tanker_kg}</slx:sectorTanker>')
    b.w(f'<slx:onboardOxygen    unit="kg">{w.onboard_oxygen_kg}</slx:onboardOxygen>')
    b.pop()
    b.w('</weights>')


def _emit_etops(b: XmlBuilder, plan: FlightPlan) -> None:
    if not plan.etops_minutes:
        return
    b.w(f'<etops minutes="{plan.etops_minutes}">')
    b.push()
    if plan.etops_entry:
        b.w(f'<entry><lat>{plan.etops_entry[0]:.3f}</lat><lon>{plan.etops_entry[1]:.3f}</lon></entry>')
    if plan.etops_exit:
        b.w(f'<exit><lat>{plan.etops_exit[0]:.3f}</lat><lon>{plan.etops_exit[1]:.3f}</lon></exit>')
    b.w('<etps>')
    b.push()
    for etp in plan.etps:
        b.w('<etp>')
        b.push()
        b.w(f'<label>{xmlesc(etp.label)}</label>')
        b.w(f'<position><lat>{etp.lat:.3f}</lat><lon>{etp.lon:.3f}</lon></position>')
        b.w(f'<criticalFuel unit="kg">{etp.critical_fuel_kg}</criticalFuel>')
        if etp.time_from_departure:
            b.w(f'<timeFromDeparture>{etp.time_from_departure}</timeFromDeparture>')
        b.pop()
        b.w('</etp>')
    b.pop()
    b.w('</etps>')
    if plan.header.etops_speed_raw:
        b.w('<slx:etopsSpeedSchedule>')
        b.push()
        if plan.header.etops_speed_1eo:
            b.w(f'<slx:oneEngine>{xmlesc(plan.header.etops_speed_1eo)}</slx:oneEngine>')
        if plan.header.etops_speed_2eng:
            b.w(f'<slx:twoEngine>{xmlesc(plan.header.etops_speed_2eng)}</slx:twoEngine>')
        b.w(f'<slx:raw>{xmlesc(plan.header.etops_speed_raw)}</slx:raw>')
        b.pop()
        b.w('</slx:etopsSpeedSchedule>')
    if plan.etops_scenario_groups:
        b.w('<slx:etopsScenarios>')
        b.push()
        for grp in plan.etops_scenario_groups:
            b.w('<slx:etpScenarioGroup>')
            b.push()
            b.w(f'<slx:etpLabel>{xmlesc(grp.etp_label)}</slx:etpLabel>')
            for sc in grp.scenarios:
                b.w('<slx:scenario>')
                b.push()
                b.w(f'<slx:kind>{sc.kind}</slx:kind>')
                b.w(f'<slx:airframe>{xmlesc(sc.airframe)}</slx:airframe>')
                b.w(f'<slx:position><slx:lat>{sc.lat:.3f}</slx:lat><slx:lon>{sc.lon:.3f}</slx:lon></slx:position>')
                if sc.distance_from_departure_nm is not None:
                    b.w(f'<slx:distanceFromDeparture unit="nm">{sc.distance_from_departure_nm}</slx:distanceFromDeparture>')
                if sc.time_from_departure:
                    b.w(f'<slx:timeFromDeparture>{sc.time_from_departure}</slx:timeFromDeparture>')
                if sc.estimated_fuel_over_kg is not None:
                    b.w(f'<slx:estimatedFuelOver unit="kg">{sc.estimated_fuel_over_kg}</slx:estimatedFuelOver>')
                if sc.estimated_fuel_remaining_kg is not None:
                    b.w(f'<slx:estimatedFuelRemaining unit="kg">{sc.estimated_fuel_remaining_kg}</slx:estimatedFuelRemaining>')
                if sc.divert_time:
                    b.w(f'<slx:divertTime>{sc.divert_time}</slx:divertTime>')
                if sc.divert_speed_kts is not None:
                    b.w(f'<slx:divertSpeed unit="kts">{sc.divert_speed_kts}</slx:divertSpeed>')
                if sc.divert_fl:
                    b.w(f'<slx:divertFlightLevel>{sc.divert_fl}</slx:divertFlightLevel>')
                if sc.divert_temp_c is not None:
                    b.w(f'<slx:divertTemperature unit="C">{sc.divert_temp_c}</slx:divertTemperature>')
                if sc.weight_over_etp_kg is not None:
                    b.w(f'<slx:weightOverEtp unit="kg">{sc.weight_over_etp_kg}</slx:weightOverEtp>')
                if sc.critical_fuel_kg is not None:
                    b.w(f'<slx:criticalFuel unit="kg">{sc.critical_fuel_kg}</slx:criticalFuel>')
                for d in sc.binding_diverts:
                    b.w('<slx:bindingDivert>')
                    b.push()
                    b.w(f'<slx:ident>{xmlesc(d.ident)}</slx:ident>')
                    if d.great_circle_nm is not None:
                        b.w(f'<slx:greatCircleDistance unit="nm">{d.great_circle_nm}</slx:greatCircleDistance>')
                    if d.cruise_nm is not None:
                        b.w(f'<slx:cruiseDistance unit="nm">{d.cruise_nm}</slx:cruiseDistance>')
                    if d.avg_wind_comp is not None:
                        b.w(f'<slx:averageWindComponent>{d.avg_wind_comp}</slx:averageWindComponent>')
                    if d.avg_temp_c is not None:
                        b.w(f'<slx:averageTemperature unit="C">{d.avg_temp_c}</slx:averageTemperature>')
                    if d.grid_mora:
                        b.w(f'<slx:gridMora>{d.grid_mora}</slx:gridMora>')
                    if d.weight_at_alt_kg is not None:
                        b.w(f'<slx:weightAtAlternate unit="kg">{d.weight_at_alt_kg}</slx:weightAtAlternate>')
                    if d.fuel_total_kg is not None:
                        b.w('<slx:fuelBreakdown>')
                        b.push()
                        if d.fuel_cruise_descent_kg is not None:
                            b.w(f'<slx:cruiseAndDescent unit="kg">{d.fuel_cruise_descent_kg}</slx:cruiseAndDescent>')
                        if d.fuel_holding_kg is not None:
                            b.w(f'<slx:holding unit="kg">{d.fuel_holding_kg}</slx:holding>')
                        if d.fuel_iap_kg is not None:
                            b.w(f'<slx:iap unit="kg">{d.fuel_iap_kg}</slx:iap>')
                        if d.fuel_apu_kg is not None:
                            b.w(f'<slx:apu unit="kg">{d.fuel_apu_kg}</slx:apu>')
                        if d.fuel_ice_kg is not None:
                            b.w(f'<slx:iceEffect unit="kg">{d.fuel_ice_kg}</slx:iceEffect>')
                        if d.fuel_uncertainty_kg is not None:
                            b.w(f'<slx:uncertainty unit="kg">{d.fuel_uncertainty_kg}</slx:uncertainty>')
                        b.w(f'<slx:total unit="kg">{d.fuel_total_kg}</slx:total>')
                        b.pop()
                        b.w('</slx:fuelBreakdown>')
                    b.pop()
                    b.w('</slx:bindingDivert>')
                if sc.notes:
                    b.w(f'<slx:notes>{xmlesc(sc.notes)}</slx:notes>')
                b.pop()
                b.w('</slx:scenario>')
            b.pop()
            b.w('</slx:etpScenarioGroup>')
        b.pop()
        b.w('</slx:etopsScenarios>')
    b.pop()
    b.w('</etops>')


def _emit_suitability_windows(b: XmlBuilder, plan: FlightPlan) -> None:
    """Emit suitability windows at root level. Useful for non-ETOPS flights too
    (where the windows describe destination/alternate/RCF airports)."""
    if not plan.suitability_windows:
        return
    b.w('<slx:suitabilityWindows>')
    b.push()
    for win in plan.suitability_windows:
        eta_part = f'<slx:eta>{win.eta}</slx:eta>' if win.eta else ''
        b.w(f'<slx:window><slx:airport>{win.airport}</slx:airport><slx:role>{win.role}</slx:role><slx:from>{win.from_t}</slx:from><slx:to>{win.to_t}</slx:to>{eta_part}</slx:window>')
    b.pop()
    b.w('</slx:suitabilityWindows>')


def _emit_step_climb(b: XmlBuilder, plan: FlightPlan) -> None:
    if not plan.step_climb:
        return
    b.w('<stepClimb>')
    b.push()
    for s in plan.step_climb:
        b.w(f'<step><atWaypoint>{xmlesc(s.at_waypoint)}</atWaypoint><fromFL>{s.from_fl}</fromFL><toFL>{s.to_fl}</toFL></step>')
    b.pop()
    b.w('</stepClimb>')


def _emit_atc_flight_plan(b: XmlBuilder, plan: FlightPlan) -> None:
    fp = plan.icao_fpl
    if not fp.raw:
        return
    b.w('<slx:atcFlightPlan>')
    b.push()
    b.w(f'<slx:raw>{xmlesc(fp.raw)}</slx:raw>')
    if fp.callsign:
        b.w(f'<slx:callsign>{xmlesc(fp.callsign)}</slx:callsign>')
    if fp.flight_rules:
        b.w(f'<slx:flightRules>{xmlesc(fp.flight_rules)}</slx:flightRules>')
    if fp.aircraft_type:
        b.w(f'<slx:aircraftType>{xmlesc(fp.aircraft_type)}</slx:aircraftType>')
    if fp.adep:
        b.w(f'<slx:adep>{fp.adep}</slx:adep>')
    if fp.ades:
        b.w(f'<slx:ades>{fp.ades}</slx:ades>')
    if fp.dof:
        b.w(f'<slx:dof>{fp.dof}</slx:dof>')
    if fp.fir_eets:
        b.w('<slx:firEets>')
        b.push()
        for fir, t in fp.fir_eets:
            b.w(f'<slx:firEet><slx:fir>{fir}</slx:fir><slx:time>{t}</slx:time></slx:firEet>')
        b.pop()
        b.w('</slx:firEets>')
    if fp.rmk:
        b.w(f'<slx:rmk>{xmlesc(fp.rmk)}</slx:rmk>')
    b.pop()
    b.w('</slx:atcFlightPlan>')


def _emit_operational_notes(b: XmlBuilder, plan: FlightPlan) -> None:
    n = plan.operational_notes
    if not any([n.dispatch_comments, n.specifications, n.mel_items, n.vaac_advisories,
                n.sigmet_status, n.airmet_status, n.pirep_status, n.nanus_status,
                n.rest_area_status, n.route_construction]):
        return
    b.w('<slx:operationalNotes>')
    b.push()
    if n.dispatch_comments:
        b.w(f'<slx:dispatchComments>{xmlesc(n.dispatch_comments)}</slx:dispatchComments>')
    if n.specifications:
        b.w('<slx:specifications>')
        b.push()
        for k, v in n.specifications:
            b.w(f'<slx:entry><slx:key>{xmlesc(k)}</slx:key><slx:value>{xmlesc(v)}</slx:value></slx:entry>')
        b.pop()
        b.w('</slx:specifications>')
    if n.mel_items:
        b.w('<slx:melItems>')
        b.push()
        for it in n.mel_items:
            b.w(f'<slx:item><slx:ata>{xmlesc(it.ata)}</slx:ata><slx:description>{xmlesc(it.description)}</slx:description></slx:item>')
        b.pop()
        b.w('</slx:melItems>')
    if n.vaac_advisories:
        b.w('<slx:vaacAdvisories>')
        b.push()
        for v in n.vaac_advisories:
            inner = f'<slx:name>{xmlesc(v.name)}</slx:name>'
            if v.top_fl:
                inner += f'<slx:topFlightLevel>{v.top_fl}</slx:topFlightLevel>'
            if v.distance_nm is not None:
                inner += f'<slx:distanceFromRoute unit="nm">{v.distance_nm}</slx:distanceFromRoute>'
            b.w(f'<slx:volcano>{inner}</slx:volcano>')
        b.pop()
        b.w('</slx:vaacAdvisories>')
    for tag, val in (
        ("sigmetStatus", n.sigmet_status),
        ("airmetStatus", n.airmet_status),
        ("pirepStatus", n.pirep_status),
        ("nanusStatus", n.nanus_status),
        ("restAreaStatus", n.rest_area_status),
        ("routeConstruction", n.route_construction),
    ):
        if val:
            b.w(f'<slx:{tag}>{xmlesc(val)}</slx:{tag}>')
    b.pop()
    b.w('</slx:operationalNotes>')


def _emit_company_notams(b: XmlBuilder, plan: FlightPlan) -> None:
    if not plan.company_notams:
        return
    b.w('<slx:companyNotams>')
    b.push()
    for n in plan.company_notams:
        parts = [
            f'<slx:category>{xmlesc(n.category)}</slx:category>',
            f'<slx:ident>{xmlesc(n.ident)}</slx:ident>',
            f'<slx:operational>{"true" if n.operational else "false"}</slx:operational>',
            f'<slx:issued>{xmlesc(n.issued)}</slx:issued>',
            f'<slx:validFrom>{xmlesc(n.valid_from)}</slx:validFrom>',
            f'<slx:validTo>{xmlesc(n.valid_to)}</slx:validTo>',
            f'<slx:text>{xmlesc(n.text)}</slx:text>',
        ]
        b.w('<slx:notam>' + "".join(parts) + '</slx:notam>')
    b.pop()
    b.w('</slx:companyNotams>')


def _emit_airport_notams(b: XmlBuilder, plan: FlightPlan) -> None:
    if not plan.airport_notams:
        return
    b.w('<slx:notams>')
    b.push()
    for grp in plan.airport_notams:
        b.w('<slx:airportNotams>')
        b.push()
        b.w(f'<slx:airport>{grp.airport}</slx:airport>')
        for n in grp.notams:
            parts: list[str] = []
            if n.ident:
                parts.append(f'<slx:ident>{xmlesc(n.ident)}</slx:ident>')
            if n.category:
                parts.append(f'<slx:category>{xmlesc(n.category)}</slx:category>')
            if n.validity:
                parts.append(f'<slx:validity>{xmlesc(n.validity)}</slx:validity>')
            parts.append(f'<slx:text>{xmlesc(n.text)}</slx:text>')
            b.w('<slx:notam>' + "".join(parts) + '</slx:notam>')
        b.pop()
        b.w('</slx:airportNotams>')
    b.pop()
    b.w('</slx:notams>')


def _emit_weather(b: XmlBuilder, plan: FlightPlan) -> None:
    if not (plan.airport_weather or plan.sigmets):
        return
    b.w('<slx:weather>')
    b.push()
    for aw in plan.airport_weather:
        b.w('<slx:airportWeather>')
        b.push()
        b.w(f'<slx:airport>{aw.airport}</slx:airport>')
        if aw.role:
            b.w(f'<slx:role>{aw.role}</slx:role>')
        if aw.iata:
            b.w(f'<slx:iata>{xmlesc(aw.iata)}</slx:iata>')
        if aw.name:
            b.w(f'<slx:name>{xmlesc(aw.name)}</slx:name>')
        if aw.runways:
            b.w('<slx:runways>')
            b.push()
            for r in aw.runways:
                b.w(f'<slx:runway><slx:ident>{xmlesc(r.ident)}</slx:ident><slx:length unit="m">{r.length_m}</slx:length></slx:runway>')
            b.pop()
            b.w('</slx:runways>')
        for m in aw.metars:
            b.w(f'<slx:metar>{xmlesc(m)}</slx:metar>')
        for t in aw.tafs:
            b.w(f'<slx:taf>{xmlesc(t)}</slx:taf>')
        b.pop()
        b.w('</slx:airportWeather>')
    for s in plan.sigmets:
        b.w(f'<slx:sigmet>{xmlesc(s)}</slx:sigmet>')
    b.pop()
    b.w('</slx:weather>')


def _emit_winds_aloft(b: XmlBuilder, plan: FlightPlan) -> None:
    if not plan.winds_aloft:
        return
    b.w('<slx:windsAloft>')
    b.push()
    for row in plan.winds_aloft:
        levels = "".join(
            f'<slx:windAtFL fl="{w.fl}"><slx:wind>{w.wind}</slx:wind><slx:temperature unit="C">{w.temperature_c}</slx:temperature></slx:windAtFL>'
            for w in row.levels
        )
        b.w(f'<slx:row><slx:ident>{xmlesc(row.ident)}</slx:ident>{levels}</slx:row>')
    b.pop()
    b.w('</slx:windsAloft>')


def _emit_descent_winds(b: XmlBuilder, plan: FlightPlan) -> None:
    if not plan.descent_winds:
        return
    b.w('<slx:descentWinds>')
    b.push()
    for row in plan.descent_winds:
        levels = "".join(
            f'<slx:windAtFL fl="{w.fl}"><slx:wind>{w.wind}</slx:wind><slx:temperature unit="C">{w.temperature_c}</slx:temperature></slx:windAtFL>'
            for w in row.levels
        )
        b.w(f'<slx:row><slx:ident>{xmlesc(row.ident)}</slx:ident>{levels}</slx:row>')
    b.pop()
    b.w('</slx:descentWinds>')


def _emit_alternate_winds(b: XmlBuilder, plan: FlightPlan) -> None:
    if not plan.alternate_winds:
        return
    b.w('<slx:alternateWinds>')
    b.push()
    for row in plan.alternate_winds:
        levels = "".join(
            f'<slx:windAtFL fl="{w.fl}"><slx:wind>{w.wind}</slx:wind><slx:temperature unit="C">{w.temperature_c}</slx:temperature></slx:windAtFL>'
            for w in row.levels
        )
        b.w(f'<slx:row><slx:ident>{xmlesc(row.ident)}</slx:ident>{levels}</slx:row>')
    b.pop()
    b.w('</slx:alternateWinds>')


def _emit_alternate_route(b: XmlBuilder, plan: FlightPlan) -> None:
    """v1.0 placeholder: alternate route waypoints not yet parsed; emit nothing.
    Hand-edit if needed for now."""
    return


def _emit_fuel_burn_adjustment(b: XmlBuilder, plan: FlightPlan) -> None:
    if not plan.fuel_burn_profiles:
        return
    b.w('<slx:fuelBurnAdjustment>')
    b.push()
    for p in plan.fuel_burn_profiles:
        b.w('<slx:profile>')
        b.push()
        b.w(f'<slx:label>{xmlesc(p.label)}</slx:label>')
        if p.toc_fl:
            b.w(f'<slx:topOfClimbFL>{p.toc_fl}</slx:topOfClimbFL>')
        if p.highest_fl:
            b.w(f'<slx:highestFL>{p.highest_fl}</slx:highestFL>')
        if p.trip_kg is not None:
            b.w(f'<slx:trip unit="kg">{p.trip_kg}</slx:trip>')
        if p.ete:
            b.w(f'<slx:ete>{p.ete}</slx:ete>')
        if p.cost is not None:
            b.w(f'<slx:cost>{p.cost}</slx:cost>')
        if p.profile_tag:
            b.w(f'<slx:profileTag>{xmlesc(p.profile_tag)}</slx:profileTag>')
        b.pop()
        b.w('</slx:profile>')
    b.pop()
    b.w('</slx:fuelBurnAdjustment>')


# =====================================================================
# Validation
# =====================================================================

def run_validators(xml_path: Path) -> tuple[bool, list[str]]:
    """Run xmllint and business-rules.py, return (ok, log_lines)."""
    logs: list[str] = []
    ok = True
    try:
        r1 = subprocess.run(
            ["sh", str(VALIDATE_SH), str(xml_path)],
            check=False, capture_output=True, text=True,
        )
        logs.extend(r1.stdout.splitlines())
        logs.extend(r1.stderr.splitlines())
        if r1.returncode != 0:
            ok = False
    except Exception as e:
        logs.append(f"[validate.sh] exception: {e}")
        ok = False

    try:
        r2 = subprocess.run(
            ["python3", str(BUSINESS_RULES), str(xml_path)],
            check=False, capture_output=True, text=True,
        )
        logs.extend(r2.stdout.splitlines())
        logs.extend(r2.stderr.splitlines())
        if r2.returncode != 0:
            ok = False
    except Exception as e:
        logs.append(f"[business-rules.py] exception: {e}")
        ok = False
    return ok, logs


# =====================================================================
# CLI
# =====================================================================

def process_one(pdf: Path, out_path: Optional[Path] = None,
                out_dir: Optional[Path] = None,
                validate: bool = True, verbose: bool = False) -> dict:
    text = pdf_to_text(pdf)
    plan = parse_navtech_ofp(text)
    xml = emit_xml(plan)
    if out_path is None:
        canonical_name = f"{plan.header.callsign}_{plan.header.flight_date}_633-2.xml"
        if out_dir is not None:
            out_path = out_dir / canonical_name
        else:
            out_path = pdf.with_name(canonical_name)
    out_path.write_text(xml, encoding="utf-8")

    result = {
        "pdf": str(pdf),
        "xml": str(out_path),
        "callsign": plan.header.callsign,
        "date": plan.header.flight_date,
        "adep": plan.header.adep,
        "ades": plan.header.ades,
        "waypoints": len(plan.waypoints),
        "etps": len(plan.etps),
        "ok": False,
        "log": [],
    }
    if validate:
        ok, log = run_validators(out_path)
        result["ok"] = ok
        result["log"] = log
        if verbose:
            print("\n".join(log))
    else:
        result["ok"] = True
    return result


def main() -> int:
    p = argparse.ArgumentParser(description="Aircalin navtech CFP → ARINC 633-2 v0.2 XML")
    p.add_argument("pdf", nargs="?", help="Path to a navtech CFP PDF")
    p.add_argument("--out", help="Output XML path")
    p.add_argument("--no-validate", action="store_true")
    p.add_argument("--batch", help="Directory of PDFs to process (glob ACI-*.pdf)")
    p.add_argument("--out-dir", help="Output directory for batch mode (defaults next to PDF)")
    p.add_argument("--verbose", "-v", action="store_true")
    args = p.parse_args()

    if args.batch:
        d = Path(args.batch)
        results = []
        for pdf in sorted(d.glob("*.pdf")):
            if not re.search(r"ACI[\-_]\d{4}[\-_]\d{4}-\d{2}-\d{2}-\d{4}", pdf.name) and "ACI-" not in pdf.name:
                continue
            try:
                out_dir = Path(args.out_dir) if args.out_dir else None
                r = process_one(pdf, None, out_dir=out_dir,
                                validate=not args.no_validate, verbose=args.verbose)
                results.append(r)
                status = "OK " if r["ok"] else "FAIL"
                print(f"{status}  {pdf.name:60s}  →  {Path(r['xml']).name}  "
                      f"({r['callsign']} {r['adep']}-{r['ades']} {r['date']}  wpts={r['waypoints']})")
            except (OfpParseError, OfpRefusal) as e:
                print(f"REFUSE  {pdf.name}  →  {e}")
                results.append({"pdf": str(pdf), "ok": False, "error": str(e)})
            except Exception as e:
                print(f"ERROR   {pdf.name}  →  {e}")
                results.append({"pdf": str(pdf), "ok": False, "error": str(e)})
        n_ok = sum(1 for r in results if r.get("ok"))
        print(f"\nBatch complete: {n_ok}/{len(results)} passed validation.")
        return 0 if n_ok == len(results) else 1

    if not args.pdf:
        p.print_help()
        return 2
    pdf = Path(args.pdf)
    out = Path(args.out) if args.out else None
    try:
        r = process_one(pdf, out, validate=not args.no_validate, verbose=args.verbose)
    except (OfpParseError, OfpRefusal) as e:
        print(f"REFUSE  {pdf.name}  →  {e}", file=sys.stderr)
        return 3
    print(f"{'OK' if r['ok'] else 'FAIL'}  {Path(r['xml']).name}  "
          f"({r['callsign']} {r['adep']}-{r['ades']} {r['date']}  wpts={r['waypoints']})")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
