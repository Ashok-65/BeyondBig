from scripts.job_discovery import dom_jobs, jsonld_jobs, normalize_job, parse_location, sitemap_jobs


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


def test_location_parser_recognizes_hyderabad_and_remote_india():
    assert parse_location("Hyderabad, Telangana") == "Hyderabad/Secunderabad"
    assert parse_location("Remote - India") == "Remote - India"


def test_normalize_job_rejects_missing_apply_url():
    assert normalize_job("Engineer", "Hyderabad", "", "json_ld") is None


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
