import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from backtest_prep.cli import main
from backtest_prep.nse_download import (
    NseDownloadError,
    download_nse_udiff,
    udiff_urls,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self, limit=-1):
        if limit < 0:
            return self.payload
        return self.payload[:limit]


def udiff_zip():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "BhavCopy_NSE_FO_0_0_0_20260915_F_0000.csv",
            "TradDt,XpryDt,TckrSymb\n2026-09-15,2026-09-29,NIFTY\n",
        )
    return buffer.getvalue()


class NseDownloadTests(unittest.TestCase):
    def test_url_construction_and_invalid_date(self):
        self.assertEqual(
            udiff_urls("2026-09-15"),
            [
                "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_20260915_F_0000.csv.zip",
                "https://archives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_20260915_F_0000.csv.zip",
            ],
        )
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            udiff_urls("2026-9-5")
        with self.assertRaisesRegex(ValueError, "invalid NSE date"):
            udiff_urls("2026-02-30")

    def test_download_writes_atomic_file_and_checksum_manifest(self):
        payload = udiff_zip()
        captured = {}

        def opener(request, timeout):
            captured["url"] = request.full_url
            captured["method"] = request.get_method()
            captured["timeout"] = timeout
            return FakeResponse(payload)

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "nse"
            manifest = Path(directory) / "manifest.json"
            records = download_nse_udiff(
                ["2026-09-15"],
                output,
                opener=opener,
                timeout=7,
                manifest=manifest,
            )
            target = output / "BhavCopy_NSE_FO_0_0_0_20260915_F_0000.csv.zip"
            self.assertEqual(target.read_bytes(), payload)
            self.assertEqual(json.loads(manifest.read_text(encoding="utf-8")), records)
        self.assertEqual(captured["method"], "GET")
        self.assertEqual(captured["timeout"], 7)
        self.assertEqual(captured["url"], udiff_urls("2026-09-15")[0])
        self.assertEqual(records[0]["bytes"], len(payload))
        self.assertEqual(records[0]["sha256"], hashlib.sha256(payload).hexdigest())

    def test_fallback_is_used_after_primary_http_error(self):
        payload = udiff_zip()
        calls = []

        def opener(request, timeout):
            calls.append(request.full_url)
            if len(calls) == 1:
                raise HTTPError(request.full_url, 503, "unavailable", {}, None)
            return FakeResponse(payload)

        with tempfile.TemporaryDirectory() as directory:
            records = download_nse_udiff(["2026-09-15"], directory, opener=opener)
        self.assertEqual(calls, udiff_urls("2026-09-15"))
        self.assertEqual(records[0]["source"], udiff_urls("2026-09-15")[1])

    def test_http_errors_are_bounded_and_do_not_save_files(self):
        calls = []

        def opener(request, timeout):
            calls.append(request.full_url)
            raise HTTPError(request.full_url, 404, "not found", {}, None)

        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(NseDownloadError):
                download_nse_udiff(["2026-09-15"], directory, opener=opener)
            self.assertEqual(list(Path(directory).iterdir()), [])
        self.assertEqual(calls, udiff_urls("2026-09-15"))

    def test_invalid_zip_is_not_saved_and_fallback_is_attempted(self):
        calls = []

        def opener(request, timeout):
            calls.append(request.full_url)
            if len(calls) == 1:
                return FakeResponse(b"not a zip")
            return FakeResponse(udiff_zip())

        with tempfile.TemporaryDirectory() as directory:
            records = download_nse_udiff(["2026-09-15"], directory, opener=opener)
        self.assertEqual(len(calls), 2)
        self.assertEqual(records[0]["source"], udiff_urls("2026-09-15")[1])

    def test_invalid_dates_and_limits_do_not_call_network(self):
        def opener(request, timeout):
            raise AssertionError("network opener must not be called")

        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "invalid NSE date"):
                download_nse_udiff(["not-a-date"], directory, opener=opener)
            with self.assertRaisesRegex(ValueError, "at least one"):
                download_nse_udiff([], directory, opener=opener)
            with self.assertRaisesRegex(ValueError, "max_files"):
                download_nse_udiff(["2026-09-15"], directory, opener=opener, max_files=0)
            with self.assertRaisesRegex(ValueError, "timeout"):
                download_nse_udiff(["2026-09-15"], directory, opener=opener, timeout=0)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                download_nse_udiff(
                    ["2026-09-15", "2026-09-15"], directory, opener=opener
                )

    def test_response_size_is_bounded(self):
        def opener(request, timeout):
            return FakeResponse(b"x" * 100)

        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(NseDownloadError):
                download_nse_udiff(
                    ["2026-09-15"], directory, opener=opener, max_bytes=10
                )

    def test_cli_passes_bounded_arguments_without_network(self):
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "backtest_prep.nse_download.download_nse_udiff",
                return_value=[{"bytes": 12}],
            ) as download:
                with redirect_stdout(output):
                    main(
                        [
                            "download-nse-udiff",
                            "2026-09-15",
                            "--output",
                            directory,
                            "--timeout",
                            "7",
                            "--max-files",
                            "2",
                            "--max-bytes",
                            "1000",
                        ]
                    )
        self.assertEqual(download.call_args.args[0], ["2026-09-15"])
        self.assertEqual(download.call_args.args[1], directory)
        self.assertEqual(download.call_args.kwargs["timeout"], 7)
        self.assertEqual(download.call_args.kwargs["max_files"], 2)
        self.assertEqual(download.call_args.kwargs["max_bytes"], 1000)
        self.assertEqual(json.loads(output.getvalue())["files"], 1)


if __name__ == "__main__":
    unittest.main()
