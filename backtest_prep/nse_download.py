from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


PRIMARY_BASE_URL = "https://nsearchives.nseindia.com"
FALLBACK_BASE_URL = "https://archives.nseindia.com"
UDIFF_PATH = "/content/fo/BhavCopy_NSE_FO_0_0_0_{day}_F_0000.csv.zip"
DEFAULT_TIMEOUT = 15.0
DEFAULT_MAX_FILES = 31
DEFAULT_MAX_BYTES = 20 * 1024 * 1024
MAX_FILES_LIMIT = 100
MAX_BYTES_LIMIT = 100 * 1024 * 1024
MAX_EXPANDED_BYTES = 100 * 1024 * 1024


class NseDownloadError(RuntimeError):
    pass


def _parse_date(value):
    text = str(value).strip()
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"invalid NSE date: {value}; expected YYYY-MM-DD") from exc
    if parsed.isoformat() != text:
        raise ValueError(f"invalid NSE date: {value}; expected YYYY-MM-DD")
    return parsed


def udiff_urls(value):
    day = _parse_date(value).strftime("%Y%m%d")
    path = UDIFF_PATH.format(day=day)
    return [f"{PRIMARY_BASE_URL}{path}", f"{FALLBACK_BASE_URL}{path}"]


def _fetch(url, opener, timeout, max_bytes):
    request = Request(url, headers={"Accept": "application/zip"}, method="GET")
    with opener(request, timeout=timeout) as response:
        payload = response.read(max_bytes + 1)
    if len(payload) > max_bytes:
        raise ValueError(f"UDiFF download exceeds {max_bytes} bytes: {url}")
    return payload


def _validate_udiff_zip(payload):
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        members = [member for member in archive.infolist() if not member.is_dir()]
        if not members:
            raise ValueError("UDiFF ZIP contains no CSV member")
        member = members[0]
        if member.file_size > MAX_EXPANDED_BYTES:
            raise ValueError("UDiFF ZIP expands beyond the bounded size")
        with archive.open(member) as handle:
            header = handle.read(4096).decode("utf-8-sig", errors="replace")
    if not header.splitlines() or not header.splitlines()[0].startswith("TradDt"):
        raise ValueError("UDiFF ZIP does not contain a UDiFF CSV header")


def _write_atomic(path, payload):
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_bytes(payload)
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _validate_limits(dates, timeout, max_files, max_bytes):
    if isinstance(dates, str):
        dates = [dates]
    dates = list(dates)
    if not dates:
        raise ValueError("at least one explicit NSE date is required")
    if not isinstance(max_files, int) or not 1 <= max_files <= MAX_FILES_LIMIT:
        raise ValueError(f"max_files must be between 1 and {MAX_FILES_LIMIT}")
    if len(dates) > max_files:
        raise ValueError(f"download is limited to {max_files} explicit dates")
    if not isinstance(max_bytes, int) or not 1 <= max_bytes <= MAX_BYTES_LIMIT:
        raise ValueError(f"max_bytes must be between 1 and {MAX_BYTES_LIMIT}")
    if not isinstance(timeout, (int, float)) or not 0 < timeout <= 60:
        raise ValueError("timeout must be greater than 0 and at most 60 seconds")
    parsed = [_parse_date(value) for value in dates]
    if len({item.isoformat() for item in parsed}) != len(parsed):
        raise ValueError("duplicate NSE dates are not allowed")
    return parsed


def download_nse_udiff(
    dates,
    output_directory,
    *,
    opener=None,
    timeout=DEFAULT_TIMEOUT,
    max_files=DEFAULT_MAX_FILES,
    max_bytes=DEFAULT_MAX_BYTES,
    manifest=None,
):
    parsed_dates = _validate_limits(dates, timeout, max_files, max_bytes)
    output = Path(output_directory)
    output.mkdir(parents=True, exist_ok=True)
    opener = opener or urlopen
    records = []
    for parsed in parsed_dates:
        day = parsed.isoformat()
        compact = parsed.strftime("%Y%m%d")
        target = output / f"BhavCopy_NSE_FO_0_0_0_{compact}_F_0000.csv.zip"
        errors = []
        for url in udiff_urls(day):
            try:
                payload = _fetch(url, opener, timeout, max_bytes)
                _validate_udiff_zip(payload)
            except (HTTPError, URLError, TimeoutError, OSError, ValueError, zipfile.BadZipFile) as error:
                errors.append(f"{url}: {error}")
                continue
            _write_atomic(target, payload)
            records.append(
                {
                    "date": day,
                    "source": url,
                    "path": str(target),
                    "bytes": len(payload),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                }
            )
            break
        else:
            raise NseDownloadError(
                f"unable to download official NSE UDiFF for {day}: " + " | ".join(errors)
            )
    if manifest is not None:
        manifest_path = Path(manifest)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
    return records
