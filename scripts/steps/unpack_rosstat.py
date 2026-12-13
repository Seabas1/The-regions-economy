# -*- coding: utf-8 -*-
"""Распаковка архива сборника Росстата (rar -> docx) в shared/rosstat.

Архив общий для всех регионов. Если docx уже распакованы — шаг ничего не делает.
Используются те упаковщики, которые есть в системе (7-Zip, WinRAR, UnRAR).
"""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths
from source_data import valid_archive

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
P = paths.get()

ARCHIVE = P.shared_archive
OUT = Path(P.shared_docx)
CHAPTERS = {stem + ".docx" for stem in paths.ROSSTAT_CHAPTERS}

if all((OUT / name).is_file() and (OUT / name).stat().st_size > 0 for name in CHAPTERS):
    print("[skip] в кэше все %d разделов DOCX" % len(CHAPTERS))
    raise SystemExit(0)

if not valid_archive(ARCHIVE):
    raise SystemExit("нет архива %s — сначала шаг download_rosstat" % ARCHIVE)

CANDIDATES = [
    ["7z", "x", "-y", "-o{work}", ARCHIVE],
    [r"C:\Program Files\7-Zip\7z.exe", "x", "-y", "-o{work}", ARCHIVE],
    [r"C:\Program Files\WinRAR\UnRAR.exe", "x", "-y", ARCHIVE, "{work}" + os.sep],
    ["unrar", "x", "-y", ARCHIVE, "{work}" + os.sep],
    ["unar", "-f", "-o", "{work}", ARCHIVE],
    ["tar", "-xf", ARCHIVE, "-C", "{work}"],
]

for template in CANDIDATES:
    exe = template[0]
    if not (shutil.which(exe) or os.path.exists(exe)):
        continue
    with tempfile.TemporaryDirectory(dir=P.shared_rosstat) as work:
        cmd = [arg.replace("{work}", work) for arg in template]
        print("[run ]", " ".join(cmd[:2]), "...", flush=True)
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=600)
        except (OSError, subprocess.TimeoutExpired) as error:
            print("   ошибка:", error)
            continue
        extracted = {file.name: file for file in Path(work).rglob("*.docx") if file.stat().st_size > 0}
        if result.returncode == 0 and CHAPTERS <= extracted.keys():
            OUT.mkdir(exist_ok=True)
            for name, file in extracted.items():
                os.replace(file, OUT / name)
            print("[ok  ] распаковано разделов: %d" % len(CHAPTERS))
            raise SystemExit(0)
        print("   получено %d из %d разделов (код %d): %s" % (
            len(CHAPTERS & extracted.keys()), len(CHAPTERS), result.returncode, result.stderr[:200]))

raise SystemExit("не удалось распаковать архив: установите 7-Zip, WinRAR или unar")
