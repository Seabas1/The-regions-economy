# -*- coding: utf-8 -*-
"""Разбор PBF OpenStreetMap: объекты экономики внутри границы региона + города.

Берутся только точки и линии (nodes/ways), отношения не разбираются — поэтому
некоторые крупные объекты (заводы-мультиполигоны) могут потеряться.
Объекты фильтруются по реальному контуру области (point-in-polygon на numpy),
а не по прямоугольнику: bbox региона захватывает соседние области.

Дополнительно собираются города и посёлки городского типа (place=city|town):
они нужны шагу привязки объектов к населённым пунктам и не требуют Nominatim.
"""
import csv, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths  # добавляет папку .tools в sys.path (там лежит osmium)

import numpy as np
import osmium as o

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
P = paths.get()

OSMDIR = P.osm_data
PBF = P.pbf
BOUNDARY = P.boundary
CITY_KINDS = ("city", "town")


def load_boundary(path):
    """Возвращает список (outer, holes) для Polygon и MultiPolygon."""
    geo = json.load(open(path, encoding="utf-8"))
    kind = geo.get("type")
    polys = []
    if kind == "MultiPolygon":
        raw = geo["coordinates"]
    elif kind == "Polygon":
        raw = [geo["coordinates"]]
    else:
        raise SystemExit("в %s ожидался Polygon/MultiPolygon, а не %r" % (path, kind))
    for poly in raw:
        outer = np.asarray(poly[0], dtype=np.float64)
        holes = [np.asarray(h, dtype=np.float64) for h in poly[1:]]
        polys.append((outer, holes))
    return polys


POLYS = load_boundary(BOUNDARY)


def ray_inside(poly, pts):
    """Векторно: точки внутри многоугольника (луч вправо, нечётное число пересечений)."""
    n = len(poly)
    inside_mask = np.zeros(len(pts), dtype=bool)
    x, y = pts[:, 0], pts[:, 1]
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        cond = (y1 > y) != (y2 > y)
        xint = (x2 - x1) * (y - y1) / (y2 - y1 + 1e-300) + x1
        inside_mask ^= cond & (x < xint)
    return inside_mask


def inside_batch(pts, batch=800):
    """Маска «точка внутри региона» с учётом дырок; считается порциями по памяти."""
    result = np.zeros(len(pts), dtype=bool)
    for start in range(0, len(pts), batch):
        chunk = pts[start:start + batch]
        mask = np.zeros(len(chunk), dtype=bool)
        for outer, holes in POLYS:
            m = ray_inside(outer, chunk)
            for h in holes:
                m &= ~ray_inside(h, chunk)
            mask |= m
        result[start:start + batch] = mask
    return result


# --- классификация тегов -----------------------------------------------------
def classify(t):
    """Категория объекта по тегам + дополнительные поля строки CSV."""
    amenity = t.get("amenity", "")
    if amenity in ("bank", "atm"):
        return "bank" if amenity == "bank" else "atm", t.get("name", ""), t.get("operator", ""), t.get("brand", "")
    shop = t.get("shop", "")
    if shop in ("supermarket", "convenience", "general"):
        return "shop", t.get("name", ""), t.get("operator", ""), t.get("brand", "")
    if t.get("industrial"):
        return "industry", t.get("name", ""), t.get("operator", ""), t.get("brand", "")
    if shop in ("beauty", "hairdresser", "massage"):
        return "service", t.get("name", ""), t.get("operator", ""), t.get("brand", "")
    if t.get("leisure") in ("tanning_salon",):
        return "service", t.get("name", ""), t.get("operator", ""), t.get("brand", "")
    return None, "", "", ""


rows = []
warn = [0]


class Parser(o.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.count = 0

    def node(self, n):
        t = n.tags
        place = t.get("place", "")
        if place in CITY_KINDS and t.get("name"):
            name = t.get("name")
            if not any(c["name"] == name and abs(c["lon"] - n.location.lon) < 0.2
                       and abs(c["lat"] - n.location.lat) < 0.2 for c in cities):
                cities.append({"name": name, "lon": n.location.lon, "lat": n.location.lat,
                               "kind": "city" if place == "city" else "town"})
        cat, name, operator, brand = classify(t)
        if not cat:
            return
        rows.append({
            "osm_type": "node", "osm_id": n.id, "category": cat, "name": name,
            "lon": n.location.lon, "lat": n.location.lat, "city": "",
            "street": t.get("addr:street", ""), "housenumber": t.get("addr:housenumber", ""),
            "operator": operator, "brand": brand,
            "shop": t.get("shop", ""), "industrial": t.get("industrial", ""),
            "amenity": t.get("amenity", ""),
        })
        self.count += 1

    def way(self, w):
        t = w.tags
        cat, name, operator, brand = classify(t)
        if not cat:
            return
        try:
            locs = [n.location for n in w.nodes]
        except (o.InvalidLocationError, RuntimeError):
            warn[0] += 1
            return
        if not locs:
            return
        lon, lat = w.nodes[0].location.lon, w.nodes[0].location.lat
        street = t.get("addr:street", "")
        hn = t.get("addr:housenumber", "")
        rows.append({
            "osm_type": "way", "osm_id": w.id, "category": cat, "name": name,
            "lon": lon, "lat": lat, "city": "", "street": street, "housenumber": hn,
            "operator": operator, "brand": brand,
            "shop": t.get("shop", ""), "industrial": t.get("industrial", ""),
            "amenity": t.get("amenity", ""),
        })
        self.count += 1


cities = []
t0 = time.time()
h = Parser()
h.apply_file(PBF, locations=True, idx="flex_mem")
print("объектов-кандидатов: %d, городов: %d (%.1f с)" % (len(rows), len(cities), time.time() - t0))
if warn[0]:
    print("предупреждений о локациях:", warn[0])

# --- фильтр по границе -------------------------------------------------------
pts = np.array([[r["lon"], r["lat"]] for r in rows], dtype=np.float64)
mask = inside_batch(pts) if len(rows) else np.zeros(0, dtype=bool)
inside_rows = [r for r, ok in zip(rows, mask) if ok]
print("объектов внутри границы: %d (%.1f%% кандидатов)" % (len(inside_rows), 100.0 * len(inside_rows) / max(1, len(rows))))

# --- города внутри границы ---------------------------------------------------
if cities:
    cpts = np.array([[c["lon"], c["lat"]] for c in cities], dtype=np.float64)
    cmask = inside_batch(cpts)
    cities = [c for c, ok in zip(cities, cmask) if ok]
    with open(P.cities, "w", encoding="utf-8") as f:
        json.dump({"cities": cities}, f, ensure_ascii=False, indent=1)
    print("городов внутри границы: %d -> %s" % (len(cities), P.cities))
else:
    print("ВНИМАНИЕ: в выгрузке не нашлось place=city|town — привязка к городам не сработает")

FIELDS = ["osm_type", "osm_id", "category", "name", "lon", "lat", "city", "street",
          "housenumber", "operator", "brand", "shop", "industrial", "amenity"]
with open(P.objects, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=FIELDS, delimiter=";")
    w.writeheader()
    w.writerows(inside_rows)

by_cat = {}
for r in inside_rows:
    by_cat[r["category"]] = by_cat.get(r["category"], 0) + 1
print("по категориям:", ", ".join("%s=%d" % (k, v) for k, v in sorted(by_cat.items())))
print("сохранено:", P.objects)
