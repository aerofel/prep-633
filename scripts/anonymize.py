#!/usr/bin/env python3
"""
anonymize.py — strip operator-identifying content from an OFP / 633-2 XML.

v0.1 is intentionally a *stub*: it reads an input file, applies a configurable
list of literal string replacements, writes the result to an output path, and
prints a summary of how many substitutions were made. Stdlib only.

The default replacement table strips Aircalin / SB501 identifiers; pass
--config <json> for a different mapping. The intent of the stub is to be
**predictable** — running it twice on the same input yields the same output
— so a human can review the diff before committing to `examples/`.

v1.1 will add automated PII / watermark detection (regex-based callsign
patterns, registration prefix detection, dispatch-provider headers). Until
then, this script's output **must** be reviewed manually before being
committed to a public repository.

Usage:
    python3 scripts/anonymize.py input.xml output.xml
    python3 scripts/anonymize.py --config replacements.json in out
    python3 scripts/anonymize.py --print-default

The config JSON must be a flat object: {"OldString": "NewString", ...}.
Replacements are applied in iteration order; longer-key-first is recommended
for the caller (Python 3.7+ preserves dict insertion order).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Default replacements: Aircalin SB501 -> generic. Order matters — longer
# keys first so "ACI501" is rewritten before a hypothetical "ACI" prefix.
DEFAULT_REPLACEMENTS: dict[str, str] = {
    "ACI501": "XX001",
    "ACI500": "XX000",
    "SB501":  "XX001",
    "SB500":  "XX000",
    "F-ONEO": "X-XXXX",
    "F-ONEA": "X-XXXY",
    "Aircalin": "Generic Carrier",
    "AIRCALIN": "GENERIC CARRIER",
    "aircalin": "generic carrier",
    "NEO":    "FAKE",
}


def anonymize(text: str, replacements: dict[str, str]) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}
    out = text
    for old, new in replacements.items():
        n = out.count(old)
        if n:
            out = out.replace(old, new)
            counts[old] = n
    return out, counts


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description="Anonymize an OFP / 633-2 XML.")
    p.add_argument("input",  nargs="?", help="path to source file")
    p.add_argument("output", nargs="?", help="path to write anonymized output")
    p.add_argument("--config", help="JSON file with custom {old: new} replacement map")
    p.add_argument("--print-default", action="store_true",
                   help="print the default replacement table and exit")
    args = p.parse_args(argv[1:])

    if args.print_default:
        json.dump(DEFAULT_REPLACEMENTS, sys.stdout, indent=2)
        print()
        return 0

    if not args.input or not args.output:
        p.error("input and output paths are required (or use --print-default)")

    src = Path(args.input)
    dst = Path(args.output)
    if not src.exists():
        print(f"input not found: {src}", file=sys.stderr)
        return 2

    if args.config:
        with Path(args.config).open() as f:
            replacements = json.load(f)
    else:
        replacements = DEFAULT_REPLACEMENTS

    text = src.read_text(encoding="utf-8")
    out, counts = anonymize(text, replacements)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(out, encoding="utf-8")

    total = sum(counts.values())
    print(f"wrote {dst} ({len(out)} bytes, {total} substitutions)")
    for old, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  {n:4d} x {old!r} -> {replacements[old]!r}")
    print("\nREMINDER: v0.1 is a string-replace stub. Review the diff manually")
    print("before committing the output to a public repository.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
