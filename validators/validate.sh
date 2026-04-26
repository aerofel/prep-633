#!/bin/sh
# validate.sh — Layer 1 of the prep-633 validation gate.
#
# Usage: validators/validate.sh path/to/flightplan.xml [more.xml ...]
#
# Runs xmllint against the bundled ARINC 633-2 nav-log XSD. Exits non-zero
# if any input file fails schema validation.

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
XSD="$SCRIPT_DIR/../references/arinc633-2-navlog.xsd"

if [ "$#" -eq 0 ]; then
  echo "usage: $0 file.xml [file.xml ...]" >&2
  exit 2
fi

if [ ! -f "$XSD" ]; then
  echo "XSD not found at $XSD" >&2
  exit 3
fi

xmllint --schema "$XSD" --noout "$@"
