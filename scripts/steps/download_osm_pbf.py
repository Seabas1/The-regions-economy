# -*- coding: utf-8 -*-
"""Скачивание выгрузки OpenStreetMap по федеральному округу региона.

Выгрузка общая для всех регионов округа (лежит в shared/osm), поэтому качается
один раз. Размер файла — сотни мегабайт, это самая долгая загрузка в пайплайне.
"""
import os, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths
from source_data import USER_AGENT, atomic_output, valid_pbf

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
P = paths.get()

DEST = P.pbf
os.makedirs(os.path.dirname(DEST), exist_ok=True)


if valid_pbf(DEST):
    print("[skip] уже скачано: %s (%.1f МБ)" % (DEST, os.path.getsize(DEST) / 1e6))
else:
    import ssl, urllib.request

    ctx = ssl.create_default_context()
    print("[get ] %s -> %s" % (P.district_url, DEST), flush=True)
    req = urllib.request.Request(P.district_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120, context=ctx) as r, atomic_output(DEST, binary=True) as f:
        total = int(r.headers.get("Content-Length") or 0)
        head = r.read(64)
        if head[4:15] != b"\x0a\x09OSMHeader":
            raise SystemExit("сервер не вернул PBF")
        f.write(head)
        shutil.copyfileobj(r, f, 1 << 20)
        if total and f.tell() != total:
            raise SystemExit("PBF скачан не полностью")
    print("[ok  ] %.1f МБ" % (os.path.getsize(DEST) / 1e6))
