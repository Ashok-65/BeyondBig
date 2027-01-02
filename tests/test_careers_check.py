import json
from datetime import datetime, timezone

import requests

from scripts.careers_check import check_all_careers_pages, check_careers_page


class Response:
    status_code = 200
    url = "https://example.com/careers"
    text = "<html><body>Current openings and apply now</body></html>"


class Session:
    def get(self, url, **_kwargs):
        return Response()


def test_careers_page_check_detects_accessible_job_page_signal():
    result = check_careers_page("https://example.com/careers", session=Session())

    assert result["accessible"] is True
    assert result["job_page_signal"] is True
    assert result["http_status"] == 200
    assert result["error"] is None


def test_careers_page_check_does_not_treat_google_search_as_official_source():
    class UnusedSession:
        def get(self, *_args, **_kwargs):
            raise AssertionError("Search URLs must not be fetched")

    result = check_careers_page(
        "https://www.google.com/search?q=example+careers",
        session=UnusedSession(),
    )

    assert result["accessible"] is False
    assert result["error"] == "search_engine_url_not_official"
    assert result["final_url"].startswith("https://www.google.com/")


def test_careers_page_check_records_blocked_page():
    class BlockedResponse(Response):
        status_code = 403
        text = "Forbidden"

    class BlockedSession:
        def get(self, url, **_kwargs):
            return BlockedResponse()

    result = check_careers_page("https://example.com/careers", session=BlockedSession())

    assert result["accessible"] is False
    assert result["error"] == "blocked"


def test_careers_page_check_records_timeout():
    class TimeoutSession:
        def get(self, url, **_kwargs):
            raise requests.Timeout()

    result = check_careers_page("https://example.com/careers", session=TimeoutSession())

    assert result["accessible"] is False
    assert result["error"] == "timeout"


def test_all_careers_pages_writes_every_company(tmp_path):
    csv_path = tmp_path / "companies.csv"
    output_path = tmp_path / "careers_checks.json"
    csv_path.write_text(
        "slug,careers_url\n"
        "one,https://example.com/one\n"
        "two,https://example.com/two\n",
        encoding="utf-8",
    )

    document = check_all_careers_pages(
        csv_path,
        output_path,
        session=Session(),
        now=datetime(2027, 1, 1, tzinfo=timezone.utc),
        workers=2,
    )

    assert set(document["companies"]) == {"one", "two"}
    assert json.loads(output_path.read_text(encoding="utf-8")) == document
