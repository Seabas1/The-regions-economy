# -*- coding: utf-8 -*-
"""Единый вход в пайплайн: сбор -> парсинг -> аналитика -> каталог/карточка региона.

Регион обязателен: если он не указан ключом --region, скрипт спросит его сам.

Примеры:
    python scripts/run.py --region "Ульяновская область"   # по названию
    python scripts/run.py --region ulyanovskaya            # по слагу из реестра
    python scripts/run.py                                   # спросит регион (с примером ввода)
    python scripts/run.py --from vacancies         # начиная с этапа (остальное пропустится)
    python scripts/run.py --only overview,finance  # только выбранные этапы
    python scripts/run.py --force                  # пересчитать всё, даже если файлы есть
    python scripts/run.py --list                   # список этапов
    python scripts/run.py --list-regions           # список регионов из config/regions.json

Этапы пропускаются, если их результат уже на месте: повторный запуск не качает
и не парсит заново. Каждый прогон пишет манифест в runs/.
"""
import argparse, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import paths
from source_data import (REGIONAL_SOURCES, read_json, record_status, source_status, valid_archive,
                         valid_pbf, write_json)

# Регион выбирается в main(): --region -> переменная окружения REGION -> ввод с клавиатуры.
P = None
PY = sys.executable
RUNS = os.path.join(ROOT, "runs")

# (id, описание, скрипт, ключевой результат)
STAGES = [
    ("download_rosstat", "получить архив сборника Росстата 2025",        "steps/download_rosstat.py",     "shared_archive"),
    ("unpack",         "распаковать архив сборника (rar -> docx)",       "steps/unpack_rosstat.py",       "shared_docx"),
    ("rosstat_text",   "перевести разделы DOCX в текст",                "steps/rosstat_docx_to_text.py", "shared_txt"),
    ("rosstat_region", "отобрать таблицы со строкой региона",           "steps/rosstat_extract_region.py", "tables"),
    ("boundary",       "получить контур области (Nominatim)",           "steps/get_region_boundary.py",  "boundary"),
    ("pbf",            "скачать выгрузку OSM по округу (сотни МБ)",     "steps/download_osm_pbf.py",     "pbf"),
    ("cities_osm",     "разобрать PBF: объекты экономики + города",     "steps/parse_osm_objects.py",    "objects"),
    ("cities_assign",  "привязать объекты к ближайшим городам",         "steps/assign_cities.py",        "objects_by_city"),
    ("vacancies",      "полный перечень вакансий региона (API / CSV)",   "steps/parse_vacancies_trudvsem.py", "vacancies"),
    ("cbr",            "справочник БИК Банка России (банки региона)",     "steps/fetch_cbr.py",            "cbr_csv"),
    ("cbr_series",     "ряды вкладов и кредитов Банка России",          "steps/fetch_cbr_series.py",     "bank_series"),
    ("sme",           "реестр МСП ФНС: региональные итоги",             "steps/fetch_fns_sme.py",        "sme_csv"),
    ("hh",             "вакансии HH.ru (второй источник спроса)",        "steps/parse_vacancies_hh.py",   "hh_csv"),
    ("hh_stats",       "публичные месячные показатели hh Статистики",    "steps/fetch_hh_stats.py",       "hh_stats_csv"),
    ("pmo",            "население по муниципальным образованиям",       "steps/fetch_pmo.py",            "mo_population"),
    ("rosstat_market", "оперативные ряды торговли и услуг Росстата",     "steps/fetch_rosstat_market.py", "rosstat_market"),
    ("overview",       "общая сводка: регион в цифрах и секторы",       "overview.py",                   "overview"),
    ("finance",        "финансовый сектор",                             "finance.py",                    "fin_series"),
    ("labor",          "рынок труда",                                   "labor.py",                      "spheres"),
    ("goods",          "рынок товаров и услуг",                         "goods.py",                      "goods"),
    ("catalog",        "карточки данных (catalog/)",                    "steps/make_catalog.py",         "catalog"),
    ("card",           "карточка региона (region_card.json)",           "steps/make_region_card.py",     "region_card"),
]

STAGE_KEYS = {s[0]: s[3] for s in STAGES}
SOURCE_STATUS = {stage: status for stage, (_, status) in REGIONAL_SOURCES.items()}
EXTRA_OUTPUTS = {
    "rosstat_region": ("tables_txt",),
    "cities_osm": ("cities",),
    "cbr": ("cbr_summary",),
    "overview": ("sectors",),
    "finance": ("bank_analysis",),
    "labor": ("top_prof", "labor_sources", "hh_stats_analysis"),
    "goods": ("cities_table", "market_analysis"),
}
ANALYSIS_INPUTS = {
    "overview": ("tables", "mo_population", "municipal_status"),
    "finance": ("tables", "objects_by_city", "mo_population", "bank_series", "bank_series_status", "cbr_summary"),
    "labor": ("tables", "vacancies", "vacancies_status", "hh_csv", "hh_status", "hh_stats_csv", "hh_stats_status"),
    "goods": ("tables", "objects_by_city", "mo_population", "sme_csv", "sme_status", "rosstat_market", "rosstat_market_status"),
}
ANALYSIS_OUTPUTS = ("overview", "sectors", "fin_series", "brands", "bank_analysis", "spheres",
                    "top_prof", "labor_sources", "hh_stats_analysis", "goods", "cities_table", "market_analysis")
DATA_INPUTS = ("boundary", "objects", "objects_by_city", "cbr_summary", *SOURCE_STATUS.values(),
               *(STAGE_KEYS[stage] for stage in SOURCE_STATUS))


def out_path(key):
    if key == "catalog":
        return os.path.join(P.home, "catalog", "index.md")
    return getattr(P, key)


def has_file(path):
    return os.path.isfile(path) and os.path.getsize(path) > 0


def outputs(stage, key):
    path = out_path(key)
    if key in ("shared_docx", "shared_txt"):
        ext = ".docx" if key == "shared_docx" else ".txt"
        return [os.path.join(path, chapter + ext) for chapter in paths.ROSSTAT_CHAPTERS]
    if stage == "catalog":
        return [path, *(os.path.join(os.path.dirname(path), card + ".json")
                        for card in ("fns.sme", "cbr.series", "rosstat.market", "municipal.pmo", "labor.hh_stats"))]
    return [path, *(out_path(other) for other in EXTRA_OUTPUTS.get(stage, ()))]


def input_files(stage):
    if stage == "rosstat_text":
        return outputs("unpack", "shared_docx")
    if stage == "rosstat_region":
        return outputs("rosstat_text", "shared_txt")
    keys = {
        "cities_osm": ("pbf", "boundary"),
        "cities_assign": ("objects", "cities"),
        "catalog": ("tables", *DATA_INPUTS, *ANALYSIS_OUTPUTS),
        "card": ("catalog", "tables", *DATA_INPUTS, *ANALYSIS_OUTPUTS),
    }.get(stage, ANALYSIS_INPUTS.get(stage, ()))
    return [out_path(key) for key in keys]


def stage_info(stage, key):
    path = out_path(key)
    if stage == "download_rosstat":
        archive_status = read_json(os.path.join(P.shared_rosstat, "source.json"))
        if valid_archive(path):
            return archive_status if archive_status.get("status") == "ready" else {"status": "ready"}
        return archive_status if archive_status.get("status") == "unavailable" else {"status": "missing"}
    if stage == "pbf":
        return {"status": "ready" if valid_pbf(path) else "missing"}
    files = outputs(stage, key)
    if stage in SOURCE_STATUS:
        info = source_status(out_path(SOURCE_STATUS[stage]), path)
        if info["status"] == "ready" and not all(map(has_file, files)):
            info.update(status="partial", reason="не все выходные файлы на месте")
        if stage in ("vacancies", "pmo") and info["status"] == "ready":
            snapshot = info.get("snapshot") or {}
            manual = os.environ.get("TRUDVSEM_DUMP" if stage == "vacancies" else "ROSSTAT_MUNICIPAL_FILE")
            if stage == "vacancies" and not manual and os.path.isfile(os.path.join(paths.SHARED, "trudvsem", "vacancies.csv")):
                manual = os.path.join(paths.SHARED, "trudvsem", "vacancies.csv")
            cached_input = snapshot.get("input_file")
            local = manual or (cached_input if cached_input and os.path.isfile(cached_input) else None)
            if stage == "vacancies" and not manual and os.environ.get("TRUDVSEM_MODE") == "api":
                if snapshot.get("method") != "regional_api":
                    info.update(status="stale", reason="выбран региональный API")
            elif local:
                file = os.path.realpath(os.path.expanduser(local))
                if (snapshot.get("input_file") != file or not os.path.isfile(file)
                        or snapshot.get("input_mtime_ns") != os.stat(file).st_mtime_ns):
                    info.update(status="stale", reason="выбран или изменился входной файл")
        return info
    if not all(map(has_file, files)):
        return {"status": "missing"}
    oldest = min(os.stat(file).st_mtime_ns for file in files)
    if any(os.path.isfile(file) and os.stat(file).st_mtime_ns > oldest for file in input_files(stage)):
        return {"status": "stale"}
    return {"status": "ready"}


def run_stage(stage, force=False):
    sid, title, script, key = stage
    path = out_path(key)
    info = stage_info(sid, key)
    details = {"stage": sid, "result": path}
    if info["status"] == "ready" and not force:
        print("[cached] %-15s %s" % (sid, title), flush=True)
        return {**details, **info, "action": "cached"}
    print("[run ] %-15s %s" % (sid, title), flush=True)
    t0 = time.time()
    cmd = [PY, os.path.join(HERE, script), "--region", P.slug]
    env = dict(os.environ, REGION=P.slug, PYTHONIOENCODING="utf-8", REGION_FORCE="1" if force else "0")
    try:
        returncode = subprocess.run(cmd, cwd=ROOT, env=env).returncode
    except OSError as error:
        return {**details, "status": "failed", "action": "run", "reason": str(error)}
    info = stage_info(sid, key)
    if returncode and (sid != "download_rosstat" or info["status"] != "unavailable"):
        reason = "код выхода %d" % returncode
        if sid in SOURCE_STATUS:
            status_file = out_path(SOURCE_STATUS[sid])
            record_status(status_file, "failed", url=info.get("url"), reason=reason)
            info = source_status(status_file, path)
        else:
            info.update(status="failed", reason=reason)
    elif info["status"] in ("missing", "stale"):
        info.update(status="failed", reason="этап не создал актуальный результат")
    seconds = round(time.time() - t0, 1)
    print("[%s] %-15s %.1f с" % (info["status"], sid, seconds), flush=True)
    return {**details, **info, "action": "run", "seconds": seconds, "returncode": returncode}


def _region_from_env():
    q = os.environ.get("REGION")
    return q.strip() if q else None


def resolve_region(argument):
    """Регион из ключа, переменной окружения или диалога."""
    q = argument or _region_from_env()
    if q:
        return paths.get(q)
    return ask_region()


COLECTED_MARK = "с карточкой"


def _collected_slugs(cfg, limit=12):
    """Слаги регионов, для которых уже есть папка с данными."""
    found = []
    rdir = os.path.join(ROOT, "regions")
    if not os.path.isdir(rdir):
        return found
    for slug in sorted(os.listdir(rdir)):
        if slug not in cfg["regions"]:
            continue
        if has_file(os.path.join(rdir, slug, "region_card.json")):
            found.append(slug)
    return found[:limit]


def _ask(prompt, default=""):
    try:
        q = input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("\nотменено")
    return q or default


def ask_region():
    """Меню регионов: собранные + ручной ввод названия или слага."""
    cfg = paths.load_config()
    collected = _collected_slugs(cfg)

    print()
    print("Регион для парсинга и анализа:")
    for i, slug in enumerate(collected, 1):
        print("  %d. %s  (%s)" % (i, cfg["regions"][slug]["name"], COLECTED_MARK))
    manual = len(collected) + 1
    print("  %d. Ввести другой регион вручную" % manual)
    print("  0. Назад")
    print("Пример ввода названия:  Ульяновская область")
    print("Пример ввода слага:     ulyanovskaya")
    print("Весь список:            python scripts/run.py --list-regions")

    while True:
        q = _ask("\nВыбор [1]: ", "1")
        if q == "0":
            return None
        if q == str(manual):
            return _manual_region()
        if not q.isdigit():
            return _manual_region(input_text=q)
        if q.isdigit() and 1 <= int(q) <= len(collected):
            return paths.get(collected[int(q) - 1])
        print("Нет такого пункта: %s" % q)


def _manual_region(input_text=""):
    """Ввод названия/слага с подсказкой и повтором при ошибке."""
    if not input_text:
        print()
        print("Введите название области или слаг региона.")
        print("Пример:  Ульяновская область    или     ulyanovskaya")
        input_text = ""
    while True:
        if not input_text:
            input_text = _ask("Регион: ")
        if not input_text:
            print("Пустой ввод. Пример: Саратовская область")
            input_text = ""
            continue
        try:
            return paths.get(input_text)
        except SystemExit as e:
            print(e)
            print("Попробуйте ещё раз. Пример: Саратовская область")
            input_text = ""


def ask_action():
    """Меню действий для запуска без аргументов."""
    print()
    print("Что сделать?")
    print("  1. Полный пайплайн: сбор -> парсинг -> анализ (первый запуск региона)")
    print("  2. Только анализ по уже собранным данным")
    print("  3. Каталог данных и карточка региона")
    print("  4. Показать этапы пайплайна")
    print("  5. Показать список регионов")
    print("  0. Выход")
    while True:
        q = _ask("\nВыбор [1]: ", "1")
        if q in ("0", "1", "2", "3", "4", "5"):
            return q
        print("Нет такого пункта: %s" % q)


def _stages_for(action):
    if action == "1":
        return list(STAGES)
    if action == "2":
        return [s for s in STAGES if s[0] in ("overview", "finance", "labor", "goods")]
    if action == "3":
        return [s for s in STAGES if s[0] in ("catalog", "card")]
    return []


def interactive():
    """Запуск без аргументов: меню действий и регионов."""
    global P
    action = ask_action()
    if action == "0":
        print("выход")
        return None, None
    if action == "4":
        P = paths.get()
        print_stages()
        return None, None
    if action == "5":
        P = paths.get()
        print_regions()
        return None, None

    P = ask_region()
    if P is None:
        print("выход")
        return None, None
    return _stages_for(action), False


def print_regions():
    cfg = paths.load_config()
    collected = set(_collected_slugs(cfg, limit=99))
    print("регион по умолчанию: %s" % cfg["default"])
    for slug, r in sorted(cfg["regions"].items(), key=lambda kv: kv[1]["name"]):
        mark = "*" if slug == P.slug else " "
        title = cfg["districts"].get(r["district"], {}).get("title", r["district"])
        extra = "  [с карточкой]" if slug in collected else ""
        print("%s %-32s %-32s %s%s" % (mark, slug, r["name"], title, extra))


def print_stages():
    for i, (sid, title, script, key) in enumerate(STAGES, 1):
        info = stage_info(sid, key)
        print("%2d. %-16s %-11s %s  (%s)" % (i, sid, info["status"], title, script))


def run_pipeline(stages, force):
    print("=" * 78)
    print("РЕГИОН: %s (%s)" % (P.name, P.slug))
    print("округ:  %s" % P.district_title)
    print("папка:  %s" % P.home)
    print("этапов: %d%s" % (len(stages), "  (--force)" if force else ""))
    print("=" * 78)

    t0 = time.time()
    results = []
    stop = None
    for stage in stages:
        result = run_stage(stage, force=force)
        results.append(result)
        if result["status"] in ("unavailable", "failed") and stage[0] not in SOURCE_STATUS:
            stop = result
            break

    total = time.time() - t0
    os.makedirs(RUNS, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(t0))
    status = "failed" if stop else "partial" if any(r["status"] != "ready" for r in results) else "ready"
    manifest = {
        "region": P.slug, "region_name": P.name, "district": P.district,
        "started": stamp, "status": status, "seconds": round(total, 1),
        "stages": results,
    }
    path = os.path.join(RUNS, "%s_%s_%d.json" % (P.slug, stamp, time.time_ns()))
    write_json(path, manifest)

    print("\n" + "=" * 78)
    print("[%s] %.1f мин, манифест: %s" % (status, total / 60, os.path.relpath(path, ROOT)))
    print("=" * 78)
    if stop:
        raise SystemExit("ОСТАНОВКА: %s — %s" % (stop["stage"], stop["reason"]))
    print("данные:      %s" % os.path.relpath(P.data, ROOT))
    print("аналитика:   %s" % os.path.relpath(P.analiz, ROOT))
    print("карточка:    %s" % os.path.relpath(P.region_card, ROOT))
    print("каталог:     %s" % os.path.relpath(os.path.join(P.home, "catalog"), ROOT))


def main():
    ap = argparse.ArgumentParser(description="Пайплайн экономического описания региона")
    ap.add_argument("--region", help="слаг или название региона (например, ulyanovskaya)")
    ap.add_argument("--from", dest="start", help="начать с этапа")
    ap.add_argument("--to", dest="stop", help="закончить на этапе")
    ap.add_argument("--only", help="только перечисленные этапы (через запятую)")
    ap.add_argument("--force", action="store_true", help="пересчитать всё заново")
    ap.add_argument("--list", action="store_true", help="показать этапы")
    ap.add_argument("--list-regions", action="store_true", help="показать регионы")
    ap.add_argument("--non-interactive", action="store_true",
                    help="без меню: требует --region (для скриптов)")
    args = ap.parse_args()

    global P
    bare = (not args.region and not args.only and not args.start and not args.stop
            and not args.force and not args.list and not args.list_regions
            and not args.non_interactive)

    if args.list_regions:
        P = paths.get(args.region or _region_from_env())
        print_regions()
        return
    if args.list:
        P = paths.get(args.region or _region_from_env())
        print_stages()
        return

    if bare:
        stages, force = interactive()
        if not stages:
            return
        run_pipeline(stages, force)
        return

    if args.non_interactive and not (args.region or _region_from_env()):
        raise SystemExit("регион не указан: с --non-interactive нужен --region <слаг или название> "
                         "(список: python scripts/run.py --list-regions)")

    P = resolve_region(args.region)
    if P is None:
        print("выход")
        return
    ids = [s[0] for s in STAGES]
    if args.only:
        wanted = [x.strip() for x in args.only.split(",") if x.strip()]
        unknown = [x for x in wanted if x not in ids]
        if unknown:
            raise SystemExit("неизвестные этапы: %s (см. --list)" % ", ".join(unknown))
        stages = [s for s in STAGES if s[0] in wanted]
    else:
        lo = ids.index(args.start) if args.start else 0
        hi = ids.index(args.stop) + 1 if args.stop else len(STAGES)
        stages = STAGES[lo:hi]
    run_pipeline(stages, args.force)


if __name__ == "__main__":
    main()
