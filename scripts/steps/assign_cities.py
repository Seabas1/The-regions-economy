# -*- coding: utf-8 -*-
"""Привязка объектов к ближайшему городу региона.

В OSM тег addr:city заполнен редко, поэтому город определяется геометрически:
ближайший из городов и посёлков городского типа (place=city|town), собранных
шагом parse_osm_objects из того же PBF. Nominatim не нужен.

Расстояние считается в плоской аппроксимации: 111 км на градус широты и
111*cos(широта) на градус долготы. Сравниваются квадраты расстояний, корень
берётся один раз для найденного минимума.
"""
import csv, json, os, sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
P = paths.get()

CITIES = P.cities
SRC = P.objects
OUT = P.objects_by_city
THRESHOLD_KM = 30.0

if not os.path.exists(CITIES):
    raise SystemExit("нет %s — сначала шаг parse_osm_objects" % CITIES)

cities = json.load(open(CITIES, encoding="utf-8")).get("cities", [])
if not cities:
    raise SystemExit("в %s пусто — шаг parse_osm_objects не нашёл place=city|town" % CITIES)

# одноимённые пункты схлопываем: оставляем более крупный тип (city > town)
best = {}
for c in cities:
    key = c["name"].strip().lower()
    if key not in best or (c.get("kind") == "city" and best[key].get("kind") != "city"):
        best[key] = c
cities = list(best.values())

names = [c["name"] for c in cities]
clon = np.array([c["lon"] for c in cities], dtype=np.float64)
clat = np.array([c["lat"] for c in cities], dtype=np.float64)

rows = []
with open(SRC, encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f, delimiter=";"))

lons = np.array([float(r["lon"]) for r in rows])
lats = np.array([float(r["lat"]) for r in rows])

idx = np.zeros(len(rows), dtype=np.int64)
dist = np.zeros(len(rows), dtype=np.float64)
BATCH = 5000
for start in range(0, len(rows), BATCH):
    sl = slice(start, start + BATCH)
    lo, la = lons[sl], lats[sl]
    lon_km = 111.0 * np.cos(np.radians(np.clip(la.mean(), -60, 60)))
    dlon = (lo[:, None] - clon[None, :]) * lon_km
    dlat = (la[:, None] - clat[None, :]) * 111.0
    d2 = dlon ** 2 + dlat ** 2
    i = d2.argmin(axis=1)
    idx[sl] = i
    dist[sl] = np.sqrt(d2[np.arange(len(i)), i])

n_far = 0
for r, i, d in zip(rows, idx, dist):
    if d <= THRESHOLD_KM:
        r["settlement"] = names[i]
    else:
        r["settlement"] = "прочие населённые пункты"
        n_far += 1

FIELDS = list(rows[0].keys())
if "settlement" not in FIELDS:
    FIELDS.append("settlement")
with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=FIELDS, delimiter=";")
    w.writeheader()
    w.writerows(rows)

share = 100.0 * (1 - n_far / max(1, len(rows)))
print("объектов: %d, городов/пгт: %d" % (len(rows), len(cities)))
print("в пределах %.0f км: %.1f%%" % (THRESHOLD_KM, share))
print("в «прочие населённые пункты»: %d" % n_far)
top = {}
for r in rows:
    top[r["settlement"]] = top.get(r["settlement"], 0) + 1
for name, n in sorted(top.items(), key=lambda kv: -kv[1])[:8]:
    print("  %-32s %d" % (name, n))
print("сохранено:", OUT)
