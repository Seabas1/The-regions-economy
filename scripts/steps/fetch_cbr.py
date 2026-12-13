# -*- coding: utf-8 -*-
"""Банк России: справочник БИК — кредитные организации региона.

Что даёт: список банков, у которых головной офис в регионе, на текущую дату.
Это не то же самое, что «число кредитных организаций» в сборнике Росстата:
Росстат фиксирует срез на начало года, а справочник БИК — действующие записи,
включая банки в стадии ликвидации. Расхождение — предмет разбора, а не ошибка.

Как определяется регион:
  * ИНН начинается с кода региона (2 цифры, как code2 в реестре) — банк зарегистрирован здесь;
  * из этих банков берётся самый частый префикс БИК (цифры 3–4 = код ОКАТО),
    и по нему отбираются банки, головной офис которых стоит на учёте в регионе.

Пишет:
  data/cbr/credit_orgs.csv   — БИК, название, ИНН, дата, головной офис (1/0)
  data/cbr/summary.json      — сколько всего в РФ, сколько в регионе, как считали
"""
import collections, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import paths
from source_data import fetch, publish_source, record_status, write_json

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

URL = "https://www.cbr.ru/scripts/XML_bic.asp"

RECORD_RE = re.compile(
    r'<Record ID="(\d+)"[^>]*DU="([^"]*)"><ShortName>([^<]*)</ShortName>'
    r'<Bic>(\d+)</Bic><Inn>([^<]*)</Inn>')


def parse(xml_text):
    out = []
    for _id, du, name, bic, inn in RECORD_RE.findall(xml_text):
        out.append({"bic": bic, "name": " ".join(name.split()), "inn": inn.strip(),
                    "registered": du})
    return out


def main():
    P = paths.get()
    os.makedirs(P.cbr_data, exist_ok=True)

    try:
        raw = fetch(URL, timeout=35)
    except OSError as error:
        record_status(P.cbr_status, "unavailable", url=URL, reason=str(error))
        return
    text = raw.decode("cp1251", errors="replace")
    recs = parse(text)
    if not recs:
        record_status(P.cbr_status, "failed", url=URL,
                      reason="справочник БИК скачан (%d байт), но записи не разобраны" % len(raw))
        return

    prefix = str(P.code2).zfill(2)
    in_region = [r for r in recs if r["inn"].startswith(prefix)]

    okato = None
    if in_region:
        okato = collections.Counter(r["bic"][2:4] for r in in_region).most_common(1)[0][0]
    for r in in_region:
        r["head_office"] = 1 if (okato and r["bic"].startswith("04" + okato)) else 0

    home = [r for r in in_region if r["head_office"]]
    summary = {
        "source": "Банк России, справочник БИК (XML_bic.asp)",
        "url": URL,
        "date": time.strftime("%Y-%m-%d"),
        "region": P.name,
        "code2": P.code2,
        "okato_detected": okato,
        "total_rf": len(recs),
        "registered_in_region": len(in_region),
        "head_office_in_region": len(home),
        "banks_head_office": [{"name": r["name"], "bic": r["bic"], "inn": r["inn"]} for r in home],
        "banks_registered_elsewhere": [r["name"] for r in in_region if not r["head_office"]],
        "caveat": "справочник БИК — текущие записи; статистика Росстата — срез на начало года, "
                  "поэтому числа могут расходиться",
    }
    fields = ("bic", "name", "inn", "registered", "head_office")
    rows = sorted(in_region, key=lambda row: (-row["head_office"], row["name"]))
    write_json(P.cbr_summary, summary)
    publish_source(P.cbr_csv, P.cbr_status, fields, rows, url=URL, as_of=summary["date"])

    print("Банк России, справочник БИК: всего в РФ %d" % len(recs))
    print("зарегистрировано в регионе (ИНН %s…): %d, головной офис здесь: %d"
          % (prefix, len(in_region), len(home)))
    for r in home:
        print("  %s  %s" % (r["bic"], r["name"]))
    print("файл: %s" % P.cbr_csv)


if __name__ == "__main__":
    main()
