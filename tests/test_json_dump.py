"""Tests for `prep_633.py --json` (the dump read by the flight briefing).

Run from the repository root:

    python3 -m unittest discover -s tests -v

The golden packs are real flight packs kept outside the repository. A test
that needs one is skipped when the file is absent. Every output (XML, JSON)
goes to a temporary directory, never next to a pack.
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "prep_633.py"
GOLDEN_XML = json.loads((Path(__file__).parent / "golden_xml.json").read_text())
FLIGHTS = Path.home() / "Flights"
PACKS = {
    "G11": FLIGHTS / "FULL ACI-0500-2026-11-11-0255-VTBS.pdf",
    "G_ETOPS": FLIGHTS / "Archive" / "ACI-0501-2026-05-10-0935-VTBS FULL PACK.pdf",
    "G_NIGHT": FLIGHTS / "Archive" / "ACI-0501-2026-06-03-1930-LFPG FULL PACK.pdf",
}

_TMP = None
_RUNS = {}


def setUpModule():
    global _TMP
    _TMP = Path(tempfile.mkdtemp(prefix="prep633-tests-"))


def tearDownModule():
    shutil.rmtree(_TMP, ignore_errors=True)


def run_cli(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True)


def run_pack(key):
    """Run the script once per golden pack: (exit code, XML path, JSON dict)."""
    if key not in _RUNS:
        pack = PACKS[key]
        if not pack.exists() or not shutil.which("pdftotext"):
            raise unittest.SkipTest(f"golden pack {key} or pdftotext not available")
        out_dir = _TMP / key
        out_dir.mkdir()
        json_path = out_dir / "prep.json"
        r = run_cli(pack, "--out-dir", out_dir, "--json", json_path)
        data = json.loads(json_path.read_text()) if json_path.exists() else None
        _RUNS[key] = (r.returncode, out_dir / GOLDEN_XML[key]["xml"], data)
    return _RUNS[key]


def derived(key):
    data = run_pack(key)[2]
    if data is None:
        raise AssertionError(f"{key}: --json wrote no file")
    return data["derived"]


def windows(key):
    return {(w["airport"], w["role"]): w for w in derived(key)["windows"]}


class XmlUnchanged(unittest.TestCase):
    def test_xml_unchanged(self):
        ran = 0
        for key in PACKS:
            with self.subTest(pack=key):
                try:
                    code, xml, _ = run_pack(key)
                except unittest.SkipTest:
                    continue
                ran += 1
                self.assertEqual(code, 0)
                self.assertEqual(hashlib.sha256(xml.read_bytes()).hexdigest(),
                                 GOLDEN_XML[key]["sha256"])
        if not ran:
            self.skipTest("no golden pack available")


class JsonDump(unittest.TestCase):
    def test_json_is_plan_plus_derived(self):
        data = run_pack("G11")[2]
        self.assertIsNotNone(data)
        for key in ("header", "waypoints", "fuel", "weights", "suitability_windows",
                    "airport_weather", "icao_fpl", "derived"):
            self.assertIn(key, data)
        self.assertEqual(data["header"]["callsign"], "ACI500")
        self.assertEqual(len(data["waypoints"]), 121)
        self.assertEqual(sorted(data["derived"]), [
            "alt_time_min", "eta_min", "etd_date", "etd_min", "raim", "rcf",
            "tdv_min", "weather", "windows"])

    def test_json_has_clock(self):
        d = derived("G11")
        self.assertEqual(d["etd_min"], 175)
        self.assertEqual(d["eta_min"], 988)
        self.assertEqual(d["tdv_min"], 793)
        self.assertEqual(d["etd_date"], "2026-11-11")

    def test_json_has_windows(self):
        w = windows("G11")
        expected = {
            ("LFPG", "destination"): (928, 1048, 988),
            ("LFLL", "alternate"): (960, 1080, 1020),
            ("LIMC", "rcf_destination"): (855, 975, 915),
            ("LIPZ", "rcf_alternate"): (916, 1036, 976),
        }
        self.assertEqual(set(w), set(expected))
        for key, (frm, to, eta) in expected.items():
            self.assertEqual((w[key]["from"], w[key]["to"], w[key]["eta"]),
                             (frm, to, eta), key)

    def test_json_raim(self):
        self.assertEqual(derived("G11")["raim"], "passed")

    def test_json_rcf(self):
        self.assertEqual(derived("G11")["rcf"], {
            "decision_point": "OLMIP",
            "ete_min": 663,
            "burn_kg": 62765,
            "fob_kg": 16046,
            "required_kg": 15046,
            "dest2": "LIMC",
            "dest2_trip_min": 92,
            "dest2_trip_kg": 5615,
            "alt2": "LIPZ",
            "alt2_min": 35,
            "alt2_kg": 3314,
            "dest_trip_min": 130,
            "min_required_fuel_kg": 77723,
        })

    def test_json_alt_time(self):
        self.assertEqual(derived("G11")["alt_time_min"], 42)

    def test_json_weather_without_empty_duplicates(self):
        data = run_pack("G11")[2]
        wx = data["derived"]["weather"]
        airports = [a["airport"] for a in wx]
        self.assertEqual(len(airports), len(set(airports)))
        self.assertEqual(airports[:3], ["VTBS", "LFPG", "LFLL"])
        self.assertTrue(all(a["metars"] or a["tafs"] for a in wx))
        # The plan itself is dumped as parsed (the XML emitters read it).
        self.assertGreater(len(data["airport_weather"]), len(wx))


class JsonDumpEtops(unittest.TestCase):
    def test_no_rcf(self):
        self.assertIsNone(derived("G_ETOPS")["rcf"])

    def test_etops_windows(self):
        w = derived("G_ETOPS")["windows"]
        etops = {x["airport"]: (x["from"], x["to"], x["eta"])
                 for x in w if x["role"] == "etops"}
        self.assertEqual(etops, {
            "WAAA": (922, 1116, None),
            "YBCS": (1038, 1236, None),
            "NWWW": (1156, 1236, None),
        })
        self.assertEqual(len([x for x in w if x["role"] == "etops"]), 3)
        self.assertEqual([x["airport"] for x in w if x["role"] == "fuel_era"], ["YBCS"])
        roles = {(x["airport"], x["role"]) for x in w}
        self.assertIn(("NWWW", "destination"), roles)
        self.assertIn(("YBBN", "alternate"), roles)
        self.assertEqual(len(w), 6)

    def test_clock_and_raim(self):
        d = derived("G_ETOPS")
        self.assertEqual((d["etd_min"], d["eta_min"], d["tdv_min"], d["etd_date"]),
                         (575, 1152, 557, "2026-05-10"))
        self.assertEqual(d["raim"], "passed")
        self.assertEqual(d["alt_time_min"], 133)


class JsonDumpNight(unittest.TestCase):
    def test_eta_next_day(self):
        d = derived("G_NIGHT")
        self.assertEqual(d["etd_min"], 1170)
        self.assertEqual(d["etd_date"], "2026-06-03")
        self.assertGreater(d["eta_min"], 1440)
        self.assertEqual(d["eta_min"], 1440 + 6 * 60 + 46)
        self.assertEqual(d["tdv_min"], 656)

    def test_windows_on_next_day(self):
        w = windows("G_NIGHT")
        self.assertEqual(set(w), {("VTBS", "destination"), ("VTBU", "alternate"),
                                  ("VGHS", "fuel_era")})
        dest = w[("VTBS", "destination")]
        self.assertEqual((dest["from"], dest["to"], dest["eta"]), (1786, 1906, 1846))
        era = w[("VGHS", "fuel_era")]
        self.assertEqual((era["from"], era["to"], era["eta"]), (1657, 1777, 1717))
        for x in w.values():
            self.assertGreater(x["from"], 1440)
            self.assertLess(x["from"], x["to"])

    def test_raim_failed_and_no_rcf(self):
        d = derived("G_NIGHT")
        self.assertEqual(d["raim"], "failed")
        self.assertIsNone(d["rcf"])


class ExitCodes(unittest.TestCase):
    """0 OK, 1 validation failed, 2 usage, 3 refusal: with and without --json."""

    def test_exit_codes_unchanged(self):
        tmp = _TMP / "exit-codes"
        tmp.mkdir()
        minimal = ROOT / "examples" / "minimal.txt"

        # 0: a valid plan, with and without --json.
        r = run_cli(minimal, "--out", tmp / "ok.xml")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_cli(minimal, "--out", tmp / "ok-json.xml", "--json", tmp / "ok.json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((tmp / "ok.xml").read_bytes(), (tmp / "ok-json.xml").read_bytes())
        data = json.loads((tmp / "ok.json").read_text())
        self.assertEqual(data["header"]["adep"], "NZAA")
        self.assertIsNone(data["derived"]["rcf"])
        self.assertIsNone(data["derived"]["etd_min"])
        self.assertEqual(data["derived"]["raim"], "unknown")

        # 1: the plan is written but fails the business rules (block fuel wrong).
        bad = tmp / "bad-fuel.txt"
        bad.write_text(minimal.read_text().replace("BLOCK       :   3675",
                                                   "BLOCK       :   9999"))
        r = run_cli(bad, "--out", tmp / "bad.xml", "--json", tmp / "bad.json")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertTrue((tmp / "bad.xml").exists())
        self.assertTrue((tmp / "bad.json").exists())

        # 2: usage.
        self.assertEqual(run_cli().returncode, 2)
        self.assertEqual(run_cli("--json", tmp / "none.json").returncode, 2)

        # 3: refusal (no flight identification): nothing is written.
        refused = tmp / "refused.txt"
        refused.write_text("GENERIC CARRIER\nDATE       : 2026-04-26\n")
        r = run_cli(refused, "--out", tmp / "refused.xml", "--json", tmp / "refused.json")
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertFalse((tmp / "refused.json").exists())

    def test_pack_exit_code(self):
        self.assertEqual(run_pack("G11")[0], 0)


if __name__ == "__main__":
    unittest.main()
