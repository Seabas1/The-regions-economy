# -*- coding: utf-8 -*-
"""Полный перечень вакансий: региональный API или официальный CSV-срез."""
import csv
import gzip
import json
import os
import re
import shutil
import ssl
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from email.utils import parsedate_to_datetime
from hashlib import sha256
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths
from source_data import (USER_AGENT, atomic_output, fetch, publish_source, read_csv, read_json,
                         record_status, source_status, write_json)

API = "https://opendata.trudvsem.ru/api/v1/vacancies/region/"
DATASETS = "https://trudvsem.ru/opendata/datasets"
DISTRICT_DUMPS = {
    "far-eastern-fed-district": 2, "volga-fed-district": 4, "northwestern-fed-district": 5,
    "north-caucasus-fed-district": 6, "siberian-fed-district": 7, "ural-fed-district": 8,
    "central-fed-district": 9, "south-fed-district": 10, "crimean-fed-district": 10, "kaliningrad": 5,
}
PAGE_SIZE = 100
MAX_PAGES = 100
CHUNK_SIZE = 8 * 1024 * 1024
FIELDS = ("id", "job_name", "salary_min", "salary_max", "company", "inn", "city", "lat", "lng",
          "creation_date", "category", "experience", "education", "employment", "schedule")


def mapping(value):
    return value if isinstance(value, dict) else {}


def page(api, offset):
    url = api + "?" + urlencode({"limit": PAGE_SIZE, "offset": offset})
    try:
        payload = json.loads(fetch(url, timeout=15))
    except URLError as error:
        if not isinstance(error.reason, ssl.SSLCertVerificationError):
            raise
        # Публичный API, без токенов и учётных данных.
        payload = json.loads(fetch(url, timeout=15, context=ssl._create_unverified_context()))
    payload = mapping(payload)
    total = mapping(payload.get("meta")).get("total")
    items = mapping(payload.get("results")).get("vacancies", [])
    if type(total) is not int or total < 0 or not isinstance(items, list):
        raise ValueError("ответ API не содержит числа вакансий или списка записей")
    return total, items


def api_row(item):
    vacancy = mapping(mapping(item).get("vacancy"))
    addresses = mapping(vacancy.get("addresses")).get("address")
    address = mapping(next(iter(addresses), None) if isinstance(addresses, list) else addresses)
    company = mapping(vacancy.get("company"))
    req = mapping(vacancy.get("requirement"))
    category = vacancy.get("category") or {}
    return dict(zip(FIELDS, (
        vacancy.get("id"), vacancy.get("job-name"), vacancy.get("salary_min"), vacancy.get("salary_max"),
        company.get("name"), company.get("inn"), address.get("city") or address.get("location"),
        address.get("lat"), address.get("lng"), vacancy.get("creation-date"),
        category.get("specialisation") if isinstance(category, dict) else category,
        req.get("experience"), req.get("education"), vacancy.get("employment"), vacancy.get("schedule"),
    )))


def collect_api(api):
    expected, first = page(api, 0)
    pages = (expected + PAGE_SIZE - 1) // PAGE_SIZE
    issues = []
    if pages > MAX_PAGES:
        issues.append("регион превышает предел API; используйте полный CSV")

    def safe_page(index):
        for attempt in range(2):
            try:
                total, items = page(api, index)
                return total, items, None
            except (OSError, ValueError) as error:
                refused = isinstance(error, HTTPError) and error.code < 500
                if refused or attempt == 1:
                    return None, [], "страница %d: %s" % (index, error)

    rows = {}
    totals = {expected}
    received = 0
    with ThreadPoolExecutor(max_workers=4) as executor:
        batches = ((expected, first, None),)
        for start in range(0, max(1, min(pages, MAX_PAGES)), 8):
            batch = list(executor.map(safe_page, range(max(1, start), min(start + 8, pages, MAX_PAGES))))
            for total, items, error in (*batches, *batch):
                if error:
                    issues.append(error)
                elif total is not None:
                    totals.add(total)
                for item in items:
                    received += 1
                    row = api_row(item)
                    if isinstance(row["id"], str) and row["id"]:
                        rows[row["id"]] = row
            batches = ()
            print("API «Работа России»: %d из %d уникальных объявлений" % (len(rows), expected), flush=True)
            if batch and all(error for _, _, error in batch):
                break
    if len(totals) > 1:
        issues.append("число объявлений менялось во время сбора")
    if len(rows) != expected or len(rows) != received:
        issues.append("%d уникальных записей из %d ожидаемых" % (len(rows), expected))
    return list(rows.values()), expected, issues


def json_object(value):
    try:
        parsed = json.loads(value or "{}")
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def collect_dump(path, region_code):
    """Читает официальный разделитель | и отбирает по явному коду региона."""
    opener = gzip.open if path.suffix.lower() == ".gz" else open
    required = {"id", "stateRegionCode", "vacancyName", "salaryMin", "salaryMax"}
    rows = {}
    invalid = 0
    found_region = False
    csv.field_size_limit(16 * 1024 * 1024)
    with opener(path, "rt", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="|", strict=True)
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError("нужен оригинальный CSV «Работы России» с полем stateRegionCode")
        for entry in reader:
            if (entry.get("stateRegionCode") or "").strip().zfill(len(region_code)) != region_code:
                continue
            found_region = True
            if None in entry or entry.get("salaryMax") is None or not entry.get("id"):
                invalid += 1
                continue
            if (entry.get("deleted") or "").lower() in ("true", "1"):
                continue
            company = json_object(entry.get("company"))
            geo = json_object(entry.get("geo"))
            education = json_object(entry.get("educationRequirements"))
            row = dict(zip(FIELDS, (
                entry["id"], entry["vacancyName"], entry["salaryMin"], entry["salaryMax"],
                entry.get("fullCompanyName") or company.get("name"), company.get("inn"),
                entry.get("vacancyAddress"), geo.get("latitude"), geo.get("longitude"),
                entry.get("creationDate") or entry.get("datePublished"), entry.get("professionalSphereName"),
                entry.get("experienceRequirements"), education.get("educationType"),
                entry.get("busyType"), entry.get("scheduleType"),
            )))
            rows[row["id"]] = row
    if not found_region:
        raise ValueError("в CSV нет строк с кодом региона %s" % region_code)
    return list(rows.values()), invalid


def dump_path():
    configured = os.environ.get("TRUDVSEM_DUMP")
    if configured:
        return Path(configured).expanduser()
    default = Path(paths.SHARED) / "trudvsem" / "vacancies.csv"
    return default if default.is_file() else None


def check_header(header):
    if not header.removeprefix(b"\xef\xbb\xbf").startswith(b"id|stateRegionCode|vacancyName|"):
        raise ValueError("сервер не вернул официальный CSV вакансий")


def stream_dump(url, handle):
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
    with urlopen(request, timeout=25) as response:
        compressed = response.headers.get("Content-Encoding", "").lower() == "gzip"
        stream = gzip.GzipFile(fileobj=response) if compressed else response
        with stream:
            header = stream.readline(16384)
            check_header(header)
            handle.write(header)
            shutil.copyfileobj(stream, handle, 1 << 20)
        expected = response.headers.get("Content-Length")
        if expected and not compressed and handle.tell() != int(expected):
            raise ValueError("CSV округа скачан не полностью")
        return response.headers.get("Last-Modified")


def read_range(url, start, end, etag):
    headers = {"User-Agent": USER_AGENT, "Range": "bytes=%d-%d" % (start, end),
               "Accept-Encoding": "identity"}
    if etag:
        headers["If-Range"] = etag
    request = Request(url, headers=headers)
    with urlopen(request, timeout=30) as response:
        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
        tag = response.headers.get("ETag")
        if response.status != 206 or not match or not tag or tag.startswith("W/") or (etag and tag != etag):
            raise ValueError("сервер не подтвердил диапазон той же версии CSV")
        offset, last, total = map(int, match.groups())
        if offset != start or last != min(end, total - 1):
            raise ValueError("неожиданный диапазон CSV")
        part = response.read(last - start + 2)
        if len(part) != last - start + 1:
            raise OSError("диапазон CSV скачан не полностью")
        return part, total, tag, response.headers.get("Last-Modified")


def download_range(url, start, end, etag=None):
    try:
        return read_range(url, start, end, etag)
    except HTTPError:
        raise
    except (OSError, IncompleteRead):
        return read_range(url, start, end, etag)


def ranged_dump(url, dest):
    _, total, etag, modified = download_range(url, 0, 0)
    version = sha256(f"{etag}:{total}:{CHUNK_SIZE}".encode()).hexdigest()
    cache = dest.with_suffix(".ranges") / version
    offsets = range(0, total, CHUNK_SIZE)

    def load(start):
        path = cache / f"{start}.chunk"
        expected = min(CHUNK_SIZE, total - start)
        try:
            part = path.read_bytes()
            if len(part) == expected:
                return part, True
        except FileNotFoundError:
            pass
        part, found_size, _, _ = download_range(url, start, start + CHUNK_SIZE - 1, etag)
        if found_size != total:
            raise ValueError("размер CSV изменился во время загрузки")
        if start == 0:
            check_header(part)
        with atomic_output(path, binary=True) as handle:
            handle.write(part)
        return part, False

    downloaded = reused = 0
    with ThreadPoolExecutor(max_workers=4) as executor:
        for index in range(0, len(offsets), 4):
            for part, cached in executor.map(load, offsets[index:index + 4]):
                downloaded += len(part)
                if cached:
                    reused += len(part)
            print("CSV округа: %.0f / %.0f МБ (из кэша %.0f МБ)"
                  % (downloaded / 1e6, total / 1e6, reused / 1e6), flush=True)

    with atomic_output(dest, binary=True) as handle:
        for start in offsets:
            part, _ = load(start)
            if start == 0:
                check_header(part)
            handle.write(part)
        if handle.tell() != total:
            raise ValueError("CSV округа скачан не полностью")

    for start in offsets:
        try:
            (cache / f"{start}.chunk").unlink(missing_ok=True)
        except PermissionError:
            # Другой процесс может ещё читать уже собранный диапазон.
            pass
    return modified


def official_dump(region):
    name = "vacancy_%d.csv" % DISTRICT_DUMPS[region.district]
    url = "https://opendata.trudvsem.ru/csv/" + name
    dest = Path(paths.SHARED) / "trudvsem" / name
    meta_path = dest.with_suffix(".json")
    meta = read_json(meta_path)
    if os.environ.get("REGION_FORCE") != "1" and dest.is_file() and meta.get("size_bytes") == dest.stat().st_size:
        return dest, url, meta.get("as_of")
    print("Скачиваю официальный CSV округа: " + url, flush=True)
    try:
        modified = ranged_dump(url, dest)
    except ValueError as error:
        print("Диапазоны не подтверждены, запрашиваю сжатый поток:", error, flush=True)
        with atomic_output(dest, binary=True) as handle:
            modified = stream_dump(url, handle)
    try:
        as_of = parsedate_to_datetime(modified).date().isoformat() if modified else None
    except ValueError:
        as_of = None
    write_json(meta_path, {"url": url, "size_bytes": dest.stat().st_size, "as_of": as_of})
    return dest, url, as_of


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    region = paths.get()
    data, status = region.vacancies, region.vacancies_status
    path = dump_path()
    source = DATASETS
    as_of, bulk_error = None, None
    if path is None and os.environ.get("TRUDVSEM_MODE") != "api":
        try:
            path, source, as_of = official_dump(region)
        except (OSError, ValueError, EOFError, IncompleteRead, KeyError) as error:
            bulk_error = str(error)
            print("CSV округа недоступен, проверяю региональный API:", bulk_error, flush=True)
    try:
        if path:
            rows, invalid = collect_dump(path, region.trudvsem_code)
            expected = None
            issues = ["повреждённых строк региона: %d" % invalid] if invalid else []
            metadata = {"method": "official_csv", "input_file": str(path.resolve()),
                        "input_mtime_ns": path.stat().st_mtime_ns, "as_of": as_of}
        else:
            source = API + region.trudvsem_code
            rows, expected, issues = collect_api(source)
            metadata = {"method": "regional_api", "as_of": date.today().isoformat()}
    except (OSError, ValueError, csv.Error, EOFError) as error:
        record_status(status, "unavailable" if isinstance(error, OSError) else "failed",
                      url=source, reason="; ".join(part for part in (bulk_error, str(error)) if part))
        return

    if issues and not rows:
        record_status(status, "unavailable", url=source, reason="; ".join(issues[:5]), expected=expected)
        return
    previous = source_status(status, data)
    if issues and previous["has_data"] and len(read_csv(data)) > len(rows):
        record_status(status, "partial", url=source, reason="; ".join(issues[:5]),
                      received_rows=len(rows), expected=expected, kept_snapshot=True, **metadata)
        return
    publish_source(data, status, FIELDS, rows, state="partial" if issues else "ready", url=source,
                   reason="; ".join(issues[:5]) or None, expected=expected, **metadata)
    print("Вакансий получено: %d; регион: %s" % (len(rows), region.name))


if __name__ == "__main__":
    main()
