import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import compare_with_sdn_snapshot as cmp  # noqa: E402

# SDN.CSV has no header. Two records share the name AMBIGUOUS CO.
CSV_TEXT = (
    '100,"ALPHA, Ann","individual","PROG",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n'
    '200,"AMBIGUOUS CO","entity","PROG",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n'
    '201,"AMBIGUOUS CO","entity","PROG",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n'
    "not-a-number,\"BAD ROW\",x\n"
    "short\n"
)


def case(cid, party, assertion="entity_match", state=None, listed_on="SDN"):
    out = {"id": cid, "list": listed_on, "assertion": assertion, "expected_party": party}
    if assertion == "list_membership":
        out["expected_membership"] = {"list": listed_on, "as_of": cid[4:14], "state": state}
    return out


class Snapshot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="latin-1")
        handle.write(CSV_TEXT)
        handle.close()
        cls.path = handle.name
        cls.names = cmp.load_sdn(cls.path)

    @classmethod
    def tearDownClass(cls):
        Path(cls.path).unlink()

    def outcome(self, c):
        return cmp.lookup(c, self.names)[0]

    def test_loader_skips_bad_rows_and_uppercases(self):
        self.assertEqual(self.names["ALPHA, ANN"], ["100"])
        self.assertEqual(sorted(self.names["AMBIGUOUS CO"]), ["200", "201"])
        self.assertNotIn("BAD ROW", self.names)

    def test_repeated_rows_do_not_create_additional_record_candidates(self):
        # Keep first-seen record order, including genuinely distinct IDs.
        with tempfile.TemporaryDirectory() as directory:
            csv_path = Path(directory) / "SDN.CSV"
            csv_path.write_text(
                '100,"ALPHA, Ann"\n'
                '100," alpha, ANN "\n'
                '201,"AMBIGUOUS CO"\n'
                '200,"AMBIGUOUS CO"\n'
                '201,"AMBIGUOUS CO"\n'
                '100,"OTHER NAME"\n',
                encoding="latin-1",
            )
            names = cmp.load_sdn(csv_path)
        self.assertEqual(cmp.lookup(case("WLD-2026-10-01-001", "ALPHA, Ann"), names),
                         (cmp.ONE, ["100"]))
        self.assertEqual(cmp.lookup(case("WLD-2026-10-01-002", "AMBIGUOUS CO"), names),
                         (cmp.MANY, ["201", "200"]))
        self.assertEqual(cmp.lookup(case("WLD-2026-10-01-003", "OTHER NAME"), names),
                         (cmp.ONE, ["100"]))

    def test_hit_is_case_insensitive_and_returns_record(self):
        self.assertEqual(cmp.lookup(case("WLD-2026-10-01-001", "alpha, ann"), self.names), (cmp.ONE, ["100"]))

    def test_no_hit(self):
        self.assertEqual(self.outcome(case("WLD-2026-10-01-001", "GONE, Bob")), cmp.NO_HIT)

    def test_multiple_candidates_list_every_record(self):
        outcome, records = cmp.lookup(case("WLD-2026-10-01-001", "AMBIGUOUS CO"), self.names)
        self.assertEqual(outcome, cmp.MANY)
        self.assertEqual(sorted(records), ["200", "201"])

    def test_outcome_ignores_fixture_assertion_and_dates(self):
        # Same party, opposite asserted states, dates before and after the
        # snapshot: the lookup result must not change.
        results = set()
        for state in ("listed", "not_listed"):
            for day in ("2020-01-01", "2026-11-23", "2030-01-01"):
                c = case(f"WLD-{day}-001", "ALPHA, Ann", "list_membership", state)
                outcome, records = cmp.lookup(c, self.names)
                results.add((outcome, tuple(records)))
        self.assertEqual(results, {(cmp.ONE, ("100",))})

    def test_context_shows_assertion_unevaluated(self):
        c = case("WLD-2026-10-01-001", "ALPHA, Ann", "list_membership", "listed")
        text = cmp.fixture_context(c)
        self.assertIn("listed", text)
        self.assertIn("not evaluated", text)
        self.assertEqual(cmp.fixture_context(case("WLD-2026-10-01-001", "ALPHA, Ann")), "")

    def test_other_list_is_skipped(self):
        c = case("WLD-2026-10-01-001", "ALPHA, Ann", listed_on="NS-MBS")
        self.assertEqual(self.outcome(c), cmp.SKIPPED_OTHER_LIST)

    def test_no_party(self):
        self.assertEqual(self.outcome(case("WLD-2026-10-01-001", None)), cmp.NO_PARTY)


class CommandLine(unittest.TestCase):
    def run_main(self, args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                code = cmp.main(args)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.csv = Path(self.tmp.name) / "SDN.CSV"
        self.csv.write_text(CSV_TEXT, encoding="latin-1")
        self.fixtures = Path(self.tmp.name) / "f.json"
        self.fixtures.write_text(json.dumps({"cases": [
            case("WLD-2026-10-01-001", "GONE, Bob", "list_membership", "listed"),
        ]}), encoding="utf-8")

    ARGS = ["--snapshot-source", "test copy", "--snapshot-date", "2026-11-23"]

    def test_no_hit_exits_zero_and_prints_limits(self):
        code, text = self.run_main([str(self.csv), *self.ARGS, "--fixtures", str(self.fixtures)])
        self.assertEqual(code, 0)
        self.assertIn("no fixture assertion is evaluated", text)
        self.assertIn("supplied, unchecked", text)
        self.assertIn("test copy", text)
        self.assertNotIn("differs", text)
        self.assertNotIn("same as", text)

    def test_provenance_is_required(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(self.run_main([str(self.csv)])[0], 2)
            self.assertEqual(self.run_main([str(self.csv), "--snapshot-date", "2026-11-23"])[0], 2)
            self.assertEqual(self.run_main([str(self.csv), "--snapshot-source", "x"])[0], 2)

    def test_bad_inputs_exit_2(self):
        self.assertEqual(self.run_main([str(self.csv), "--snapshot-source", "x", "--snapshot-date", "nope"])[0], 2)
        self.assertEqual(self.run_main([str(Path(self.tmp.name) / "none.csv"), *self.ARGS])[0], 2)
        empty = Path(self.tmp.name) / "empty.csv"
        empty.write_text("", encoding="latin-1")
        self.assertEqual(self.run_main([str(empty), *self.ARGS])[0], 2)

    def test_committed_fixtures_load(self):
        code, text = self.run_main([str(self.csv), *self.ARGS])
        self.assertEqual(code, 0)
        self.assertIn("Summary (literal name lookups):", text)


if __name__ == "__main__":
    unittest.main()
