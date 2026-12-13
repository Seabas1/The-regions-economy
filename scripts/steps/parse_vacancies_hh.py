# -*- coding: utf-8 -*-
"""HH.ru (HeadHunter): вакансии региона как второй источник спроса на труд.

Зачем: trudvsem — государственный портал, HH — коммерческий. Сравнение двух
источников показывает, насколько выборка зависит от площадки.

Доступ: публичный API HH требует зарегистрированный User-Agent приложения
и с 2024 года отдаёт 403 без токена. Поэтому скрипт:
  * берёт токен из переменной окружения HH_TOKEN (и UA из HH_USER_AGENT);
  * если доступа нет — пишет статус и не роняет пайплайн: отсутствие второго
    источника фиксируется в карточке данных, а не маскируется пустым файлом.

Пишет:
  data/labor/hh_vacancies.csv — вакансии (если доступ есть)
  data/labor/hh_status.json   — что ответил сервер и что из этого следует
"""
import json, os, sys, urllib.error, urllib.request
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import paths
from source_data import publish_source, record_status

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

API = "https://api.hh.ru"
DEFAULT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
PER_PAGE = 100
MAX_PAGES = 20          # предохранитель: 20 страниц по 100 = 2000 вакансий
FIELDS = ("id", "name", "employer", "salary_from", "salary_to", "currency", "area",
          "published_at", "experience", "schedule", "roles", "url")


def get_json(url, timeout=30):
    """GET с заголовками HH; возвращает (код, данные или текст ошибки)."""
    headers = {
        "User-Agent": os.environ.get("HH_USER_AGENT") or DEFAULT_UA,
        "HH-User-Agent": os.environ.get("HH_USER_AGENT") or DEFAULT_UA,
    }
    token = os.environ.get("HH_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:400]
        return e.code, body
    except Exception as e:                                    # сеть, таймаут, TLS
        return 0, "%s: %s" % (type(e).__name__, e)


def find_area(region_name):
    """Id региона в справочнике HH по названию («Саратовская область»)."""
    code, data = get_json(API + "/areas")
    if code != 200 or not isinstance(data, list):
        return None, code, data
    want = region_name.strip().lower().replace("ё", "е")
    for country in data:
        for area in country.get("areas", []):
            if area.get("name", "").strip().lower().replace("ё", "е") == want:
                return area.get("id"), 200, area.get("name")
    return None, 200, "регион не найден в справочнике HH"


def vacancy_row(it):
    salary = it.get("salary") or {}
    return {
        "id": it.get("id"),
        "name": (it.get("name") or "").strip(),
        "employer": ((it.get("employer") or {}).get("name") or "").strip(),
        "salary_from": salary.get("from") or "",
        "salary_to": salary.get("to") or "",
        "currency": salary.get("currency") or "",
        "area": ((it.get("area") or {}).get("name") or ""),
        "published_at": (it.get("published_at") or "")[:10],
        "experience": ((it.get("experience") or {}).get("name") or ""),
        "schedule": ((it.get("schedule") or {}).get("name") or ""),
        "roles": ", ".join(r.get("name", "") for r in (it.get("professional_roles") or [])),
        "url": it.get("alternate_url") or "",
    }


def main():
    P = paths.get()
    os.makedirs(P.labor_data, exist_ok=True)

    status = {
        "source": "HH.ru (api.hh.ru)",
        "region": P.name,
        "token_env": bool(os.environ.get("HH_TOKEN")),
        "available": False,
        "http": None,
        "area_id": None,
        "found": None,
        "collected": 0,
    }
    url = API + "/vacancies"

    area_id, code, info = find_area(P.name)
    status["area_id"] = area_id
    if area_id is None:
        status["http"] = code
        record_status(P.hh_status, "unavailable", url=url,
                      reason="справочник регионов HH недоступен или регион не найден: %s" % (info,),
                      **status)
        return

    rows, page, totals = {}, 0, set()
    reason = None
    while page < MAX_PAGES:
        query = "%s?area=%s&per_page=%d&page=%d" % (url, area_id, PER_PAGE, page)
        code, data = get_json(query)
        status["http"] = code
        if code != 200 or not isinstance(data, dict):
            reason = str(data)[:300]
            break
        if isinstance(data.get("found"), int):
            totals.add(data["found"])
        items = data.get("items") or []
        for item in items:
            row = vacancy_row(item)
            if row["id"]:
                rows[row["id"]] = row
        page += 1
        if not items or page >= (data.get("pages") or 0):
            break

    found = max(totals) if totals else None
    status["found"] = found
    status["collected"] = len(rows)
    status["pages_read"] = page

    if not rows and (reason or found != 0):
        record_status(P.hh_status, "unavailable", url=url,
                      reason=reason or "сервер не вернул ожидаемые записи", **status)
        return
    complete = not reason and len(totals) == 1 and found == len(rows)
    status["available"] = True
    publish_source(P.hh_csv, P.hh_status, FIELDS, list(rows.values()), url=url,
                   state="ready" if complete else "partial", as_of=date.today().isoformat(),
                   reason=reason or (None if complete else "получены не все объявления HH"), **status)


if __name__ == "__main__":
    main()
