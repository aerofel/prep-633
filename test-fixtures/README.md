# test-fixtures/

Local-only directory for **real** OFPs the skill is iterated against. Everything inside (with the exception of this README) is gitignored — see the repo's `.gitignore`.

## Why this exists

Anonymized samples in `examples/` cover the *shape* of the data, but real-world iteration needs unredacted CFPs to find format edge cases (unusual fuel comments, exotic ETP scenarios, malformed coordinates, dispatch-provider quirks). Those CFPs may contain operator-identifying watermarks, real callsigns, passenger counts, and crew names — so they never leave the local machine.

## Where the corpus lives

The user's working corpus is on the Desktop, not under this repo:

- **Current**: `~/Desktop/🌺 Aircalin/Flight/ACI-0501-2026-04-23-0935-VTBS.pdf` (BKK -> NOU SB501, the flight that the public `examples/sample-anonymized.xml` is modelled on, after anonymization).
- **Archive**: `~/Desktop/🌺 Aircalin/Flight/Archive/` — 12+ historical OFPs spanning ACI-0500 / 0501 / 0503 / 0740, multiple destinations (VTBS / NWWW / LFPG), dates 2026-03 to 2026-04. This is the corpus to mine for format edge cases.

## Workflow

1. Copy a real CFP into this folder (or symlink it) for fast access during iteration.
2. Run the skill against it; emit XML to a scratch path.
3. Validate: `validators/validate.sh scratch.xml && python3 validators/business-rules.py scratch.xml`.
4. **Before committing anything to `examples/`**: run `python3 ../scripts/anonymize.py real.xml anonymized.xml` and review the diff manually. v0.1 is a string-replace stub — automated PII detection lands in v1.1.
5. Confirm the anonymized output is free of real callsigns, registrations, operator names, CFP / OFP numbers, watermarks, passenger / cargo counts, crew names.
6. Move the cleaned file to `examples/` and let CI re-validate it.

## Hard rule

`*.pdf` and `*.ofp` are gitignored repo-wide; `test-fixtures/*` is gitignored as a directory. **Never** force-add binary OFP files into git, even momentarily — the history would leak.
