# -*- coding: utf-8 -*-
"""Региональные сводки Единого реестра субъектов МСП ФНС."""
import os
import sys
from datetime import datetime
from urllib.parse import urlencode

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths
from lxml import html
from lxml.etree import ParserError
from source_data import fetch, publish_source, record_status, region_matches, text_key

URL = "https://rmsp.nalog.ru/statistics.html"
CATEGORIES = {"всего": "total", "микропредприятия": "micro",
              "малые предприятия": "small", "средние предприятия": "medium"}
FIELDS = ("as_of", "category", "enterprises", "legal_entities", "entrepreneurs")


def parse_statistics(payload, region):
    document = html.fromstring(payload.decode("utf-8-sig"))
    if not any(region_matches(node.text_content(), region) for node in document.xpath("//h2")):
        raise ValueError("страница ФНС не подтвердила выбранный регион")
    selected = document.xpath("//select[@id='statDate']/option[@selected]/@value")
    if len(selected) != 1:
        raise ValueError("не найдена дата среза ФНС")
    as_of = datetime.strptime(selected[0].strip(), "%d.%m.%Y").date().isoformat()

    rows = {}
    for table_row in document.xpath("//tr"):
        cells = [text_key(node.text_content()) for node in table_row.xpath("./th|./td")]
        if len(cells) < 4 or cells[0] not in CATEGORIES:
            continue
        try:
            values = [int("".join(cell.split())) for cell in cells[1:4]]
        except ValueError:
            continue
        if values[0] != sum(values[1:]) or min(values) < 0:
            raise ValueError("итог ФНС не совпал с суммой ИП и юрлиц")
        category = CATEGORIES[cells[0]]
        rows[category] = dict(zip(FIELDS, (as_of, category, *values)))

    if "total" not in rows:
        raise ValueError("не найдена итоговая строка ФНС")
    complete = len(rows) == len(CATEGORIES)
    if complete:
        for key in FIELDS[2:]:
            if rows["total"][key] != sum(row[key] for cat, row in rows.items() if cat != "total"):
                raise ValueError("сумма категорий МСП отличается от общего итога")
    return as_of, list(rows.values()), complete


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    region = paths.get()
    url = URL + "?" + urlencode({"fo": "", "level": 0, "ssrf": "%02d" % region.code2, "statDate": ""})
    try:
        as_of, rows, complete = parse_statistics(fetch(url), region)
    except OSError as error:
        record_status(region.sme_status, "unavailable", url=url, reason=str(error))
        return
    except (ValueError, ParserError) as error:
        record_status(region.sme_status, "failed", url=url, reason=str(error))
        return
    publish_source(region.sme_csv, region.sme_status, FIELDS, rows, url=url, as_of=as_of,
                   state="ready" if complete else "partial",
                   reason=None if complete else "доступны не все категории МСП")


if __name__ == "__main__":
    main()
