# -*- coding: utf-8 -*-
"""Розничный оборот и индексы розницы/платных услуг по данным Росстата."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths
from steps.rosstat_resources import REPOSITORY, fetch_public, gzip_rows, latest_resource
from source_data import number, publish_source, record_status, region_matches, text_key

DATASETS = {
    "retail_turnover_ytd": ("rsdocs-1421000210037", "с_начала_года", "млн руб.", "миллион рублей"),
    "retail_volume_index": ("rsdocs-1421000210039", "месяц", "% к тому же месяцу прошлого года", "процент"),
    "services_volume_index": ("rsdocs-1421000210055", "месяц", "% к тому же месяцу прошлого года", "процент"),
}
FIELDS = ("indicator", "period", "period_kind", "value", "unit", "source")
MONTHS = {month: index for index, month in enumerate(
    "январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь".split(), 1)}


def parse_rows(payload, region, indicator, period_kind, unit, source_unit, url):
    table = gzip_rows(payload)
    required = {"region", "year", "time_frame", "value", "measure_unit", "indicator_id"}
    if not required.issubset(table.fieldnames or ()):
        raise ValueError("изменилась схема CSV Росстата")
    rows = {}
    for row in table:
        if row["indicator_id"] != DATASETS[indicator][0].removeprefix("rsdocs-") or not region_matches(row["region"], region):
            continue
        period = text_key(row["time_frame"]).replace("–", "-").replace("—", "-")
        if "-" in period and period_kind == "месяц":
            continue
        if period_kind == "с_начала_года" and not (period == "январь" or period.startswith("январь-")):
            continue
        month = MONTHS.get(period.split("-")[-1].strip())
        value = number(row["value"])
        if not month or not row["year"].isdigit() or value is None:
            continue
        if text_key(row["measure_unit"]) != source_unit:
            raise ValueError("неожиданная единица измерения: " + row["measure_unit"])
        date = "%s-%02d" % (row["year"], month)
        if date in rows and rows[date]["value"] != value:
            raise ValueError("конфликт значений за " + date)
        rows[date] = dict(zip(FIELDS, (indicator, date, period_kind, value, unit, url)))
    if not rows:
        raise ValueError("в выпуске нет показателей для «%s»" % region.name)
    return sorted(rows.values(), key=lambda row: row["period"])


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    region = paths.get()
    rows, issues, resources, failed = [], [], [], False
    for indicator, (dataset, *spec) in DATASETS.items():
        try:
            url = latest_resource(dataset, r"_long_monitoring_info-stat-(\d{2})-(\d{4})\.csv\.gz$",
                                  lambda match: (int(match[2]), int(match[1])))
            rows.extend(parse_rows(fetch_public(url), region, indicator, *spec, url))
            resources.append(url)
        except OSError as error:
            issues.append(dataset + ": " + str(error))
        except (ValueError, EOFError) as error:
            failed = True
            issues.append(dataset + ": " + str(error))
    reason = "; ".join(issues) or None
    if not rows:
        record_status(region.rosstat_market_status, "failed" if failed else "unavailable", url=REPOSITORY, reason=reason)
        return
    publish_source(region.rosstat_market, region.rosstat_market_status, FIELDS, rows, url=REPOSITORY,
                   state="partial" if issues else "ready", reason=reason,
                   as_of=max(row["period"] for row in rows), resources=resources)


if __name__ == "__main__":
    main()
