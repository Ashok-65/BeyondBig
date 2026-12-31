from scripts.job_discovery import jsonld_jobs, normalize_job, parse_location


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
