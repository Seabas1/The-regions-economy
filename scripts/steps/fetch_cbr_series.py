# -*- coding: utf-8 -*-
"""Помесячные остатки по вкладам и кредитам из таблиц Банка России."""
import io
import os
import sys
from datetime import date, datetime
from zipfile import BadZipFile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from source_data import fetch, number, publish_source, record_status, region_matches, text_key

BASE = "https://www.cbr.ru"
PAGE = BASE + "/statistics/bank_sector/sors/"
DEPOSITS = BASE + "/vfs/statistics/banksector/borrowings/02_27_Dep_ind_excluding_escrow.xlsx"
CREDITS = BASE + "/vfs/statistics/BankSector/Loans_to_corporations/01_05_D_Debt_subj.xlsx"
SHEETS = {
    DEPOSITS: {"итого": ("household_deposits_excl_escrow", "без учета счетов эскроу")},
    CREDITS: {"итого": ("business_credit_debt", "задолженность по кредитам"),
              "в т.ч. просроч. итого": ("business_overdue_debt", "просроченная задолженность")},
}
FIELDS = ("indicator", "period", "value", "unit", "source")


def period(cell):
    if isinstance(cell, datetime):
        return cell.date().isoformat()
    if isinstance(cell, date):
        return cell.isoformat()
    try:
        return datetime.strptime(str(cell).strip(), "%d.%m.%Y").date().isoformat()
    except ValueError:
        return None


def parse_sheet(sheet, region, indicator, title_fragment, url):
    table = iter(sheet.values)
    title = text_key(next(table)[0])
    if title_fragment not in title or "млн руб" not in title:
        raise ValueError("изменилась шапка листа «%s»" % sheet.title)
    dates = {i: parsed for i, cell in enumerate(next(table)) if (parsed := period(cell))}
    matched = [row for row in table if row and region_matches(row[0], region)]
    if not dates or len(matched) != 1:
        raise ValueError("не найдены месяцы или однозначная строка региона на листе «%s»" % sheet.title)
    values = matched[0]
    rows = []
    for i, as_of in dates.items():
        value = number(values[i]) if i < len(values) else None
        if value is not None and value >= 0:
            rows.append(dict(zip(FIELDS, (indicator, as_of, value, "млн руб.", url))))
    if not rows:
        raise ValueError("на листе «%s» отсутствуют значения" % sheet.title)
    return rows, len(rows) == len(dates)


def parse_workbook(payload, region, url, specification):
    book = load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
    rows, issues = [], []
    try:
        for name, (indicator, title_fragment) in specification.items():
            try:
                result, complete = parse_sheet(book[name], region, indicator, title_fragment, url)
                rows.extend(result)
                if not complete:
                    issues.append("пропуски по датам: " + indicator)
            except (KeyError, ValueError, StopIteration) as error:
                issues.append(indicator + ": " + str(error))
    finally:
        book.close()
    return rows, issues


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    region = paths.get()
    rows, issues, failed = [], [], False
    for url, specification in SHEETS.items():
        try:
            parsed, notes = parse_workbook(fetch(url, timeout=40), region, url, specification)
            rows.extend(parsed)
            issues.extend(notes)
            failed |= not parsed
        except OSError as error:
            issues.append(str(error))
        except (InvalidFileException, BadZipFile, ValueError) as error:
            failed = True
            issues.append(str(error))
    reason = "; ".join(issues) or None
    if not rows:
        record_status(region.bank_series_status, "failed" if failed else "unavailable", url=PAGE, reason=reason)
        return
    publish_source(region.bank_series, region.bank_series_status, FIELDS, rows, url=PAGE,
                   state="partial" if issues else "ready", reason=reason,
                   as_of=max(row["period"] for row in rows))


if __name__ == "__main__":
    main()
