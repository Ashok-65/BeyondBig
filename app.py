from flask import Flask, render_template, request, jsonify
import math
import os
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from data_loader import (
    COMPANY_GROUP_LABELS,
    filter_companies,
    get_company_count,
    get_filter_options,
    get_monitor_status,
    load_companies,
)


app = Flask(__name__, static_folder="public", static_url_path="")
app.config["BUY_ME_A_COFFEE_URL"] = os.environ.get("BUY_ME_A_COFFEE_URL", "")
DEFAULT_PAYMENT_LINK = "https://rzp.io/l/your-payment-link"
app.config["PAYMENT_LINK"] = os.environ.get(
    "PAYMENT_LINK",
    DEFAULT_PAYMENT_LINK,
)
app.config["UPI_ID"] = os.environ.get("UPI_ID", "beyongbig@axl")
app.config["UPI_PAYEE_NAME"] = os.environ.get("UPI_PAYEE_NAME", "BeyondBig")


@app.context_processor
def support_links():
    payment_url = str(app.config.get("PAYMENT_LINK", "")).strip()
    parsed = urlsplit(payment_url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        payment_url = ""

    buy_me_a_coffee_url = str(app.config.get("BUY_ME_A_COFFEE_URL", "")).strip()
    parsed = urlsplit(buy_me_a_coffee_url)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {"buymeacoffee.com", "www.buymeacoffee.com"}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not parsed.path.strip("/")
        or "/" in parsed.path.strip("/")
    ):
        buy_me_a_coffee_url = ""

    payment_link = payment_url or buy_me_a_coffee_url
    if payment_url == DEFAULT_PAYMENT_LINK and buy_me_a_coffee_url:
        payment_link = buy_me_a_coffee_url
    upi_id = str(app.config.get("UPI_ID", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]+@[A-Za-z0-9.-]+", upi_id):
        upi_id = ""
    upi_payee_name = str(app.config.get("UPI_PAYEE_NAME", "Ashok")).strip() or "Ashok"
    return {
        "buy_me_a_coffee_url": buy_me_a_coffee_url,
        "payment_link": payment_link,
        "directory_count": get_company_count(load_companies()),
        "upi_id": upi_id,
        "upi_payee_name": upi_payee_name,
    }


@app.context_processor
def seo_metadata():
    path = request.path or "/"
    canonical_url = request.url_root.rstrip("/") + path
    seo_robots = "noindex, nofollow" if path == "/saved" else "index, follow"
    return {
        "canonical_url": canonical_url,
        "seo_robots": seo_robots,
    }


@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' https://cdn.jsdelivr.net; "
        "style-src 'self'; img-src 'self' data:; connect-src 'self'; "
        "font-src 'self' data:; object-src 'none'; base-uri 'self'; "
        "form-action 'self'; frame-ancestors 'none'"
    )
    return response


@app.template_filter("ist")
def format_ist(value):
    if not value:
        return "Not checked"
    text = str(value).strip()
    if len(text) == 10:
        try:
            parsed = datetime.strptime(text, "%Y-%m-%d")
        except ValueError:
            return "Not checked"
        return f"{parsed.strftime('%d %b %Y')} (time not recorded; IST)"
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return "Not checked (timezone not recorded)"
        return parsed.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %I:%M %p IST")
    except (TypeError, ValueError):
        return "Not checked"


@app.route("/")
def home():
    companies = load_companies()
    track = request.args.get("track", "core").strip().lower()
    if track not in {"core", "it"}:
        track = "core"
    featured = filter_companies(companies, track=track)
    featured.sort(key=lambda item: (item["hiring_status"] != "open", item["name"].lower()))
    featured_companies = featured[:6]
    freshers_roles = [
        item for item in companies
        if item.get("fresher_status") == "open" and item.get("fresher_role")
    ]
    freshers_roles.sort(key=lambda item: (
        not bool(item.get("fresher_deadline")),
        item.get("fresher_deadline") or "9999-12-31",
        item["name"].lower(),
    ))
    monitor_status = get_monitor_status()
    active_hiring_companies = []
    if monitor_status["active"]:
        for company in companies:
            if not company.get("jobs_current") or company.get("hiring_status") != "open":
                continue
            local_jobs = [
                job for job in company.get("jobs", [])
                if isinstance(job, dict) and job.get("location") == "Hyderabad/Secunderabad"
            ]
            if local_jobs:
                active_hiring_companies.append({
                    **company,
                    "jobs": local_jobs,
                    "live_open_roles": len(local_jobs),
                })
        active_hiring_companies.sort(key=lambda item: item["name"].lower())
    monitor_status = {
        **monitor_status,
        "open_companies": len(active_hiring_companies),
        "open_roles": sum(
            company["live_open_roles"] for company in active_hiring_companies
        ),
    }
    options = get_filter_options(companies)
    profile_groups = [
        {
            "value": group,
            "label": label,
            "count": sum(1 for item in companies if item["company_group"] == group),
        }
        for group, label in COMPANY_GROUP_LABELS.items()
        if group != "other"
    ]
    return render_template(
        "home.html",
        track=track,
        companies=featured_companies,
        company_count=len(featured),
        featured_count=len(featured_companies),
        total_company_count=get_company_count(companies),
        freshers_roles=freshers_roles[:6],
        fresher_open_count=len(freshers_roles),
        fresher_company_count=len({item["slug"] for item in freshers_roles}),
        monitor_status=monitor_status,
        active_hiring_companies=active_hiring_companies,
        options=options,
        profile_groups=profile_groups,
    )


@app.route("/companies")
def companies():
    companies = load_companies()
    filters = {
        "track": request.args.get("track", "").strip().lower(),
        "company_type": request.args.get("type", "").strip(),
        "area": request.args.get("area", "").strip(),
        "hiring_status": request.args.get("status", "").strip().lower(),
        "hires": request.args.get("hires", "").strip().lower(),
        "branch": request.args.get("branch", "").strip(),
        "category": request.args.get("category", "").strip(),
        "company_group": request.args.get("company_group", "").strip().lower(),
        "q": request.args.get("q", "").strip(),
        "sort": request.args.get("sort", "open").strip().lower(),
    }
    page_size = request.args.get("page_size", "25").strip().lower()
    if page_size not in {"25", "50", "100", "all"}:
        page_size = "25"
    view_mode = request.args.get("view", "cards").strip().lower()
    if view_mode not in {"cards", "table"}:
        view_mode = "cards"

    results = filter_companies(companies, **filters)
    if filters["sort"] == "name":
        results.sort(key=lambda item: item["name"].lower())
    elif filters["sort"] == "checked":
        results.sort(
            key=lambda item: item.get("hiring_checked_at") or item.get("checked_at") or item.get("checked_on") or "",
            reverse=True,
        )
    else:
        results.sort(key=lambda item: item["name"].lower())
        results.sort(key=lambda item: item.get("opened_on") or "", reverse=True)
        results.sort(key=lambda item: (
            0 if item.get("hiring_status") == "open"
            else 1 if item.get("hiring_status") == "none"
            else 2
        ))
    try:
        page = max(1, int(request.args.get("page", 1) or 1))
    except (TypeError, ValueError):
        page = 1
    per_page = max(1, len(results)) if page_size == "all" else int(page_size)
    total_pages = max(1, math.ceil(len(results) / per_page))
    page = min(page, total_pages)
    start = (page - 1) * per_page
    return render_template(
        "companies.html",
        companies=results[start:start + per_page],
        filters=filters,
        options=get_filter_options(companies),
        company_count=get_company_count(companies),
        total_results=len(results),
        page=page,
        total_pages=total_pages,
        page_size=page_size,
        view_mode=view_mode,
        page_start=start + 1 if results else 0,
        page_end=min(start + per_page, len(results)),
    )


@app.route("/companies/<slug>")
def company_detail(slug):
    companies = load_companies()
    company = next((item for item in companies if item["slug"] == slug), None)
    if company is None:
        return render_template("404.html"), 404
    similar = [
        item for item in companies
        if item["slug"] != slug
        and (item["track"] == company["track"] or item["area"] == company["area"])
    ][:3]
    return render_template("company.html", company=company, similar=similar)


@app.route("/saved")
def saved():
    return render_template("saved.html")


@app.route("/about")
def about():
    return render_template("about.html", published_count=get_company_count(load_companies()))


@app.route("/health")
def health():
    jobs_file = Path(app.root_path) / "data" / "jobs.json"
    try:
        monitor = get_monitor_status(jobs_file=jobs_file)
    except (OSError, RuntimeError, TypeError, ValueError) as error:
        app.logger.error("Health check could not validate live hiring monitoring: %s", error)
        return jsonify({"status": "invalid_data"}), 503
    if monitor["active"]:
        return jsonify({
            "status": "ok",
            "last_run": monitor["last_run"],
            "monitored_companies": monitor["source_count"],
            "checked_companies": monitor["checked_count"],
            "career_pages_checked": monitor["career_checked_count"],
            "career_pages_total": monitor["career_page_count"],
            "career_pages_accessible": monitor["career_accessible_count"],
            "job_discovery_checked": monitor["discovery_checked_count"],
            "job_discovery_total": monitor["discovery_company_count"],
            "open_companies": monitor["open_companies"],
            "open_roles": monitor["open_roles"],
        }), 200
    status = "not_configured" if monitor["source_count"] == 0 else "stale"
    return jsonify({"status": status, "last_run": monitor["last_run"]}), 503


@app.route("/api/companies")
def companies_api():
    companies = load_companies()
    return jsonify([
        {
            "name": item["name"],
            "slug": item["slug"],
            "track": item["track"],
            "area": item.get("area") or item.get("city") or "",
            "company_type": item.get("company_type") or "",
            "company_category": item.get("company_category") or "",
            "company_group": item.get("company_group") or "other",
            "company_group_label": item.get("company_group_label") or "Other",
            "hires": item.get("hires") or "unknown",
            "branches": item.get("branches") or "",
            "careers_url": item.get("careers_url") or "",
            "fresher_role": item.get("fresher_role") or "" if item.get("fresher_status") == "open" else "",
            "fresher_status": item.get("fresher_status") or "unknown",
            "fresher_deadline": item.get("fresher_deadline") or "" if item.get("fresher_status") == "open" else "",
            "hiring_status": item.get("hiring_status") or "unknown",
            "hiring_source_type": item.get("hiring_source_type") or "manual",
            "checked_at": item.get("hiring_checked_at") or item.get("checked_at") or item.get("checked_on") or "",
            "hiring_deadline": item.get("hiring_deadline") or "" if item.get("jobs_current") else "",
            "jobs": item.get("jobs", []) if item.get("jobs_current") else [],
        }
        for item in companies
    ])


@app.route("/robots.txt")
def robots():
    sitemap_url = request.url_root.rstrip("/") + "/sitemap.xml"
    return (
        f"User-agent: *\nAllow: /\nSitemap: {sitemap_url}\n",
        200,
        {"Content-Type": "text/plain; charset=utf-8"},
    )


@app.route("/sitemap.xml")
def sitemap():
    from flask import Response
    from data_loader import load_companies
    from xml.sax.saxutils import escape

    base_url = request.url_root.rstrip("/")
    urls = [base_url + "/", base_url + "/companies", base_url + "/about"]
    urls.extend(base_url + "/companies/" + item["slug"] for item in load_companies())
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n'
    xml += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    xml += "".join(f"<url><loc>{escape(url)}</loc></url>\n" for url in urls)
    xml += "</urlset>\n"
    return Response(xml, mimetype="application/xml")


@app.route("/api/hiring-status/<slug>")
def hiring_status_api(slug):
    from data_loader import get_status
    company = next((item for item in load_companies() if item["slug"] == slug), None)
    if company is None:
        return jsonify({"error": "Company not found"}), 404
    return jsonify({
        "slug": slug,
        "hiring": get_status(company, "hiring"),
        "freshers": get_status(company, "fresher"),
        "experienced": get_status(company, "experienced"),
        "checked_at": company.get("hiring_checked_at") or company.get("checked_at") or company.get("checked_on") or None,
        "source_type": company.get("hiring_source_type") or "manual",
    })


@app.errorhandler(404)
def not_found(error):
    return render_template("404.html"), 404


@app.errorhandler(500)
def server_error(error):
    return render_template("500.html"), 500
