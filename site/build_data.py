# -*- coding: utf-8 -*-
"""Собирает данные регионов для статического сайта в site/data.js."""
import json
import os
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import paths
from metrics import SERIES_LABELS
from source_data import REGIONAL_SOURCES, number, read_csv, read_json, source_status

OUT = Path(__file__).resolve().parent / "data.js"
SOURCE_LABELS = {
    "vacancies": "Вакансии «Работа России»",
    "cbr": "Банк России, справочник БИК",
    "cbr_series": "Банк России, месячные ряды",
    "sme": "ФНС, реестр МСП",
    "hh": "HH.ru, объявления",
    "hh_stats": "hh Статистика",
    "pmo": "Росстат, население по МО",
    "rosstat_market": "Росстат, торговля и услуги",
}
OBJECT_LABELS = {
    "shop": "Магазины",
    "service": "Услуги",
    "industry": "Производства",
    "bank": "Банки",
    "atm": "Банкоматы",
}


def rounded(value, digits=4):
    number_value = number(value)
    if number_value is None:
        return None
    return round(number_value, digits)


def point(lat, lon):
    y, x = rounded(lat), rounded(lon)
    if y is None or x is None or not -90 <= y <= 90 or not -180 <= x <= 180:
        return None
    return y, x


def trim_geojson(data):
    """Оставляем только геометрию и уменьшаем точность координат."""
    if not isinstance(data, dict) or data.get("type") not in ("Polygon", "MultiPolygon", "FeatureCollection"):
        return None
    if data["type"] == "FeatureCollection":
        features = []
        for feature in data.get("features", []):
            geometry = feature.get("geometry") if isinstance(feature, dict) else None
            trimmed = trim_geojson(geometry)
            if trimmed:
                features.append({"type": "Feature", "geometry": trimmed, "properties": {}})
        return {"type": "FeatureCollection", "features": features} if features else None
    if data["type"] == "Polygon":
        rings = [[[round(x, 4), round(y, 4)] for x, y in ring] for ring in data.get("coordinates", [])]
        return {"type": "Polygon", "coordinates": rings} if rings else None
    polygons = []
    for polygon in data.get("coordinates", []):
        rings = [[[round(x, 4), round(y, 4)] for x, y in ring] for ring in polygon]
        if rings:
            polygons.append(rings)
    return {"type": "MultiPolygon", "coordinates": polygons} if polygons else None


def field(row, *names):
    for name in names:
        if name in row:
            return row[name]
    return None


def chart_series(rows, indicator, label):
    points = []
    for row in rows:
        if field(row, "indicator", "показатель") != indicator:
            continue
        value = number(field(row, "value", "значение"))
        if value is None:
            continue
        date = str(field(row, "period", "месяц") or "")[:10]
        if date < "2025-01":
            continue
        points.append((date, value))
    points = sorted(points)[-24:]
    unit = next((field(row, "unit", "единица") or ""
                 for row in rows if field(row, "indicator", "показатель") == indicator), "")
    return {
        "label": label,
        "unit": unit,
        "labels": [date[5:7] + "." + date[2:4] if len(date) >= 7 else date for date, _ in points],
        "values": [round(value, 3) for _, value in points],
    }


def counter_values(rows, field, limit=6):
    counts = {}
    for row in rows:
        key = (row.get(field) or "").strip()
        if not key:
            continue
        counts[key] = counts.get(key, 0) + 1
    return [{"name": name, "value": count} for name, count in
            sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]]


def vacancy_stats(p, rows):
    salaries = sorted(value for row in rows if (value := number(row.get("salary_min"))) is not None and value > 0)
    quartiles = statistics.quantiles(salaries, n=4) if len(salaries) >= 4 else (None, None, None)
    bins = [
        {"name": "до 30 тыс.", "value": 0},
        {"name": "30–50 тыс.", "value": 0},
        {"name": "50–80 тыс.", "value": 0},
        {"name": "80–120 тыс.", "value": 0},
        {"name": "свыше 120 тыс.", "value": 0},
    ]
    for salary in salaries:
        index = 0 if salary < 30000 else 1 if salary < 50000 else 2 if salary < 80000 else 3 if salary < 120000 else 4
        bins[index]["value"] += 1
    experience = counter_values(rows, "experience", 5)
    for item in experience:
        item["name"] = {"0": "без опыта", "1": "до 1 года"}.get(item["name"], item["name"])
    source_rows = read_csv(p.labor_sources)
    return {
        "total": len(rows),
        "with_salary": len(salaries),
        "median": round(statistics.median(salaries)) if salaries else None,
        "q1": round(quartiles[0]) if quartiles[0] is not None else None,
        "q3": round(quartiles[2]) if quartiles[2] is not None else None,
        "mean": round(statistics.mean(salaries)) if salaries else None,
        "salary_bins": bins,
        "experience": experience,
        "education": counter_values(rows, "education", 5),
        "schedule": counter_values(rows, "schedule", 5),
        "top_professions": [{"name": row.get("профессия", ""), "value": number(row.get("вакансий"))}
                            for row in read_csv(p.top_prof)[:8]],
        "top_employers": counter_values(rows, "company", 8),
        "sources": source_rows,
    }


def kpis(card, tables_count):
    result = []
    if not card:
        if tables_count:
            result.append({"label": "Таблиц Росстата со строкой региона", "value": tables_count, "unit": ""})
        return result
    indicators = card.get("indicators", {})
    finance = card.get("finance", {})
    labor = card.get("labor", {})
    goods = card.get("goods", {})
    bank = finance.get("bank_of_russia", {}).get("business_overdue_share", {})
    hh = labor.get("hh_stats", {})
    retail = goods.get("rosstat_market", {}).get("retail_turnover_month", {})
    sme = goods.get("sme", {})
    items = (
        ("Население", indicators.get("population_ths"), "тыс. чел.", 1),
        ("ВРП", indicators.get("grp_bln_rub"), "млрд ₽", 0),
        ("Занятые", indicators.get("employed_ths"), "тыс. чел.", 1),
        ("Доля просрочки", bank.get("value"), "%", 2),
        ("Объявления", labor.get("vacancies"), "", 0),
        ("hh.индекс", hh.get("hh_index", {}).get("value"), "резюме/вакансия", 1),
        ("Оборот розницы", number(retail.get("value")) / 1000 if number(retail.get("value")) is not None else None, "млрд ₽", 2),
        ("Субъекты МСП", sme.get("enterprises"), "", 0),
        ("Магазины в OSM", goods.get("shops"), "", 0),
    )
    for label, value, unit, digits in items:
        numeric = number(value)
        if numeric is None:
            continue
        result.append({"label": label, "value": round(numeric, digits), "unit": unit, "digits": digits})
    return result


def region_data(slug, config):
    entry = config["regions"][slug]
    p = paths.get(slug)
    card = read_json(p.region_card)
    tables_file = Path(p.tables)
    tables_data = json.loads(tables_file.read_text(encoding="utf-8")) if tables_file.is_file() else []
    tables_count = len(tables_data) if isinstance(tables_data, list) else 0
    result = {
        "slug": slug,
        "name": card.get("region", {}).get("name") or entry["name"],
        "district": card.get("region", {}).get("district_title")
        or config["districts"].get(entry["district"], {}).get("title", entry["district"]),
        "built": (card.get("built") or "")[:10],
        "kpis": kpis(card, tables_count),
        "boundary": None,
        "cities": [],
        "objects": [],
        "vacancies": [],
        "charts": [],
        "spheres": [],
        "vacancy_stats": {},
        "sectors": card.get("sectors", {}),
        "sources": [],
    }

    if os.path.isfile(p.boundary):
        result["boundary"] = trim_geojson(read_json(p.boundary))
    for city in read_json(p.cities).get("cities", []):
        coords = point(city.get("lat"), city.get("lon"))
        if coords:
            result["cities"].append({"name": city.get("name", ""), "kind": city.get("kind", ""),
                                     "lat": coords[0], "lon": coords[1]})
    for row in read_csv(p.objects_by_city):
        coords = point(row.get("lat"), row.get("lon"))
        if not coords:
            continue
        category = (row.get("category") or "").strip()
        result["objects"].append({
            "lat": coords[0], "lon": coords[1],
            "category": category,
            "category_label": OBJECT_LABELS.get(category, "Прочее"),
            "name": (row.get("name") or row.get("brand") or row.get("operator") or "").strip(),
            "brand": (row.get("brand") or row.get("operator") or "").strip(),
            "settlement": (row.get("settlement") or "").strip(),
        })
    vacancy_rows = read_csv(p.vacancies)
    for row in vacancy_rows:
        coords = point(row.get("lat"), row.get("lng"))
        if not coords:
            continue
        result["vacancies"].append({
            "lat": coords[0], "lon": coords[1],
            "job": (row.get("job_name") or "").strip(),
            "company": (row.get("company") or "").strip(),
            "salary_from": number(row.get("salary_min")),
            "salary_to": number(row.get("salary_max")),
            "category": (row.get("category") or "").strip(),
            "city": (row.get("city") or "").strip()[:110],
            "date": (row.get("creation_date") or "")[:10],
        })
    if not card:
        result["kpis"] = [
            {"label": "Таблиц Росстата со строкой региона", "value": tables_count, "unit": "", "digits": 0},
            {"label": "Объектов OSM", "value": len(result["objects"]), "unit": "", "digits": 0},
            {"label": "Населённых пунктов", "value": len(result["cities"]), "unit": "", "digits": 0},
            {"label": "Вакансий с координатами", "value": len(result["vacancies"]), "unit": "", "digits": 0},
        ]

    result["vacancy_stats"] = vacancy_stats(p, vacancy_rows)

    hh_rows = read_csv(p.hh_stats_analysis)
    bank_rows = read_csv(p.bank_analysis)
    market_rows = read_csv(p.market_analysis)
    result["charts"] = [
        chart_series(hh_rows, SERIES_LABELS["hh_index"], "hh.индекс"),
        chart_series(bank_rows, "business_overdue_share", "Просрочка по кредитам"),
        chart_series(market_rows, "retail_turnover_month", "Оборот розницы за месяц"),
        chart_series(market_rows, "services_volume_index", "Объём платных услуг"),
    ]
    for row in read_csv(p.spheres)[:8]:
        result["spheres"].append({
            "name": row.get("сфера деятельности", ""),
            "vacancies": number(row.get("вакансий")),
            "salary": number(row.get("медиана зарплаты, ₽")),
        })

    for key, label in SOURCE_LABELS.items():
        data_attr, status_attr = REGIONAL_SOURCES[key]
        info = source_status(getattr(p, status_attr), getattr(p, data_attr))
        snapshot = info.get("snapshot") or {}
        rows = snapshot.get("rows")
        if rows is None and info.get("has_data"):
            rows = len(read_csv(getattr(p, data_attr)))
        result["sources"].append({
            "label": label,
            "status": info.get("status", "missing"),
            "date": (snapshot.get("as_of") or snapshot.get("period_from") or "")[:10],
            "rows": rows,
            "reason": info.get("reason") or "",
        })
    return result


def main():
    config = paths.load_config()
    regions = {}
    for slug in sorted(entry.name for entry in (ROOT / "regions").iterdir()
                       if entry.is_dir() and (entry / "data").is_dir() and slug_ok(entry.name, config)):
        regions[slug] = region_data(slug, config)
    payload = {"generated_by": "site/build_data.py", "regions": regions}
    text = "/* Сгенерировано site/build_data.py. Не редактируйте вручную. */\n"
    text += "window.REGION_DATA = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n"
    OUT.write_text(text, encoding="utf-8")
    print(f"site/data.js: {OUT.stat().st_size // 1024} КБ; регионов: {len(regions)}")
    for slug, data in regions.items():
        print(f"  {slug}: {len(data['objects'])} объектов, {len(data['vacancies'])} вакансий, "
              f"{len(data['cities'])} городов")


def slug_ok(slug, config):
    return slug in config["regions"]


if __name__ == "__main__":
    main()
