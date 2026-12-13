# -*- coding: utf-8 -*-
"""Рынок труда: объявления по площадкам и официальная занятость из Росстата."""
import statistics
import sys
from collections import Counter, defaultdict

import paths
from metrics import SERIES_LABELS, latest_series, positive_salary, salary_metrics, shown
from source_data import read_csv, source_status, write_csv
from steps import rosstat_values as rv

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
P = paths.get()
t = rv.load(P.tables)

rows = read_csv(P.vacancies)
status = source_status(P.vacancies_status, P.vacancies)
prof = Counter(row["job_name"].strip().lower() for row in rows if row["job_name"].strip())
categories = Counter(row["category"].strip() for row in rows if row["category"].strip())
companies = Counter(row["company"].strip() for row in rows if row["company"].strip())
experience = Counter(row["experience"].strip() or "не указан" for row in rows)
by_category = defaultdict(list)
for row in rows:
    value = positive_salary(row["salary_min"])
    if row["category"].strip() and value is not None:
        by_category[row["category"].strip()].append(value)

summary = salary_metrics(rows)
coords = sum(bool(row["lat"].strip() and row["lng"].strip()) for row in rows)
print("РЫНОК ТРУДА")
print("Работа России: %s; объявлений в срезе: %s" % (status["status"], len(rows) if status["has_data"] else "—"))
if rows:
    print("  с зарплатой «от»: %d; с координатами: %d" % (summary["with_salary"], coords))
    print("  зарплата «от», ₽: мин. %s | Q1 %s | медиана %s | средняя %s | Q3 %s | макс. %s"
          % tuple(shown(summary["salary_rub"][key]) for key in ("min", "q1", "median", "mean", "q3", "max")))
    print("  профессий: %d; работодателей: %d; опыт 0–1 год: %.1f%%" % (
        len(prof), len(companies), 100 * (experience["0"] + experience["1"]) / len(rows)))
    print("  чаще всего ищут: " + ", ".join("%s — %d" % entry for entry in prof.most_common(5)))

employed = rv.require(t, "1.1", label="численность занятых", part=0)
wage = rv.require(t, "4.6", year=2024)
print("Росстат, 2024: занятых %.1f тыс. чел.; средняя начисленная зарплата %.0f ₽" % (employed, wage))

write_csv(P.top_prof, ("профессия", "вакансий"),
          [{"профессия": name, "вакансий": count} for name, count in prof.most_common()])
write_csv(P.spheres, ("сфера деятельности", "вакансий", "медиана зарплаты, ₽"), [
    {"сфера деятельности": category, "вакансий": count,
     "медиана зарплаты, ₽": round(statistics.median(by_category[category])) if by_category[category] else None}
    for category, count in categories.most_common()
])

hh = read_csv(P.hh_csv)
hh_status = source_status(P.hh_status, P.hh_csv)
hh_salary = salary_metrics(hh, "salary_from", rubles_only=True)
source_rows = []
for title, dataset, info, stats in (("Работа России", rows, status, summary), ("HH.ru", hh, hh_status, hh_salary)):
    snapshot = info.get("snapshot") or {}
    source_rows.append({"источник": title, "статус получения": info["status"],
                        "статус среза": snapshot.get("status"), "дата среза": snapshot.get("as_of"),
                        "объявлений": len(dataset) if info["has_data"] else None,
                        "с зарплатой «от» в ₽": stats["with_salary"] if info["has_data"] else None,
                        "медиана зарплаты «от», ₽": stats["salary_rub"]["median"]})
write_csv(P.labor_sources, tuple(source_rows[0]), source_rows)

hh_stats = read_csv(P.hh_stats_csv)
stats_status = source_status(P.hh_stats_status, P.hh_stats_csv)
print("hh Статистика: %s" % stats_status["status"])
for indicator, metric in latest_series(hh_stats).items():
    precision = ".1f" if indicator == "hh_index" else ".0f"
    print("  %s, %s: %s %s" % (metric["label"], metric["period"],
                                   shown(metric["value"], precision), metric["unit"]))
write_csv(P.hh_stats_analysis, ("месяц", "показатель", "значение", "единица", "источник"), [
    {"месяц": row["period"], "показатель": SERIES_LABELS[row["indicator"]], "значение": row["value"],
     "единица": row["unit"], "источник": row["source"]}
    for row in hh_stats
])
