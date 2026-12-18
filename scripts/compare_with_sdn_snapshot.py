#!/usr/bin/env python3
"""Look up fixture parties by literal name in ONE SDN.CSV snapshot you supply.

This is a lookup, not a test and not a validation. Read the limits first.

* It reports only what the snapshot literally contains for each SDN fixture
  party name: no hit, one record, or several candidate records.
* It does NOT evaluate any fixture assertion. A fixture's listed or not_listed
  state and its as_of date are printed as context only. A snapshot does not
  establish what the list said on a fixture's date, whether that date is
  before or after the snapshot, so nothing here is "same", "differs" or
  "verified", and nothing here can fail a fixture. No hit never means a party
  was delisted or is clear.
* Name equality is not record identity. Several records can share a name and
  one record can change its name. Every candidate record number is listed; the
  script cannot say which one a fixture means.
* Only party names in SDN.CSV are read. Aliases (ALT.CSV) are not read, and
  other lists are not read: NS-MBS fixtures are reported as skipped.
* Provenance is yours to supply. SDN.CSV has no date inside it, and an HTTP
  header on a download is not proof of the content's issue date. Pass
  --snapshot-source (where and how you got the file) and --snapshot-date (the
  date you are asserting for it). Both are printed back unchecked.

Usage:
  python3 scripts/compare_with_sdn_snapshot.py SDN.CSV \\
      --snapshot-source "OFAC download, how you got it" --snapshot-date YYYY-MM-DD \\
      [--fixtures FILE]

Exit status is 0 whenever the lookup ran, and 2 for unreadable input.
"""
import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FIXTURES = ROOT / "tests" / "regression-cases.json"
SDN_LIST = "SDN"

SKIPPED_OTHER_LIST = "skipped: not the SDN list (other lists are not read)"
NO_PARTY = "no party name to look up"
NO_HIT = "no hit"
ONE = "1 record"
MANY = "multiple candidate records"


def load_sdn(path):
    """Return {UPPERCASE NAME: [record numbers]}.

    SDN.CSV has no header row. Column 0 is the record number, column 1 the
    name. Rows whose first column is not a number are ignored. Repeated
    rows with the same name and record number count once. Different record
    numbers for the same name remain separate candidates, in file order.
    """
    names = {}
    with open(path, newline="", encoding="latin-1") as handle:
        for row in csv.reader(handle):
            if len(row) < 2 or not row[0].strip().isdigit():
                continue
            name, number = row[1].strip().upper(), row[0].strip()
            names.setdefault(name, {})[number] = None
    return {name: list(numbers) for name, numbers in names.items()}


def lookup(case, names):
    """Return (outcome, record_numbers) for one fixture. Looks up the name only."""
    if case.get("list") != SDN_LIST:
        return SKIPPED_OTHER_LIST, []
    party = case.get("expected_party")
    if not party:
        return NO_PARTY, []
    records = names.get(party.strip().upper(), [])
    if not records:
        return NO_HIT, []
    return (ONE if len(records) == 1 else MANY), records


def fixture_context(case):
    """The fixture's own historical assertion, shown but never evaluated."""
    membership = case.get("expected_membership") or {}
    if not membership:
        return ""
    return f"fixture asserts {membership.get('state')} as of {membership.get('as_of')} (not evaluated)"


def run(cases, names):
    out = []
    for case in cases:
        outcome, records = lookup(case, names)
        out.append({
            "id": case.get("id"),
            "party": case.get("expected_party"),
            "outcome": outcome,
            "records": records,
            "context": fixture_context(case),
        })
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description="Literal SDN name lookup for fixture parties.")
    parser.add_argument("sdn_csv")
    parser.add_argument("--snapshot-source", required=True, help="where and how you obtained the file (unchecked)")
    parser.add_argument("--snapshot-date", required=True, help="date you assert for the file, YYYY-MM-DD (unchecked)")
    parser.add_argument("--fixtures", default=str(DEFAULT_FIXTURES))
    args = parser.parse_args(argv)
    try:
        snapshot_date = date.fromisoformat(args.snapshot_date)
        names = load_sdn(args.sdn_csv)
        cases = json.loads(Path(args.fixtures).read_text(encoding="utf-8"))["cases"]
    except (OSError, ValueError, KeyError) as exc:
        print(f"cannot run: {exc}")
        return 2
    if not names:
        print(f"no SDN records read from {args.sdn_csv}")
        return 2

    print(f"Snapshot source (supplied, unchecked): {args.snapshot_source}")
    print(f"Snapshot date (supplied, unchecked): {snapshot_date}")
    print(f"{len(names)} distinct names in the file. Lookup only: no fixture assertion is evaluated.")
    results = run(cases, names)
    tally = {}
    for item in results:
        tally[item["outcome"]] = tally.get(item["outcome"], 0) + 1
        if item["outcome"] == MANY:
            print(f"{item['id']}: {item['party']}: {item['outcome']} {item['records']}")
    print("Summary (literal name lookups):")
    for outcome, count in sorted(tally.items()):
        print(f"  {count:3d}  {outcome}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
