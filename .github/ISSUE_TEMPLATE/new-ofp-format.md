---
name: New OFP format
about: Contribute a new dispatch-provider OFP format (anonymized).
title: "[ofp] <provider> <route>"
labels: ofp-sample
---

## Provider / format

<!-- e.g. navtech, Jeppesen JetPlanner, Lido FlightPlanner, SITA ProFlight -->

## Route / aircraft

<!-- e.g. NZAA -> NZWN, A320; or BKK -> NOU, A330-900 -->

## Anonymization checklist

Before opening this issue, confirm the attached OFP and any companion XML are stripped of:

- [ ] Real callsigns
- [ ] Real registrations
- [ ] Real operator / airline name and watermarks
- [ ] Real CFP / OFP / dispatch numbers
- [ ] Real passenger / cargo counts
- [ ] Real crew names

`scripts/anonymize.py` is a starting point; **review the diff manually** because v0.1 is a string-replace stub.

## Attachments

- [ ] `<provider>-<route>-anonymized.txt` (or `.pdf` for binary OFPs — only attach if you cleaned operator-identifying watermarks)
- [ ] (optional) `<provider>-<route>-anonymized.xml` — your hand-crafted 633-2 output for this OFP

## Schema gaps

<!--
List any element you needed to express but couldn't with the current XSD.
We will treat schema gaps as separate issues / PRs.
-->

## Notes / quirks

<!-- Any format-specific quirks worth recording in LEARNING.md? -->
