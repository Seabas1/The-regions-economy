# -*- coding: utf-8 -*-
"""Численность населения по муниципальным образованиям из бюллетеня Росстата."""
import csv
import gzip
import os
import re
import sys
from itertools import chain
from pathlib import Path
from zipfile import BadZipFile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from steps.rosstat_resources import fetch_public, gzip_rows, latest_resource
from source_data import number, publish_source, record_status, region_matches, text_key

DATASET = "rsdocs-1081001400029"
PAGE = "https://rosstat.gov.ru/compendium/document/13282"
FIELDS = ("municipality", "population", "code", "code_source", "level", "as_of", "source")


def workbook_rows(path):
    """Локальный XLSX с явными кодами ОКТМО/ТЕРСОН-МО и годом в названии или шапке."""
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in book.worksheets:
            values = iter(sheet.values)
            header = [next(values, ()) for _ in range(30)]
            heading = " ".join(str(cell) for row in header for cell in row if cell is not None)
            year = re.search(r"\b(?:19|20)\d{2}\b", path.stem.replace("_", " ") + " " + heading)
            if not year:
                continue
            for i, row in enumerate(header):
                labels = [text_key(cell) for cell in row]
                name = next((j for j, label in enumerate(labels) if "наименован" in label), None)
                code = next((j for j, label in enumerate(labels) if "октмо" in label or "терсон" in label), None)
                pop = next((j for j, label in enumerate(labels) if "населен" in label or label == "всего"), None)
                if None in (name, code, pop):
                    continue
                code_source = "ОКТМО" if "октмо" in labels[code] else "ТЕРСОН-МО"
                for entry in chain(header[i + 1:], values):
                    if len(entry) > max(name, code, pop):
                        yield {"mun_obr_name": entry[name], "mun_obr_code": entry[code],
                               "mun_obr_code_source": code_source, "year": year[0], "value": entry[pop],
                               "subindicator_name": "Все население", "measure_unit": "человек"}
                break
    finally:
        book.close()


def select_population(raw, region, source):
    """Привязка к коду субъекта: соседние строки не считаются частью его блока."""
    totals = []
    for row in raw:
        if text_key(row.get("subindicator_name")) != "все население" or text_key(row.get("measure_unit")) != "человек":
            continue
        value = number(row.get("value"))
        name = str(row.get("mun_obr_name") or "").strip()
        code_source = str(row.get("mun_obr_code_source") or "").strip()
        code = str(row.get("mun_obr_code") or "").strip()
        # В Excel числовой столбец может терять первый ноль кода.
        if len(code) in (7, 9, 14):
            code = "0" + code
        year = str(row.get("year") or "").strip()
        if not (name and code.isdigit() and len(code) >= 8 and year.isdigit()
                and len(year) == 4 and value is not None and value >= 0 and value.is_integer()):
            continue
        totals.append((name, int(value), code, code_source, year))

    anchors = [row for row in totals if region_matches(row[0], region) and not row[2][2:].strip("0")]
    if not anchors:
        raise ValueError("в таблице не найден итог субъекта с кодом территории")
    subject = max(anchors, key=lambda item: item[-1])
    _, _, region_code, scheme, year = subject
    as_of = year + "-01-01"
    rows = {}
    for name, value, code, code_source, value_year in totals:
        if value_year != year or code_source != scheme or code[:2] != region_code[:2]:
            continue
        if code == region_code:
            level = "region"
        elif (len(code) == 10 and scheme == "ТЕРСОН-МО" and code.endswith("00000")) or (
                len(code) == 8 and scheme == "ОКТМО" and code.endswith("000")):
            level = "municipality"
        else:
            continue
        if code in rows and rows[code]["population"] != value:
            raise ValueError("неоднозначное население территории " + code)
        rows[code] = dict(zip(FIELDS, (name, value, code, scheme, level, as_of, source)))
    if len(rows) < 2:
        raise ValueError("кроме субъекта не найдены округа или муниципальные районы")
    return as_of, list(rows.values())


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    region = paths.get()
    manual = os.environ.get("ROSSTAT_MUNICIPAL_FILE")
    files = sorted((Path(paths.SHARED) / "municipal").glob("*.xlsx"), reverse=True)
    local = Path(manual).expanduser() if manual else (files[0] if files else None)
    source = PAGE
    try:
        if local and local.suffix.lower() == ".xlsx":
            raw = workbook_rows(local)
        elif local:
            opener = gzip.open if local.suffix.lower() == ".gz" else open
            with opener(local, "rt", encoding="utf-8-sig", newline="") as handle:
                raw = list(csv.DictReader(handle, delimiter=";"))
        else:
            source = latest_resource(DATASET, r"_long_(\d{4})\.csv\.gz$", lambda match: int(match[1]))
            raw = gzip_rows(fetch_public(source), delimiter=";")
        as_of, rows = select_population(raw, region, source)
    except OSError as error:
        record_status(region.municipal_status, "unavailable", url=source, reason=str(error))
        return
    except (ValueError, EOFError, BadZipFile, InvalidFileException) as error:
        record_status(region.municipal_status, "failed", url=source, reason=str(error))
        return
    metadata = {"input_file": str(local.resolve()), "input_mtime_ns": local.stat().st_mtime_ns} if local else {}
    publish_source(region.mo_population, region.municipal_status, FIELDS, rows, url=source, as_of=as_of,
                   **metadata)


if __name__ == "__main__":
    main()
