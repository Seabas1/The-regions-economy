# -*- coding: utf-8 -*-
"""Сборка config/regions.json: названия регионов, коды trudvsem, федеральные округа.

Откуда берутся данные:
  * API «Работа в России»: по коду региона (2 цифры) отдаёт его название —
    это самый надёжный способ получить коды trudvsem для всех субъектов;
  * таблица 1.1 сборника Росстата — как регион называется в статистике
    (по этой подстроке rosstat_extract_region ищет строку региона).

Запуск: python scripts/steps/update_regions.py [--refresh]
  --refresh — заново опросить API, не используя кэш .tools/regions_raw.json
"""
import json, os, ssl, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import paths

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
P = paths.get()
CACHE = os.path.join(paths.TOOLS, "regions_raw.json")
CTX = ssl._create_unverified_context()
API = "https://opendata.trudvsem.ru/api/v1/vacancies/region/%02d00000000000?limit=1"

DISTRICTS = {
    "central-fed-district": "Центральный",
    "northwestern-fed-district": "Северо-Западный",
    "south-fed-district": "Южный",
    "north-caucasus-fed-district": "Северо-Кавказский",
    "volga-fed-district": "Приволжский",
    "urals-fed-district": "Уральский",
    "siberian-fed-district": "Сибирский",
    "far-eastern-fed-district": "Дальневосточный",
    "crimean-fed-district": "Крымский",
}

# код trudvsem (2 цифры) -> федеральный округ
DISTRICT_BY_CODE = {
    "central-fed-district": [31, 32, 33, 36, 37, 40, 44, 46, 48, 50, 57, 62, 67, 68, 69, 71, 76, 77],
    "northwestern-fed-district": [10, 11, 29, 35, 39, 47, 51, 53, 60, 78, 83],
    "south-fed-district": [1, 8, 23, 30, 34, 61],
    "north-caucasus-fed-district": [5, 6, 7, 9, 15, 20, 26],
    "volga-fed-district": [2, 12, 13, 16, 18, 21, 43, 52, 56, 58, 59, 63, 64, 73],
    "urals-fed-district": [45, 66, 72, 74, 86, 89],
    "siberian-fed-district": [4, 17, 19, 22, 24, 38, 42, 54, 55, 70],
    "far-eastern-fed-district": [3, 14, 25, 27, 28, 41, 49, 65, 75, 79, 87],
    "crimean-fed-district": [91, 92],
}
CODE_TO_DISTRICT = {c: d for d, codes in DISTRICT_BY_CODE.items() for c in codes}

# ручные замены: код -> как искать регион в тексте сборника (подстрока)
MATCH_OVERRIDES = {
    1: "Республика Адыгея",
    21: "Чувашская Республика",
    42: "Кемеровская область",
    77: "Москва",
    78: "Санкт-Петербург",
    15: "Северная Осетия",
    86: "Ханты-Мансийский",
    89: "Ямало-Ненецкий автономный округ",
    91: "Республика Крым",
    92: "Севастополь",
}

TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}


def slugify(name):
    s = name.lower()
    s = re.sub(r"\(.*?\)", "", s)
    s = s.replace(" - ", "-").replace(" ", "-")
    out = "".join(TRANSLIT.get(ch, ch) for ch in s)
    out = re.sub(r"[^a-z0-9-]+", "-", out)
    out = re.sub(r"-+", "-", out).strip("-")
    for pref in ("respublika-", "gorod-"):
        if out.startswith(pref) and len(out) > len(pref) + 3:
            out = out[len(pref):]
    for suf in ("-oblast", "-kray"):
        if out.endswith(suf) and len(out) > len(suf) + 3:
            out = out[:-len(suf)]
    return out


def clean_name(name):
    n = re.sub(r"\s*\([^)]*\)\s*", " ", name).strip()
    return re.sub(r"\s+", " ", n)


def probe(code):
    url = API % code
    req = urllib.request.Request(url, headers={"User-Agent": "region-econ-research/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        vacs = d.get("results", {}).get("vacancies") or []
        if not vacs:
            return {"code2": code, "code": "%02d00000000000" % code, "name": None}
        reg = vacs[0]["vacancy"].get("region") or {}
        return {"code2": code, "code": reg.get("region_code") or "%02d00000000000" % code,
                "name": reg.get("name")}
    except Exception as e:
        return {"code2": code, "code": "%02d00000000000" % code, "name": None, "error": repr(e)[:80]}


def load_raw(refresh=False):
    if os.path.exists(CACHE) and not refresh:
        return json.load(open(CACHE, encoding="utf-8"))
    print("опрос API trudvsem по кодам 01..99 ...", flush=True)
    with ThreadPoolExecutor(max_workers=8) as ex:
        rows = list(ex.map(probe, range(1, 100)))
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(rows, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False)
    print("кэш: %s (с названием: %d)" % (CACHE, sum(1 for r in rows if r.get("name"))))
    return rows


def main():
    refresh = "--refresh" in sys.argv
    rows = load_raw(refresh)

    txt_path = os.path.join(P.shared_txt, "R_01.txt")
    if not os.path.exists(txt_path):
        raise SystemExit("нет %s — сначала этапы download_rosstat/unpack/rosstat_text" % txt_path)
    txt = open(txt_path, encoding="utf-8", errors="replace").read()

    regions, problems = {}, []
    for r in rows:
        name = r.get("name")
        if not name:
            continue
        c = r["code2"]
        district = CODE_TO_DISTRICT.get(c)
        if district is None:
            continue    # Байконур и новые территории: нет выгрузок Geofabrik
        match = MATCH_OVERRIDES.get(c) or clean_name(name)
        slug = slugify(clean_name(name))
        if slug in regions:
            slug = slug + "-" + str(c)
        found = txt.count(match)
        if not found:
            problems.append((c, name, match))
        regions[slug] = {
            "code2": c, "name": clean_name(name), "trudvsem_code": r["code"],
            "rosstat_match": match, "district": district, "rosstat_hits": found,
        }

    cfg = {
        "version": 1,
        "default": slugify("Саратовская область"),
        "districts": {k: {"title": v,
                          "url": "https://download.geofabrik.de/russia/%s-latest.osm.pbf" % k}
                      for k, v in DISTRICTS.items()},
        "regions": dict(sorted(regions.items(), key=lambda kv: kv[1]["code2"])),
    }
    out = os.path.join(paths.CONFIG, "regions.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(cfg, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print("регионов в реестре: %d -> %s" % (len(regions), out))
    if problems:
        print("\nНЕ НАЙДЕНЫ в таблице 1.1 (проверить вручную):")
        for c, name, match in problems:
            print("  %02d  %-45s искали: %r" % (c, name, match))
    by_d = {}
    for reg in regions.values():
        by_d[reg["district"]] = by_d.get(reg["district"], 0) + 1
    print("по округам:", ", ".join("%s=%d" % (k, v) for k, v in sorted(by_d.items())))


if __name__ == "__main__":
    main()
