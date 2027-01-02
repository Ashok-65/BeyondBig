import csv
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

import app as app_module
import data_loader
from app import app
from data_loader import DATA_FILE, filter_companies, get_status, load_companies


@pytest.fixture()
def client(monkeypatch):
    app.config.update(TESTING=True)
    monkeypatch.setattr(
        app_module,
        "load_companies",
        lambda: data_loader.load_companies(include_hidden=True),
    )
    monkeypatch.setattr(app_module, "get_monitor_status", lambda: {
        "active": True,
        "source_count": 1,
        "checked_count": 1,
        "open_companies": 0,
        "open_roles": 0,
        "last_run": "2026-12-29T06:20:49.258483Z",
    })
    with app.test_client() as test_client:
        yield test_client


def test_home_route(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Find jobs for freshers in Hyderabad." in response.data
    assert b'id="theme-toggle"' in response.data
    assert b"brand-mark.svg" in response.data
    assert b"Before you apply" in response.data
    assert b"Browse company types" in response.data
    assert b"Live checks active" in response.data
    assert b'href="/companies?status=open"' in response.data
    assert b'<body data-page="home">' in response.data
    assert b'<a class="skip-link" href="#main-content">Skip to main content</a>' in response.data
    assert b'<main id="main-content" tabindex="-1">' in response.data
    assert b"BeyondBig" in response.data
    assert b'aria-current="page"' in response.data
    assert b"Go back" not in response.data
    assert b"Refresh page" not in response.data


def test_homepage_reports_all_company_scan_coverage(client, monkeypatch):
    monkeypatch.setattr(app_module, "get_monitor_status", lambda: {
        "active": True,
        "source_count": 6,
        "checked_count": 6,
        "open_companies": 0,
        "open_roles": 0,
        "last_run": "2027-01-02T07:50:00Z",
        "career_page_count": 273,
        "career_checked_count": 273,
        "career_accessible_count": 182,
        "discovery_company_count": 273,
        "discovery_checked_count": 273,
    })

    response = client.get("/")
    page_text = re.sub(r"\s+", " ", response.data.decode("utf-8"))

    assert response.status_code == 200
    assert "6 verified job feeds" in page_text
    assert "career URLs processed 273/273 (182 accessible)" in page_text
    assert "job discovery processed 273/273" in page_text


@pytest.mark.parametrize(
    ("path", "title", "description_fragment"),
    [
        ("/", "Fresher jobs in Hyderabad | BeyondBig", "Find fresher jobs and graduate roles"),
        ("/companies", "Hyderabad companies and careers | BeyondBig", "Hyderabad companies by industry"),
        ("/about", "How BeyondBig checks Hyderabad jobs | BeyondBig", "Learn how BeyondBig checks"),
        ("/companies/zenoti", "Zenoti jobs and careers | BeyondBig", "Explore Zenoti in"),
    ],
)
def test_indexable_pages_have_relevant_seo_metadata(client, path, title, description_fragment):
    response = client.get(path)

    assert response.status_code == 200
    html = response.data.decode("utf-8")
    assert f"<title>{title}</title>" in html
    assert '<meta name="google-site-verification" content="3t5JT_6L1YMkgxLRWY2ejlTFdktXj91DZ3BOUDFPqWA">' in html
    description = re.search(r'<meta name="description" content="([^"]+)">', html)
    assert description
    assert description_fragment in description.group(1)
    assert len(description.group(1)) <= 160
    assert f'<meta property="og:title" content="{title}">' in html
    assert f'<meta name="twitter:title" content="{title}">' in html
    assert f'<meta name="robots" content="index, follow">' in html
    assert f'<link rel="canonical" href="http://localhost{path}">' in html
    for name in ("og:description", "twitter:description"):
        social_description = re.search(
            rf'<meta (?:property|name)="{re.escape(name)}" content="([^"]+)">',
            html,
        )
        assert social_description
        assert social_description.group(1) == description.group(1)


def test_saved_page_is_noindex(client):
    response = client.get("/saved")

    assert response.status_code == 200
    assert b'<meta name="robots" content="noindex, nofollow">' in response.data


def test_homepage_has_valid_search_action_structured_data(client):
    response = client.get("/")
    structured_data = re.search(
        rb'<script type="application/ld\+json">\s*(.*?)\s*</script>',
        response.data,
        re.DOTALL,
    )

    assert structured_data
    data = json.loads(structured_data.group(1))
    website = next(item for item in data["@graph"] if item["@type"] == "WebSite")
    assert website["potentialAction"]["target"].endswith(
        "/companies?q={search_term_string}"
    )


def test_search_result_meta_description_is_bounded(client):
    response = client.get("/companies?q=" + "x" * 500)
    description = re.search(
        rb'<meta name="description" content="([^"]+)">',
        response.data,
    )

    assert response.status_code == 200
    assert description
    assert len(description.group(1)) <= 155


@pytest.mark.parametrize(
    ("path", "mimetype"),
    [
        ("/theme.js", "text/javascript"),
        ("/app.js", "text/javascript"),
        ("/style.css", "text/css"),
        ("/brand-mark.svg", "image/svg+xml"),
    ],
)
def test_public_assets_are_served(client, path, mimetype):
    response = client.get(path)

    assert response.status_code == 200
    assert response.mimetype == mimetype
    assert response.data


def test_vercel_python_bundle_includes_public_assets():
    config_path = Path(__file__).resolve().parents[1] / "vercel.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    python_build = next(build for build in config["builds"] if build["src"] == "app.py")

    assert python_build["config"]["includeFiles"] == "public/**"


def test_home_shows_open_roles_separately_from_fresher_jobs(client, monkeypatch):
    companies = data_loader.load_companies(include_hidden=True)
    for company in companies:
        company.update(
            hiring_status="unknown",
            jobs_current=False,
            jobs=[],
            fresher_status="unknown",
            fresher_role="",
        )
    companies[0].update(
        hiring_status="open",
        jobs_current=True,
        jobs=[{
            "title": f"Engineer {index}",
            "location": "Hyderabad/Secunderabad",
            "apply_url": f"https://example.com/jobs/{index}",
        } for index in range(30)],
    )
    monkeypatch.setattr(app_module, "load_companies", lambda: companies)
    monkeypatch.setattr(app_module, "get_monitor_status", lambda: {
        "active": True,
        "source_count": 1,
        "checked_count": 1,
        "open_companies": 1,
        "open_roles": 30,
        "last_run": "2026-12-29T19:28:50.232055Z",
    })

    response = client.get("/")

    assert response.status_code == 200
    assert b'<span class="stat-overline">OPEN JOBS</span>' in response.data
    assert b'<span class="stat-number">30</span>' in response.data
    assert b"open jobs in Hyderabad" in response.data
    assert b"No jobs for freshers are confirmed right now." in response.data
    assert b"Companies hiring freshers" in response.data
    assert b"See all 0 companies" in response.data
    assert b"See all 0 open jobs" not in response.data


def test_home_links_to_currently_hiring_company(monkeypatch):
    zenoti = next(
        company
        for company in data_loader.load_companies(include_hidden=True)
        if company["slug"] == "zenoti"
    )
    companies = [zenoti]
    zenoti.update(
        hiring_status="open",
        fresher_status="unknown",
        jobs_current=True,
        hiring_checked_at="2026-12-29T19:28:50.232055Z",
        hiring_deadline="",
        jobs=[{
            "title": "Engineer",
            "location": "Hyderabad/Secunderabad",
            "apply_url": "https://example.com/jobs/engineer",
        }, {
            "title": "Remote role",
            "location": "Remote - India",
            "apply_url": "https://example.com/jobs/remote",
        }],
    )
    monkeypatch.setattr(app_module, "load_companies", lambda: companies)
    monkeypatch.setattr(app_module, "get_monitor_status", lambda: {
        "active": True,
        "source_count": 1,
        "checked_count": 1,
        "open_companies": 1,
        "open_roles": 1,
        "last_run": "2026-12-29T06:20:49.258483Z",
    })

    with app.test_client() as test_client:
        response = test_client.get("/")

    assert response.status_code == 200
    assert b"scheduled to refresh twice daily" in response.data
    assert b'class="hero-hiring-indicator" role="status" aria-label="Companies hiring now"' in response.data
    html = response.data.decode("utf-8")
    hero_indicator = re.search(r'<div class="hero-hiring-indicator"[^>]*>(.*?)</div>', html, re.S)
    assert hero_indicator
    assert "<strong>Hiring companies (1):</strong>" in hero_indicator.group(1)
    assert "Zenoti" not in hero_indicator.group(1)
    live_check = re.search(r"<strong>Live checks active</strong>\s*<small>(.*?)</small>", html, re.S)
    assert live_check
    assert "1 company currently hiring" in live_check.group(1)
    assert "Zenoti" not in live_check.group(1)
    assert b'<a href="/companies/zenoti">Zenoti</a>' in response.data
    assert zenoti["fresher_status"] == "unknown"
    assert b"Companies hiring now" in response.data
    assert b"Hiring now" in response.data
    assert b"Engineer" in response.data
    assert b"Remote role" not in response.data
    assert b"Application deadline:</strong> Not listed in the checked feed" in response.data
    assert b"Last checked:</strong> 30 Dec 2026, 12:58 AM IST" in response.data


def test_home_does_not_call_stale_feed_results_active(monkeypatch):
    companies = data_loader.load_companies(include_hidden=True)
    zenoti = next(company for company in companies if company["slug"] == "zenoti")
    zenoti.update(
        hiring_status="open",
        jobs_current=True,
        jobs=[{"location": "Hyderabad/Secunderabad"}],
    )
    monkeypatch.setattr(app_module, "load_companies", lambda: companies)
    monkeypatch.setattr(app_module, "get_monitor_status", lambda: {
        "active": False,
        "source_count": 1,
        "checked_count": 0,
        "open_companies": 1,
        "open_roles": 1,
        "last_run": "2026-12-27T06:20:49.258483Z",
    })

    with app.test_client() as test_client:
        response = test_client.get("/")

    assert response.status_code == 200
    assert b"results may be out of date" in response.data
    assert b'href="/companies/zenoti">Zenoti: 1 open Hyderabad job</a>' not in response.data
    assert b"Hiring now" not in response.data
    assert b'<span class="stat-number">-</span>' in response.data
    assert b"count unavailable" in response.data


def test_main_navigation_is_link_based_and_after_the_page_content(client):
    response = client.get("/companies")
    assert response.status_code == 200
    assert b'href="/companies" aria-current="page"' in response.data
    assert b">Home</span>" in response.data
    assert b">Saved</span>" in response.data
    navigation_start = response.data.index(b'<nav id="primary-navigation"')
    main_start = response.data.index(b"<main")
    main_end = response.data.index(b"</main>")
    footer_start = response.data.index(b'<footer class="site-footer">')
    footer_end = response.data.index(b"</footer>")
    assert main_start < main_end < footer_start < footer_end < navigation_start


def test_companies_route(client):
    response = client.get("/companies")
    assert response.status_code == 200
    assert b"Search companies" in response.data


def test_company_cards_can_expand_and_filters_use_clear_labels(client):
    response = client.get("/companies")
    assert response.status_code == 200
    assert b"Field" in response.data
    assert b"Experience level" in response.data
    assert b"Tap a card or select More to see details." in response.data
    assert response.data.count(b'data-card-expand') == 25
    assert b'class="card-expanded-details"' in response.data


def test_company_search_results_name_the_query(client):
    response = client.get("/companies?q=AmpleLogic")
    assert response.status_code == 200
    assert b"Search results" in response.data
    assert b"for <strong class=\"search-term\">AmpleLogic</strong>" in response.data
    assert b"AmpleLogic" in response.data


def test_company_directory_table_and_page_size(client):
    response = client.get("/companies?view=table&page_size=50")
    assert response.status_code == 200
    assert response.data.count(b'class="directory-row"') == 50
    assert b"Showing <strong>1-50</strong> of <strong>273</strong>" in response.data
    assert b"page_size=50" in response.data
    assert b"company_group=" in response.data
    assert b'Area</th>' in response.data


def test_advanced_filters_are_collapsed_until_needed(client):
    default_response = client.get("/companies")
    assert b'<details class="advanced-filters">' in default_response.data
    assert b'name="company_group"' in default_response.data

    filtered_response = client.get("/companies?branch=Mechanical")
    assert b'<details class="advanced-filters">' in filtered_response.data
    assert b"1 active" in filtered_response.data


def test_company_directory_all_page_size_and_invalid_view(client):
    response = client.get("/companies?view=invalid&page_size=all")
    assert response.status_code == 200
    assert response.data.count(b'class="company-card"') == 273
    assert b"Showing <strong>1-273</strong> of <strong>273</strong>" in response.data


def test_about_route(client):
    response = client.get("/about")
    assert response.status_code == 200
    assert b"How we check companies" in response.data
    assert b"BeyondBig is not part of any company on this list" in response.data


def test_footer_contains_owner_handle_and_safe_actions(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Find companies and jobs in Hyderabad." in response.data
    assert b"Ashok" in response.data
    assert b"@Ashokk_65" in response.data
    assert b"By Ashok" in response.data
    assert b"x.com/Ashokk_65" in response.data
    assert b"Never pay to apply" in response.data
    assert b'href="/saved"' in response.data


def test_buy_me_a_coffee_link_requires_a_valid_profile_url(client, monkeypatch):
    monkeypatch.setitem(app.config, "BUY_ME_A_COFFEE_URL", "https://www.buymeacoffee.com/ashokk65")
    response = client.get("/")
    assert b"Buy me a coffee" in response.data
    assert b'href="https://www.buymeacoffee.com/ashokk65"' not in response.data

    monkeypatch.setitem(app.config, "BUY_ME_A_COFFEE_URL", "javascript:alert(1)")
    response = client.get("/")
    assert b"Payment setup required" not in response.data
    assert b"Buy me a coffee" in response.data
    assert b'href="javascript:alert(1)"' not in response.data


def test_payment_link_accepts_a_secure_https_gateway(client, monkeypatch):
    monkeypatch.setitem(app.config, "PAYMENT_LINK", "https://rzp.io/l/example")
    response = client.get("/")
    assert b"data-donation-trigger" in response.data
    assert b"Cards" not in response.data
    assert b"Net Banking" not in response.data


def test_support_button_is_visible_with_the_placeholder(client, monkeypatch):
    monkeypatch.setitem(app.config, "PAYMENT_LINK", "https://rzp.io/l/your-payment-link")
    response = client.get("/")
    assert b"data-donation-trigger" in response.data
    assert b"Payment setup required" not in response.data
    assert b"Buy me a coffee" in response.data


def test_direct_upi_id_generates_qr_and_copy_option(client, monkeypatch):
    monkeypatch.setitem(app.config, "UPI_ID", "beyongbig@axl")
    monkeypatch.setitem(app.config, "UPI_PAYEE_NAME", "BeyondBig")
    response = client.get("/")
    assert b'data-upi-uri="upi://pay?pa=beyongbig@axl&pn=BeyondBig&cu=INR"' in response.data
    assert b"Take me to UPI" not in response.data
    assert b'href="upi://pay' not in response.data
    assert b"beyongbig@axl" in response.data
    assert b'<h2 id="donation-title">Buy me a coffee</h2>' in response.data
    assert b"Scan the QR code with your UPI app. Or take a screenshot and upload it, if supported." in response.data
    assert b"Or copy the UPI ID." in response.data
    assert b"Help keep BeyondBig free for job seekers." in response.data
    assert b"I\xe2\x80\x99m buying the coffee" not in response.data
    assert b"Coffee in. Job leads out." in response.data
    assert b"Current status:" not in response.data
    assert b"Check payment details in your UPI app. Never share your UPI PIN." in response.data


def test_core_it_switch_keeps_explore_section(client):
    response = client.get("/")
    assert b'href="/?track=core#explore"' in response.data
    assert b'href="/?track=it#explore"' in response.data


def test_company_detail_and_saved_routes(client):
    response = client.get("/companies/mtar-technologies")
    assert response.status_code == 200
    assert b"MTAR Technologies" in response.data
    assert client.get("/saved").status_code == 200


def test_fresher_role_tracker_and_saved_board_markup(client):
    detail = client.get("/companies/amplelogic")
    assert detail.status_code == 200
    assert b'data-application-stage="amplelogic"' not in detail.data
    assert b"Saved in this browser only" not in detail.data

    saved = client.get("/saved")
    assert b'id="tracked-applications"' in saved.data
    assert b'id="saved-companies"' in saved.data
    assert b"data-application-feedback" in saved.data
    assert b"Find a confirmed job for freshers" in saved.data


def test_company_api_includes_fields_needed_for_saved_board(client):
    response = client.get("/api/companies")
    assert response.status_code == 200
    company = next(item for item in response.get_json() if item["slug"] == "amplelogic")
    assert company["fresher_role"] == ""
    assert company["fresher_status"] == "unknown"
    assert company["hiring_status"] in {"open", "none", "unknown"}
    assert company["hiring_source_type"] in {"manual", "discovered", "greenhouse", "lever"}
    assert company["careers_url"].startswith("https://")
    assert company["company_group_label"]


def test_refroid_and_branch_filters():
    companies = load_companies(include_hidden=True)
    refroid = next((item for item in companies if item["name"] == "Refroid"), None)
    assert refroid is not None
    assert "EEE" in refroid["branches"]
    assert [item["name"] for item in filter_companies(companies, branch="b.com") if "B.Com" in item.get("branches", "")] 


def test_unknown_address_returns_helpful_404(client):
    response = client.get("/this-address-does-not-exist")
    assert response.status_code == 404
    assert b"Page not found" in response.data


def test_filter_by_track():
    companies = [
        {"name": "Core Co", "track": "core", "company_type": "Product", "area": "Hyderabad", "fresher_status": "unknown", "experienced_status": "unknown"},
        {"name": "IT Co", "track": "it", "company_type": "Service", "area": "Hyderabad", "fresher_status": "unknown", "experienced_status": "unknown"},
    ]
    assert [item["name"] for item in filter_companies(companies, track="core")] == ["Core Co"]
    assert [item["name"] for item in filter_companies(companies, track="it")] == ["IT Co"]


def test_search_and_filter_by_company_profile():
    companies = load_companies(include_hidden=True)
    startups = filter_companies(companies, q="startup")
    mncs = filter_companies(companies, company_group="mnc")
    established = filter_companies(companies, q="established")

    assert startups
    assert all(company["company_group"] == "startup" for company in startups)
    assert mncs
    assert all(company["company_group"] == "mnc" for company in mncs)
    assert established
    assert all(company["company_group"] == "established" for company in established)


def test_company_profile_filter_route_and_location_icons(client):
    response = client.get("/companies?company_group=startup")
    assert response.status_code == 200
    assert b"Startup" in response.data
    assert b'class="location-icon"' in response.data

    detail = client.get("/companies/skyroot-aerospace")
    assert b"detail-location" in detail.data
    assert b"Startup" in detail.data


def test_fresher_core_word_filter():
    companies = [
        {"name": "Mechanical Co", "track": "core", "company_type": "Manufacturing", "area": "Hyderabad", "fresher_status": "open", "experienced_status": "unknown", "checked_on": "2026-12-27"},
        {"name": "Software Co", "track": "it", "company_type": "Product", "area": "Hyderabad", "fresher_status": "open", "experienced_status": "unknown", "checked_on": "2026-12-27"},
    ]
    assert [item["name"] for item in filter_companies(companies, q="fresher core")] == ["Mechanical Co"]


def test_search_handles_case_spaces_partial_words_and_keyword_filters():
    companies = [
        {
            "name": "Skyroot Aerospace",
            "track": "core",
            "company_type": "Manufacturing",
            "company_category": "Startup / Deep Tech",
            "company_group": "startup",
            "area": "Hitech City",
            "city": "Hyderabad",
            "fresher_status": "open",
            "experienced_status": "unknown",
            "checked_on": date.today().isoformat(),
            "source_type": "manual",
        },
        {
            "name": "Technology Services",
            "track": "it",
            "company_type": "IT",
            "company_category": "MNC / IT",
            "company_group": "mnc",
            "area": "Gachibowli",
            "city": "Hyderabad",
            "fresher_status": "unknown",
            "experienced_status": "unknown",
            "checked_on": "",
            "source_type": "manual",
        },
    ]
    assert [item["name"] for item in filter_companies(companies, q="  SKYROOT   ")] == ["Skyroot Aerospace"]
    assert [item["name"] for item in filter_companies(companies, q="skyro")] == ["Skyroot Aerospace"]
    assert [item["name"] for item in filter_companies(companies, q="fresher core")] == ["Skyroot Aerospace"]
    assert [item["name"] for item in filter_companies(companies, q="it")] == ["Technology Services"]
    assert [item["name"] for item in filter_companies(companies, q="core hitech")] == ["Skyroot Aerospace"]
    assert filter_companies(companies, q="!@#$") == []
    assert filter_companies(companies, q="x" * 2048) == []


def test_combined_filters_apply_together():
    companies = load_companies(include_hidden=True)
    candidate = next(item for item in companies if item["track"] == "core")
    results = filter_companies(
        companies,
        track="core",
        area=candidate["area"] or candidate["city"],
        category=candidate["company_category"],
        company_group=candidate["company_group"],
    )
    assert candidate["slug"] in {item["slug"] for item in results}


def test_status_expires_after_two_days():
    today = date(2026, 12, 27)
    recent = {"fresher_status": "open", "checked_on": "2026-12-25"}
    stale = {"fresher_status": "open", "checked_on": "2026-12-24"}
    assert get_status(recent, "fresher", today=today) == "open"
    assert get_status(stale, "fresher", today=today) == "unknown"


def test_date_only_status_uses_hyderabad_date_after_utc_midnight():
    now = datetime(2026, 12, 29, 20, 0, tzinfo=timezone.utc)
    company = {
        "fresher_status": "open",
        "checked_on": "2026-12-30",
        "source_type": "manual",
    }
    assert get_status(company, "fresher", today=now) == "open"


def test_fresher_status_expires_after_application_deadline():
    role = {
        "fresher_status": "open",
        "checked_on": "2026-12-29",
        "fresher_deadline": "2026-12-29",
    }

    assert get_status(role, "fresher", today=date(2026, 12, 29)) == "open"
    assert get_status(role, "fresher", today=date(2026, 12, 30)) == "unknown"


def test_directory_entries_have_source_and_conservative_hiring_status():
    assert len(load_companies()) == 273
    companies = load_companies(include_hidden=True)
    assert len(companies) == 273
    assert all(company["careers_url"].startswith("https://") for company in companies)
    assert all(company["evidence_url"].startswith("https://") for company in companies)
    assert all(company["checked_on"] in {"2026-12-27", "2026-12-28", "2026-12-29", "2026-12-31", ""} for company in companies)
    assert all(
        not company["fresher_role"] or company["fresher_evidence_url"].startswith("https://")
        for company in companies
    )
    assert all(company["experienced_status"] == "unknown" for company in companies)
    assert all(company["fresher_status"] == "unknown" for company in companies)
    assert all(company["visible"] == "yes" for company in companies)
    assert all(company["verified"] == "false" for company in companies)


def test_verified_fresher_roles_have_current_official_and_eligibility_sources(client):
    companies = {company["name"]: company for company in load_companies(include_hidden=True)}
    role_companies = {name: company for name, company in companies.items() if company["fresher_role"]}
    assert not any(company["fresher_status"] == "open" for company in role_companies.values())

    with DATA_FILE.open("r", encoding="utf-8-sig", newline="") as handle:
        raw_companies = {row["name"]: row for row in csv.DictReader(handle)}

    assert all(row["fresher_status"] == "unknown" for row in raw_companies.values())

    detail = client.get("/companies/amplelogic")
    assert detail.status_code == 200
    assert b"Applied AI/LLM Engineer" not in detail.data


def test_new_company_entries_are_source_linked_and_unconfirmed():
    directory = load_companies(include_hidden=True)
    companies = {company["name"]: company for company in directory}
    expected_groups = {
        "Access Healthcare": "established",
        "o9 Solutions": "mnc",
        "Synopsys": "mnc",
        "Medtronic": "mnc",
    }

    for name, group in expected_groups.items():
        company = companies[name]
        assert company["company_group"] == group
        assert company["careers_url"].startswith("https://")
        assert company["evidence_url"].startswith("https://")
        assert company["fresher_status"] == "unknown"
        assert company["experienced_status"] == "unknown"
        assert company["checked_on"] == ""
        assert name in {item["name"] for item in filter_companies(directory, company_group=group)}
        if company["track"] == "both":
            assert name in {item["name"] for item in filter_companies(directory, track="core")}
            assert name in {item["name"] for item in filter_companies(directory, track="it")}


def test_hiring_status_api_and_expiry(client):
    response = client.get("/api/hiring-status/refroid")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["freshers"] == "unknown"
    assert payload["experienced"] == "unknown"


def test_candidate_directory_is_public_without_claiming_verified_hiring():
    with app.test_client() as public_client:
        response = public_client.get("/api/companies")
        assert response.status_code == 200
        payload = response.get_json()
        assert len(payload) == 273
        amplelogic = next(item for item in payload if item["slug"] == "amplelogic")
        assert amplelogic["hiring_status"] in {"open", "none", "unknown"}
        assert amplelogic["fresher_status"] == "unknown"
        assert b"Being on this list does not mean a company is hiring." in public_client.get("/").data
        assert b"273" in public_client.get("/").data


def test_candidate_company_detail_is_public_with_unconfirmed_status():
    with app.test_client() as public_client:
        response = public_client.get("/companies/amplelogic")
        assert response.status_code == 200
        assert b"Not confirmed" in response.data


def test_only_visible_rows_load_and_manual_csv_status_wins(tmp_path, monkeypatch):
    data_path = tmp_path / "companies.csv"
    fields = [
        "name", "slug", "track", "company_type", "company_category",
        "visible", "fresher_status", "experienced_status", "checked_on",
        "careers_url",
    ]
    today = date.today().isoformat()
    rows = [
        ["Hidden", "hidden", "core", "test", "Private / Manufacturing", "no", "open", "unknown", today, "https://example.com"],
        ["Not confirmed", "not-confirmed", "core", "test", "Private / Manufacturing", "yes", "unknown", "unknown", "", "https://example.com"],
        ["Manual status", "manual-status", "core", "test", "Private / Manufacturing", "yes", "none", "unknown", today, "https://example.com"],
    ]
    with data_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        writer.writerows(rows)
    jobs_path = tmp_path / "jobs.json"
    jobs_path.write_text(
        json.dumps({"companies": {"manual-status": {"status": "open", "jobs": []}}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(data_loader, "DATA_FILE", data_path)
    monkeypatch.setattr(data_loader, "JOBS_FILE", jobs_path)

    companies = data_loader.load_companies()
    assert [item["slug"] for item in companies] == ["not-confirmed", "manual-status"]
    assert companies[0]["fresher_status"] == "unknown"
    assert companies[0]["hiring_status"] == "unknown"
    assert companies[1]["source_type"] == "manual"
    assert companies[1]["fresher_status"] == "none"
    assert companies[1]["jobs"] == []
    assert companies[1]["jobs_current"] is False


def test_discovery_only_publishes_trusted_jobs_and_complete_empty_ats_results(
    tmp_path,
    monkeypatch,
):
    checked_at = datetime.now(timezone.utc).isoformat()
    companies_path = tmp_path / "companies.csv"
    with companies_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "name", "slug", "track", "company_type", "visible",
            "fresher_status", "experienced_status", "careers_url",
        ])
        writer.writeheader()
        for slug in (
            "false-positive",
            "verified",
            "complete-empty",
            "incomplete-empty",
            "search-source",
            "malformed-link",
        ):
            writer.writerow({
                "name": slug,
                "slug": slug,
                "track": "it",
                "company_type": "software",
                "visible": "yes",
                "fresher_status": "unknown",
                "experienced_status": "unknown",
                "careers_url": (
                    "https://www.google.com/search?q=example+careers"
                    if slug == "search-source"
                    else "https://example.com/careers"
                ),
            })

    jobs_path = tmp_path / "jobs.json"
    jobs_path.write_text(json.dumps({"companies": {}}), encoding="utf-8")
    discovered_path = tmp_path / "discovered_jobs.json"
    discovered_path.write_text(json.dumps({
        "companies": {
            "false-positive": {
                "checked_at": checked_at,
                "method": "browser",
                "status": "open",
                "open_jobs": [{
                    "title": "ABOUT US",
                    "location": "Hyderabad/Secunderabad",
                    "apply_url": "https://example.com/careers",
                    "source": "browser_dom",
                }],
            },
            "verified": {
                "checked_at": checked_at,
                "method": "json_ld",
                "status": "open",
                "careers_url": "https://example.com/careers",
                "open_jobs": [{
                    "title": "Software Engineer",
                    "location": "Hyderabad/Secunderabad",
                    "apply_url": "https://example.com/jobs/1",
                    "source": "json_ld",
                }],
            },
            "search-source": {
                "checked_at": checked_at,
                "method": "json_ld",
                "status": "open",
                "careers_url": "https://www.google.com/search?q=example+careers",
                "open_jobs": [{
                    "title": "Software Engineer",
                    "location": "Hyderabad/Secunderabad",
                    "apply_url": "https://example.com/jobs/search-source",
                    "source": "json_ld",
                }],
            },
            "malformed-link": {
                "checked_at": checked_at,
                "method": "json_ld",
                "status": "open",
                "careers_url": "https://example.com/careers",
                "open_jobs": [{
                    "title": "Software Engineer",
                    "location": "Hyderabad/Secunderabad",
                    "apply_url": (
                        "https://careers.example.com/postings/"
                        "{'@type': 'PropertyValue'}"
                    ),
                    "source": "json_ld",
                }],
            },
            "complete-empty": {
                "checked_at": checked_at,
                "method": "ats_api",
                "status": "none",
                "complete": True,
                "open_jobs": [],
            },
            "incomplete-empty": {
                "checked_at": checked_at,
                "method": "ats_api",
                "status": "none",
                "complete": False,
                "open_jobs": [],
            },
        },
    }), encoding="utf-8")
    monkeypatch.setattr(data_loader, "DATA_FILE", companies_path)
    monkeypatch.setattr(data_loader, "JOBS_FILE", jobs_path)
    monkeypatch.setattr(data_loader, "DISCOVERED_FILE", discovered_path)

    companies = {
        company["slug"]: company
        for company in data_loader.load_companies()
    }

    assert companies["false-positive"]["hiring_status"] == "unknown"
    assert companies["false-positive"]["jobs"] == []
    assert companies["verified"]["hiring_status"] == "open"
    assert companies["verified"]["jobs"][0]["title"] == "Software Engineer"
    assert companies["search-source"]["hiring_status"] == "unknown"
    assert companies["malformed-link"]["hiring_status"] == "unknown"
    assert companies["complete-empty"]["hiring_status"] == "none"
    assert companies["incomplete-empty"]["hiring_status"] == "unknown"


def test_fresh_automatic_feed_updates_company_hiring_status(tmp_path, monkeypatch):
    data_path = tmp_path / "companies.csv"
    fields = [
        "name", "slug", "track", "company_type", "company_category",
        "visible", "fresher_status", "experienced_status", "checked_on",
        "careers_url",
    ]
    with data_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        writer.writerow([
            "Example", "example", "core", "manufacturing", "Private / Manufacturing",
            "yes", "unknown", "unknown", "", "https://example.com/careers",
        ])
    checked_at = datetime.now(timezone.utc).isoformat()
    jobs_path = tmp_path / "jobs.json"
    jobs_path.write_text(json.dumps({
        "last_run": checked_at,
        "companies": {
            "example": {
                "source_type": "greenhouse",
                "status": "open",
                "checked_at": checked_at,
                "deadline": "2027-01-15",
                "jobs": [{
                    "title": "Engineer",
                    "location": "Hyderabad/Secunderabad",
                    "apply_url": "https://example.com/job/1",
                    "source": "greenhouse",
                    "entry_level": False,
                    "first_seen": checked_at,
                    "last_seen": checked_at,
                }],
            },
        },
    }), encoding="utf-8")
    monkeypatch.setattr(data_loader, "DATA_FILE", data_path)
    monkeypatch.setattr(data_loader, "JOBS_FILE", jobs_path)

    company = data_loader.load_companies()[0]
    assert company["hiring_status"] == "open"
    assert company["hiring_source_type"] == "greenhouse"
    assert company["fresher_status"] == "unknown"
    assert company["jobs_current"] is True
    assert company["hiring_deadline"] == "2027-01-15"
    assert company["jobs"][0]["title"] == "Engineer"

    with app.test_client() as test_client:
        detail = test_client.get("/companies/example")
        api = test_client.get("/api/companies")
    assert detail.status_code == 200
    assert b"Jobs in Hyderabad" in detail.data
    assert b"Application deadline: 2027-01-15" in detail.data
    assert b"Engineer" in detail.data
    assert api.status_code == 200
    api_company = api.get_json()[0]
    assert api_company["hiring_status"] == "open"
    assert api_company["hiring_deadline"] == "2027-01-15"
    assert api_company["jobs"][0]["title"] == "Engineer"


def test_stale_automatic_feed_does_not_publish_open_status_or_jobs(tmp_path, monkeypatch):
    data_path = tmp_path / "companies.csv"
    with data_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "name", "slug", "track", "company_type", "visible",
            "fresher_status", "experienced_status", "careers_url",
        ])
        writer.writeheader()
        writer.writerow({
            "name": "Example",
            "slug": "example",
            "track": "core",
            "company_type": "manufacturing",
            "visible": "yes",
            "fresher_status": "unknown",
            "experienced_status": "unknown",
            "careers_url": "https://example.com/careers",
        })
    old_check = (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat()
    jobs_path = tmp_path / "jobs.json"
    jobs_path.write_text(json.dumps({
        "last_run": old_check,
        "companies": {
            "example": {
                "source_type": "greenhouse",
                "status": "open",
                "checked_at": old_check,
                "jobs": [{
                    "title": "Engineer",
                    "location": "Hyderabad/Secunderabad",
                    "apply_url": "https://example.com/job/1",
                    "source": "greenhouse",
                    "entry_level": False,
                    "first_seen": old_check,
                    "last_seen": old_check,
                }],
            },
        },
    }), encoding="utf-8")
    monkeypatch.setattr(data_loader, "DATA_FILE", data_path)
    monkeypatch.setattr(data_loader, "JOBS_FILE", jobs_path)

    company = data_loader.load_companies()[0]
    assert company["hiring_status"] == "unknown"
    assert company["jobs_current"] is False
    assert company["jobs"] == []


def test_security_headers_and_absolute_sitemap_reference(client):
    response = client.get("/")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    csp = response.headers["Content-Security-Policy"]
    assert "script-src 'self' https://cdn.jsdelivr.net" in csp
    assert "'unsafe-inline'" not in csp
    assert b"theme.js?v=1" in response.data
    assert b"/_vercel/insights/script.js" in response.data
    assert b"/_vercel/speed-insights/script.js" in response.data
    robots = client.get("/robots.txt")
    assert b"Sitemap: http://localhost/sitemap.xml" in robots.data


def test_sitemap_excludes_noindex_saved_page(client):
    response = client.get("/sitemap.xml")

    assert response.status_code == 200
    assert b"http://localhost/saved" not in response.data
    assert b"http://localhost/companies" in response.data


def test_problem_reporting_is_not_claimed_as_delivered(client):
    detail = client.get("/companies/amplelogic")
    assert b"Reports are not available yet" in detail.data
    assert b"mailto:" not in detail.data


def write_health_coverage(data_dir, slugs, checked_at):
    with (data_dir / "companies.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["slug", "careers_url"])
        writer.writeheader()
        for slug in slugs:
            writer.writerow({
                "slug": slug,
                "careers_url": f"https://example.com/{slug}/careers",
            })
    for filename in ("careers_checks.json", "discovered_jobs.json"):
        (data_dir / filename).write_text(json.dumps({
            "last_run": checked_at.isoformat(),
            "companies": {
                slug: {
                    "checked_at": checked_at.isoformat(),
                    "accessible": True,
                    "open_jobs": [],
                }
                for slug in slugs
            },
        }), encoding="utf-8")


@pytest.mark.parametrize(
    "age,status",
    [(timedelta(hours=35), 200), (timedelta(hours=37), 503)],
)
def test_health_endpoint_expires_last_run_at_36_hours(tmp_path, monkeypatch, age, status):
    data = tmp_path / "data"
    data.mkdir()
    last_run = datetime.now(timezone.utc) - age
    write_health_coverage(data, ["example"], last_run)
    (data / "sources.json").write_text(json.dumps({
        "example": {
            "source_type": "greenhouse",
            "token": "verified",
            "verified_from_url": "https://example.com/careers",
        },
    }), encoding="utf-8")
    (data / "jobs.json").write_text(json.dumps({
        "last_run": last_run.isoformat(),
        "companies": {
            "example": {
                "source_type": "greenhouse",
                "status": "none",
                "checked_at": last_run.isoformat(),
                "jobs": [],
            },
        },
    }), encoding="utf-8")
    monkeypatch.setattr(app, "root_path", str(tmp_path))
    with app.test_client() as test_client:
        response = test_client.get("/health")
    assert response.status_code == status
    if status == 200:
        assert response.get_json()["career_pages_checked"] == 1
        assert response.get_json()["job_discovery_checked"] == 1


def test_health_requires_a_recent_check_for_every_configured_feed(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    recent = datetime.now(timezone.utc)
    stale = recent - timedelta(hours=37)
    write_health_coverage(data, ["example"], recent)
    (data / "sources.json").write_text(json.dumps({
        "example": {
            "source_type": "greenhouse",
            "token": "verified",
            "verified_from_url": "https://example.com/careers",
        },
    }), encoding="utf-8")
    (data / "jobs.json").write_text(json.dumps({
        "last_run": recent.isoformat(),
        "companies": {
            "example": {
                "source_type": "greenhouse",
                "status": "none",
                "checked_at": stale.isoformat(),
                "jobs": [],
            },
        },
    }), encoding="utf-8")
    monkeypatch.setattr(app, "root_path", str(tmp_path))

    with app.test_client() as test_client:
        response = test_client.get("/health")
    assert response.status_code == 503
    assert response.get_json()["status"] == "stale"


def test_health_is_not_ok_when_no_automatic_feed_is_configured(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    (data / "jobs.json").write_text(json.dumps({
        "last_run": datetime.now(timezone.utc).isoformat(),
        "companies": {},
    }), encoding="utf-8")
    monkeypatch.setattr(app, "root_path", str(tmp_path))

    with app.test_client() as test_client:
        response = test_client.get("/health")
    assert response.status_code == 503
    assert response.get_json()["status"] == "not_configured"


def test_health_requires_recent_checks_for_every_careers_url(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    recent = datetime.now(timezone.utc)
    write_health_coverage(data, ["one", "two"], recent)
    discovery = json.loads((data / "discovered_jobs.json").read_text(encoding="utf-8"))
    discovery["companies"].pop("two")
    (data / "discovered_jobs.json").write_text(json.dumps(discovery), encoding="utf-8")
    (data / "sources.json").write_text(json.dumps({
        "example": {
            "source_type": "greenhouse",
            "token": "verified",
            "verified_from_url": "https://example.com/careers",
        },
    }), encoding="utf-8")
    (data / "jobs.json").write_text(json.dumps({
        "last_run": recent.isoformat(),
        "companies": {
            "example": {
                "source_type": "greenhouse",
                "status": "none",
                "checked_at": recent.isoformat(),
                "jobs": [],
            },
        },
    }), encoding="utf-8")
    monkeypatch.setattr(app, "root_path", str(tmp_path))

    with app.test_client() as test_client:
        response = test_client.get("/health")

    assert response.status_code == 503
    assert response.get_json()["status"] == "stale"
