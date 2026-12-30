import csv
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests


TIMEOUT = 10
RETRIES = 2
LEVER_PAGE_SIZE = 100
JOB_LOCATIONS = {"Hyderabad/Secunderabad", "Remote - India"}


class UpdateRejected(ValueError):
    pass


def http_json(url, session=None, timeout=TIMEOUT, retries=RETRIES):
    client = session or requests
    for attempt in range(retries + 1):
        try:
            response = client.get(url, timeout=timeout, headers={"Accept": "application/json"})
            if response.status_code in {403, 404, 429}:
                raise requests.HTTPError(f"HTTP {response.status_code}")
            if response.status_code >= 500:
                raise requests.HTTPError(f"HTTP {response.status_code}")
            response.raise_for_status()
            content_type = (response.headers.get("Content-Type") or "").lower()
            if "json" not in content_type:
                raise ValueError("Response Content-Type is not JSON")
            payload = response.json()
            if not isinstance(payload, (dict, list)):
                raise ValueError("Unexpected JSON structure")
            return payload
        except (requests.Timeout, requests.RequestException, requests.JSONDecodeError, ValueError):
            if attempt >= retries:
                raise
            time.sleep(attempt + 1)
    raise RuntimeError("Request failed")


def parse_location(location):
    text = " ".join(str(location or "").split()).strip()
    lower = text.lower()
    if re.search(r"\b(?:hyderabad|secunderabad)\b", lower):
        return "Hyderabad/Secunderabad"
    if lower in {"remote - india", "india (remote)"}:
        return "Remote - India"
    return None


def is_entry_level(title, description=""):
    text = f"{title} {description}".lower()
    if re.search(r"\bsenior\s+graduate\b", text):
        return False
    return any(re.search(pattern, text) for pattern in (
        r"\bfreshers?\b",
        r"\bgraduates?\b",
        r"\btrainees?\b",
        r"\bintern(?:s|ship)?\b",
        r"\b0\s+years?\b",
        r"\bentry[- ]level\b",
    ))


def is_http_url(value):
    parsed = urlparse(str(value or "").strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def parse_aware_datetime(value, field, slug=None):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as error:
        owner = f" for {slug}" if slug else ""
        raise UpdateRejected(f"Invalid {field}{owner}") from error
    if parsed.tzinfo is None:
        owner = f" for {slug}" if slug else ""
        raise UpdateRejected(f"{field} must include a timezone{owner}")
    return parsed


def greenhouse_jobs(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError("Unexpected Greenhouse structure")
    jobs = []
    seen = set()
    for posting in payload["jobs"]:
        if not isinstance(posting, dict):
            raise ValueError("Invalid Greenhouse job")
        title = str(posting.get("title") or "").strip()
        location_data = posting.get("location") or {}
        location = location_data.get("name") if isinstance(location_data, dict) else location_data
        apply_url = str(posting.get("absolute_url") or "").strip()
        if not title or not location or not apply_url:
            raise ValueError("Missing Greenhouse job fields")
        if not is_http_url(apply_url):
            raise ValueError("Invalid Greenhouse apply link")
        region = parse_location(location)
        if region is None or apply_url in seen:
            continue
        seen.add(apply_url)
        jobs.append({
            "title": title,
            "location": region,
            "apply_url": apply_url,
            "source": "greenhouse",
            "entry_level": is_entry_level(title, str(posting.get("content") or "")),
        })
    return jobs


def lever_jobs(payload):
    if not isinstance(payload, list):
        raise ValueError("Unexpected Lever structure")
    jobs = []
    seen = set()
    for posting in payload:
        if not isinstance(posting, dict):
            raise ValueError("Invalid Lever job")
        title = str(posting.get("text") or "").strip()
        categories = posting.get("categories") if isinstance(posting.get("categories"), dict) else {}
        location = str(categories.get("location") or "").strip()
        apply_url = str(posting.get("applyUrl") or posting.get("hostedUrl") or "").strip()
        if not title or not location or not apply_url:
            raise ValueError("Missing Lever job fields")
        if not is_http_url(apply_url):
            raise ValueError("Invalid Lever apply link")
        region = parse_location(location)
        if region is None or apply_url in seen:
            continue
        seen.add(apply_url)
        jobs.append({
            "title": title,
            "location": region,
            "apply_url": apply_url,
            "source": "lever",
            "entry_level": is_entry_level(title, str(posting.get("descriptionPlain") or "")),
        })
    return jobs


def fetch_source(source_type, token, session=None):
    if source_type == "greenhouse":
        url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
        return greenhouse_jobs(http_json(url, session=session))
    if source_type == "lever":
        postings = []
        skip = 0
        while True:
            url = (
                f"https://api.lever.co/v0/postings/{token}"
                f"?mode=json&skip={skip}&limit={LEVER_PAGE_SIZE}"
            )
            page = http_json(url, session=session)
            if not isinstance(page, list):
                raise ValueError("Unexpected Lever structure")
            postings.extend(page)
            if len(page) < LEVER_PAGE_SIZE:
                break
            skip += LEVER_PAGE_SIZE
        return lever_jobs(postings)
    raise ValueError("Unsupported source type")


def validate_document(document, now=None):
    if not isinstance(document, dict):
        raise UpdateRejected("Jobs document must be an object")
    if not isinstance(document.get("last_run"), str):
        raise UpdateRejected("last_run is required")
    last_run = parse_aware_datetime(document["last_run"], "last_run")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    if last_run > now:
        raise UpdateRejected("last_run cannot be in the future")
    if not isinstance(document.get("companies"), dict):
        raise UpdateRejected("companies must be an object")
    for slug, company in document["companies"].items():
        if not slug or not isinstance(company, dict):
            raise UpdateRejected("Invalid company record")
        if company.get("status") not in {"open", "none", "unknown"}:
            raise UpdateRejected(f"Invalid status for {slug}")
        if company.get("source_type") not in {"manual", "greenhouse", "lever"}:
            raise UpdateRejected(f"Invalid source type for {slug}")
        checked_at = company.get("checked_at")
        if checked_at is not None:
            if not isinstance(checked_at, str):
                raise UpdateRejected(f"Invalid checked_at for {slug}")
            if len(checked_at) == 10:
                try:
                    checked = datetime.strptime(checked_at, "%Y-%m-%d").replace(tzinfo=timezone.utc)
                except ValueError as error:
                    raise UpdateRejected(f"Invalid checked_at for {slug}") from error
            else:
                checked = parse_aware_datetime(checked_at, "checked_at", slug)
            if checked > now:
                raise UpdateRejected(f"checked_at cannot be in the future for {slug}")
        evidence_url = company.get("evidence_url")
        if evidence_url and not is_http_url(evidence_url):
            raise UpdateRejected(f"Invalid evidence URL for {slug}")
        deadline = company.get("deadline")
        if deadline is not None:
            try:
                datetime.strptime(deadline, "%Y-%m-%d")
            except (TypeError, ValueError) as error:
                raise UpdateRejected(f"Invalid deadline for {slug}") from error
        if company.get("status") in {"open", "none"} and (not checked_at or not evidence_url):
            raise UpdateRejected(f"Confirmed status requires checked_at and evidence_url for {slug}")
        if not isinstance(company.get("jobs"), list):
            raise UpdateRejected(f"Invalid jobs list for {slug}")
        for job in company["jobs"]:
            if not isinstance(job, dict):
                raise UpdateRejected(f"Invalid job for {slug}")
            if job.get("location") not in JOB_LOCATIONS:
                raise UpdateRejected(f"Invalid job location for {slug}")
            if not is_http_url(job.get("apply_url")):
                raise UpdateRejected(f"Invalid apply URL for {slug}")
            if job.get("source") not in {"greenhouse", "lever"}:
                raise UpdateRejected(f"Invalid job source for {slug}")
            if not isinstance(job.get("entry_level"), bool):
                raise UpdateRejected(f"Invalid entry_level flag for {slug}")
            for field in ("title", "first_seen", "last_seen"):
                if not job.get(field):
                    raise UpdateRejected(f"Missing {field} for {slug}")
            first_seen = parse_aware_datetime(job["first_seen"], "first_seen", slug)
            last_seen = parse_aware_datetime(job["last_seen"], "last_seen", slug)
            if first_seen > now or last_seen > now:
                raise UpdateRejected(f"Job dates cannot be in the future for {slug}")
            if last_seen < first_seen:
                raise UpdateRejected(f"last_seen precedes first_seen for {slug}")
        if company.get("source_type") in {"greenhouse", "lever"}:
            has_hyderabad_job = any(
                job["location"] == "Hyderabad/Secunderabad" for job in company["jobs"]
            )
            if company["status"] == "open" and not has_hyderabad_job:
                raise UpdateRejected(f"Open requires a Hyderabad job for {slug}")
            if company["status"] == "none" and has_hyderabad_job:
                raise UpdateRejected(f"No openings cannot include a Hyderabad job for {slug}")
    return True


def atomic_write(path, document, now=None):
    validate_document(document, now=now)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    try:
        temp_path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def load_previous(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as error:
        raise UpdateRejected(f"Could not read previous jobs data: {error}") from error


def update_jobs(companies_csv, jobs_file, sources=None, session=None, now=None):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    iso_now = now.isoformat().replace("+00:00", "Z")
    with companies_csv.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    previous = load_previous(jobs_file) or {}
    if not isinstance(previous, dict):
        raise UpdateRejected("Previous jobs data must be an object")
    if previous:
        validate_document(previous, now=now)
    previous_companies = previous.get("companies", {})
    if not isinstance(previous_companies, dict):
        raise UpdateRejected("Previous companies data must be an object")
    source_config = sources or {}
    if not isinstance(source_config, dict):
        raise UpdateRejected("Source configuration must be an object")
    companies = {}
    failed_sources = 0
    automatic_sources = 0
    seen_slugs = set()

    for row in rows:
        slug = (row.get("slug") or "").strip()
        if not slug:
            raise UpdateRejected("Company row is missing a slug")
        if slug in seen_slugs:
            raise UpdateRejected(f"Duplicate company slug: {slug}")
        seen_slugs.add(slug)
        config = source_config.get(slug, {})
        if not isinstance(config, dict):
            raise UpdateRejected(f"Invalid source configuration for {slug}")
        previous_company = previous_companies.get(slug, {})
        if not isinstance(previous_company, dict):
            raise UpdateRejected(f"Invalid previous record for {slug}")
        source_type = str(
            config.get("source_type")
            or previous_company.get("source_type")
            or "manual"
        ).strip().lower()
        token = str(config.get("token") or "").strip()
        if source_type not in {"manual", "greenhouse", "lever"}:
            raise UpdateRejected(f"Unsupported source type for {slug}: {source_type}")
        record = {
            "source_type": source_type,
            "status": "unknown",
            "checked_at": None,
            "evidence_url": None,
            "deadline": None,
            "jobs": [],
        }
        if source_type in {"greenhouse", "lever"}:
            automatic_sources += 1
            verified_from_url = str(config.get("verified_from_url") or "").strip()
            if not token or not is_http_url(verified_from_url):
                failed_sources += 1
                record["jobs"] = previous_company.get("jobs", [])
                record["checked_at"] = previous_company.get("checked_at")
                record["evidence_url"] = previous_company.get("evidence_url")
                companies[slug] = record
                continue
            try:
                jobs = fetch_source(source_type, token, session=session)
            except (requests.RequestException, requests.JSONDecodeError, ValueError, RuntimeError):
                failed_sources += 1
                record["jobs"] = previous_company.get("jobs", [])
                record["checked_at"] = previous_company.get("checked_at")
                record["evidence_url"] = previous_company.get("evidence_url")
                companies[slug] = record
                continue
            record["checked_at"] = iso_now
            record["evidence_url"] = verified_from_url
            old_jobs = previous_company.get("jobs", [])
            if not isinstance(old_jobs, list):
                raise UpdateRejected(f"Invalid previous jobs list for {slug}")
            for job in jobs:
                old_match = next((old for old in old_jobs if old.get("apply_url") == job["apply_url"]), None)
                record["jobs"].append({
                    **job,
                    "first_seen": old_match["first_seen"] if isinstance(old_match, dict) and old_match.get("first_seen") else iso_now,
                    "last_seen": iso_now,
                })
            record["status"] = (
                "open"
                if any(job["location"] == "Hyderabad/Secunderabad" for job in record["jobs"])
                else "none"
            )
        else:
            checked_at = str(config.get("checked_at") or row.get("checked_on") or "").strip()
            evidence_url = str(
                config.get("evidence_url")
                or row.get("fresher_evidence_url")
                or row.get("evidence_url")
                or ""
            ).strip()
            deadline = str(config.get("deadline") or row.get("fresher_deadline") or "").strip()
            if evidence_url:
                if not is_http_url(evidence_url):
                    raise UpdateRejected(f"Invalid manual evidence URL for {slug}")
                record["evidence_url"] = evidence_url
            if deadline:
                record["deadline"] = deadline
            if checked_at:
                try:
                    if len(checked_at) == 10:
                        datetime.strptime(checked_at, "%Y-%m-%d")
                        record["checked_at"] = checked_at
                    else:
                        parsed = datetime.fromisoformat(checked_at.replace("Z", "+00:00"))
                        if parsed.tzinfo is None:
                            raise ValueError("checked_at must include a timezone")
                        record["checked_at"] = parsed.isoformat().replace("+00:00", "Z")
                    manual_status = str(config.get("status") or row.get("fresher_status") or "unknown").strip().lower()
                    if evidence_url and manual_status in {"open", "none"}:
                        record["status"] = manual_status
                except ValueError:
                    raise UpdateRejected(f"Invalid manual checked_at for {slug}")
        companies[slug] = record

    if automatic_sources and failed_sources / automatic_sources > 0.30:
        raise UpdateRejected(
            f"Automatic source failure threshold exceeded: {failed_sources}/{automatic_sources} sources failed"
        )
    previous_jobs = sum(
        len(company.get("jobs", []))
        for company in previous_companies.values()
        if isinstance(company, dict)
    )
    new_jobs = sum(len(company["jobs"]) for company in companies.values())
    if previous_jobs and new_jobs < previous_jobs * 0.5:
        raise UpdateRejected(
            f"Total jobs dropped by more than half: {previous_jobs} to {new_jobs}"
        )
    document = {"last_run": iso_now, "companies": companies}
    if set(source_config) - seen_slugs:
        raise UpdateRejected("Source configuration contains unknown company slugs")
    atomic_write(jobs_file, document, now=now)
    return document


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sources_file = root / "data" / "sources.json"
    sources = {}
    if sources_file.exists():
        try:
            sources = json.loads(sources_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            print(f"Invalid sources.json: {error}", file=sys.stderr)
            sys.exit(1)
    try:
        document = update_jobs(root / "data" / "companies.csv", root / "data" / "jobs.json", sources=sources)
    except UpdateRejected as error:
        print(f"Update rejected: {error}", file=sys.stderr)
        sys.exit(1)
    print(
        f"Jobs update published: {len(document['companies'])} companies, "
        f"{sum(len(company['jobs']) for company in document['companies'].values())} current jobs."
    )
