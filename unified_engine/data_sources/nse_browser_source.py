"""NSE Browser-based data source.

Uses blood-browser + api-anything to access NSE public APIs
that may be blocked for direct HTTP clients in some environments.

Discovered endpoints (via api-anything capture):
- /api/marketStatus — market open/close status, index prices
- /api/regulatorymodulestatus — regulatory module status
- /api/eventnotification — event notifications

Requires: blood-browser installed (see context-dot-dev/blood-browser)
"""
import json
import logging
import subprocess
import tempfile
import os
from datetime import date, datetime
from typing import Optional

import pandas as pd

from .base import DataSource, OptionChainData, HistoricalData

log = logging.getLogger(__name__)


class NSEBrowserSource(DataSource):
    """Data source using blood-browser to access NSE public APIs.

    This source works when direct HTTP clients are blocked by NSE,
    by routing requests through a headless browser.
    """

    BASE_URL = "https://www.nseindia.in"

    def __init__(self):
        self._available = self._check_blood_browser()
        if not self._available:
            log.warning("blood-browser not found. Install from: https://github.com/context-dot-dev/blood-browser")

    def _check_blood_browser(self) -> bool:
        try:
            result = subprocess.run(
                ["blood-browser", "version"],
                capture_output=True, timeout=10,
            )
            return result.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False

    @property
    def name(self) -> str:
        return "NSEBrowser"

    def _check(self):
        if not self._available:
            raise RuntimeError("blood-browser is not available")

    def _fetch_via_browser(self, endpoint: str) -> Optional[dict]:
        """Fetch data from NSE API endpoint via blood-browser.

        Uses a JavaScript snippet that blood-browser executes
        in a real browser context, bypassing CORS restrictions.
        """
        self._check()
        url = f"{self.BASE_URL}{endpoint}"

        js_code = f"""
await page.goto("{self.BASE_URL}");
const result = await page.evaluate(async (u) => {{
  try {{
    const resp = await fetch(u, {{ headers: {{ 'Accept': 'application/json' }} }});
    const text = await resp.text();
    return text.substring(0, 50000);
  }} catch (e) {{
    return JSON.stringify({{ error: e.message }});
  }}
}}, "{url}");
return result;
"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.js', delete=False) as f:
            f.write(js_code)
            js_file = f.name

        try:
            result = subprocess.run(
                ["blood-browser", "run", js_file],
                capture_output=True, timeout=30, text=True,
            )
            if result.returncode == 0 and result.stdout.strip():
                output = result.stdout.strip()
                # Try to parse as JSON
                try:
                    return json.loads(output)
                except json.JSONDecodeError:
                    log.warning(f"Non-JSON response from {endpoint}: {output[:200]}")
                    return None
            else:
                log.warning(f"blood-browser failed: {result.stderr[:200]}")
                return None
        except subprocess.TimeoutExpired:
            log.warning(f"blood-browser timeout for {endpoint}")
            return None
        finally:
            os.unlink(js_file)

    def get_market_status(self) -> Optional[dict]:
        """Get NSE market open/close status."""
        return self._fetch_via_browser("/api/marketStatus")

    def get_regulatory_status(self) -> Optional[dict]:
        """Get NSE regulatory module status."""
        return self._fetch_via_browser("/api/regulatorymodulestatus")

    def get_event_notifications(self) -> Optional[dict]:
        """Get NSE event notifications."""
        return self._fetch_via_browser("/api/eventnotification")

    def get_quote(self, symbol: str) -> dict:
        """Get quote via market status data."""
        status = self.get_market_status()
        if status and "marketState" in status:
            for m in status["marketState"]:
                if m.get("market") == "Capital Market" and m.get("index") == "NIFTY 50":
                    return {
                        "symbol": symbol,
                        "last_price": m.get("last", 0),
                        "change": m.get("variation", 0),
                        "change_percent": m.get("percentChange", 0),
                        "market_status": m.get("marketStatus", "Unknown"),
                    }
        return {"symbol": symbol, "last_price": 0}

    # -- Unimplemented (require specific endpoints) ---

    def get_option_chain(
        self, symbol: str, expiry_date: Optional[str] = None
    ) -> OptionChainData:
        raise NotImplementedError(
            "Option chain via browser not yet implemented. "
            "Use NseIndiaApi or jugaad-data instead."
        )

    def get_historical_data(
        self, symbol: str, from_date: date, to_date: date, timeframe: str = "1d"
    ) -> HistoricalData:
        raise NotImplementedError(
            "Historical data via browser not yet implemented. "
            "NSE redirects historical data pages."
        )
