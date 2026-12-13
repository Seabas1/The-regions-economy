# -*- coding: utf-8 -*-
"""Загрузка именно того выпуска сборника, под который настроены расчёты."""
import json
import os
import shutil
import ssl
import sys
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths
from source_data import USER_AGENT, atomic_output, record_status, valid_archive

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ARCHIVE = paths.ROSSTAT_STEM + ".rar"
URL = "https://rosstat.gov.ru/storage/mediabank/" + ARCHIVE


def open_rosstat(url):
    request = Request(url, headers={"User-Agent": USER_AGENT})
    try:
        return urlopen(request, timeout=30)
    except URLError as error:
        if not isinstance(error.reason, ssl.SSLCertVerificationError):
            raise
        # Совместимость с TLS-прокси в сетях, где раньше работал загрузчик Росстата.
        return urlopen(request, timeout=30, context=ssl._create_unverified_context())


def download(url, dest):
    with open_rosstat(url) as response, atomic_output(dest, binary=True) as handle:
        expected = response.headers.get("Content-Length")
        head = response.read(8)
        if not head.startswith((b"Rar!\x1a\x07", b"PK\x03\x04")):
            raise ValueError("ответ не является архивом")
        handle.write(head)
        shutil.copyfileobj(response, handle, 1 << 20)
        if expected and handle.tell() != int(expected):
            raise ValueError("архив скачан не полностью")


def wayback(url):
    api = "https://archive.org/wayback/available?" + urlencode({"url": url})
    with open_rosstat(api) as response:
        snap = json.load(response).get("archived_snapshots", {}).get("closest", {})
    if snap.get("status") == "200":
        archived_url = snap.get("url", "").replace("http://web.archive.org/", "https://web.archive.org/")
        return archived_url if "if_/http" in archived_url else archived_url.replace("/http", "if_/http", 1)
    return None


def main():
    region = paths.get()
    dest = region.shared_archive
    status_file = os.path.join(region.shared_rosstat, "source.json")
    if valid_archive(dest):
        print("[cached] %s" % dest)
        return 0

    attempts = []
    for location in ("Росстат", "Wayback Machine"):
        url = URL
        try:
            if location == "Wayback Machine":
                url = wayback(URL)
                if not url:
                    raise ValueError("нет архивной копии")
            download(url, dest)
        except (OSError, ValueError) as error:
            attempts.append({"source": location, "url": url, "error": str(error)})
            continue
        record_status(status_file, "ready", url=url,
                      snapshot={"edition": paths.ROSSTAT_EDITION}, chosen=ARCHIVE, checked=attempts)
        return 0

    record_status(status_file, "unavailable", url=URL, checked=attempts,
                  reason="Архив выпуска %d недоступен. Положите %s и повторите запуск."
                         % (paths.ROSSTAT_EDITION, dest))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
