#!/usr/bin/env python3
"""Check the structure of tests/regression-cases.json.

This validates the fixture file only. It does not run any name matcher and
says nothing about whether a screening system would pass these cases.

Usage: python3 scripts/validate_fixtures.py [path-to-fixtures.json]
Exit status is 0 when the file is clean, 1 when any problem is found.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = ROOT / "tests" / "regression-cases.json"

ID_RE = re.compile(r"^WLD-(\d{4}-\d{2}-\d{2})-(\d{3})$")
SOURCE_RE = re.compile(r"^https://ofac\.treasury\.gov/recent-actions/(\d{4})(\d{2})(\d{2})$")
ASSERTIONS = {"entity_match", "list_membership"}
MEMBERSHIP_STATES = {"listed", "not_listed"}
REQUIRED = ("id", "change", "source", "list", "assertion", "query", "query_kind", "why")


def _is_date(text):
    try:
        date.fromisoformat(text)
    except (TypeError, ValueError):
        return False
    return True


def check_case(case, root=ROOT):
    """Return a list of problem strings for one case."""
    cid = case.get("id", "<no id>")
    problems = []

    def bad(msg):
        problems.append(f"{cid}: {msg}")

    for key in REQUIRED:
        value = case.get(key)
        if not isinstance(value, str) or not value.strip():
            bad(f"missing or empty '{key}'")
    if problems:
        return problems

    id_match = ID_RE.match(case["id"])
    if not id_match:
        bad("id must look like WLD-YYYY-MM-DD-NNN")
    elif not _is_date(id_match.group(1)):
        bad("id contains an invalid date")

    source_match = SOURCE_RE.match(case["source"])
    if not source_match:
        bad("source must be an https://ofac.treasury.gov/recent-actions/YYYYMMDD URL")
    elif id_match:
        source_date = "-".join(source_match.groups())
        if source_date != id_match.group(1):
            bad(f"id date {id_match.group(1)} does not match source date {source_date}")

    change_path = Path(root) / case["change"]
    if not change_path.is_file():
        bad(f"change file not found: {case['change']}")
    elif case["source"] not in change_path.read_text(encoding="utf-8"):
        bad(f"change file does not cite the case source {case['source']}")

    if case["assertion"] not in ASSERTIONS:
        bad(f"assertion must be one of {sorted(ASSERTIONS)}")
        return problems

    membership = case.get("expected_membership")
    if case["assertion"] == "entity_match":
        if membership is not None:
            bad("entity_match must not carry expected_membership")
        if case["query_kind"] == "synthetic":
            if case.get("expected_party") is not None:
                bad("synthetic queries must have expected_party null (no oracle)")
        elif not isinstance(case.get("expected_party"), str) or not case["expected_party"].strip():
            bad("entity_match needs a non-empty expected_party")
    else:
        if not isinstance(case.get("expected_party"), str) or not case["expected_party"].strip():
            bad("list_membership needs a non-empty expected_party")
        if not isinstance(membership, dict):
            bad("list_membership needs expected_membership")
        else:
            if membership.get("list") != case["list"]:
                bad("expected_membership.list must equal the case list")
            if membership.get("state") not in MEMBERSHIP_STATES:
                bad(f"expected_membership.state must be one of {sorted(MEMBERSHIP_STATES)}")
            if not _is_date(membership.get("as_of")):
                bad("expected_membership.as_of must be an ISO date")
            elif id_match and membership["as_of"] != id_match.group(1):
                bad("expected_membership.as_of must equal the action date in the id")
    return problems


def check_file(path=DEFAULT_PATH, root=ROOT):
    """Return a list of problem strings for a fixtures file."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"cannot read {path}: {exc}"]
    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, list) or not cases:
        return ["top level needs a non-empty 'cases' list"]

    problems = []
    seen = {}
    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            problems.append(f"case #{index}: not an object")
            continue
        problems.extend(check_case(case, root))
        cid = case.get("id")
        if cid in seen:
            problems.append(f"{cid}: duplicate id (also case #{seen[cid]})")
        else:
            seen[cid] = index
    return problems


def main(argv):
    path = Path(argv[1]) if len(argv) > 1 else DEFAULT_PATH
    problems = check_file(path)
    if problems:
        for line in problems:
            print(line)
        print(f"{len(problems)} problem(s) found")
        return 1
    count = len(json.loads(path.read_text(encoding="utf-8"))["cases"])
    print(f"ok: {count} cases")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
