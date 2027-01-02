import json

from scripts.job_discovery import (
    ats_board_urls,
    ats_jobs,
    discover_all,
    discover_company,
    dom_jobs,
    jsonld_jobs,
    normalize_job,
    parse_location,
    sitemap_jobs,
)


def test_jsonld_jobposting_is_extracted():
    html = """
    <script type="application/ld+json">
    {"@type":"JobPosting","title":"Engineer","jobLocation":{"addressLocality":"Hyderabad"},
     "url":"https://example.com/jobs/1"}
    </script>
    """

    jobs = jsonld_jobs(html, "https://example.com/careers")

    assert jobs == [{
        "title": "Engineer",
        "location": "Hyderabad/Secunderabad",
        "apply_url": "https://example.com/jobs/1",
        "source": "json_ld",
        "entry_level": False,
    }]


def test_jsonld_expired_posting_is_not_extracted():
    html = """
    <script type="application/ld+json">
    {"@type":"JobPosting","title":"Engineer","jobLocation":{"addressLocality":"Hyderabad"},
     "validThrough":"2000-01-01","url":"https://example.com/jobs/1"}
    </script>
    """

    assert jsonld_jobs(html, "https://example.com/careers") == []


def test_jsonld_property_value_identifier_is_not_used_as_a_job_link():
    html = """
    <script type="application/ld+json">
    {"@type":"JobPosting","title":"Software Engineer",
     "jobLocation":{"addressLocality":"Hyderabad"},
     "identifier":{"@type":"PropertyValue","name":"Job ID","value":"123"}}
    </script>
    """

    assert jsonld_jobs(html, "https://example.com/careers") == []


def test_location_parser_recognizes_hyderabad_and_remote_india():
    assert parse_location("Hyderabad, Telangana") == "Hyderabad/Secunderabad"
    assert parse_location("Remote - India") == "Remote - India"


def test_normalize_job_rejects_missing_apply_url():
    assert normalize_job("Engineer", "Hyderabad", "", "json_ld") is None


def test_normalize_job_rejects_malformed_and_search_result_apply_urls():
    malformed = "https://careers.example.com/jobs/{'@type': 'PropertyValue'}"
    search_result = "https://www.google.com/search?q=engineer"

    assert normalize_job("Engineer", "Hyderabad", malformed, "json_ld") is None
    assert normalize_job("Engineer", "Hyderabad", search_result, "json_ld") is None


def test_dom_jobs_extracts_visible_job_link_and_nearby_location():
    class Locator:
        def inner_text(self, timeout=5000):
            return "Hyderabad careers"

    class Page:
        def locator(self, selector):
            assert selector == "body"
            return Locator()

        def eval_on_selector_all(self, selector, expression):
            assert selector == "a[href]"
            return [{
                "href": "https://example.com/jobs/1",
                "text": "Software Engineer",
                "parent": "Hyderabad/Secunderabad",
            }]

    jobs = dom_jobs(Page(), "https://example.com/careers")

    assert jobs == [{
        "title": "Software Engineer",
        "location": "Hyderabad/Secunderabad",
        "apply_url": "https://example.com/jobs/1",
        "source": "browser_dom",
        "entry_level": False,
    }]


def test_dom_jobs_rejects_navigation_links_and_page_wide_locations():
    class Page:
        def eval_on_selector_all(self, selector, expression):
            assert selector == "a[href]"
            return [
                {
                    "href": "https://example.com/careers",
                    "text": "About us",
                    "parent": "Hyderabad, India",
                },
                {
                    "href": "https://example.com/jobs/software-engineer",
                    "text": "Software Engineer",
                    "parent": "Software Engineering team",
                },
            ]

    assert dom_jobs(Page(), "https://example.com/careers") == []


def test_ats_board_links_are_discovered_only_for_supported_hosts():
    html = """
    <a href="https://jobs.ashbyhq.com/example">View jobs</a>
    <a href="https://www.google.com/search?q=jobs">Search jobs</a>
    """

    assert ats_board_urls(html, "https://example.com/careers") == [
        "https://jobs.ashbyhq.com/example"
    ]


def test_discovery_skips_google_search_urls_without_requesting_them():
    class Session:
        def get(self, *_args, **_kwargs):
            raise AssertionError("Search engine URLs must not be fetched")

    result = discover_company(
        "example",
        "https://www.google.com/search?q=example+careers",
        session=Session(),
    )

    assert result["status"] == "unknown"
    assert result["accessible"] is False
    assert result["error"] == "search_engine_url_not_official"


def test_linked_ashby_board_confirms_open_jobs():
    career_url = "https://example.com/careers"

    class Response:
        status_code = 200

        def __init__(self, url, text="", payload=None):
            self.url = url
            self.text = text
            self.payload = payload

        def json(self):
            return self.payload

    class Session:
        def __init__(self):
            self.urls = []

        def get(self, url, **_kwargs):
            self.urls.append(url)
            if url == career_url:
                return Response(
                    url,
                    '<a href="https://jobs.ashbyhq.com/example">Careers</a>',
                )
            return Response(url, payload={
                "jobPostings": [{
                    "title": "Graduate Software Engineer",
                    "location": "Hyderabad, India",
                    "jobUrl": "https://jobs.ashbyhq.com/example/job/1",
                }],
            })

    session = Session()
    result = discover_company("example", career_url, session=session)

    assert session.urls == [
        career_url,
        "https://api.ashbyhq.com/posting-api/job-board/example",
    ]
    assert result["status"] == "open"
    assert result["method"] == "ats_api"
    assert result["open_jobs"][0]["title"] == "Graduate Software Engineer"


def test_empty_complete_ats_feed_confirms_no_local_openings():
    career_url = "https://example.com/careers"

    class Response:
        status_code = 200
        url = career_url
        text = '<a href="https://jobs.ashbyhq.com/example">Careers</a>'

        def json(self):
            return {"jobPostings": []}

    class Session:
        def get(self, *_args, **_kwargs):
            return Response()

    result = discover_company("example", career_url, session=Session())

    assert result["method"] == "ats_api"
    assert result["status"] == "none"
    assert result["complete"] is True
    assert result["open_jobs"] == []


def test_full_ats_page_is_not_treated_as_complete_when_more_may_exist():
    class Response:
        status_code = 200

        def json(self):
            return {
                "results": [{
                    "title": f"Engineer {index}",
                    "location": "United States",
                    "application_url": f"https://example.com/jobs/{index}",
                } for index in range(100)],
            }

    class Session:
        def get(self, *_args, **_kwargs):
            return Response()

    jobs, complete = ats_jobs(
        "https://apply.workable.com/example/",
        session=Session(),
    )

    assert jobs == []
    assert complete is False


def test_discovery_writes_one_result_for_each_company_row(tmp_path, monkeypatch):
    companies_file = tmp_path / "companies.csv"
    with companies_file.open("w", encoding="utf-8", newline="") as handle:
        handle.write("slug,careers_url\n")
        for index in range(273):
            handle.write(f"company-{index},https://example.com/{index}\n")

    def unknown_result(slug, url):
        return {
            "careers_url": url,
            "checked_at": "2027-01-01T00:00:00Z",
            "method": "none",
            "accessible": False,
            "status": "unknown",
            "complete": False,
            "open_jobs": [],
            "error": "test",
        }

    monkeypatch.setattr("scripts.job_discovery.discover_company", unknown_result)
    document = discover_all(
        companies_file,
        tmp_path / "discovered_jobs.json",
        workers=4,
        browser_fallback=False,
    )

    assert len(document["companies"]) == 273
    assert len(json.loads(
        (tmp_path / "discovered_jobs.json").read_text(encoding="utf-8")
    )["companies"]) == 273


def test_sitemap_jobs_reads_job_url_and_json_ld():
    class Response:
        status_code = 200
        url = ""
        text = ""

    class Session:
        def get(self, url, **_kwargs):
            response = Response()
            response.url = url
            if url.endswith("/robots.txt"):
                response.text = "Sitemap: https://example.com/sitemap.xml"
            elif url.endswith("/sitemap.xml"):
                response.text = (
                    '<urlset><url><loc>https://example.com/jobs/1</loc></url></urlset>'
                )
            else:
                response.text = (
                    '<script type="application/ld+json">'
                    '{"@type":"JobPosting","title":"Engineer",'
                    '"jobLocation":{"addressLocality":"Hyderabad"},'
                    '"url":"https://example.com/jobs/1"}'
                    '</script>'
                )
            return response

    jobs = sitemap_jobs("https://example.com/careers", session=Session(), limit=5)

    assert jobs[0]["title"] == "Engineer"
    assert jobs[0]["location"] == "Hyderabad/Secunderabad"
