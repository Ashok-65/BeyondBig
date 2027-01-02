import csv
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import re
from urllib.parse import urlparse
from zoneinfo import ZoneInfo


DATA_FILE = Path(__file__).resolve().parent / "data" / "companies.csv"
JOBS_FILE = Path(__file__).resolve().parent / "data" / "jobs.json"
DISCOVERED_FILE = Path(__file__).resolve().parent / "data" / "discovered_jobs.json"
AUTOMATIC_STATUS_MAX_AGE_HOURS = 48
MONITOR_HEALTH_MAX_AGE_HOURS = 36
MANUAL_STATUS_MAX_AGE_DAYS = 14
UNKNOWN_STATUS = "unknown"
SEARCH_DOMAINS = (
    "google.com",
    "google.co.in",
    "bing.com",
    "search.yahoo.com",
    "duckduckgo.com",
)
AUTOMATIC_SOURCE_TYPES = {"greenhouse", "lever"}
DISCOVERED_JOB_SOURCES = {
    "ashby",
    "greenhouse",
    "json_ld",
    "lever",
    "recruitee",
    "smartrecruiters",
    "workable",
    "workday",
}
LOCAL_TIMEZONE = ZoneInfo("Asia/Kolkata")
COMPANY_GROUP_LABELS = {
    "startup": "Startup",
    "mnc": "MNC / GCC",
    "established": "Established / Private",
    "public-sector": "Public sector",
    "other": "Other",
}
def get_company_group(company):
    category = (company.get("company_category") or "").strip().lower()
    company_type = (company.get("company_type") or "").strip().lower()

    if "startup" in category or "startup" in company_type:
        return "startup"
    if "mnc" in category or company_type == "gcc":
        return "mnc"
    if "psu" in category:
        return "public-sector"
    if category.startswith("private"):
        return "established"
    return "other"


def is_visible_company(company):
    return (company.get("visible") or "").strip().lower() == "yes"


def is_search_engine_url(value):
    host = (urlparse(str(value or "").strip()).hostname or "").lower()
    return any(host == domain or host.endswith(f".{domain}") for domain in SEARCH_DOMAINS)


def is_valid_job_apply_url(value):
    value = str(value or "").strip()
    parsed = urlparse(value)
    return bool(
        parsed.scheme in {"http", "https"}
        and parsed.netloc
        and not re.search(r"""[\s{}<>"']""", value)
        and not is_search_engine_url(value)
    )


def _read_jobs_document(path):
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"last_run": None, "companies": {}}
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not read monitored jobs data at {path}: {error}") from error
    if not isinstance(document, dict) or not isinstance(document.get("companies"), dict):
        raise ValueError(f"Monitored jobs data at {path} has an invalid structure")
    return document


def _parse_monitor_timestamp(value):
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return datetime.combine(date.fromisoformat(value), datetime.min.time(), tzinfo=timezone.utc)
        except ValueError as error:
            raise ValueError(f"Invalid monitored timestamp: {value}") from error
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"Invalid monitored timestamp: {value}") from error
    if parsed.tzinfo is None:
        raise ValueError(f"Monitored timestamp must include a timezone: {value}")
    return parsed


def get_monitor_status(
    jobs_file=None,
    sources_file=None,
    now=None,
    careers_file=None,
    discovery_file=None,
    companies_file=None,
):
    jobs_file = Path(jobs_file or JOBS_FILE)
    sources_file = Path(sources_file or jobs_file.with_name("sources.json"))
    careers_file = Path(careers_file or jobs_file.with_name("careers_checks.json"))
    discovery_file = Path(discovery_file or jobs_file.with_name("discovered_jobs.json"))
    companies_file = Path(companies_file or jobs_file.with_name("companies.csv"))
    try:
        source_config = json.loads(sources_file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        source_config = {}
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not read job source configuration at {sources_file}: {error}") from error
    if not isinstance(source_config, dict):
        raise ValueError(f"Job source configuration at {sources_file} must be an object")

    configured_sources = {}
    for slug, config in source_config.items():
        if not isinstance(config, dict):
            raise ValueError(f"Invalid job source configuration for {slug}")
        source_type = str(config.get("source_type") or "").strip().lower()
        if source_type not in AUTOMATIC_SOURCE_TYPES:
            raise ValueError(f"Unsupported job source type for {slug}: {source_type or 'missing'}")
        configured_sources[slug] = source_type

    document = _read_jobs_document(jobs_file)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    last_run = _parse_monitor_timestamp(document.get("last_run"))
    fresh_cutoff = timedelta(hours=MONITOR_HEALTH_MAX_AGE_HOURS)
    last_run_is_fresh = bool(
        last_run and last_run <= now and now - last_run <= fresh_cutoff
    )

    def coverage(path):
        document = _read_jobs_document(path)
        run_at = _parse_monitor_timestamp(document.get("last_run"))
        run_is_fresh = bool(
            run_at and run_at <= now and now - run_at <= fresh_cutoff
        )
        checked = 0
        accessible = 0
        for record in document["companies"].values():
            if not isinstance(record, dict):
                continue
            checked_at = _parse_monitor_timestamp(record.get("checked_at"))
            if not checked_at or checked_at > now or now - checked_at > fresh_cutoff:
                continue
            checked += 1
            if record.get("accessible") is True:
                accessible += 1
        return checked, accessible, document.get("last_run"), run_is_fresh

    careers_checked, careers_accessible, careers_last_run, careers_fresh = coverage(careers_file)
    discovery_checked, _, discovery_last_run, discovery_fresh = coverage(discovery_file)
    try:
        with companies_file.open("r", encoding="utf-8-sig", newline="") as handle:
            company_count = sum(
                1 for row in csv.DictReader(handle) if (row.get("slug") or "").strip()
            )
    except FileNotFoundError:
        company_count = 0

    checked_sources = 0
    open_companies = 0
    open_roles = 0
    records = document["companies"]
    for slug, source_type in configured_sources.items():
        record = records.get(slug)
        if not isinstance(record, dict) or record.get("source_type") != source_type:
            continue
        status = record.get("status")
        checked_at = _parse_monitor_timestamp(record.get("checked_at"))
        jobs = record.get("jobs")
        if not isinstance(jobs, list):
            continue
        local_job_count = sum(
            1 for job in jobs
            if isinstance(job, dict) and job.get("location") == "Hyderabad/Secunderabad"
        )
        if (
            status not in {"open", "none"}
            or not checked_at
            or checked_at > now
            or now - checked_at > fresh_cutoff
            or (status == "open" and local_job_count == 0)
            or (status == "none" and local_job_count > 0)
        ):
            continue
        checked_sources += 1
        if status == "open":
            open_companies += 1
            open_roles += local_job_count

    source_count = len(configured_sources)
    coverage_active = bool(
        company_count > 0
        and careers_fresh
        and discovery_fresh
        and careers_checked == company_count
        and discovery_checked == company_count
    )
    return {
        "active": (
            source_count > 0
            and last_run_is_fresh
            and checked_sources == source_count
            and coverage_active
        ),
        "source_count": source_count,
        "checked_count": checked_sources,
        "open_companies": open_companies,
        "open_roles": open_roles,
        "last_run": document.get("last_run"),
        "coverage_active": coverage_active,
        "career_page_count": company_count,
        "career_checked_count": careers_checked,
        "career_accessible_count": careers_accessible,
        "career_last_run": careers_last_run,
        "discovery_company_count": company_count,
        "discovery_checked_count": discovery_checked,
        "discovery_last_run": discovery_last_run,
    }


def load_companies(include_hidden=False):
    if not DATA_FILE.exists():
        return []

    jobs_document = _read_jobs_document(JOBS_FILE)
    monitored_companies = jobs_document["companies"]
    discovered_document = _read_jobs_document(DISCOVERED_FILE)
    discovered_companies = discovered_document["companies"]
    with DATA_FILE.open("r", encoding="utf-8-sig", newline="") as handle:
        companies = [
            dict(row) for row in csv.DictReader(handle)
            if include_hidden or is_visible_company(row)
        ]

    for company in companies:
        company["source_type"] = "manual"
        company["fresher_status"] = company.get("fresher_status") or UNKNOWN_STATUS
        company["experienced_status"] = company.get("experienced_status") or UNKNOWN_STATUS
        company["hiring_status"] = (
            "open" if "open" in {company["fresher_status"], company["experienced_status"]}
            else "none" if {company["fresher_status"], company["experienced_status"]} == {"none"}
            else UNKNOWN_STATUS
        )
        company["checked_at"] = company.get("checked_on") or ""
        company["hiring_source_type"] = "manual"
        company["hiring_checked_at"] = company["checked_at"]
        company["hiring_deadline"] = ""
        company["jobs"] = []
        company["hiring_status"] = get_status(company, "hiring")
        company["fresher_status"] = get_status(company, "fresher")
        company["experienced_status"] = get_status(company, "experienced")
        company["jobs_current"] = False
        monitored = monitored_companies.get(company.get("slug"))
        if isinstance(monitored, dict) and monitored.get("source_type") in AUTOMATIC_SOURCE_TYPES:
            company["hiring_source_type"] = monitored["source_type"]
            company["hiring_checked_at"] = monitored.get("checked_at") or ""
            deadline = monitored.get("deadline")
            if deadline is not None and not isinstance(deadline, str):
                raise ValueError(f"Invalid hiring deadline for {company['slug']}")
            company["hiring_deadline"] = deadline or ""
            company["hiring_status"] = (
                monitored.get("status") if monitored.get("status") in {"open", "none"} else UNKNOWN_STATUS
            )
            company["hiring_status"] = get_status(company, "hiring")
            company["jobs_current"] = company["hiring_status"] in {"open", "none"}
            jobs = monitored.get("jobs")
            if not isinstance(jobs, list):
                raise ValueError(f"Monitored jobs for {company['slug']} must be a list")
            local_job_count = sum(
                1 for job in jobs
                if isinstance(job, dict) and job.get("location") == "Hyderabad/Secunderabad"
            )
            if (
                (company["hiring_status"] == "open" and local_job_count == 0)
                or (company["hiring_status"] == "none" and local_job_count > 0)
            ):
                company["hiring_status"] = UNKNOWN_STATUS
                company["jobs_current"] = False
            company["jobs"] = jobs if company["jobs_current"] else []
        discovered = discovered_companies.get(company.get("slug"))
        if (
            not company["jobs_current"]
            and isinstance(discovered, dict)
            and isinstance(discovered.get("open_jobs"), list)
            and not is_search_engine_url(discovered.get("careers_url"))
        ):
            jobs = discovered["open_jobs"]
            local_jobs = [
                job for job in jobs
                if (
                    isinstance(job, dict)
                    and job.get("source") in DISCOVERED_JOB_SOURCES
                    and job.get("location") == "Hyderabad/Secunderabad"
                    and is_valid_job_apply_url(job.get("apply_url"))
                )
            ]
            if local_jobs:
                company["hiring_source_type"] = "discovered"
                company["hiring_checked_at"] = discovered.get("checked_at") or ""
                company["hiring_status"] = "open"
                company["hiring_status"] = get_status(company, "hiring")
                company["jobs_current"] = company["hiring_status"] == "open"
                company["jobs"] = local_jobs if company["jobs_current"] else []
            elif (
                discovered.get("method") == "ats_api"
                and discovered.get("status") == "none"
                and discovered.get("complete") is True
            ):
                company["hiring_source_type"] = "discovered"
                company["hiring_checked_at"] = discovered.get("checked_at") or ""
                company["hiring_status"] = "none"
                company["hiring_status"] = get_status(company, "hiring")
                company["jobs_current"] = company["hiring_status"] == "none"
        if not company.get("slug"):
            company["slug"] = re.sub(r"[^a-z0-9]+", "-", company["name"].lower()).strip("-")
        company.setdefault("website", "")
        company.setdefault("branches", "")
        company.setdefault("opened_on", "")
        for field in ("fresher_role", "fresher_evidence_url", "fresher_deadline"):
            company[field] = company.get(field) or ""
        company.setdefault("company_category", "Private / IT" if company["track"].lower() == "it" else "Private / Manufacturing")
        company.setdefault("fresher_indicator", "Hiring status pending")
        company["company_group"] = get_company_group(company)
        company["company_group_label"] = COMPANY_GROUP_LABELS[company["company_group"]]
    return companies


def get_company_count(companies):
    return len(companies)


def get_status(company, kind="fresher", today=None):
    status_key = f"{kind}_status"
    raw_status = (company.get(status_key) or (company.get("status") if kind == "hiring" else None) or "unknown").strip().lower()
    checked_at_key = "hiring_checked_at" if kind == "hiring" else "checked_at"
    checked_on_key = "hiring_checked_on" if kind == "hiring" else "checked_on"
    checked_at = (company.get(checked_at_key) or company.get("checked_at") or "").strip()
    checked_on = (company.get(checked_on_key) or company.get("checked_on") or "").strip()

    if raw_status not in {"open", "none"} or not checked_on:
        if not checked_at:
            return "unknown"

    now = today or datetime.now(timezone.utc)
    if isinstance(now, date) and not isinstance(now, datetime):
        now = datetime.combine(now, datetime.min.time(), tzinfo=LOCAL_TIMEZONE)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    checked = None
    if checked_at:
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", checked_at):
                checked = datetime.combine(
                    date.fromisoformat(checked_at),
                    datetime.min.time(),
                    tzinfo=LOCAL_TIMEZONE,
                )
            else:
                checked = datetime.fromisoformat(checked_at.replace("Z", "+00:00"))
                if checked.tzinfo is None:
                    checked = checked.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            checked = None
    if checked is None and checked_on:
        try:
            checked = datetime.combine(
                date.fromisoformat(checked_on),
                datetime.min.time(),
                tzinfo=LOCAL_TIMEZONE,
            )
        except (TypeError, ValueError):
            return "unknown"
    if checked is None or checked > now:
        return "unknown"

    source_type_key = "hiring_source_type" if kind == "hiring" else "source_type"
    source_type = (company.get(source_type_key) or company.get("source_type") or "greenhouse").strip().lower()
    age = now - checked
    if source_type in {"greenhouse", "lever", "discovered"}:
        if age > timedelta(hours=AUTOMATIC_STATUS_MAX_AGE_HOURS):
            return "unknown"
    else:
        if age > timedelta(days=MANUAL_STATUS_MAX_AGE_DAYS):
            return "unknown"

    if kind == "fresher" and raw_status == "open":
        deadline = (company.get("fresher_deadline") or "").strip()
        if deadline:
            try:
                deadline_date = datetime.strptime(deadline, "%Y-%m-%d").date()
            except (TypeError, ValueError):
                return "unknown"
            deadline_today = now.astimezone(LOCAL_TIMEZONE).date()
            if deadline_today > deadline_date:
                return "unknown"

    return raw_status


def filter_companies(companies, track="", company_type="", area="", hiring_status="", hires="", branch="", category="", q="", company_group="", **kwargs):
    track = (track or kwargs.get("track") or "").strip().lower()
    company_type = (company_type or kwargs.get("company_type") or "").strip().lower()
    area = (area or kwargs.get("area") or "").strip().lower()
    hiring_status = (hiring_status or kwargs.get("hiring_status") or "").strip().lower()
    hires = (hires or kwargs.get("hires") or "").strip().lower()
    branch = (branch or kwargs.get("branch") or "").strip().lower()
    category = (category or kwargs.get("category") or "").strip().lower()
    q = (q or kwargs.get("q") or "").strip().lower()
    company_group = (company_group or kwargs.get("company_group") or "").strip().lower()

    words = q.split()
    track_words = {"core", "it", "fresher"}
    extra_words = [word for word in words if word not in track_words]
    track_hint = "core" if "core" in words else "it" if "it" in words else ""

    if "fresher" in words:
        hiring_status = hiring_status or "open"

    effective_track = track_hint or track

    results = []
    for company in companies:
        company_track = company.get("track", "").strip().lower()
        if effective_track:
            if effective_track not in {"core", "it"}:
                continue
            if effective_track not in company_track and company_track != "both":
                continue

        if company_type:
            if company_type not in company.get("company_type", "").lower():
                continue

        if area:
            if area not in company.get("area", "").lower() and area not in company.get("city", "").lower():
                continue

        if hiring_status:
            status_company = company
            if not company.get("source_type"):
                status_company = dict(company, source_type="manual")
            company_hiring_status = get_status(status_company, "hiring")
            fresher_status = get_status(status_company, "fresher")
            experienced_status = get_status(status_company, "experienced")
            if hiring_status not in {company_hiring_status, fresher_status, experienced_status}:
                continue

        if hires:
            company_hires = company.get("hires", "").strip().lower()
            if hires not in {company_hires, "both"} and company_hires != "both":
                continue

        if branch:
            branches = company.get("branches", "").lower()
            if not branches or branch not in branches:
                continue

        if category:
            company_category = company.get("company_category", "").lower()
            if category not in company_category:
                continue

        if company_group and company_group != get_company_group(company):
            continue

        haystack = " ".join(
            value for key, value in company.items()
            if key not in {"evidence_url", "fresher_evidence_url", "careers_url", "checked_on"}
            and isinstance(value, str)
        ).lower()
        haystack = f"{haystack} {COMPANY_GROUP_LABELS[get_company_group(company)].lower()}"
        if extra_words and not all(word in haystack for word in extra_words):
            continue

        results.append(company)

    return results


def get_filter_options(companies):
    types = sorted({
        value.strip()
        for company in companies
        for value in company.get("company_type", "").split("|")
        if value.strip()
    })
    areas = sorted({
        company.get("area", "").strip()
        or company.get("city", "").strip()
        for company in companies
        if company.get("area", "").strip() or company.get("city", "").strip()
    })
    branches = sorted({
        value.strip()
        for company in companies
        for value in company.get("branches", "").split("|")
        if value.strip()
    })
    categories = sorted({
        company.get("company_category", "").strip()
        for company in companies
        if company.get("company_category", "").strip()
    })
    company_groups = [
        {"value": group, "label": label}
        for group, label in COMPANY_GROUP_LABELS.items()
        if any(get_company_group(company) == group for company in companies)
    ]
    return {
        "types": types,
        "areas": areas,
        "branches": branches,
        "categories": categories,
        "company_groups": company_groups,
    }
