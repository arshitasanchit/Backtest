import tempfile
import unittest
from pathlib import Path

from backtest_prep.data import load_snapshots_csv
from backtest_prep.nse_snapshot import snapshot_from_nse_option_chain, write_snapshot_csv


def nse_row(**changes):
    row = {
        "strike": 24000,
        "expiry": "29-Dec-2026",
        "callBid": 90,
        "callAsk": 110,
        "callLast": 100,
        "callOI": 1000.5,
        "callVolume": 500,
        "callIV": 25.5,
        "callUnderlying": 24000,
        "putBid": 80,
        "putAsk": 100,
        "putLast": 90,
        "putOI": 2000,
        "putVolume": 600,
        "putIV": 26.5,
        "putUnderlying": 24000,
    }
    row.update(changes)
    return row


class NseSnapshotTests(unittest.TestCase):
    def test_nse_rows_become_normalized_snapshot(self):
        snapshot = snapshot_from_nse_option_chain(
            {"data": [nse_row()]},
            timestamp="2026-12-24T15:50",
            forward=24100,
        )
        self.assertEqual(snapshot.timestamp, "2026-12-24 15:50:00")
        self.assertEqual(snapshot.expiry, "2026-12-29")
        self.assertEqual(snapshot.spot, 24000)
        self.assertEqual(snapshot.atm, 24100)
        self.assertEqual(len(snapshot.quotes), 2)
        call = next(quote for quote in snapshot.quotes if quote.option_type == "CE")
        self.assertEqual(call.oi, 1000.5)
        self.assertEqual(call.iv, 25.5)
        self.assertEqual(call.mid, 100)

    def test_zero_price_zero_oi_side_is_skipped(self):
        snapshot = snapshot_from_nse_option_chain(
            [nse_row(callBid=0, callAsk=0, callLast=0, callOI=0)],
            timestamp="2026-12-24 15:50:00",
        )
        self.assertEqual([quote.option_type for quote in snapshot.quotes], ["PE"])

    def test_oi_without_executable_price_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "OI but no executable price"):
            snapshot_from_nse_option_chain(
                [nse_row(callBid=0, callAsk=0, callLast=0, callOI=10)],
                timestamp="2026-12-24 15:50:00",
            )

    def test_csv_round_trip_preserves_fractional_oi_and_iv(self):
        snapshot = snapshot_from_nse_option_chain(
            [nse_row()],
            timestamp="2026-12-24 15:50:00",
            forward=24100,
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.csv"
            write_snapshot_csv(snapshot, path)
            loaded = load_snapshots_csv(path)[0]
        self.assertEqual(loaded.forward, 24100)
        self.assertEqual(loaded.quotes[0].oi, 1000.5)
        self.assertEqual(loaded.quotes[0].iv, 25.5)

    def test_nested_v3_rows_become_normalized_snapshot(self):
        row = {
            "strikePrice": 24000,
            "expiryDates": "29-Dec-2026",
            "CE": {
                "buyPrice1": 90,
                "sellPrice1": 110,
                "lastPrice": 100,
                "openInterest": 1000.5,
                "totalTradedVolume": 500,
                "impliedVolatility": 25.5,
                "underlyingValue": 24000,
            },
            "PE": {
                "buyPrice1": 80,
                "sellPrice1": 100,
                "lastPrice": 90,
                "openInterest": 2000,
                "totalTradedVolume": 600,
                "impliedVolatility": 26.5,
                "underlyingValue": 24000,
            },
        }
        snapshot = snapshot_from_nse_option_chain(
            {"records": {"data": [row]}},
            timestamp="2026-12-24 15:50:00",
            forward=24100,
        )
        self.assertEqual(snapshot.expiry, "2026-12-29")
        self.assertEqual(snapshot.spot, 24000)
        self.assertEqual(len(snapshot.quotes), 2)
        self.assertEqual(snapshot.quotes[0].oi, 1000.5)

    def test_inconsistent_expiry_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "exactly one expiry"):
            snapshot_from_nse_option_chain(
                [nse_row(), nse_row(strike=24100, expiry="30-Dec-2026")],
                timestamp="2026-12-24 15:50:00",
            )


if __name__ == "__main__":
    unittest.main()
