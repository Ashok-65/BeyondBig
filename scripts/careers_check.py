import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests


USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
SEARCH_DOMAINS = (
    "google.com",
    "google.co.in",
    "bing.com",
    "search.yahoo.com",
    "duckduckgo.com",
)
JOB_SIGNALS = (
    "current openings",
    "open positions",
    "job openings",
    "careers",
    "vacancies",
    "apply now",
)


def valid_http_url(value):
    parsed = urlparse((value or "").strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def is_search_engine_url(value):
    host = (urlparse((value or "").strip()).hostname or "").lower()
    return any(host == domain or host.endswith(f".{domain}") for domain in SEARCH_DOMAINS)


def check_careers_page(url, session=None, timeout=8):
    url = (url or "").strip()
    if not valid_http_url(url):
        return {
            "careers_url": url,
            "http_status": None,
            "final_url": None,
            "accessible": False,
            "job_page_signal": False,
            "error": "invalid_url",
        }
    if is_search_engine_url(url):
        return {
            "careers_url": url,
            "http_status": None,
            "final_url": url,
            "accessible": False,
            "job_page_signal": False,
            "error": "search_engine_url_not_official",
        }

    http = session or requests.Session()
    try:
        response = http.get(
            url,
            timeout=timeout,
            allow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.8"},
        )
        text = response.text or ""
        lowered = text.casefold()
        status = response.status_code
        accessible = 200 <= status < 400 and bool(text.strip())
        return {
            "careers_url": url,
            "http_status": status,
            "final_url": response.url,
            "accessible": accessible,
            "job_page_signal": any(signal in lowered for signal in JOB_SIGNALS),
            "error": None if accessible else (
                "blocked" if status in {401, 403, 429} else "http_error"
            ),
        }
    except requests.Timeout:
        return {
            "careers_url": url,
            "http_status": None,
            "final_url": None,
            "accessible": False,
            "job_page_signal": False,
            "error": "timeout",
        }
    except requests.RequestException as error:
        return {
            "careers_url": url,
            "http_status": None,
            "final_url": None,
            "accessible": False,
            "job_page_signal": False,
            "error": f"request_error:{type(error).__name__}",
        }


def check_all_careers_pages(
    companies_csv,
    output_file,
    session=None,
    now=None,
    workers=12,
    timeout=8,
):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    iso_now = now.isoformat().replace("+00:00", "Z")
    with companies_csv.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    targets = []
    seen_slugs = set()
    for row in rows:
        slug = (row.get("slug") or "").strip()
        if not slug:
            raise ValueError("Company row is missing a slug")
        if slug in seen_slugs:
            raise ValueError(f"Duplicate company slug: {slug}")
        seen_slugs.add(slug)
        targets.append((slug, (row.get("careers_url") or "").strip()))

    results = {}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(check_careers_page, url, session, timeout): slug
            for slug, url in targets
        }
        for future in as_completed(futures):
            slug = futures[future]
            result = future.result()
            result["checked_at"] = iso_now
            results[slug] = result

    document = {
        "last_run": iso_now,
        "companies": {slug: results[slug] for slug in sorted(results)},
    }
    output_file.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_file.with_suffix(output_file.suffix + ".tmp")
    temporary.write_text(
        json.dumps(document, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(output_file)
    return document


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    try:
        document = check_all_careers_pages(
            root / "data" / "companies.csv",
            root / "data" / "careers_checks.json",
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Careers check failed: {error}", file=sys.stderr)
        sys.exit(1)
    print(
        "Careers pages checked: "
        f"{len(document['companies'])} companies, "
        f"{sum(item['accessible'] for item in document['companies'].values())} accessible."
    )
