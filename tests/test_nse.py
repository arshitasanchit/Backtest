import unittest

from backtest_prep.nse import build_proxy_trade, monthly_expiry_from_rows


def option_row(strike, option_type, close, oi, expiry="2026-01-29", lot=65):
    return {
        "TckrSymb": "NIFTY",
        "FinInstrmTp": "IDO",
        "XpryDt": expiry,
        "OptnTp": option_type,
        "StrkPric": str(strike),
        "ClsPric": str(close),
        "OpnIntrst": str(oi),
        "TtlTradgVol": "100",
        "NewBrdLotQty": str(lot),
        "UndrlygPric": "23000",
    }


def future_row(expiry="2026-01-29"):
    return {
        "TckrSymb": "NIFTY",
        "FinInstrmTp": "IDF",
        "XpryDt": expiry,
        "ClsPric": "24000",
    }


class NseEodProxyTests(unittest.TestCase):
    def test_monthly_future_atm_selection_and_official_lot_size(self):
        entry_rows = []
        for strike, call_oi, put_oi in [(23900, 100, 1000), (24000, 1000, 100), (24100, 100, 100)]:
            entry_rows.append(option_row(strike, "CE", 100, call_oi))
            entry_rows.append(option_row(strike, "PE", 100, put_oi))
        entry_rows.append(option_row(25200, "CE", 20, 0))
        exit_rows = [option_row(25200, "CE", 5, 0)]
        result = build_proxy_trade(
            entry_rows,
            exit_rows,
            [future_row()],
            "2026-01-15 15:00:00",
            "2026-01-29 15:15:00",
            975,
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["max_pain"], 24000)
        self.assertEqual(result["atm_future"], 24000)
        self.assertEqual(result["strike"], 25200)
        self.assertEqual(result["lot_size"], 65)
        self.assertEqual(result["proxy_gross_pnl"], 975)
        self.assertEqual(result["difference_from_published"], 0)

    def test_official_calendar_preserves_holiday_shifted_expiry(self):
        rows = [future_row("2026-03-30"), future_row("2026-04-28")]
        self.assertEqual(monthly_expiry_from_rows(rows, "2026-03-16"), "2026-03-30")

    def test_missing_monthly_future_is_skipped(self):
        result = build_proxy_trade(
            [option_row(25200, "CE", 20, 0)],
            [option_row(25200, "CE", 5, 0)],
            [],
            "2026-01-15 15:00:00",
            "2026-01-29 15:15:00",
            975,
        )
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["reason"], "monthly contract or future missing")


if __name__ == "__main__":
    unittest.main()
