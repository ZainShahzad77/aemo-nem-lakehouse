"""Download AEMO NEM reports from nemweb and unpack them into a landing folder.

This module is plain Python (no Spark) so it can run in three places:
  * a Databricks notebook or job (writing to a Unity Catalog volume path),
  * your laptop (writing to a local folder you then upload),
  * a unit test (with a fake HTTP session).

How nemweb is laid out
----------------------
https://nemweb.com.au/Reports/Current/<REPORT>/ is a plain HTML directory
listing. For DispatchIS_Reports it holds one small zip per 5-minute dispatch
interval for roughly the last two days, e.g.

    PUBLIC_DISPATCHIS_202612210850_0000000555205190.zip

Each zip contains one CSV in AEMO's "MMS" format (several tables in one file,
see mms_csv.py). Older data moves to /Reports/Archive/<REPORT>/ as daily zips
that themselves contain the 5-minute zips, so extraction handles nested zips.
"""

from __future__ import annotations

import io
import os
import re
import time
import zipfile
from dataclasses import dataclass
from typing import Iterable, Iterator, Protocol
from urllib.parse import urljoin

NEMWEB_BASE = "https://nemweb.com.au"
CURRENT_DISPATCHIS = f"{NEMWEB_BASE}/Reports/Current/DispatchIS_Reports/"
ARCHIVE_DISPATCHIS = f"{NEMWEB_BASE}/Reports/Archive/DispatchIS_Reports/"

# Matches hrefs like ".../PUBLIC_DISPATCHIS_202612210850_0000000555205190.zip"
# Group 1 is the file name, group 2 is the timestamp (YYYYMMDD or YYYYMMDDHHMM).
_ZIP_HREF = re.compile(
    r'href="([^"]*?(PUBLIC_[A-Z0-9_]+?_(\d{8}(?:\d{4})?)(?:_\d+)?\.zip))"',
    re.IGNORECASE,
)

USER_AGENT = "aemo-nem-lakehouse/0.1 (portfolio project; polite downloader)"


class HttpSession(Protocol):
    """The tiny slice of requests.Session we use, so tests can fake it."""

    def get(self, url: str, timeout: float = ...) -> "HttpResponse": ...


class HttpResponse(Protocol):
    content: bytes
    text: str

    def raise_for_status(self) -> None: ...


@dataclass(frozen=True)
class RemoteFile:
    name: str        # PUBLIC_DISPATCHIS_202612210850_0000000555205190.zip
    url: str         # absolute URL
    stamp: str       # 202612210850 (or 20261221 for archive files)


def list_zip_files(listing_html: str, base_url: str) -> list[RemoteFile]:
    """Parse a nemweb directory listing into RemoteFile records, oldest first.

    SQL analogy: SELECT DISTINCT name, url, stamp FROM listing ORDER BY stamp.
    """
    seen: dict[str, RemoteFile] = {}
    for href, name, stamp in _ZIP_HREF.findall(listing_html):
        if name not in seen:
            seen[name] = RemoteFile(name=name, url=urljoin(base_url, href), stamp=stamp)
    return sorted(seen.values(), key=lambda f: (f.stamp, f.name))


def iter_csv_members(zip_bytes: bytes) -> Iterator[tuple[str, bytes]]:
    """Yield (csv_name, csv_bytes) from a zip, descending into nested zips."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            data = zf.read(info)
            lower = info.filename.lower()
            if lower.endswith(".zip"):
                yield from iter_csv_members(data)
            elif lower.endswith(".csv"):
                yield os.path.basename(info.filename), data


def landing_path_for(landing_dir: str, csv_name: str, stamp: str) -> str:
    """Partition landing files by day: <landing>/<YYYYMMDD>/<file>.CSV

    Day folders keep directory listings small, which helps Auto Loader and
    makes it easy to delete or replay one day.
    """
    return os.path.join(landing_dir, stamp[:8], csv_name)


def download_new_files(
    session: HttpSession,
    files: Iterable[RemoteFile],
    landing_dir: str,
    *,
    max_files: int | None = None,
    pause_seconds: float = 0.2,
) -> list[str]:
    """Download each zip whose CSV is not already in landing_dir; return written paths.

    Idempotent: re-running only fetches files you don't have yet, the same
    idea as INSERT ... WHERE NOT EXISTS.
    """
    written: list[str] = []
    fetched = 0
    for remote in files:
        if max_files is not None and fetched >= max_files:
            break
        # Cheap pre-check: a 5-minute zip holds one CSV named like the zip.
        expected_csv = landing_path_for(
            landing_dir, remote.name[:-4] + ".CSV", remote.stamp
        )
        if os.path.exists(expected_csv):
            continue

        resp = session.get(remote.url, timeout=60)
        if getattr(resp, "status_code", 200) == 404:
            # The oldest files in Current/ roll off every 5 minutes, so one
            # can vanish between reading the listing and downloading it.
            continue
        resp.raise_for_status()
        fetched += 1
        for csv_name, data in iter_csv_members(resp.content):
            stamp = _stamp_from_name(csv_name) or remote.stamp
            target = landing_path_for(landing_dir, csv_name, stamp)
            if os.path.exists(target):
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            # Write to a temp name then rename, so Auto Loader never sees a
            # half-written file.
            tmp = os.path.join(os.path.dirname(target), "_tmp_" + csv_name)
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, target)
            written.append(target)
        if pause_seconds:
            time.sleep(pause_seconds)  # be polite to a free public service
    return written


def _stamp_from_name(name: str) -> str | None:
    m = re.search(r"_(\d{12})_", name)
    return m.group(1) if m else None


def make_session() -> "HttpSession":
    import requests  # imported here so tests don't need it

    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    return s


def sync_current_dispatchis(
    landing_dir: str, *, max_files: int | None = None, session: HttpSession | None = None
) -> list[str]:
    """One call to pull everything new from Current/DispatchIS_Reports."""
    session = session or make_session()
    resp = session.get(CURRENT_DISPATCHIS, timeout=60)
    resp.raise_for_status()
    files = list_zip_files(resp.text, CURRENT_DISPATCHIS)
    return download_new_files(session, files, landing_dir, max_files=max_files)
