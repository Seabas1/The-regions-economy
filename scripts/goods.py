# -*- coding: utf-8 -*-
"""РЫНОК ТОВАРОВ И УСЛУГ: размещение объектов и стоимостной масштаб.

Источники: objects_by_city.csv (OpenStreetMap) + табл. 1.1 сборника.
"""
import csv, os, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import paths

P = paths.get()
PROJECT = P.home
sys.path.insert(0, os.path.join(HERE, "steps"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import rosstat_values as rv
from metrics import market_metrics, shown, sme_metrics
from source_data import divide, read_csv, write_csv

OUT = os.path.join(PROJECT, "analiz")
os.makedirs(OUT, exist_ok=True)
t = rv.load(PROJECT)

path = os.path.join(PROJECT, "data", "osm", "objects_by_city.csv")
rows = read_csv(path)
if not rows:
    print("нет data/osm/objects_by_city.csv — блок объектов OSM пропущен")

shops = [r for r in rows if r["category"] == "shop"]
serv = [r for r in rows if r["category"] == "service"]
ind = [r for r in rows if r["category"] == "industry"]

# ---------------------------------------------------------------- деньги
# У городов федерального значения часть строк таблицы 1.1 может отсутствовать.
mining = rv.value(t, "1.1", label="добыча  полезных  ископаемых", part=1)
manuf = rv.value(t, "1.1", label="обрабаты- вающие производства", part=1)
energy = rv.value(t, "1.1", label="обеспечение электрической энергией", part=1)
water = rv.value(t, "1.1", label="водоснабжение; водоотведение", part=1)
agro = rv.value(t, "1.1", label="Продукция  сельского  хозяйства", part=1)
retail = rv.value(t, "1.1", label="Оборот  розничной  торговли", part=1)
finres = rv.value(t, "1.1", label="Сальдированный  финансовый  результат", part=1)
parts = [value for value in (mining, manuf, energy, water) if value is not None]
industry = sum(parts) if parts else None

print("=" * 84)
print("РЫНОК ТОВАРОВ И УСЛУГ")
print("=" * 84)
print("объекты OSM в границах области:")
print("   магазины %d | услуги %d | производства %d | всего %d"
      % (len(shops), len(serv), len(ind), len(rows)))

print("\nформаты магазинов:")
for k, v in Counter(r["shop"] for r in shops).most_common():
    print("   %-14s %4d  (%.1f%%)" % (k, v, 100 * v / len(shops)))

brands = Counter((r["brand"] or r["operator"]).strip() for r in shops
                 if (r["brand"] or r["operator"]).strip())
print("\nторговые сети (brand или operator):")
for k, v in brands.most_common(10):
    print("   %-26s %4d" % (k[:26], v))
print("   с указанием сети: %d из %d (%s%%), сетей всего %d"
      % (sum(brands.values()), len(shops), shown(divide(100 * sum(brands.values()), len(shops)), ".1f"), len(brands)))

print("\nпроизводства по видам:")
ci = Counter(r["industrial"] for r in ind)
for k, v in ci.most_common(8):
    print("   %-14s %4d" % (k, v))
oil_gas = sum(v for k, v in ci.items() if k in ("oil", "gas"))
print("   нефть и газ: %d из %d (%s%%)" % (oil_gas, len(ind), shown(divide(100 * oil_gas, len(ind)))))

by = defaultdict(Counter)
for r in rows:
    by[r["settlement"]][r["category"]] += 1
print("\nтерритории (топ-6 по магазинам): магазины / услуги / производства")
for city, cnt in sorted(by.items(), key=lambda kv: -kv[1]["shop"])[:6]:
    print("   %-24s %4d / %3d / %2d" % (city[:24], cnt["shop"], cnt["service"], cnt["industry"]))
top_names = [city for city, cnt in sorted(by.items(), key=lambda kv: -kv[1]["shop"])[:3]]
top3 = sum(by[c]["shop"] for c in top_names)
total_shop = sum(cnt["shop"] for cnt in by.values())
if total_shop:
    print("   доля трёх территорий с наибольшим числом магазинов (%s): %.1f%%"
          % (", ".join(top_names), 100 * top3 / total_shop))
street = sum(1 for r in rows if r["street"].strip())
print("   адрес улицы указан у %d из %d (%s%%)" % (street, len(rows), shown(divide(100 * street, len(rows)), ".1f")))

print("\nденежный масштаб (Росстат, 2024), млрд ₽:")
print("   промышленность всего %s  (добыча %s + обработка %s + энергетика %s + вода %s)"
      % tuple(shown(value, ".1f") for value in (industry, mining, manuf, energy, water)))
print("   доля обрабатывающих производств в промышленности: %s%%"
      % shown(divide(100 * manuf, industry) if manuf is not None else None, ".1f"))
print("   продукция сельского хозяйства %s" % shown(agro, ".1f"))
print("   оборот розничной торговли     %s" % shown(retail, ".1f"))
print("   сальдированный финансовый результат %s" % shown(finres, ".1f"))
print("\nотношение магазинов к производствам в OSM: %s; отношение отгрузки к обороту розницы: %s"
      % (shown(divide(len(shops), len(ind)), ".1f"), shown(divide(industry, retail), ".1f")))

sme = sme_metrics(read_csv(P.sme_csv), t, read_csv(P.mo_population))
if sme:
    print("Реестр МСП ФНС на %s: %s субъектов, из них ИП — %s; микропредприятия — %s%%" % (
        sme["as_of"], shown(sme["enterprises"]), shown(sme["entrepreneurs"]), shown(sme["micro_share_pct"], ".2f")))

with open(os.path.join(OUT, "объекты_по_городам.csv"), "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["населённый пункт", "банки", "банкоматы", "производства", "магазины", "услуги", "всего"])
    for city, cnt in sorted(by.items(), key=lambda kv: -sum(kv[1].values())):
        w.writerow([city, cnt["bank"], cnt["atm"], cnt["industry"], cnt["shop"],
                    cnt["service"], sum(cnt.values())])

with open(os.path.join(OUT, "товары_сводка.csv"), "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["показатель", "значение", "единица", "источник"])
    for name, val, unit, src in [("магазины", len(shops), "объектов", "OSM"),
                                 ("услуги", len(serv), "объектов", "OSM"),
                                 ("производства", len(ind), "объектов", "OSM"),
                                 ("промышленность всего", industry, "млрд ₽", "табл. 1.1"),
                                 ("обрабатывающие производства", manuf, "млрд ₽", "табл. 1.1"),
                                 ("продукция сельского хозяйства", agro, "млрд ₽", "табл. 1.1"),
                                 ("оборот розничной торговли", retail, "млрд ₽", "табл. 1.1")]:
        w.writerow([name, "%.2f" % val if val is not None else "", unit, src])
    if sme:
        src = "ФНС, реестр МСП на " + sme["as_of"]
        for name, key, unit in [("субъекты МСП", "enterprises", "шт."), ("ИП в реестре МСП", "entrepreneurs", "шт."),
                                ("юрлица в реестре МСП", "legal_entities", "шт."),
                                ("доля микропредприятий в МСП", "micro_share_pct", "%")]:
            w.writerow([name, sme[key], unit, src])
        if sme["per_10000_residents"] is not None:
            w.writerow(["субъекты МСП на 10 000 жителей", sme["per_10000_residents"], "шт.",
                        src + "; население на " + sme["population_as_of"]])

write_csv(P.market_analysis, ("indicator", "period", "period_kind", "value", "unit", "source"),
          market_metrics(read_csv(P.rosstat_market)))

print("\nфайлы записаны в %s" % OUT)
