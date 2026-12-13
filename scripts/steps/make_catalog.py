# -*- coding: utf-8 -*-
"""Карточки данных: что это за датасет, откуда, какие поля, чего в нём нет.

Пишет regions/<slug>/catalog/:
  index.md            — оглавление со сводной таблицей
  rosstat.tables.json — таблицы сборника, отобранные по региону
  labor.vacancies.json— вакансии «Работа в России»
  labor.hh.json       — вакансии HH.ru (статус, если доступа нет)
  labor.hh_stats.json — публичные месячные показатели hh Статистики
  cbr.credit_orgs.json— кредитные организации по справочнику БИК
  municipal.pmo.json  — муниципальный разрез (ПМО), если доступен
  osm.objects.json    — объекты экономики из OSM
  osm.boundary.json   — контур региона
  analiz.summary.json — сводные таблицы аналитики

Карточка — это паспорт файла, а не копия данных: объём, поля, как получен,
ограничения. Нужна, чтобы через полгода не выяснять заново, что где лежит.
"""
import csv, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import paths
from metrics import positive_salary
from source_data import atomic_output, read_csv, source_status, write_json

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
P = paths.get()
CAT = os.path.join(P.home, "catalog")
os.makedirs(CAT, exist_ok=True)
TODAY = time.strftime("%Y-%m-%d")

def rel(path):
    return os.path.relpath(path, paths.ROOT).replace("\\", "/")


def size_mb(path):
    return round(os.path.getsize(path) / 1e6, 2) if os.path.exists(path) else None


def csv_info(path):
    """Заголовок и число строк CSV с разделителем «;»."""
    if not os.path.exists(path):
        return None, 0
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter=";")
        fields = reader.fieldnames or []
        n = sum(1 for _ in reader)
    return fields, n


def write_card(card):
    path = os.path.join(CAT, card["id"] + ".json")
    write_json(path, card)
    return path


def attach_status(card, data_path, status_path):
    info = source_status(status_path, data_path)
    snapshot = info.get("snapshot") or {}
    card["availability"] = info
    card["status_file"] = rel(status_path) if os.path.isfile(status_path) else None
    card["file"] = rel(data_path) if info["has_data"] else None
    card["source"]["date"] = snapshot.get("as_of") or card["source"].get("date")
    card["source"]["url"] = snapshot.get("url") or card["source"]["url"]
    if info.get("reason"):
        card["limitations"].append("Последняя попытка: " + info["reason"])


def external_card(card_id, title, name, url, data_path, status_path, unit, uses, limitations):
    fields, count = csv_info(data_path)
    card = {"id": card_id, "schema": 1, "title": title, "unit": unit,
            "source": {"name": name, "url": url}, "rows": count if fields else None,
            "size_mb": size_mb(data_path), "fields": fields or [], "uses": uses,
            "limitations": limitations, "built": TODAY}
    attach_status(card, data_path, status_path)
    write_card(card)
    return card


# ------------------------------------------------------------------ 1. Росстат
tables = json.load(open(P.tables, encoding="utf-8")) if os.path.exists(P.tables) else []
years = sorted({int(m) for t in tables for h in t.get("head", [])
                for m in re.findall(r"\b((?:19|20)\d\d)\b", h)})
n_with_no = sum(1 for t in tables if t.get("table_no"))
chapters = len({t.get("file") for t in tables})
rosstat_card = {
    "id": "rosstat.tables",
    "schema": 1,
    "title": "Сборник Росстата: таблицы, где есть строка региона",
    "source": {
        "name": "Росстат, «Регионы России. Социально-экономические показатели — 2025»",
        "url": "https://rosstat.gov.ru/folder/210/document/13204",
        "license": "открытые данные",
        "date": "2025",
    },
    "file": rel(P.tables),
    "human_file": rel(P.tables_txt),
    "unit": "одна таблица сборника, в которой нашлась строка региона",
    "rows": len(tables),
    "availability": {"status": "ready" if tables else "missing"},
    "size_mb": size_mb(P.tables),
    "why": "официальная статистика по региону: ВРП, население, труд, инвестиции, "
           "организации, банковский сектор — основа всех расчётов",
    "how": ["download_rosstat.py — загружает закреплённый архив выпуска 2025 года",
            "unpack_rosstat.py — распаковывает DOCX",
            "rosstat_docx_to_text.py — переводит docx в текст, сохраняя таблицы",
            "rosstat_extract_region.py — отбирает блоки со строкой региона"],
    "fields": [
        {"name": "file", "type": "str", "desc": "раздел сборника (R_01 … R_22)"},
        {"name": "chapter", "type": "str", "desc": "номер главы"},
        {"name": "table_no", "type": "str", "desc": "номер таблицы, например 20.10; наследуется от подписи"},
        {"name": "title", "type": "str", "desc": "подпись таблицы"},
        {"name": "head", "type": "list[str]", "desc": "первые 4 строки шапки: годы и подписи столбцов"},
        {"name": "saratov", "type": "list[str]", "desc": "строки региона; ключ оставлен для совместимости"},
    ],
    "coverage": {
        "chapters": chapters,
        "tables_with_number": n_with_no,
        "tables_without_number": len(tables) - n_with_no,
        "years_in_headers": [years[0], years[-1]] if years else None,
    },
    "quality": {
        "share_with_number": round(n_with_no / len(tables), 3) if tables else None,
        "note": "номер таблицы наследуется от подписи: «продолжения» идут отдельными блоками",
    },
    "limitations": [
        "регион присутствует не во всех таблицах сборника — отбираются только те, где он есть",
        "части одной таблицы идут отдельными блоками без подписи; номер наследуется, это может ошибаться",
        "показатели в текущих ценах: ряды 2010–2025 не сопоставимы без дефлятора",
    ],
    "uses": ["overview.py", "finance.py", "labor.py", "goods.py", "make_region_card.py"],
    "built": TODAY,
}
write_card(rosstat_card)

# ------------------------------------------------------------------ 2. Вакансии
v_fields, v_rows = csv_info(P.vacancies)
vacancy_card = {
    "id": "labor.vacancies",
    "schema": 1,
    "title": "Вакансии региона с портала «Работа в России»",
    "source": {
        "name": "Портал «Работа в России» (trudvsem), открытые данные",
        "url": "https://opendata.trudvsem.ru/api/v1/vacancies/region/" + P.trudvsem_code,
        "license": "открытые данные",
        "date": None,
    },
    "file": rel(P.vacancies),
    "raw_file": rel(P.vacancies_raw) if os.path.isfile(P.vacancies_raw) else None,
    "unit": "одна вакансия (одна публикация работодателя)",
    "rows": v_rows if v_fields else None,
    "size_mb": size_mb(P.vacancies),
    "why": "показывает заявленный спрос на труд: профессии, предлагаемые зарплаты, "
           "работодателей, географию — то, чего нет в статистике занятости",
    "how": ["parse_vacancies_trudvsem.py — страницы регионального API или фильтр официального CSV "
            "по коду субъекта, дедупликация по id"],
    "fields": [{"name": f, "type": "str", "desc": d} for f, d in zip(
        v_fields or [],
        ["идентификатор вакансии", "название профессии", "зарплата от", "зарплата до",
         "работодатель", "ИНН", "город из адреса", "широта", "долгота", "дата публикации",
         "сфера деятельности", "требуемый опыт", "образование", "занятость", "график"][:len(v_fields or [])])],
    "coverage": {},
    "quality": {},
    "limitations": [
        "готовность API-среза проверяется числом уникальных id и meta.total, список может меняться при сборе",
        "вакансии — объявления портала; зарплатная метрика использует положительную нижнюю границу",
        "часть объявлений — от кадровых агентств, а не от самих работодателей",
    ],
    "uses": ["labor.py"],
    "built": TODAY,
}
attach_status(vacancy_card, P.vacancies, P.vacancies_status)
snapshot = vacancy_card["availability"].get("snapshot") or {}
if snapshot.get("method") == "legacy":
    vacancy_card["limitations"].append("Сохранена историческая выборка по ключевым словам; полнота не подтверждена.")
vacancies = read_csv(P.vacancies)
if vacancies:
    vacancy_card["coverage"] = {
        "with_salary": round(sum(positive_salary(r.get("salary_min")) is not None for r in vacancies) / len(vacancies), 3),
        "with_coords": round(sum(bool((r.get("lat") or "").strip() and (r.get("lng") or "").strip())
                                 for r in vacancies) / len(vacancies), 3),
    }
    vacancy_card["quality"] = {"rows_checked": len(vacancies)}
write_card(vacancy_card)

# ------------------------------------------------------------------ 2б. Банк России
cbr_fields, cbr_rows = csv_info(P.cbr_csv)
cbr_sum = {}
if os.path.exists(P.cbr_summary):
    cbr_sum = json.load(open(P.cbr_summary, encoding="utf-8"))
if cbr_fields:
    cbr_card = {
        "id": "cbr.credit_orgs",
        "schema": 1,
        "title": "Кредитные организации региона (справочник БИК Банка России)",
        "source": {"name": "Банк России, справочник БИК",
                   "url": cbr_sum.get("url") or "https://www.cbr.ru/scripts/XML_bic.asp",
                   "license": "открытые данные", "date": cbr_sum.get("date")},
        "file": rel(P.cbr_csv),
        "unit": "одна кредитная организация (запись справочника БИК)",
        "rows": cbr_rows,
        "size_mb": size_mb(P.cbr_csv),
        "why": "актуальный список банков региона с БИК и ИНН: проверка статистики Росстата "
               "и ключ к сопоставлению банковских объектов OSM с организациями",
        "how": ["fetch_cbr.py — скачивает XML_bic.asp (cp1251), берёт ИНН с кодом "
                "региона, определяет код ОКАТО по префиксу БИК и отделяет головные офисы"],
        "fields": [{"name": f, "type": "str", "desc": d} for f, d in zip(
            cbr_fields,
            ["БИК", "название банка", "ИНН", "дата постановки на учёт",
             "1 — головной офис в регионе, 0 — зарегистрирован здесь, офис в другом регионе"])],
        "coverage": {"total_rf": cbr_sum.get("total_rf"),
                     "registered_in_region": cbr_sum.get("registered_in_region"),
                     "head_office_in_region": cbr_sum.get("head_office_in_region"),
                     "okato_detected": cbr_sum.get("okato_detected")},
        "quality": {"fields_complete": True},
        "limitations": [
            "справочник БИК — текущие записи, статистика Росстата — срез на начало года: "
            "числа расходятся законно",
            "у банков, переехавших в Москву, ИНН остаётся региональным — поэтому «всего по ИНН» "
            "больше, чем «головных офисов здесь»",
            "в справочнике нет адресов и филиальной сети — только БИК, название и ИНН",
        ],
        "uses": ["make_region_card.py"],
        "built": TODAY,
    }
    attach_status(cbr_card, P.cbr_csv, P.cbr_status)
    write_card(cbr_card)
else:
    cbr_card = external_card("cbr.credit_orgs", "Кредитные организации (справочник БИК)",
                             "Банк России", "https://www.cbr.ru/scripts/XML_bic.asp", P.cbr_csv,
                             P.cbr_status, "запись БИК", ["make_region_card.py"], [])

# ------------------------------------------------------------------ 2в. HH.ru
hh_fields, hh_rows = csv_info(P.hh_csv)
hh_status = {}
if os.path.exists(P.hh_status):
    hh_status = json.load(open(P.hh_status, encoding="utf-8"))
hh_card = {
    "id": "labor.hh",
    "schema": 1,
    "title": "Вакансии HH.ru — второй источник спроса на труд",
    "source": {"name": "HH.ru (api.hh.ru)", "url": "https://api.hh.ru/vacancies",
               "license": "по условиям API HH", "date": None},
    "file": rel(P.hh_csv) if hh_rows else None,
    "status_file": rel(P.hh_status),
    "unit": "одна вакансия (объявление работодателя)",
    "rows": hh_rows if hh_fields else None,
    "why": "отдельный срез объявлений коммерческой площадки",
    "how": ["parse_vacancies_hh.py — определяет регион в справочнике /areas, листает /vacancies "
            "по 100 записей на страницу"],
    "coverage": {"available": hh_status.get("available"),
                 "http": hh_status.get("http"),
                 "found_on_site": hh_status.get("found"),
                 "collected": hh_status.get("collected")},
    "quality": {},
    "limitations": [
        "публичный API HH отдаёт 403 без зарегистрированного User-Agent и токена: "
        "нужны HH_USER_AGENT и HH_TOKEN",
        "скрипт не роняет пайплайн: при отказе он пишет статус, а не пустой файл",
        "даже при доступе читается не больше 20 страниц по 100 вакансий",
    ],
    "uses": ["labor.py"],
    "built": TODAY,
}
attach_status(hh_card, P.hh_csv, P.hh_status)
write_card(hh_card)
hh_stats_card = external_card(
    "labor.hh_stats", "Помесячная статистика рынка труда HH", "hh Статистика",
    "https://stats.hh.ru/", P.hh_stats_csv, P.hh_stats_status,
    "один показатель выбранного субъекта за календарный месяц", ["labor.py", "make_region_card.py"],
    ["Показатели относятся к площадке HH и рассчитаны по всем её профобластям.",
     "Вакансии и резюме представлены среднедневными количествами по месяцу.",
     "Медианы зарплат опубликованы HH по его методике; пропуски не заполняются."])

# ------------------------------------------------------------------ Дополнительные статистические наборы
pmo_card = external_card(
    "municipal.pmo", "Численность населения по муниципалитетам", "Росстат, бюллетень по МО (НЦСЭД)",
    "https://repository.nsedc.ru/dataset/rsdocs-1081001400029", P.mo_population, P.municipal_status,
    "субъект или муниципалитет на дату среза", ["overview.py", "finance.py", "make_region_card.py"],
    ["В наборе итог субъекта и отдельные районы и округа; итог не складывается с муниципальными строками."])
sme_card = external_card(
    "fns.sme", "Малое и среднее предпринимательство", "ФНС, реестр МСП",
    "https://rmsp.nalog.ru/statistics.html", P.sme_csv, P.sme_status,
    "категория МСП в регионе на дату среза", ["goods.py", "make_region_card.py"],
    ["Учёт по месту регистрации субъекта МСП; торговые точки и основной ОКВЭД в этой сводке не выделяются."])
bank_card = external_card(
    "cbr.series", "Вклады физлиц и задолженность юрлиц и ИП", "Банк России, привлечённые и размещённые средства",
    "https://www.cbr.ru/statistics/bank_sector/sors/", P.bank_series, P.bank_series_status,
    "показатель на отчётную дату", ["finance.py", "make_region_card.py"],
    ["Остатки, млн руб. Вклады без эскроу; кредиты включают юридических лиц-резидентов и ИП."])
market_card = external_card(
    "rosstat.market", "Оперативные ряды розничной торговли и платных услуг", "Росстат, мониторинг (НЦСЭД)",
    "https://repository.nsedc.ru/dataset/rsdocs-1421000210037", P.rosstat_market, P.rosstat_market_status,
    "региональный показатель за месяц или с начала года", ["goods.py", "make_region_card.py"],
    ["Рублёвый оборот в текущих ценах отделён от индекса в сопоставимых ценах. Выпуски могут уточняться."])

# ------------------------------------------------------------------ 3. OSM-объекты
o_fields, o_rows = csv_info(P.objects)
cats = {}
if o_fields:
    with open(P.objects, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter=";"):
            cats[r["category"]] = cats.get(r["category"], 0) + 1
objects_card = {
    "id": "osm.objects",
    "schema": 1,
    "title": "Объекты экономики из OpenStreetMap",
    "source": {
        "name": "OpenStreetMap, выгрузка Geofabrik по федеральному округу",
        "url": P.district_url,
        "license": "ODbL (OpenStreetMap contributors)",
        "date": TODAY,
    },
    "file": rel(P.objects),
    "with_city_file": rel(P.objects_by_city),
    "unit": "один объект: банк, банкомат, магазин, салон услуг или производство",
    "rows": o_rows,
    "availability": {"status": "ready" if o_fields else "missing"},
    "size_mb": size_mb(P.objects),
    "why": "физическое размещение объектов — то, чего нет в статистике; "
           "позволяет считать географию и конкуренцию в городах",
    "how": ["download_osm_pbf.py — выгрузка округа (сотни МБ)",
            "parse_osm_objects.py — обход PBF, отбор по тегам, фильтр по контуру области, "
            "сборка городов place=city|town",
            "assign_cities.py — привязка к ближайшему городу (до 30 км)"],
    "fields": [{"name": f, "type": "str"} for f in (o_fields or [])],
    "coverage": {"by_category": dict(sorted(cats.items(), key=lambda kv: -kv[1]))},
    "quality": {},
    "limitations": [
        "разбираются только точки и линии: заводы-мультиполигоны (отношения) теряются",
        "состав тегов взят из образца (amenity=bank|atm, shop=supermarket|convenience|general, "
        "industrial=*, салоны услуг), поэтому охвачены не все виды деятельности",
        "OSM заполнен неравномерно: в крупных городах объектов больше, в сёлах — почти нет",
        "адрес улицы указан у меньшинства объектов",
    ],
    "uses": ["finance.py", "goods.py", "make_region_card.py"],
    "built": TODAY,
}
if os.path.exists(P.objects_by_city):
    with open(P.objects_by_city, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    if rows:
        far = sum(1 for r in rows if r.get("settlement") == "прочие населённые пункты")
        objects_card["quality"] = {
            "with_coords": 1.0,
            "assigned_to_city_within_30km": round(1 - far / len(rows), 3),
            "street_share": round(sum(1 for r in rows if (r.get("street") or "").strip()) / len(rows), 3),
        }
write_card(objects_card)

# ------------------------------------------------------------------ 4. Контур
if os.path.exists(P.boundary):
    geo = json.load(open(P.boundary, encoding="utf-8"))
    kind = geo.get("type")
    if kind == "Polygon":
        pts = len(geo["coordinates"][0])
    elif kind == "MultiPolygon":
        pts = sum(len(p[0]) for p in geo["coordinates"])
    else:
        pts = 0
    boundary_card = {
        "id": "osm.boundary",
        "schema": 1,
        "title": "Контур границы региона",
        "source": {"name": "Nominatim (OpenStreetMap)", "url": "https://nominatim.openstreetmap.org",
                   "license": "ODbL", "date": TODAY},
        "file": rel(P.boundary),
        "unit": "полигон административной границы",
        "geometry": kind,
        "points": pts,
        "size_mb": size_mb(P.boundary),
        "why": "фильтр объектов по реальной территории вместо прямоугольника: "
               "bbox области захватывает соседние регионы и Казахстан",
        "how": ["get_region_boundary.py — запрос полигона в Nominatim"],
        "limitations": ["граница упрощена по сравнению с официальной; приграничные объекты "
                        "могут попасть или не попасть в выборку"],
        "uses": ["parse_osm_objects.py"],
        "built": TODAY,
    }
    write_card(boundary_card)

# ------------------------------------------------------------------ 5. Аналитика
analiz_files = sorted(f for f in os.listdir(P.analiz) if f.endswith(".csv")) if os.path.isdir(P.analiz) else []
analiz_rows = []
for name in analiz_files:
    fields, n = csv_info(os.path.join(P.analiz, name))
    analiz_rows.append({"file": rel(os.path.join(P.analiz, name)), "rows": n, "fields": fields})
summary_card = {
    "id": "analiz.summary",
    "schema": 1,
    "title": "Сводные таблицы аналитики",
    "source": {"name": "расчёт по данным выше", "url": None, "license": None, "date": TODAY},
    "dir": rel(P.analiz),
    "unit": "показатель (строка сводной таблицы)",
    "files": analiz_rows,
    "why": "готовые показатели для экономического описания и карточки региона",
    "how": ["overview.py — общие показатели и секторы",
            "finance.py — банки, вклады, кредиты, размещение",
            "labor.py — зарплаты, сферы, профессии, работодатели",
            "goods.py — магазины, услуги, производства, территории"],
    "limitations": ["каждая таблица — результат одного скрипта; при изменении источника "
                    "её нужно пересобрать (python scripts/run.py --only <этап> --force)"],
    "built": TODAY,
}
write_card(summary_card)

# ------------------------------------------------------------------ index.md
cards = [rosstat_card, vacancy_card, cbr_card, hh_card, hh_stats_card, pmo_card, sme_card,
         bank_card, market_card, objects_card]
if os.path.exists(P.boundary):
    cards.append(boundary_card)
cards.append(summary_card)

lines = ["# Каталог данных: %s" % P.name, "",
         "Паспорта файлов: что в них, откуда взяты, какие поля и чего в них нет.",
         "Обновлено: %s. Регион: `%s`, округ: %s." % (TODAY, P.slug, P.district_title), "",
         "| Набор | Файл | Строк | Статус получения | Дата среза | Источник |",
         "|---|---|---|---|---|---|"]
for c in cards:
    n = len(c["files"]) if c["id"] == "analiz.summary" else c.get("rows")
    info = c.get("availability", {})
    lines.append("| [%s](%s.json) | `%s` | %s | %s | %s | %s |" % (
        c["title"], c["id"], c.get("file", c.get("dir")) or "—", n if n is not None else "—",
        info.get("status", "—"), c["source"].get("date") or "—", c["source"]["name"]))
lines += ["", "## Ограничения по наборам", ""]
for c in cards:
    lines.append("**%s**" % c["title"])
    for lim in c.get("limitations", []):
        lines.append("- %s" % lim)
    lines.append("")
lines += ["## Как пользоваться", "",
          "- Карточка — JSON: `catalog/<id>.json`.",
          "- Данные не дублируются: в карточке путь к исходному файлу и способ его получить.",
          "- Пересобрать всё: `python scripts/run.py --region %s --force`." % P.slug]
with atomic_output(os.path.join(CAT, "index.md")) as handle:
    handle.write("\n".join(lines) + "\n")

open(os.path.join(CAT, "README.md"), "w", encoding="utf-8").write(
    "# Каталог данных\n\n"
    "Карточки данных региона `%s`. Каждая карточка — JSON-паспорт файла: источник, "
    "единица наблюдения, поля, объём, качество, ограничения.\n\n"
    "Собрать: `python scripts/steps/make_catalog.py --region %s`.\n" % (P.slug, P.slug))

print("каталог: %s" % CAT)
print("карточек: %d" % len(cards))
for c in cards:
    print("  %-20s %s" % (c["id"], c.get("file", c.get("dir"))))
