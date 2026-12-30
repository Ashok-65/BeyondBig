import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
import requests

from app import format_ist
from data_loader import get_status
from scripts import jobs_update
from scripts.jobs_update import (
    UpdateRejected,
    fetch_source,
    greenhouse_jobs,
    is_entry_level,
    lever_jobs,
    parse_location,
    update_jobs,
)


FIXTURES = Path(__file__).parent / "fixtures"
SOURCE = {
    "source_type": "greenhouse",
    "token": "verified-board",
    "verified_from_url": "https://example.com/careers",
}
NOW = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)


class Response:
    def __init__(self, status=200, payload=None, content_type="application/json", text=None, error=None):
        self.status_code = status
        self._payload = payload
        self.headers = {"Content-Type": content_type}
        self.text = text if text is not None else ""
        self.error = error

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        if self.error:
            raise self.error
        return self._payload


class Session:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        response = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(response, Exception):
            raise response
        return response


def write_company(path, slug="example", status="unknown", checked_on=""):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "name", "slug", "careers_url", "fresher_status",
                "fresher_deadline", "fresher_evidence_url", "checked_on",
            ],
        )
        writer.writeheader()
        writer.writerow({
            "name": "Example",
            "slug": slug,
            "careers_url": "https://example.com/careers",
            "fresher_status": status,
            "fresher_deadline": "",
            "fresher_evidence_url": "https://example.com/jobs/example",
            "checked_on": checked_on,
        })


def write_companies(path, slugs):
    with path.open("w", encoding="utf-8", newline="") as handle:
        fields = ["name", "slug", "careers_url", "fresher_status", "fresher_deadline", "checked_on"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for slug in slugs:
            writer.writerow({
                "name": slug.title(),
                "slug": slug,
                "careers_url": f"https://{slug}.example/careers",
                "fresher_status": "unknown",
                "fresher_deadline": "",
                "checked_on": "",
            })


def greenhouse_source():
    return dict(SOURCE)


def run_update(tmp_path, response, *, source=None, previous=None):
    companies = tmp_path / "companies.csv"
    jobs = tmp_path / "jobs.json"
    write_company(companies)
    if previous is not None:
        jobs.write_text(json.dumps(previous), encoding="utf-8")
    return update_jobs(
        companies,
        jobs,
        sources={"example": source or greenhouse_source()},
        session=Session([response]),
        now=NOW,
    )


def test_saved_greenhouse_response_finds_hyderabad_job():
    payload = json.loads((FIXTURES / "greenhouse_jobs.json").read_text(encoding="utf-8"))
    jobs = greenhouse_jobs(payload)
    assert len(jobs) == 1
    assert jobs[0]["location"] == "Hyderabad/Secunderabad"
    assert jobs[0]["entry_level"] is True
    assert jobs[0]["apply_url"] == "https://boards.greenhouse.io/example/jobs/1"


def test_successful_empty_response_means_no_openings(tmp_path):
    response = Response(payload={"jobs": []})
    document = run_update(tmp_path, response)
    assert document["companies"]["example"]["status"] == "none"
    assert document["companies"]["example"]["jobs"] == []


def test_successful_non_hyderabad_only_response_means_no_hyderabad_openings(tmp_path):
    payload = {
        "jobs": [{
            "title": "Engineer",
            "location": {"name": "Bengaluru"},
            "absolute_url": "https://boards.greenhouse.io/example/jobs/2",
        }],
    }
    document = run_update(tmp_path, Response(payload=payload))
    assert document["companies"]["example"]["status"] == "none"
    assert document["companies"]["example"]["jobs"] == []


def test_remote_only_response_is_kept_separately_and_is_not_open(tmp_path):
    payload = {
        "jobs": [{
            "title": "Engineer",
            "location": {"name": "Remote - India"},
            "absolute_url": "https://boards.greenhouse.io/example/jobs/3",
        }],
    }
    document = run_update(tmp_path, Response(payload=payload))
    company = document["companies"]["example"]
    assert company["status"] == "none"
    assert company["jobs"][0]["location"] == "Remote - India"


def test_saved_lever_response_uses_apply_url_and_location():
    payload = json.loads((FIXTURES / "lever_postings.json").read_text(encoding="utf-8"))
    jobs = lever_jobs(payload)
    assert jobs[0]["apply_url"] == "https://jobs.lever.co/example/1/apply"
    assert jobs[0]["location"] == "Hyderabad/Secunderabad"
    assert jobs[0]["entry_level"] is True


def test_lever_fetch_reads_all_pages_from_official_pagination_parameters():
    page_one = [
        {
            "text": f"Engineer {index}",
            "categories": {"location": "Hyderabad"},
            "applyUrl": f"https://jobs.lever.co/example/{index}/apply",
        }
        for index in range(100)
    ]
    page_two = [{
        "text": "Graduate Engineer",
        "categories": {"location": "Hyderabad"},
        "applyUrl": "https://jobs.lever.co/example/100/apply",
    }]
    session = Session([Response(payload=page_one), Response(payload=page_two)])
    jobs = fetch_source("lever", "verified-site", session=session)
    assert len(jobs) == 101
    assert "skip=0&limit=100" in session.calls[0][0]
    assert "skip=100&limit=100" in session.calls[1][0]


def test_location_and_entry_level_boundaries():
    assert parse_location("Secunderabad, Telangana") == "Hyderabad/Secunderabad"
    assert parse_location("Bengaluru") is None
    assert parse_location("Remote India") is None
    assert is_entry_level("Software Trainee") is True
    assert is_entry_level("Internal Controls Analyst") is False
    assert is_entry_level("Internally used monitoring system engineer") is False
    assert is_entry_level("International Benefits Analyst") is False
    assert is_entry_level("Senior Graduate Program Manager") is False


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_http_errors_fail_closed_and_keep_previous_file(tmp_path, monkeypatch, status):
    monkeypatch.setattr(jobs_update.time, "sleep", lambda _seconds: None)
    companies = tmp_path / "companies.csv"
    jobs = tmp_path / "jobs.json"
    write_company(companies)
    old_document = {
        "last_run": "2026-12-28T00:00:00Z",
        "companies": {
            "example": {
                "source_type": "greenhouse", "status": "open",
                "checked_at": "2026-12-28T00:00:00Z",
                "evidence_url": "https://example.com/careers", "deadline": None,
                "jobs": [],
            },
        },
    }
    jobs.write_text(json.dumps(old_document), encoding="utf-8")
    before = jobs.read_text(encoding="utf-8")
    with pytest.raises(UpdateRejected):
        update_jobs(
            companies,
            jobs,
            sources={"example": greenhouse_source()},
            session=Session([Response(status=status)]),
            now=NOW,
        )
    assert jobs.read_text(encoding="utf-8") == before


def test_timeout_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs_update.time, "sleep", lambda _seconds: None)
    with pytest.raises(UpdateRejected):
        run_update(tmp_path, requests.Timeout("timed out"))


@pytest.mark.parametrize("response", [
    Response(content_type="text/html", text="<html>blocked</html>"),
    Response(error=requests.JSONDecodeError("invalid", "not-json", 0)),
    Response(payload={"unexpected": True}),
])
def test_invalid_json_html_and_changed_structure_fail_closed(monkeypatch, tmp_path, response):
    monkeypatch.setattr(jobs_update.time, "sleep", lambda _seconds: None)
    with pytest.raises(UpdateRejected):
        run_update(tmp_path, response)


def test_duplicate_jobs_are_deduplicated_by_apply_url(tmp_path):
    payload = {"jobs": [
        {"title": "Engineer", "location": {"name": "Hyderabad"}, "absolute_url": "https://example.com/job"},
        {"title": "Engineer duplicate", "location": {"name": "Hyderabad"}, "absolute_url": "https://example.com/job"},
    ]}
    document = run_update(tmp_path, Response(payload=payload))
    assert len(document["companies"]["example"]["jobs"]) == 1


def test_removed_job_is_removed_after_valid_fetch_without_mass_drop(tmp_path):
    companies = tmp_path / "companies.csv"
    jobs_file = tmp_path / "jobs.json"
    write_company(companies)
    old_jobs = [{
        "title": f"Engineer {index}",
        "location": "Hyderabad/Secunderabad",
        "apply_url": f"https://example.com/job/{index}",
        "source": "greenhouse",
        "entry_level": False,
        "first_seen": "2026-12-20T00:00:00Z",
        "last_seen": "2026-12-28T00:00:00Z",
    } for index in range(4)]
    previous = {
        "last_run": "2026-12-28T00:00:00Z",
        "companies": {
            "example": {
                "source_type": "greenhouse", "status": "open",
                "checked_at": "2026-12-28T00:00:00Z",
                "evidence_url": "https://example.com/careers", "deadline": None,
                "jobs": old_jobs,
            },
        },
    }
    jobs_file.write_text(json.dumps(previous), encoding="utf-8")
    current = {
        "jobs": [{
            "title": f"Engineer {index}",
            "location": {"name": "Hyderabad"},
            "absolute_url": f"https://example.com/job/{index}",
        } for index in range(1, 4)],
    }
    document = update_jobs(
        companies,
        jobs_file,
        sources={"example": greenhouse_source()},
        session=Session([Response(payload=current)]),
        now=NOW,
    )
    records = document["companies"]["example"]["jobs"]
    assert len(records) == 3
    assert {job["apply_url"] for job in records} == {
        "https://example.com/job/1",
        "https://example.com/job/2",
        "https://example.com/job/3",
    }
    assert all(job["first_seen"] == "2026-12-20T00:00:00Z" for job in records)
    assert all(job["last_seen"] == "2026-12-29T12:00:00Z" for job in records)


def test_mass_job_drop_rejects_update_and_preserves_previous_data(tmp_path):
    companies = tmp_path / "companies.csv"
    jobs_file = tmp_path / "jobs.json"
    write_company(companies)
    previous_jobs = [{
        "title": f"Engineer {index}",
        "location": "Hyderabad/Secunderabad",
        "apply_url": f"https://example.com/job/{index}",
        "source": "greenhouse",
        "entry_level": False,
        "first_seen": "2026-12-20T00:00:00Z",
        "last_seen": "2026-12-28T00:00:00Z",
    } for index in range(4)]
    previous = {
        "last_run": "2026-12-28T00:00:00Z",
        "companies": {
            "example": {
                "source_type": "greenhouse",
                "status": "open",
                "checked_at": "2026-12-28T00:00:00Z",
                "evidence_url": "https://example.com/careers",
                "deadline": None,
                "jobs": previous_jobs,
            },
        },
    }
    jobs_file.write_text(json.dumps(previous), encoding="utf-8")
    before = jobs_file.read_text(encoding="utf-8")
    payload = {"jobs": [{
        "title": "Engineer 1",
        "location": {"name": "Hyderabad"},
        "absolute_url": "https://example.com/job/1",
    }]}

    with pytest.raises(UpdateRejected, match="dropped by more than half"):
        update_jobs(
            companies,
            jobs_file,
            sources={"example": greenhouse_source()},
            session=Session([Response(payload=payload)]),
            now=NOW,
        )

    assert jobs_file.read_text(encoding="utf-8") == before


def test_failed_company_preserves_old_jobs_while_other_sources_update(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs_update.time, "sleep", lambda _seconds: None)
    slugs = ["one", "two", "three", "four"]
    companies = tmp_path / "companies.csv"
    jobs_file = tmp_path / "jobs.json"
    write_companies(companies, slugs)
    prior = {
        "last_run": "2026-12-28T00:00:00Z",
        "companies": {
            slug: {
                "source_type": "greenhouse", "status": "open",
                "checked_at": "2026-12-28T00:00:00Z",
                "evidence_url": f"https://{slug}.example/careers", "deadline": None,
                "jobs": [{
                    "title": "Engineer", "location": "Hyderabad/Secunderabad",
                    "apply_url": f"https://{slug}.example/job/1", "source": "greenhouse",
                    "entry_level": False, "first_seen": "2026-12-20T00:00:00Z",
                    "last_seen": "2026-12-28T00:00:00Z",
                }],
            }
            for slug in slugs
        },
    }
    jobs_file.write_text(json.dumps(prior), encoding="utf-8")
    sources = {
        slug: {
            "source_type": "greenhouse",
            "token": slug,
            "verified_from_url": f"https://{slug}.example/careers",
        }
        for slug in slugs
    }
    responses = [
        requests.Timeout("offline"),
        requests.Timeout("offline"),
        requests.Timeout("offline"),
        Response(payload={"jobs": [{
            "title": "Engineer",
            "location": {"name": "Hyderabad"},
            "absolute_url": "https://two.example/job/new",
        }]}),
        Response(payload={"jobs": [{
            "title": "Engineer",
            "location": {"name": "Hyderabad"},
            "absolute_url": "https://three.example/job/1",
        }]}),
        Response(payload={"jobs": [{
            "title": "Engineer",
            "location": {"name": "Hyderabad"},
            "absolute_url": "https://four.example/job/1",
        }]}),
    ]
    document = update_jobs(companies, jobs_file, sources=sources, session=Session(responses), now=NOW)
    failed = document["companies"]["one"]
    assert failed["status"] == "unknown"
    assert failed["jobs"][0]["apply_url"] == "https://one.example/job/1"
    assert document["companies"]["two"]["status"] == "open"


def test_mass_failure_rejects_entire_run_and_preserves_file(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs_update.time, "sleep", lambda _seconds: None)
    companies = tmp_path / "companies.csv"
    jobs_file = tmp_path / "jobs.json"
    write_companies(companies, ["one", "two"])
    previous = {
        "last_run": "2026-12-28T00:00:00Z",
        "companies": {
            slug: {
                "source_type": "greenhouse", "status": "unknown",
                "checked_at": None, "evidence_url": None, "deadline": None, "jobs": [],
            }
            for slug in ("one", "two")
        },
    }
    jobs_file.write_text(json.dumps(previous), encoding="utf-8")
    before = jobs_file.read_text(encoding="utf-8")
    sources = {
        slug: {
            "source_type": "greenhouse", "token": slug,
            "verified_from_url": f"https://{slug}.example/careers",
        }
        for slug in ("one", "two")
    }
    with pytest.raises(UpdateRejected, match="failure threshold"):
        update_jobs(
            companies,
            jobs_file,
            sources=sources,
            session=Session([requests.Timeout("offline")]),
            now=NOW,
        )
    assert jobs_file.read_text(encoding="utf-8") == before


def test_source_failure_without_previous_data_is_not_published(tmp_path):
    with pytest.raises(UpdateRejected):
        run_update(tmp_path, Response(payload={"jobs": []}), source={
            "source_type": "greenhouse",
            "token": "",
            "verified_from_url": "https://example.com/careers",
        })


def test_invalid_manual_date_rejects_update_and_preserves_previous_data(tmp_path):
    companies = tmp_path / "companies.csv"
    jobs_file = tmp_path / "jobs.json"
    write_company(companies, status="unknown", checked_on="not-a-date")
    previous = {
        "last_run": "2026-12-28T00:00:00Z",
        "companies": {
            "example": {
                "source_type": "manual",
                "status": "open",
                "checked_at": "2026-12-28",
                "evidence_url": "https://example.com/jobs/example",
                "deadline": None,
                "jobs": [],
            },
        },
    }
    jobs_file.write_text(json.dumps(previous), encoding="utf-8")
    before = jobs_file.read_text(encoding="utf-8")

    with pytest.raises(UpdateRejected, match="Invalid manual checked_at"):
        update_jobs(companies, jobs_file, sources={}, now=NOW)

    assert jobs_file.read_text(encoding="utf-8") == before


@pytest.mark.parametrize(
    "company,now,expected",
    [
        (
            {"fresher_status": "open", "source_type": "greenhouse", "checked_at": "2026-12-27T13:00:00Z"},
            datetime(2026, 12, 29, 12, tzinfo=timezone.utc), "open",
        ),
        (
            {"fresher_status": "open", "source_type": "greenhouse", "checked_at": "2026-12-27T11:00:00Z"},
            datetime(2026, 12, 29, 12, tzinfo=timezone.utc), "unknown",
        ),
        (
            {"fresher_status": "open", "source_type": "manual", "checked_at": "2026-12-15T12:00:00Z"},
            datetime(2026, 12, 29, 12, tzinfo=timezone.utc), "open",
        ),
        (
            {"fresher_status": "open", "source_type": "manual", "checked_at": "2026-12-14T12:00:00Z"},
            datetime(2026, 12, 29, 12, tzinfo=timezone.utc), "unknown",
        ),
    ],
)
def test_automatic_and_manual_status_age_boundaries(company, now, expected):
    assert get_status(company, "fresher", today=now) == expected


def test_expired_deadline_changes_open_to_unknown():
    company = {
        "fresher_status": "open",
        "source_type": "manual",
        "checked_at": "2026-12-29",
        "fresher_deadline": "2026-12-28",
    }
    assert get_status(company, "fresher", today=NOW) == "unknown"


def test_ist_display_uses_real_timestamp_and_does_not_invent_date_only_time():
    assert format_ist("2026-12-29T06:30:00Z") == "29 Dec 2026, 12:00 PM IST"
    assert format_ist("2026-12-29") == "29 Dec 2026 (time not recorded; IST)"
