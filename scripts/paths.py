# -*- coding: utf-8 -*-
"""Пути проекта и реестр регионов — единственное место, где известны папки.

Регион выбирается так (по убыванию приоритета):
  1) аргумент --region <слаг или название> в командной строке;
  2) переменная окружения REGION;
  3) регион по умолчанию из config/regions.json.

Структура данных:
  shared/                  — общие файлы, не зависящие от региона
    rosstat/               — сборник «Регионы России» (архив и распакованные docx/txt)
    osm/                   — выгрузка Geofabrik на федеральный округ (PBF)
  regions/<слаг>/
    data/rosstat/tables.json   — таблицы сборника со строкой этого региона
    data/labor/vacancies.csv   — вакансии этого региона
    data/osm/                  — граница, объекты, города
    data/catalog/              — карточки данных
    analiz/                    — сводные таблицы
    region_card.json           — карточка региона

Пример:
    python scripts/overview.py --region ulyanovskaya
    REGION=ulyanovskaya python scripts/finance.py
"""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config")
SHARED = os.path.join(ROOT, "shared")
ROSSTAT_EDITION = 2025
ROSSTAT_STEM = "Region_Pokaz_%d" % ROSSTAT_EDITION
ROSSTAT_CHAPTERS = tuple(
    "R_%02d%s" % (chapter, suffix)
    for chapter in range(1, 22)
    for suffix in (("-1", "-2") if chapter in (4, 14) else ("",))
)


def _find_tools():
    """Папка со сторонними библиотеками (osmium, pypdf): сначала рядом с проектом."""
    for cand in (os.environ.get("REGION_TOOLS"),
                 os.path.join(ROOT, ".tools"),
                 os.path.join(os.path.dirname(ROOT), ".tools")):
        if cand and os.path.isdir(cand):
            return cand
    return os.path.join(ROOT, ".tools")


TOOLS = _find_tools()

# сторонние библиотеки (osmium и др.) — в .tools рядом с проектом
if os.path.isdir(TOOLS) and TOOLS not in sys.path:
    sys.path.append(TOOLS)


def load_config():
    with open(os.path.join(CONFIG, "regions.json"), encoding="utf-8") as f:
        return json.load(f)


def _arg_region():
    argv = sys.argv
    for i, a in enumerate(argv):
        if a == "--region" and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith("--region="):
            return a.split("=", 1)[1]
    return os.environ.get("REGION") or None


def _norm(s):
    return (s or "").strip().lower().replace("ё", "е")


def resolve(query=None):
    """Слаг и запись региона по слагу или названию («Ульяновская область», «татарстан»)."""
    cfg = load_config()
    regions = cfg["regions"]
    q = (query or _arg_region() or cfg.get("default") or "").strip()
    if q in regions:
        return q, regions[q]
    qn = _norm(q)
    for slug, r in regions.items():
        if _norm(r["name"]) == qn or _norm(r.get("rosstat_match")) == qn:
            return slug, r
    cands = [(slug, r) for slug, r in regions.items()
             if qn and (qn in _norm(r["name"]) or qn in slug)]
    if len(cands) == 1:
        return cands[0]
    if not cands:
        raise SystemExit("Регион «%s» не найден в config/regions.json.\n"
                         "Посмотреть список: python scripts/run.py --list-regions" % q)
    raise SystemExit("Регион «%s» неоднозначен: %s"
                     % (q, ", ".join("%s (%s)" % (s, r["name"]) for s, r in cands[:8])))


class P:
    """Все пути проекта для выбранного региона."""

    def __init__(self, slug=None):
        self.cfg = load_config()
        self.slug, self.region = resolve(slug)
        self.name = self.region["name"]
        self.code2 = self.region["code2"]
        self.rosstat_match = self.region["rosstat_match"]
        self.trudvsem_code = self.region["trudvsem_code"]
        self.district = self.region["district"]
        self.district_title = self.cfg["districts"][self.district]["title"]
        self.district_url = self.cfg["districts"][self.district]["url"]

        self.home = os.path.join(ROOT, "regions", self.slug)
        self.data = os.path.join(self.home, "data")
        self.analiz = os.path.join(self.home, "analiz")
        self.rosstat_data = os.path.join(self.data, "rosstat")
        self.labor_data = os.path.join(self.data, "labor")
        self.osm_data = os.path.join(self.data, "osm")
        self.cbr_data = os.path.join(self.data, "cbr")
        self.fns_data = os.path.join(self.data, "fns")
        self.municipal_data = os.path.join(self.data, "municipal")
        self.catalog_data = os.path.join(self.data, "catalog")

        self.tables = os.path.join(self.rosstat_data, "tables.json")
        self.tables_txt = os.path.join(self.rosstat_data, "tables.txt")
        self.boundary = os.path.join(self.osm_data, "region_boundary.geojson")
        self.objects = os.path.join(self.osm_data, "objects.csv")
        self.objects_json = os.path.join(self.osm_data, "objects.json")
        self.objects_by_city = os.path.join(self.osm_data, "objects_by_city.csv")
        self.cities = os.path.join(self.osm_data, "cities.json")
        self.vacancies = os.path.join(self.labor_data, "vacancies.csv")
        self.vacancies_raw = os.path.join(self.labor_data, "vacancies_raw.json")
        self.vacancies_status = os.path.join(self.labor_data, "vacancies_status.json")
        self.hh_csv = os.path.join(self.labor_data, "hh_vacancies.csv")
        self.hh_status = os.path.join(self.labor_data, "hh_status.json")
        self.hh_stats_csv = os.path.join(self.labor_data, "hh_stats.csv")
        self.hh_stats_status = os.path.join(self.labor_data, "hh_stats_status.json")
        self.cbr_csv = os.path.join(self.cbr_data, "credit_orgs.csv")
        self.cbr_summary = os.path.join(self.cbr_data, "summary.json")
        self.cbr_status = os.path.join(self.cbr_data, "registry_status.json")
        self.bank_series = os.path.join(self.cbr_data, "bank_series.csv")
        self.bank_series_status = os.path.join(self.cbr_data, "bank_series_status.json")
        self.sme_csv = os.path.join(self.fns_data, "sme.csv")
        self.sme_status = os.path.join(self.fns_data, "sme_status.json")
        self.rosstat_market = os.path.join(self.rosstat_data, "market.csv")
        self.rosstat_market_status = os.path.join(self.rosstat_data, "market_status.json")
        self.municipal_status = os.path.join(self.municipal_data, "status.json")
        self.mo_population = os.path.join(self.municipal_data, "mo_population.csv")

        self.brands = os.path.join(self.analiz, "финансы_бренды.csv")
        self.fin_series = os.path.join(self.analiz, "финансы_ряды.csv")
        self.bank_analysis = os.path.join(self.analiz, "финансы_Банк_России.csv")
        self.overview = os.path.join(self.analiz, "обзор_показатели.csv")
        self.sectors = os.path.join(self.analiz, "обзор_секторы.csv")
        self.spheres = os.path.join(self.analiz, "вакансии_по_сферам.csv")
        self.top_prof = os.path.join(self.analiz, "вакансии_топ_профессий.csv")
        self.labor_sources = os.path.join(self.analiz, "вакансии_источники.csv")
        self.hh_stats_analysis = os.path.join(self.analiz, "рынок_труда_HH_динамика.csv")
        self.cities_table = os.path.join(self.analiz, "объекты_по_городам.csv")
        self.goods = os.path.join(self.analiz, "товары_сводка.csv")
        self.market_analysis = os.path.join(self.analiz, "торговля_и_услуги_динамика.csv")
        self.region_card = os.path.join(self.home, "region_card.json")

        self.shared_rosstat = os.path.join(SHARED, "rosstat")
        self.shared_archive = os.path.join(self.shared_rosstat, ROSSTAT_STEM + ".rar")
        self.shared_docx = os.path.join(self.shared_rosstat, ROSSTAT_STEM)
        self.shared_txt = os.path.join(self.shared_docx, "txt")
        self.shared_osm = os.path.join(SHARED, "osm")
        self.pbf = os.path.join(self.shared_osm, os.path.basename(self.district_url))

    def makedirs(self):
        for d in (self.rosstat_data, self.labor_data, self.osm_data, self.cbr_data, self.fns_data,
                  self.municipal_data, self.catalog_data, self.analiz,
                  self.shared_rosstat, self.shared_osm):
            os.makedirs(d, exist_ok=True)
        return self

    def __repr__(self):
        return "<%s: %s (%s)>" % (self.slug, self.name, self.district)


def get(slug=None):
    """Пути для региона + создание папок."""
    return P(slug).makedirs()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = get()
    print("регион :", p.name, "| слаг:", p.slug)
    print("округ  :", p.district_title)
    print("данные :", p.data)
    print("сводки :", p.analiz)
    print("выгрузка OSM:", p.pbf)
