# -*- coding: utf-8 -*-
"""Граница региона из Nominatim (OpenStreetMap) -> data/osm/region_boundary.geojson.

Используется как фильтр: объекты из PBF отбираются по реальному контуру,
а не по прямоугольнику, который захватывает соседние регионы.
"""
import json
import os
import re
import ssl
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
P = paths.get()
CTX = ssl._create_unverified_context()

# У городов федерального значения Nominatim часто возвращает точку по queries
# вида «Город Москва». Ищем по короткому названию и разбираем все результаты.
short_name = re.sub(r"^(город|Город)\s+", "", P.name)
queries = [
    short_name + ", Россия",
    P.name + ", Россия",
    short_name + ", административный округ, Россия",
]


def fetch(query):
    url = ("https://nominatim.openstreetmap.org/search?format=json&limit=5&polygon_geojson=1&q="
           + urllib.parse.quote(query))
    request = urllib.request.Request(
        url, headers={"User-Agent": "region-econ-research/1.0 (student research)"})
    with urllib.request.urlopen(request, timeout=90, context=CTX) as response:
        return json.loads(response.read().decode("utf-8"))


chosen = None
chosen_query = None
for query in queries:
    try:
        items = fetch(query)
    except Exception as error:
        print("Nominatim вернул ошибку для «%s»: %s" % (query, error))
        continue
    for item in items:
        geometry = item.get("geojson") or {}
        kind = geometry.get("type")
        if kind not in ("Polygon", "MultiPolygon"):
            continue
        # Предпочитаем административную границу, а не отдельный район или площадь.
        if item.get("class") == "boundary" and item.get("type") == "administrative":
            chosen, chosen_query = (geometry, item), query
            break
        if chosen is None:
            chosen, chosen_query = (geometry, item), query
    if chosen:
        break

if chosen is None:
    raise SystemExit("Nominatim не вернул полигон для «%s» (пробовали: %s)"
                     % (P.name, "; ".join(queries)))

geometry, item = chosen
kind = geometry["type"]
os.makedirs(P.osm_data, exist_ok=True)
with open(P.boundary, "w", encoding="utf-8") as handle:
    json.dump(geometry, handle, ensure_ascii=False)

print("регион:", P.name, "|", item.get("display_name", "")[:120])
print("запрос:", chosen_query)
print("тип геометрии:", kind, "-> сохранено:", P.boundary)
if kind == "Polygon":
    print("полигонов: 1, точек внешнего контура:", len(geometry["coordinates"][0]))
else:
    print("полигонов:", len(geometry["coordinates"]),
          "| точек в крупнейшем:", max(len(polygon[0]) for polygon in geometry["coordinates"]))
