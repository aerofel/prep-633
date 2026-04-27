#!/bin/sh
# validate.sh — Layer 1 of the prep-633 validation gate.
#
# Usage: validators/validate.sh path/to/flightplan.xml [more.xml ...]
#
# Runs xmllint against the canonical ARINC 633-2 nav-log XSD. Exits non-zero
# if any input file fails schema validation.
#
# Note on extension elements: starting with the v0.1.2 refactor, app-specific
# fields (SHR, SAT) live in a side namespace `http://feel.aero/starlog/ext`
# defined in `arinc633-2-navlog-ext-starlog.xsd`. The canonical XSD declares
# `<xs:any namespace="##other" processContents="lax"/>` extension hooks on
# WaypointType and HeaderType, so foreign-namespace elements pass canonical
# validation untouched. Strict per-namespace validation of slx:* elements
# requires a multi-schema validator (e.g. Saxon, Xerces, libxml2's catalog
# resolver) that is out of scope for this shell wrapper. v1.x validators
# may add a second pass against the extension XSD.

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
