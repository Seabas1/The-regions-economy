# -*- coding: utf-8 -*-
"""Карточка региона: главные числа региона в одном JSON.

Собирает показатели из сводных таблиц (analiz/) и добавляет то, чего в них нет
(формы собственности, доля Сбербанка, квартили зарплат), считая прямо по данным.

Карточка — не отчёт, а машиночитаемый паспорт региона: по ней можно сравнить
регионы между собой и показать краткую сводку без презентации.
"""
import os, sys, time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import paths
import rosstat_values as rv
from metrics import (bank_metrics, deposits_per_resident, latest_series, market_metrics, municipal_metrics,
                     salary_metrics, sme_metrics)
from source_data import REGIONAL_SOURCES, divide, number as num, read_csv, read_json, source_status, write_json

P = paths.get()
TODAY = time.strftime("%Y-%m-%d")


def pick(rows, name, column="значение"):
    for r in rows:
        if r.get("показатель") == name:
            return num(r.get(column))
    return None


# ---------------------------------------------------------------- показатели
ov = read_csv(P.overview)
area = pick(ov, "площадь")
pop = pick(ov, "население на 01.01.2024")
pop_2010 = pick(ov, "население 2010")
urban = pick(ov, "городское население 2023")
employed = pick(ov, "занятые")
income = pick(ov, "среднедушевые доходы")
wage = pick(ov, "средняя зарплата")
grp = pick(ov, "ВРП 2023")
grp_pc = pick(ov, "ВРП на душу")
invest = pick(ov, "инвестиции")
mo = pick(ov, "муниципальные образования")

# дополнительно — то, что не попало в обзорную таблицу
t = rv.load(P.tables) if os.path.exists(P.tables) else []
municipalities = read_csv(P.mo_population)
municipal = municipal_metrics(municipalities)
districts = okrugs = None
org_total = org_priv = org_state = org_mun = None
turn_total = turn_priv = turn_state = turn_mun = None
if t:
    try:
        districts = rv.require(t, "1.7", label="муници- пальные районы")
        okrugs = rv.require(t, "1.7", label="городские округа")
    except LookupError:
        pass
    try:
        org_total = rv.require(t, "12.4", label="Всего организаций")
        org_priv = rv.require(t, "12.4", label="частная")
        org_state = rv.require(t, "12.4", label="государственная")
        org_mun = rv.require(t, "12.4", label="муниципальная")
        turn_total = rv.require(t, "12.7", label="Оборот –  всего")
        turn_priv = rv.require(t, "12.7", label="частная")
        turn_state = rv.require(t, "12.7", label="государственная")
        turn_mun = rv.require(t, "12.7", label="муниципальная")
    except LookupError:
        pass

indicators = {
    "area_ths_km2": area,
    "population_ths": pop,
    "population_2010_ths": pop_2010,
    "population_change_pct": round(100 * (pop / pop_2010 - 1), 1) if pop and pop_2010 else None,
    "urban_share_pct": urban,
    "employed_ths": employed,
    "income_rub_month": income,
    "wage_rub": wage,
    "grp_bln_rub": grp,
    "grp_per_capita_rub": grp_pc,
    "investment_bln_rub": invest,
    "investment_share_of_grp_pct": round(100 * invest / grp, 1) if invest and grp else None,
    "municipalities": mo,
    "municipal_districts": districts,
    "urban_okrugs": okrugs,
}

# ---------------------------------------------------------------- секторы
sec = read_csv(P.sectors)
sectors = {}
for r in sec:
    key = "grp_pct" if "ВРП" in r["разрез"] else "employment_pct"
    sectors[key] = {"primary": num(r["первичный"]), "secondary": num(r["вторичный"]),
                    "tertiary": num(r["третичный"])}

ownership = {
    "organizations_total": org_total,
    "organizations_private_share_pct": round(100 * org_priv / org_total, 1) if org_priv and org_total else None,
    "organizations_state_municipal_share_pct": round(100 * (org_state + org_mun) / org_total, 1)
    if org_state and org_mun and org_total else None,
    "turnover_bln_rub": turn_total,
    "turnover_private_share_pct": round(100 * turn_priv / turn_total, 1) if turn_priv and turn_total else None,
    "turnover_state_municipal_share_pct": round(100 * (turn_state + turn_mun) / turn_total, 1)
    if turn_state and turn_mun and turn_total else None,
}

# ---------------------------------------------------------------- финансы
fin = {r["показатель"]: r for r in read_csv(P.fin_series)}
dep_total = num((fin.get("вклады всего, млн ₽") or {}).get("2025"))
dep_pop = num((fin.get("вклады населения, млн ₽") or {}).get("2025"))
sber = num((fin.get("Сбербанк, рублёвые вклады, млн ₽") or {}).get("2025"))
per_capita = deposits_per_resident(t, municipalities, {
    year: (num(fin.get("вклады всего, млн ₽", {}).get(year)),
           num(fin.get("вклады населения, млн ₽", {}).get(year))) for year in ("2011", "2025")
})
households_per_capita = {year: values["households"] for year, values in per_capita.items()}

brands = read_csv(P.brands) if os.path.exists(P.brands) else []
by_city = read_csv(P.objects_by_city) if os.path.exists(P.objects_by_city) else []
banks = sum(1 for r in by_city if r.get("category") == "bank")
atms = sum(1 for r in by_city if r.get("category") == "atm")
finance = {
    "credit_organizations": {"2011": num((fin.get("кредитные организации") or {}).get("2011")),
                             "2025": num((fin.get("кредитные организации") or {}).get("2025"))},
    "branches": {"2011": num((fin.get("филиалы") or {}).get("2011")),
                 "2025": num((fin.get("филиалы") or {}).get("2025"))},
    "deposits_mln_rub": {"2011": num((fin.get("вклады всего, млн ₽") or {}).get("2011")),
                         "2025": dep_total},
    "deposits_population_mln_rub": {"2011": num((fin.get("вклады населения, млн ₽") or {}).get("2011")),
                                    "2025": dep_pop},
    "deposits_legal_mln_rub": {"2011": num((fin.get("вклады юрлиц, млн ₽") or {}).get("2011")),
                               "2025": num((fin.get("вклады юрлиц, млн ₽") or {}).get("2025"))},
    "credits_legal_mln_rub": {"2011": num((fin.get("кредиты юрлицам, млн ₽") or {}).get("2011")),
                              "2025": num((fin.get("кредиты юрлицам, млн ₽") or {}).get("2025"))},
    "deposits_per_capita_rub": households_per_capita,
    "household_deposits_per_capita_rub": households_per_capita,
    "all_deposits_per_capita_rub": {year: values["all"] for year, values in per_capita.items()},
    "deposits_population_as_of": {year: values["population_as_of"] for year, values in per_capita.items()},
    "bank_of_russia": latest_series(bank_metrics(read_csv(P.bank_series))),
    "sberbank_deposits_mln_rub": sber,
    "sberbank_share_of_population_deposits_pct": round(100 * sber / dep_pop, 1) if sber and dep_pop else None,
    "osm_objects": {"banks": banks, "atms": atms},
    "bank_to_atm_ratio": round(banks / atms, 2) if atms else None,
    "top_brands": [{"brand": r["бренд"], "objects": int(num(r["объектов"]) or 0)} for r in brands[:5]],
}

# ---------------------------------------------------------------- труд
vac = read_csv(P.vacancies)
labor_status = source_status(P.vacancies_status, P.vacancies)
hh = read_csv(P.hh_csv)
hh_status = source_status(P.hh_status, P.hh_csv)
salary = salary_metrics(vac)
top_spheres = [{"sphere": r["сфера деятельности"], "vacancies": int(num(r["вакансий"]) or 0),
                "median_salary": num(r["медиана зарплаты, ₽"])}
               for r in read_csv(P.spheres)[:5]]
top_prof = [{"profession": r["профессия"], "vacancies": int(num(r["вакансий"]) or 0)}
            for r in read_csv(P.top_prof)[:5]]
labor = {
    "vacancies": len(vac) if labor_status["has_data"] else None,
    "with_salary_share": round(salary["with_salary_share"], 3) if vac else None,
    "salary_rub": salary["salary_rub"],
    "vacancies_above_100k": salary["vacancies_above_100k"] if labor_status["has_data"] else None,
    "spheres": len(read_csv(P.spheres)),
    "top_spheres": top_spheres,
    "top_professions": top_prof,
    "hh": {"vacancies": len(hh), **salary_metrics(hh, "salary_from", rubles_only=True)} if hh_status["has_data"] else None,
    "hh_stats": latest_series(read_csv(P.hh_stats_csv)),
}

# ---------------------------------------------------------------- товары
gd = {r["показатель"]: r for r in read_csv(P.goods)}


def g(name, col="значение"):
    return num((gd.get(name) or {}).get(col))


by_city_rows = [r for r in by_city if r.get("category") == "shop"]
city_shop = {}
for r in by_city_rows:
    name = (r.get("settlement") or "").strip()
    if name:
        city_shop[name] = city_shop.get(name, 0) + 1
top_cities = sorted(city_shop.items(), key=lambda kv: -kv[1])[:5]
shops = g("магазины")
production = g("производства")
industry = g("промышленность всего")
manufacturing = g("обрабатывающие производства")
retail = g("оборот розничной торговли")
goods = {
    "shops": shops,
    "services": g("услуги"),
    "production_objects": production,
    "industry_bln_rub": industry,
    "manufacturing_bln_rub": manufacturing,
    "manufacturing_share_of_industry_pct": round(100 * manufacturing / industry, 1)
    if manufacturing and industry else None,
    "agriculture_bln_rub": g("продукция сельского хозяйства"),
    "retail_bln_rub": retail,
    "industry_to_retail_ratio": round(industry / retail, 2) if industry and retail else None,
    "shop_to_production_ratio": round(divide(shops, production), 1) if shops is not None and production else None,
    "sme": sme_metrics(read_csv(P.sme_csv), t, municipalities),
    "rosstat_market": latest_series(market_metrics(read_csv(P.rosstat_market))),
    "top_cities": [{"city": c, "shops": n} for c, n in top_cities],
    "top3_cities_shop_share_pct": round(100 * sum(n for _, n in top_cities[:3]) / shops, 1)
    if shops and top_cities else None,
}

cbr = {}
if os.path.exists(P.cbr_summary):
    s = read_json(P.cbr_summary)
    cbr = {
        "total_rf": s.get("total_rf"),
        "registered_in_region": s.get("registered_in_region"),
        "head_office_in_region": s.get("head_office_in_region"),
        "banks_head_office": [b.get("name") for b in s.get("banks_head_office", [])],
        "checked_at": s.get("date"),
    }

card = {
    "schema": 1,
    "built": TODAY,
    "region": {
        "slug": P.slug,
        "name": P.name,
        "district": P.district,
        "district_title": P.district_title,
        "code2": P.code2,
        "trudvsem_code": P.trudvsem_code,
        "rosstat_match": P.rosstat_match,
    },
    "indicators": indicators,
    "sectors": sectors,
    "ownership": ownership,
    "finance": finance,
    "cbr": cbr,
    "labor": labor,
    "goods": goods,
    "municipal": municipal,
    "source_status": {key: source_status(getattr(P, status), getattr(P, data))
                      for key, (data, status) in REGIONAL_SOURCES.items()},
    "cards": {file.stem: file.name for file in sorted((Path(P.home) / "catalog").glob("*.json"))},
    "sources": [
        {"name": "Росстат, «Регионы России — 2025»", "url": "https://rosstat.gov.ru/folder/210/document/13204"},
        {"name": "Портал «Работа в России» (API)", "url": "https://opendata.trudvsem.ru"},
        {"name": "OpenStreetMap (Geofabrik)", "url": P.district_url},
        {"name": "Nominatim (граница региона)", "url": "https://nominatim.openstreetmap.org"},
        {"name": "Банк России, справочник БИК", "url": "https://www.cbr.ru/scripts/XML_bic.asp"},
        {"name": "Банк России, вклады и кредиты", "url": "https://www.cbr.ru/statistics/bank_sector/sors/"},
        {"name": "ФНС, реестр МСП", "url": "https://rmsp.nalog.ru/statistics.html"},
        {"name": "Росстат, региональный мониторинг торговли и услуг (НЦСЭД)",
         "url": "https://repository.nsedc.ru/dataset/rsdocs-1421000210037"},
        {"name": "HH.ru (API вакансий)", "url": "https://api.hh.ru/vacancies"},
        {"name": "hh Статистика, публичная аналитика рынка труда", "url": "https://stats.hh.ru/"},
        {"name": "Росстат, население по муниципалитетам", "url": "https://rosstat.gov.ru/compendium/document/13282"},
    ],
}

def tidy(value):
    """Целые float → int: в JSON не должно быть 38000.0 вместо 38000."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: tidy(v) for k, v in value.items()}
    if isinstance(value, list):
        return [tidy(v) for v in value]
    return value


write_json(P.region_card, tidy(card))

print("карточка региона: %s" % P.region_card)
print("регион: %s" % P.name)
print("ключевые числа:")
print("  население %.1f тыс., ВРП %.0f млрд ₽, занятые %.1f тыс." % (pop or 0, grp or 0, employed or 0))
print("  вклады %.0f млн ₽, Сбербанк %.1f%% вкладов населения" % (dep_total or 0, finance["sberbank_share_of_population_deposits_pct"] or 0))
print("  вакансий %s, медиана зарплаты «от»: %s ₽" % (
    labor["vacancies"] if labor["vacancies"] is not None else "нет данных",
    labor["salary_rub"]["median"] if labor["salary_rub"]["median"] is not None else "—"))
