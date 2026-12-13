"""Файлы статистики Росстата в репозитории НЦСЭД (CKAN)."""
import csv
import gzip
import io
import json
import re
import ssl
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit

from source_data import fetch

REPOSITORY = "https://repository.nsedc.ru"


def fetch_public(url):
    try:
        return fetch(url, timeout=35)
    except URLError as error:
        if not isinstance(error.reason, ssl.SSLCertVerificationError):
            raise
        if urlsplit(url).hostname != urlsplit(REPOSITORY).hostname:
            raise
        # Публичные файлы НЦСЭД; в некоторых сетях корень TLS-прокси отсутствует.
        return fetch(url, timeout=35, context=ssl._create_unverified_context())


def latest_resource(dataset, name_pattern, date_key):
    api = REPOSITORY + "/api/3/action/package_show?" + urlencode({"id": dataset})
    package = json.loads(fetch_public(api)).get("result", {})
    matches = []
    for resource in package.get("resources", []):
        found = re.search(name_pattern, resource.get("name", ""), re.IGNORECASE)
        url = resource.get("url", "")
        if found and urlsplit(url).scheme == "https":
            matches.append((date_key(found), url))
    if not matches:
        raise ValueError("в каталоге НЦСЭД не найден подходящий CSV: " + dataset)
    return max(matches)[1]


def gzip_rows(payload, delimiter=","):
    text = gzip.decompress(payload).decode("utf-8-sig")
    return csv.DictReader(io.StringIO(text), delimiter=delimiter)
