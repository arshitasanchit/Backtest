import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from backtest_prep.cli import main
from backtest_prep.membership import load_membership_rows, members_on, membership_result


FNO_CSV = """symbol,valid_from,valid_to,source,source_url,circular_no,notes
RELIANCE,2014-01-01,,circular,https://example.invalid/reliance,NSE/FAOP/1,
OLD,2020-01-01,2024-01-01,circular,https://example.invalid/old,NSE/FAOP/2,
ZOMATO,2024-11-29,,circular,https://example.invalid/zomato,NSE/FAOP/3,
FUTURE,2026-01-01,,circular,https://example.invalid/future,NSE/FAOP/4,
"""

INDEX_CSV = """index_id,index_name,symbol,valid_from,valid_to,weightage,source,source_url,notes
217,Nifty 50,ACC,2014-01-01,2017-09-29,,snapshot_floor,,
217,Nifty 50,ADANIENT,2022-09-30,,,press_release,,
218,Nifty Next 50,ACC,2014-01-01,,,snapshot_floor,,
"""


class MembershipTests(unittest.TestCase):
    def write_csv(self, directory, content, name="membership.csv"):
        path = Path(directory) / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_fno_intervals_are_half_open_and_symbol_filter_works(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_csv(directory, FNO_CSV)
            rows = load_membership_rows(path)
            self.assertEqual(
                [row["symbol"] for row in members_on(rows, "2024-01-01")],
                ["RELIANCE"],
            )
            self.assertEqual(
                [row["symbol"] for row in members_on(rows, "2023-12-31")],
                ["OLD", "RELIANCE"],
            )
            self.assertEqual(
                [row["symbol"] for row in members_on(rows, "2024-11-29")],
                ["RELIANCE", "ZOMATO"],
            )
            self.assertEqual(
                [row["symbol"] for row in members_on(rows, "2025-01-01", symbol="zomato")],
                ["ZOMATO"],
            )
            result = membership_result(path, "2024-01-01")
            self.assertFalse(result["paper_eligible"])
            self.assertFalse(result["option_chain_data"])
            self.assertEqual(result["count"], 1)

    def test_index_filter_uses_requested_index_and_dates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_csv(directory, INDEX_CSV)
            rows = load_membership_rows(path)
            selected = members_on(rows, "2023-01-01", index="nifty 50")
            self.assertEqual([row["symbol"] for row in selected], ["ADANIENT"])
            selected = members_on(rows, "2023-01-01", index="Nifty Next 50", symbol="ACC")
            self.assertEqual([row["symbol"] for row in selected], ["ACC"])
            self.assertEqual(members_on(rows, "2023-01-01", index="Nifty 50", symbol="ACC"), [])

    def test_invalid_schema_dates_and_index_filter_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = self.write_csv(directory, "symbol,valid_from\nRELIANCE,2024-01-01\n", "missing.csv")
            with self.assertRaisesRegex(ValueError, "missing columns"):
                load_membership_rows(missing)
            invalid = self.write_csv(
                directory,
                "symbol,valid_from,valid_to\nRELIANCE,not-a-date,\n",
                "invalid.csv",
            )
            with self.assertRaisesRegex(ValueError, "invalid row 2 valid_from"):
                load_membership_rows(invalid)
            reversed_interval = self.write_csv(
                directory,
                "symbol,valid_from,valid_to\nRELIANCE,2024-02-01,2024-01-01\n",
                "reversed.csv",
            )
            with self.assertRaisesRegex(ValueError, "valid_to must be after"):
                load_membership_rows(reversed_interval)
            fno = self.write_csv(directory, FNO_CSV, "fno.csv")
            with self.assertRaisesRegex(ValueError, "index filter requires"):
                members_on(load_membership_rows(fno), "2024-01-01", index="Nifty 50")

    def test_cli_writes_membership_json_and_summary(self):
        with tempfile.TemporaryDirectory() as directory:
            source = self.write_csv(directory, FNO_CSV)
            output = Path(directory) / "members.json"
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                main(
                    [
                        "nse-membership",
                        str(source),
                        "--as-of",
                        "2024-01-01",
                        "--output",
                        str(output),
                    ]
                )
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(payload["symbols"], ["RELIANCE"])
            self.assertEqual(payload["count"], 1)
            self.assertEqual(json.loads(stdout.getvalue())["count"], 1)


if __name__ == "__main__":
    unittest.main()
