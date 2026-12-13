# -*- coding: utf-8 -*-
"""Помесячные агрегаты по региону из общедоступных графиков hh Статистики."""
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths
from source_data import fetch, number, publish_source, record_status, region_matches

STATS_PAGE = "https://stats.hh.ru/"
STATS_URL = STATS_PAGE + "api/v1/data/RU"
AREAS_URL = "https://api.hh.ru/areas/113"
AREA_NAMES = {
    "sakha": "Республика Саха (Якутия)",
    "severnaya-osetiya-alaniya": "Республика Северная Осетия-Алания",
    "evreyskaya-avtonomnaya": "Еврейская АО",
    "nenetskiy-avtonomnyy-okrug": "Ненецкий АО",
    "khanty-mansiyskiy-avtonomnyy-okrug-yugra": "Ханты-Мансийский АО - Югра",
    "chukotskiy-avtonomnyy-okrug": "Чукотский АО",
    "yamalo-nenetskiy-avtonomnyy-okrug": "Ямало-Ненецкий АО",
}
SERIES = {
    "hhindex": ("hh_index", "резюме/вакансия"),
    "numberVacancies": ("hh_active_vacancies", "вакансий"),
    "numberResumes": ("hh_active_resumes", "резюме"),
    "averageCompensation": ("hh_offered_salary_median", "₽/мес."),
    "averageExpected": ("hh_expected_salary_median", "₽/мес."),
}
FIELDS = ("indicator", "period", "value", "unit", "source")


def region_area(directory, region):
    areas = directory.get("areas") if isinstance(directory, dict) else None
    if not isinstance(areas, list):
        raise ValueError("в справочнике HH нет списка регионов России")
    area_name = AREA_NAMES.get(region.slug)
    matched = [area for area in areas if isinstance(area, dict) and isinstance(area.get("name"), str)
               and (region_matches(area["name"], region) or area["name"] == area_name)]
    if len(matched) != 1:
        raise LookupError("в справочнике HH нет однозначного кода субъекта «%s»" % region.name)
    area_id = str(matched[0].get("id"))
    if not area_id.isdecimal():
        raise ValueError("в справочнике HH повреждён код субъекта «%s»" % region.name)
    return area_id


def parse_series(region_data, key, indicator, unit):
    data = region_data.get(key)
    matrix = data.get("all") if isinstance(data, dict) else None
    if not isinstance(matrix, list) or not matrix or not isinstance(matrix[0], list):
        raise ValueError("не найден ряд по всем профобластям")
    years = [str(year) for year in matrix[0][1:]]
    if not years or len(set(years)) != len(years) or any(len(year) != 4 or not year.isdecimal() for year in years):
        raise ValueError("не распознаны годы наблюдений")

    rows = []
    months = set()
    for point in matrix[1:]:
        if not isinstance(point, list) or len(point) != len(years) + 1:
            raise ValueError("строка не совпадает с шапкой ряда")
        month = point[0]
        if type(month) is not int or not 0 <= month <= 11 or month in months:
            raise ValueError("неверный или повторяющийся номер месяца")
        months.add(month)
        for year, cell in zip(years, point[1:]):
            if cell is None:
                continue
            value = number(cell)
            if value is None or value < 0:
                raise ValueError("неверное значение за %s-%02d" % (year, month + 1))
            rows.append(dict(zip(FIELDS, (indicator, "%s-%02d" % (year, month + 1),
                                          value, unit, STATS_URL))))
    if not rows:
        raise ValueError("нет опубликованных наблюдений")
    return rows


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    region = paths.get()
    status_path = region.hh_stats_status
    try:
        area_id = region_area(json.loads(fetch(AREAS_URL, timeout=30)), region)
        body = fetch(STATS_URL, timeout=42, headers={"Accept-Encoding": "gzip"})
        payload = json.loads(gzip.decompress(body) if body.startswith(b"\x1f\x8b") else body)
        if not isinstance(payload, dict) or not payload:
            raise ValueError("ответ hh Статистики не содержит региональных данных")
        region_data = payload.get(area_id)
        if not isinstance(region_data, dict) or not region_data:
            raise LookupError("сервис не публикует отдельный ряд для «%s»" % region.name)
    except (OSError, LookupError) as error:
        record_status(status_path, "unavailable", url=STATS_URL, reason=str(error))
        return
    except (ValueError, EOFError) as error:
        record_status(status_path, "failed", url=STATS_URL, reason=str(error))
        return

    rows, issues = [], []
    for key, (indicator, unit) in SERIES.items():
        try:
            rows.extend(parse_series(region_data, key, indicator, unit))
        except ValueError as error:
            issues.append(key + ": " + str(error))
    if not rows:
        record_status(status_path, "failed", url=STATS_URL, reason="; ".join(issues), area_id=area_id)
        return

    rows.sort(key=lambda row: (row["period"], row["indicator"]))
    publish_source(region.hh_stats_csv, status_path, FIELDS, rows,
                   state="partial" if issues else "ready", url=STATS_URL,
                   reason="; ".join(issues) or None, area_id=area_id, region=region.name,
                   period_from=rows[0]["period"], as_of=rows[-1]["period"])


if __name__ == "__main__":
    main()
