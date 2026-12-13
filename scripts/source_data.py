"""Входные таблицы и статусы источников, общие для сбора и анализа."""
import csv
import json
import math
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from http.client import IncompleteRead
from pathlib import Path
from urllib.request import Request, urlopen

USER_AGENT = "region-econ-research/1.0 (student research)"
REGIONAL_SOURCES = {
    "vacancies": ("vacancies", "vacancies_status"),
    "cbr": ("cbr_csv", "cbr_status"),
    "cbr_series": ("bank_series", "bank_series_status"),
    "sme": ("sme_csv", "sme_status"),
    "hh": ("hh_csv", "hh_status"),
    "hh_stats": ("hh_stats_csv", "hh_stats_status"),
    "pmo": ("mo_population", "municipal_status"),
    "rosstat_market": ("rosstat_market", "rosstat_market_status"),
}


@contextmanager
def atomic_output(path, *, binary=False, encoding="utf-8"):
    """Публикует файл только после успешной записи, оставляя старый при ошибке."""
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    options = {} if binary else {"encoding": encoding, "newline": ""}
    with tempfile.NamedTemporaryFile(
        "wb" if binary else "w", dir=dest.parent, prefix=dest.name + ".",
        suffix=".part", delete=False, **options,
    ) as handle:
        pending = Path(handle.name)
        try:
            yield handle
            handle.close()
            os.replace(pending, dest)
        finally:
            handle.close()
            pending.unlink(missing_ok=True)


def write_json(path, data):
    with atomic_output(path) as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1, allow_nan=False)
        handle.write("\n")


def read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_csv(path, fields, rows):
    with atomic_output(path, encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle, delimiter=";"))
    except FileNotFoundError:
        return []


def number(value):
    try:
        result = float("".join(str(value).split()).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def divide(numerator, denominator):
    return numerator / denominator if numerator is not None and denominator else None


def text_key(value):
    return " ".join(str(value or "").lower().replace("ё", "е").split())


def region_matches(value, region):
    def key(label):
        return re.sub(r"^г\s*\.\s*|^город\s+", "", text_key(label)).rstrip("*").strip()

    return key(value) in {key(region.name), key(region.rosstat_match)}


def fetch(url, *, timeout=30, context=None, headers=None):
    request = Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urlopen(request, timeout=timeout, context=context) as response:
            return response.read()
    except IncompleteRead as error:
        raise OSError("ответ источника прервался во время передачи") from error


def file_head(path):
    try:
        with open(path, "rb") as handle:
            return handle.read(64)
    except OSError:
        return b""


def valid_archive(path):
    return file_head(path).startswith((b"Rar!\x1a\x07", b"PK\x03\x04"))


def valid_pbf(path):
    return file_head(path)[4:15] == b"\x0a\x09OSMHeader"


def record_status(path, state, *, url=None, reason=None, snapshot=None, **details):
    checked_at = datetime.now(timezone.utc).isoformat()
    if snapshot is not None:
        snapshot = {"status": state, "collected_at": checked_at, "url": url, **snapshot}
    else:
        snapshot = read_json(path).get("snapshot")
    status = {"status": state, "checked_at": checked_at, "url": url, "reason": reason,
              "snapshot": snapshot, **details}
    write_json(path, status)
    print("[%s] %s%s" % (state, Path(path).name, ": " + reason if reason else ""), flush=True)
    return status


def source_status(status_path, data_path):
    """Понимает также ранее сохранённые CSV и статусы HH/ПМО."""
    status = read_json(status_path)
    try:
        size = Path(data_path).stat().st_size if Path(data_path).is_file() else 0
    except FileNotFoundError:
        size = 0
    has_data = size > 0
    if "status" not in status:
        state = "unavailable" if status.get("available") is False else "missing"
        if has_data and state == "missing":
            state = "partial"
            status["reason"] = "сохранённый файл без подтверждения полноты"
        status["status"] = state
    if has_data and not status.get("snapshot"):
        status["snapshot"] = {"status": "partial", "method": "legacy"}
    elif has_data and status["snapshot"].get("size_bytes", size) != size:
        status.update(status="partial", reason="выходной CSV изменился после записи статуса",
                      snapshot={"status": "partial", "method": "legacy"})
    if not has_data and status["status"] in ("ready", "partial"):
        status.update(status="missing", reason="файл результатов отсутствует", snapshot=None)
    if not has_data:
        status["snapshot"] = None
    status["has_data"] = has_data
    return status


def publish_source(data_path, status_path, fields, rows, *, state="ready", url, reason=None,
                   **metadata):
    """Не заменяет последний полный срез результатом неудачного обновления."""
    previous = source_status(status_path, data_path)
    if state == "partial" and previous["has_data"] and (previous["snapshot"] or {}).get("status") == "ready":
        return record_status(status_path, state, url=url, reason=reason,
                             received_rows=len(rows), kept_snapshot=True, **metadata)
    write_csv(data_path, fields, rows)
    return record_status(status_path, state, url=url, reason=reason,
                         snapshot={"rows": len(rows), "size_bytes": Path(data_path).stat().st_size, **metadata})
