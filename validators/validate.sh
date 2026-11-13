#!/bin/sh
# validate.sh — Layer 1 of the prep-633 validation gate.
#
# Usage: validators/validate.sh path/to/flightplan.xml [more.xml ...]
#
# Two formats are supported:
#   * ARINC 633-4 master format — root in the namespace
#     http://aeec.aviation-ia.net/633. The licensed 633-4 XSD is not bundled
#     (it is not free to redistribute), so Layer 1 for v4 is an xmllint
#     well-formedness check only. Structural + business validation is Layer 2
#     (business-rules.py, which understands the v4 profile) and the Swift
#     ARINC633Kit decoder/validator downstream.
#   * Legacy non-namespaced 633-2 (emitted with --legacy-633-2) — validated
#     against the bundled canonical XSD as before.
#
# Extension elements (http://feel.aero/starlog/ext, prefix slx:) pass both
# checks untouched: the legacy XSD declares xs:any extension hooks, and the v4
# well-formedness check does not schema-validate.

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
XSD="$SCRIPT_DIR/../references/arinc633-2-navlog.xsd"
V4_NS="http://aeec.aviation-ia.net/633"

if [ "$#" -eq 0 ]; then
  echo "usage: $0 file.xml [file.xml ...]" >&2
  exit 2
fi

rc=0
for f in "$@"; do
  if [ ! -f "$f" ]; then
    echo "FAIL  $f  (not found)" >&2
    rc=1
    continue
  fi
  if grep -q "$V4_NS" "$f"; then
    # 633-4 master format: well-formedness only.
    if xmllint --noout "$f" 2>/dev/null; then
      echo "$f  well-formed (633-4)"
    else
      xmllint --noout "$f" || true
      rc=1
    fi
  else
    # Legacy 633-2: schema-validate against the bundled XSD.
    if [ ! -f "$XSD" ]; then
      echo "XSD not found at $XSD" >&2
      exit 3
    fi
    if xmllint --schema "$XSD" --noout "$f"; then
      :
    else
      rc=1
    fi
  fi
done
exit $rc
