import csv
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import requests


ROOT = Path(__file__).resolve().parents[1]
COMPANIES_FILE = ROOT / "data" / "companies.csv"
GREENHOUSE_RE = re.compile(
    r"https://(?:boards|job-boards)\.greenhouse\.io/([A-Za0-9_-]+)",
    re.I,
)
GREENHOUSE_EMBED_RE = re.compile(
    r"https://boards\.greenhouse\.io/embed/job_board[^\s\"'<]*(?:for|token)=([A-Za0-9_-]+)",
    re.I,
)
LEVER_RE = re.compile(
    r"https://jobs\.lever\.co/([A-Za0-9_-]+)",
    re.I,
)


def normalize(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def extract_boards(html):
    text = str(html or "").replace("\\/", "/")
    candidates = []
    for match in GREENHOUSE_RE.finditer(text):
        candidates.append(("greenhouse", match.group(1)))
    for match in GREENHOUSE_EMBED_RE.finditer(text):
        candidates.append(("greenhouse", match.group(1)))
    for match in LEVER_RE.finditer(text):
        candidates.append(("lever", match.group(1)))
    return sorted(set(candidates))


def official_match(company, token):
    company_key = normalize(company["name"])
    slug_key = normalize(company["slug"])
    token_key = normalize(token)
    return (
        token_key in company_key
        or company_key in token_key
        or token_key in slug_key
        or slug_key in token_key
    )


def fetch_html(url, session):
    try:
        response = session.get(
            url,
            timeout=8,
            headers={"User-Agent": "BeyondBigSourceDiscovery/1.0"},
            allow_redirects=True,
        )
        if response.status_code >= 400:
            return ""
        return response.text
    except (requests.Timeout, requests.RequestException):
        return ""


def main():
    with COMPANIES_FILE.open("r", encoding="utf-8-sig", newline="") as handle:
        companies = list(csv.DictReader(handle))
    session = requests.Session()
    candidates = []
    blocked = []
    for index, company in enumerate(companies, 1):
        careers_url = str(company.get("careers_url") or "").strip()
        parsed = urlparse(careers_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            blocked.append(company["slug"])
            continue
        html = fetch_html(careers_url, session)
        boards = extract_boards(careers_url) + extract_boards(html)
        for source_type, token in sorted(set(boards)):
            candidates.append({
                "slug": company["slug"],
                "name": company["name"],
                "source_type": source_type,
                "token": token,
                "verified_from_url": careers_url,
                "official_match": official_match(company, token),
            })
        if index % 25 == 0:
            print(f"Checked {index}/{len(companies)}", file=sys.stderr)
        time.sleep(0.08)
    print(json.dumps({
        "checked": len(companies),
        "candidates": candidates,
        "blocked_or_invalid": blocked,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()