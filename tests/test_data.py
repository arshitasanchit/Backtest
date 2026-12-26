import csv
import tempfile
import unittest
from pathlib import Path

from backtest_prep.data import load_snapshots_csv, load_trades_csv


class DataTests(unittest.TestCase):
    def test_quote_and_trade_loaders(self):
        with tempfile.TemporaryDirectory() as directory:
            quote_path = Path(directory) / "quotes.csv"
            with quote_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["timestamp", "underlying", "expiry", "spot", "strike", "option_type", "bid", "ask", "last", "oi", "volume", "delta"])
                writer.writeheader()
                writer.writerow({"timestamp": "2026-01-01 09:30", "underlying": "NIFTY", "expiry": "2026-01-29", "spot": "24000", "strike": "24000", "option_type": "CE", "bid": "90", "ask": "110", "last": "100", "oi": "1000", "volume": "500", "delta": "0.5"})
            snapshots = load_snapshots_csv(quote_path)
            self.assertEqual(len(snapshots), 1)
            self.assertEqual(snapshots[0].quotes[0].mid, 100)
            trade_path = Path(directory) / "trades.csv"
            with trade_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["strategy", "entry_time", "exit_time", "symbol", "quantity", "gross_pnl", "fees"])
                writer.writeheader()
                writer.writerow({"strategy": "synthetic", "entry_time": "2026-01-01 09:30", "exit_time": "2026-01-01 10:30", "symbol": "TEST", "quantity": "10", "gross_pnl": "100", "fees": "10"})
            trades = load_trades_csv(trade_path)
            self.assertEqual(trades[0].net_pnl, 90)

    def test_optional_forward_and_blank_quotes(self):
        with tempfile.TemporaryDirectory() as directory:
            quote_path = Path(directory) / "quotes.csv"
            fields = ["timestamp", "underlying", "expiry", "spot", "forward", "strike", "option_type", "bid", "ask", "last", "oi", "volume", "delta"]
            with quote_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                writer.writerow({"timestamp": "2026-01-01 09:30", "underlying": "NIFTY", "expiry": "2026-01-29", "spot": "24000", "forward": "24100", "strike": "24000", "option_type": "CE", "bid": "", "ask": "", "last": "100", "oi": "1000", "volume": "500", "delta": "0.5"})
            snapshot = load_snapshots_csv(quote_path)[0]
            self.assertEqual(snapshot.forward, 24100)
            self.assertEqual(snapshot.atm, 24100)
            self.assertEqual(snapshot.quotes[0].mid, 100)


if __name__ == "__main__":
    unittest.main()
