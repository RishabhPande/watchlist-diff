import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import validate_fixtures as vf  # noqa: E402

ENTITY = {
    "id": "WLD-2026-10-28-001",
    "change": "changes/2026-10-28-sdn-dprk-drc.md",
    "source": "https://ofac.treasury.gov/recent-actions/20261028",
    "list": "SDN",
    "assertion": "entity_match",
    "query": "HAN, Yu-so'ng",
    "query_kind": "listed_alias",
    "expected_party": "HAN, Yu Song",
    "why": "Exact alias from the notice.",
}
MEMBERSHIP = {
    **ENTITY,
    "id": "WLD-2026-10-21-012",
    "change": "changes/2026-10-21-sdn-iran-designations-belarus-dprk-removals.md",
    "source": "https://ofac.treasury.gov/recent-actions/20261021",
    "assertion": "list_membership",
    "query_kind": "listed_name",
    "expected_membership": {"list": "SDN", "as_of": "2026-10-21", "state": "not_listed"},
}


def problems_for(case, **changes):
    case = copy.deepcopy(case)
    for key, value in changes.items():
        if value is vf:  # sentinel: delete the key
            case.pop(key, None)
        else:
            case[key] = value
    return vf.check_case(case, ROOT)


class RealFixtures(unittest.TestCase):
    def test_committed_fixtures_are_clean(self):
        self.assertEqual(vf.check_file(), [])


class CaseRules(unittest.TestCase):
    def test_valid_cases_pass(self):
        self.assertEqual(problems_for(ENTITY), [])
        self.assertEqual(problems_for(MEMBERSHIP), [])

    def test_missing_field(self):
        self.assertTrue(problems_for(ENTITY, why=vf))
        self.assertTrue(problems_for(ENTITY, query="  "))

    def test_bad_id_shape(self):
        self.assertTrue(problems_for(ENTITY, id="WLD-2026-10-28-1"))
        self.assertTrue(problems_for(ENTITY, id="WLD-2026-13-28-001"))

    def test_id_date_must_match_source_date(self):
        out = problems_for(ENTITY, id="WLD-2026-10-29-001")
        self.assertTrue(any("does not match source date" in p for p in out))

    def test_source_must_be_primary_ofac_notice(self):
        out = problems_for(ENTITY, source="https://example.com/recent-actions/20261028")
        self.assertTrue(any("source must be" in p for p in out))

    def test_change_file_must_exist(self):
        out = problems_for(ENTITY, change="changes/does-not-exist.md")
        self.assertTrue(any("change file not found" in p for p in out))

    def test_change_file_must_cite_the_case_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            change = Path(tmp) / "changes" / "note.md"
            change.parent.mkdir()
            change.write_text("Cites a different notice: "
                              "https://ofac.treasury.gov/recent-actions/20261029\n",
                              encoding="utf-8")
            case = {**ENTITY, "change": "changes/note.md"}
            out = vf.check_case(case, tmp)
            self.assertTrue(any("does not cite the case source" in p for p in out))
            change.write_text("Source: " + ENTITY["source"] + "\n", encoding="utf-8")
            self.assertEqual(vf.check_case(case, tmp), [])

    def test_unknown_assertion(self):
        self.assertTrue(problems_for(ENTITY, assertion="fuzzy_match"))

    def test_entity_match_rejects_membership_block(self):
        out = problems_for(ENTITY, expected_membership=MEMBERSHIP["expected_membership"])
        self.assertTrue(any("must not carry expected_membership" in p for p in out))

    def test_entity_match_needs_expected_party(self):
        self.assertTrue(problems_for(ENTITY, expected_party=None))

    def test_synthetic_has_no_oracle(self):
        ok = problems_for(ENTITY, query_kind="synthetic", expected_party=None)
        self.assertEqual(ok, [])
        out = problems_for(ENTITY, query_kind="synthetic", expected_party="SOMEONE")
        self.assertTrue(any("no oracle" in p for p in out))

    def test_membership_requires_block(self):
        self.assertTrue(problems_for(MEMBERSHIP, expected_membership=vf))

    def test_membership_state_date_and_list(self):
        good = MEMBERSHIP["expected_membership"]
        self.assertTrue(problems_for(MEMBERSHIP, expected_membership={**good, "state": "cleared"}))
        self.assertTrue(problems_for(MEMBERSHIP, expected_membership={**good, "as_of": "2026-13-40"}))
        self.assertTrue(problems_for(MEMBERSHIP, expected_membership={**good, "as_of": "2026-10-22"}))
        self.assertTrue(problems_for(MEMBERSHIP, expected_membership={**good, "list": "NS-MBS"}))


class FileRules(unittest.TestCase):
    def write(self, payload):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(payload, handle)
        handle.close()
        self.addCleanup(Path(handle.name).unlink)
        return handle.name

    def test_duplicate_ids_are_reported(self):
        path = self.write({"cases": [ENTITY, ENTITY]})
        out = vf.check_file(path, ROOT)
        self.assertTrue(any("duplicate id" in p for p in out))

    def test_empty_or_wrong_shape(self):
        self.assertTrue(vf.check_file(self.write({"cases": []}), ROOT))
        self.assertTrue(vf.check_file(self.write([ENTITY]), ROOT))

    def test_unreadable_file(self):
        self.assertTrue(vf.check_file(ROOT / "tests" / "missing.json", ROOT))


if __name__ == "__main__":
    unittest.main()
