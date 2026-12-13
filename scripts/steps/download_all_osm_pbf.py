# -*- coding: utf-8 -*-
"""Скачивание выгрузок OpenStreetMap по всем федеральным округам в shared/osm.

Полный набор нужен, чтобы любой регион из config/regions.json собирался без
докачки: выгрузка одна на округ, поэтому для Владимирской нужен Центральный,
для Новосибирской — Сибирский и так далее.

Качает через curl сегментами: Geofabrik отдаёт файл редиректом на датированное
имя и ограничивает скорость одного соединения (~160 КБ/с), поэтому файл режется
на части по 8 параллельных соединений с Range (проверено: 4 потока дают 764 КБ/с
вместо 160). Уже скачанный префикс не выбрасывается: докачка продолжается с него,
а недокачанные сегменты перезапрашиваются.

Запуск:
    python scripts/steps/download_all_osm_pbf.py            # только недостающие
    python scripts/steps/download_all_osm_pbf.py --force    # перекачать всё
    python scripts/steps/download_all_osm_pbf.py --only central-fed-district
    python scripts/steps/download_all_osm_pbf.py --segs 12  # число соединений
"""
import os, subprocess, sys, threading, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
CFG = paths.load_config()
OSM = os.path.join(paths.SHARED, "osm")
os.makedirs(OSM, exist_ok=True)

FORCE = "--force" in sys.argv
ONLY = None
SEGS = 8
for i, a in enumerate(sys.argv):
    if a == "--only" and i + 1 < len(sys.argv):
        ONLY = sys.argv[i + 1]
    elif a.startswith("--only="):
        ONLY = a.split("=", 1)[1]
    elif a == "--segs" and i + 1 < len(sys.argv):
        SEGS = max(1, int(sys.argv[i + 1]))


def human(n):
    for u in ["Б", "КБ", "МБ", "ГБ"]:
        if n < 1024 or u == "ГБ":
            return "%.1f %s" % (n, u)
        n /= 1024.0


def expected_size(url):
    """Размер файла по Content-Length (curl -I идёт по редиректам)."""
    out = subprocess.run(["curl", "-k", "-sIL", "--max-time", "60", url],
                         capture_output=True, text=True, errors="replace").stdout
    size = 0
    for line in out.splitlines():
        if line.lower().startswith("content-length:"):
            try:
                size = int(line.split(":", 1)[1].strip())
            except ValueError:
                pass
    return size


def is_pbf(path):
    if not os.path.exists(path) or os.path.getsize(path) < 50 * 1024 * 1024:
        return False
    with open(path, "rb") as f:
        return not f.read(1).startswith(b"<")


def valid(path, url=None):
    if not is_pbf(path):
        return False
    if url:
        want = expected_size(url)
        if want and os.path.getsize(path) != want:
            return False
    return True


def seg_name(dest, idx):
    return "%s.seg%d" % (dest, idx)


def clean_segs(dest):
    for f in os.listdir(os.path.dirname(dest)):
        if f.startswith(os.path.basename(dest) + ".seg"):
            try:
                os.remove(os.path.join(os.path.dirname(dest), f))
            except OSError:
                pass


def fetch_segment(url, start, end, out, tries=5):
    """Один сегмент [start, end] с докачкой внутри себя."""
    want = end - start + 1
    for attempt in range(1, tries + 1):
        have = os.path.getsize(out) if os.path.exists(out) else 0
        if have >= want:
            return True
        s = start + have
        proc = subprocess.run(["curl", "-k", "-L", "-sS", "-r", "%d-%d" % (s, end),
                               "--max-time", "3600", "-o", out, url],
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if proc.returncode == 0 and os.path.exists(out) and os.path.getsize(out) >= want:
            return True
        time.sleep(3)
    return os.path.exists(out) and os.path.getsize(out) >= want


def download(url, dest, total=None, segs=SEGS):
    total = total or expected_size(url)
    if not total:
        print("   размер неизвестен, качаю одним потоком", flush=True)
        return download_single(url, dest)

    have = os.path.getsize(dest) if os.path.exists(dest) else 0
    if have > total:
        print("   файл больше ожидаемого — качаю заново", flush=True)
        os.remove(dest)
        have = 0
    if have == total:
        return True

    rest = total - have
    n = max(1, min(segs, rest // (8 * 1024 * 1024) + 1))
    step = rest // n
    spans, pos = [], have
    for i in range(n):
        end = total - 1 if i == n - 1 else pos + step - 1
        spans.append((i, pos, end))
        pos = end + 1

    print("   уже есть %s, осталось %s, сегментов %d" % (human(have), human(rest), len(spans)), flush=True)

    errors = []

    def worker(idx, start, end):
        if not fetch_segment(url, start, end, seg_name(dest, idx)):
            errors.append(idx)

    threads = [threading.Thread(target=worker, args=s) for s in spans]
    for t in threads:
        t.start()

    base = have
    last = -1
    while any(t.is_alive() for t in threads):
        time.sleep(20)
        done = base + sum(os.path.getsize(seg_name(dest, i)) for i, _, _ in spans
                          if os.path.exists(seg_name(dest, i)))
        if done - last >= 150 * 1024 * 1024:
            last = done
            print("   %8s / %s" % (human(done), human(total)), flush=True)
    for t in threads:
        t.join()

    if errors:
        print("   не докачаны сегменты: %s" % errors, flush=True)
        return False

    with open(dest, "ab") as out:
        for i, _, _ in spans:
            with open(seg_name(dest, i), "rb") as src:
                while True:
                    chunk = src.read(1 << 22)
                    if not chunk:
                        break
                    out.write(chunk)
            os.remove(seg_name(dest, i))

    ok = os.path.getsize(dest) == total
    if not ok:
        print("   после склейки %s вместо %s" % (human(os.path.getsize(dest)), human(total)), flush=True)
    return ok


def download_single(url, dest):
    have = os.path.getsize(dest) if os.path.exists(dest) else 0
    args = ["curl", "-k", "-L", "-sS"]
    if have:
        args += ["-C", "-"]
    args += ["--retry", "5", "--retry-delay", "3", "--retry-all-errors",
             "--max-time", "7200", "-o", dest, url]
    proc = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return proc.returncode == 0


def main():
    todo = []
    for slug, d in CFG["districts"].items():
        if ONLY and slug != ONLY:
            continue
        url = d["url"]
        dest = os.path.join(OSM, os.path.basename(url))
        if not FORCE and valid(dest, url):
            print("[skip] %-28s %-42s %s" % (slug, os.path.basename(dest), human(os.path.getsize(dest))))
            continue
        todo.append((slug, url, dest))

    if not todo:
        print("\nвсе выгрузки на месте")
        return 0

    print("\nк скачиванию: %d округов, соединений на файл: %d" % (len(todo), SEGS))
    ok, bad = 0, []
    for i, (slug, url, dest) in enumerate(todo, 1):
        total = expected_size(url)
        print("\n[%d/%d] %s (%s)" % (i, len(todo), slug, human(total) if total else "размер неизвестен"), flush=True)
        if download(url, dest, total) and valid(dest, url):
            print("[ok  ] %-28s %s" % (slug, human(os.path.getsize(dest))))
            ok += 1
        else:
            bad.append(slug)
            have = os.path.getsize(dest) if os.path.exists(dest) else 0
            print("[err ] %s: скачано %s (повторный запуск продолжит)" % (slug, human(have)))

    print("\nитог: скачано %d, ошибок %d" % (ok, len(bad)))
    if bad:
        print("не удалось:", ", ".join(bad))
        return 1
    files = [f for f in os.listdir(OSM) if f.endswith(".pbf")]
    print("файлов в shared/osm: %d, общий размер %s"
          % (len(files), human(sum(os.path.getsize(os.path.join(OSM, f)) for f in files))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
