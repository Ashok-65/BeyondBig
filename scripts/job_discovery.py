import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout

try:
    from scripts.jobs_update import greenhouse_jobs, lever_jobs
except ModuleNotFoundError:
    from jobs_update import greenhouse_jobs, lever_jobs


USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
JOB_LINK_RE = re.compile(r"(?:job|career|opening|vacancy|position|apply)", re.I)
HYDERABAD_RE = re.compile(r"\b(?:hyderabad|secunderabad)\b", re.I)
JOB_TITLE_RE = re.compile(
    r"\b(?:engineer|developer|analyst|manager|consultant|architect|specialist|"
    r"associate|executive|officer|scientist|designer|lead|intern|trainee|graduate|"
    r"administrator|coordinator|technician|accountant|sales|marketing|recruiter|"
    r"support|finance|legal|content|writer|editor|research|faculty|professor|"
    r"software|data|product|project|program|operations|hr|human resources|qa|test)\b",
    re.I,
)
GENERIC_LINK_TEXT = {
    "apply", "apply now", "careers", "jobs", "openings", "current openings",
    "vacancies", "view all", "see all", "search jobs", "explore jobs",
}


def location_text(value):
    if isinstance(value, dict):
        parts = [
            value.get("addressLocality"),
            value.get("addressRegion"),
            value.get("addressCountry"),
            value.get("name"),
        ]
        return ", ".join(str(part) for part in parts if part)
    if isinstance(value, list):
        return ", ".join(location_text(item) for item in value)
    return str(value or "")


def parse_location(value):
    text = location_text(value)
    if HYDERABAD_RE.search(text):
        return "Hyderabad/Secunderabad"
    if re.search(r"\bremote\b.*\bindia\b|\bindia\b.*\bremote\b", text, re.I):
        return "Remote - India"
    return None


def normalize_job(title, location, apply_url, source):
    title = str(title or "").strip()
    apply_url = str(apply_url or "").strip()
    region = parse_location(location)
    if not title or not region or not apply_url.startswith(("http://", "https://")):
        return None
    return {
        "title": title,
        "location": region,
        "apply_url": apply_url,
        "source": source,
        "entry_level": bool(re.search(r"\b(?:fresh|graduate|trainee|intern|entry[- ]level|0 years)\b", title, re.I)),
    }


def jsonld_jobs(html, base_url):
    jobs = []
    for match in re.finditer(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html,
        re.I | re.S,
    ):
        try:
            payload = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        stack = payload if isinstance(payload, list) else [payload]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                item_type = item.get("@type")
                types = item_type if isinstance(item_type, list) else [item_type]
                if "JobPosting" in types:
                    job = normalize_job(
                        item.get("title"),
                        item.get("jobLocation"),
                        urljoin(base_url, str(item.get("url") or item.get("identifier") or "")),
                        "json_ld",
                    )
                    if job:
                        jobs.append(job)
                stack.extend(item.values())
    return jobs


def dom_jobs(page, base_url):
    try:
        page_text = page.locator("body").inner_text(timeout=5000)
    except (PlaywrightTimeout, PlaywrightError):
        page_text = ""
    try:
        links = page.eval_on_selector_all(
            "a[href]",
            "elements => elements.map(e => ({"
            "href:e.href,"
            "text:(e.innerText || e.textContent || '').trim(),"
            "parent:(e.parentElement?.innerText || '').trim().slice(0,500)"
            "}))",
        )
    except (PlaywrightTimeout, PlaywrightError):
        links = []
    jobs = []
    seen = set()
    for item in links:
        if not isinstance(item, dict):
            continue
        href = str(item.get("href") or "").strip()
        text = " ".join(str(item.get("text") or "").split())
        parent = " ".join(str(item.get("parent") or "").split())
        lower_text = text.casefold()
        if (
            not href.startswith(("http://", "https://"))
            or len(text) < 3
            or len(text) > 120
            or lower_text in GENERIC_LINK_TEXT
            or text.casefold().startswith("apply ")
        ):
            continue
        job_like = (
            JOB_LINK_RE.search(href)
            or JOB_TITLE_RE.search(text)
            or JOB_TITLE_RE.search(parent)
        )
        if not job_like:
            continue
        location = parse_location(f"{text} {parent} {href}")
        if location is None and HYDERABAD_RE.search(page_text):
            location = "Hyderabad/Secunderabad"
        if location is None:
            continue
        apply_url = urljoin(base_url, href)
        if apply_url in seen:
            continue
        seen.add(apply_url)
        job = normalize_job(text, location, apply_url, "browser_dom")
        if job:
            jobs.append(job)
    return jobs


def ats_jobs(url, session=None):
    client = session or requests
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    path = parsed.path.strip("/")
    token = path.split("/")[0] if path else ""
    try:
        if "boards.greenhouse.io" in host or "job-boards.greenhouse.io" in host:
            return greenhouse_jobs(client.get(
                f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true",
                timeout=12,
                headers={"Accept": "application/json"},
            ).json())
        if "jobs.lever.co" in host:
            return lever_jobs(client.get(
                f"https://api.lever.co/v0/postings/{token}?mode=json&limit=100",
                timeout=12,
                headers={"Accept": "application/json"},
            ).json())
        if "jobs.ashbyhq.com" in host:
            payload = client.get(
                f"https://api.ashbyhq.com/posting-api/job-board/{token}",
                timeout=12,
                headers={"Accept": "application/json"},
            ).json()
            postings = payload.get("jobPostings", []) if isinstance(payload, dict) else []
            return [
                job for job in (
                    normalize_job(
                        item.get("title"),
                        item.get("location"),
                        item.get("jobUrl"),
                        "ashby",
                    ) for item in postings if isinstance(item, dict)
                ) if job
            ]
        if "apply.workable.com" in host:
            payload = client.get(
                f"https://apply.workable.com/api/v3/accounts/{token}/jobs",
                timeout=12,
                headers={"Accept": "application/json"},
            ).json()
            postings = payload.get("results", []) if isinstance(payload, dict) else []
            return [
                job for job in (
                    normalize_job(
                        item.get("title"),
                        item.get("location"),
                        item.get("application_url") or item.get("url"),
                        "workable",
                    ) for item in postings if isinstance(item, dict)
                ) if job
            ]
        if host.endswith(".recruitee.com"):
            token = host.split(".")[0]
            payload = client.get(
                f"https://{token}.recruitee.com/api/offers/",
                timeout=12,
                headers={"Accept": "application/json"},
            ).json()
            postings = payload.get("offers", []) if isinstance(payload, dict) else []
            return [
                job for job in (
                    normalize_job(
                        item.get("title"),
                        item.get("city") or item.get("location"),
                        item.get("careers_url") or item.get("url"),
                        "recruitee",
                    ) for item in postings if isinstance(item, dict)
                ) if job
            ]
        if "jobs.smartrecruiters.com" in host:
            payload = client.get(
                f"https://api.smartrecruiters.com/v1/postings?"
                f"companyIdentifier={token}&limit=100",
                timeout=12,
                headers={"Accept": "application/json"},
            ).json()
            postings = payload.get("content", []) if isinstance(payload, dict) else []
            return [
                job for job in (
                    normalize_job(
                        item.get("name"),
                        item.get("location"),
                        item.get("applyUrl") or item.get("ref"),
                        "smartrecruiters",
                    ) for item in postings if isinstance(item, dict)
                ) if job
            ]
        if host.endswith(".myworkdayjobs.com"):
            tenant = host.split(".")[0]
            site = path.split("/")[0]
            response = client.post(
                f"https://{host}/wday/cxs/{tenant}/{site}/jobs",
                json={"appliedFacets": {}, "limit": 100, "offset": 0, "searchText": ""},
                timeout=12,
                headers={"Accept": "application/json", "Content-Type": "application/json"},
            )
            payload = response.json()
            postings = payload.get("jobPostings", []) if isinstance(payload, dict) else []
            return [
                job for job in (
                    normalize_job(
                        item.get("title"),
                        item.get("locationsText"),
                        urljoin(url, item.get("externalPath", "")),
                        "workday",
                    ) for item in postings if isinstance(item, dict)
                ) if job
            ]
    except (requests.RequestException, ValueError, json.JSONDecodeError):
        return []
    return []


def sitemap_jobs(url, session=None, limit=50):
    client = session or requests
    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    sitemap_urls = set()
    try:
        robots = client.get(
            f"{origin}/robots.txt",
            timeout=8,
            headers={"User-Agent": USER_AGENT},
        )
        if robots.status_code < 400:
            sitemap_urls.update(
                line.split(":", 1)[1].strip()
                for line in robots.text.splitlines()
                if line.lower().startswith("sitemap:")
            )
    except requests.RequestException:
        pass
    sitemap_urls.update(
        f"{origin}{path}" for path in (
            "/sitemap.xml",
            "/sitemap_index.xml",
            "/jobs-sitemap.xml",
            "/careers-sitemap.xml",
        )
    )
    job_urls = set()
    visited_sitemaps = set()
    queue = list(sitemap_urls)
    while queue and len(visited_sitemaps) < 20:
        sitemap_url = queue.pop(0)
        if sitemap_url in visited_sitemaps:
            continue
        visited_sitemaps.add(sitemap_url)
        try:
            response = client.get(
                sitemap_url,
                timeout=8,
                headers={"User-Agent": USER_AGENT, "Accept": "application/xml,text/xml,*/*"},
            )
            if response.status_code >= 400:
                continue
            root = ET.fromstring(response.text)
        except (requests.RequestException, ET.ParseError):
            continue
        for element in root.iter():
            if element.tag.lower().endswith("loc") and element.text:
                loc = element.text.strip()
                if JOB_LINK_RE.search(loc):
                    job_urls.add(loc)
                elif loc.lower().endswith((".xml", ".xml.gz")):
                    queue.append(loc)
    jobs = []
    seen = set()
    for job_url in list(job_urls)[:limit]:
        try:
            response = client.get(
                job_url,
                timeout=8,
                headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.8"},
            )
            if response.status_code >= 400:
                continue
            for job in jsonld_jobs(response.text, response.url):
                apply_url = job["apply_url"]
                if apply_url not in seen:
                    seen.add(apply_url)
                    jobs.append(job)
        except requests.RequestException:
            continue
    return jobs


def browser_jobs(url, browser):
    context = browser.new_context(
        user_agent=USER_AGENT,
        locale="en-IN",
        timezone_id="Asia/Kolkata",
        viewport={"width": 1366, "height": 768},
    )
    page = context.new_page()
    page.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        "window.chrome = window.chrome || { runtime: {} };"
    )
    jobs = []
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=15000)
        page.wait_for_timeout(1000)
        html = page.content()
        jobs.extend(jsonld_jobs(html, page.url))
        jobs.extend(dom_jobs(page, page.url))
        links = page.eval_on_selector_all(
            "a[href]",
            "elements => elements.map(element => element.href)",
        )
        candidates = [
            link for link in links
            if isinstance(link, str) and JOB_LINK_RE.search(link)
        ]
        for candidate in candidates[:20]:
            try:
                response = requests.get(
                    candidate,
                    timeout=8,
                    headers={"User-Agent": USER_AGENT},
                )
                jobs.extend(jsonld_jobs(response.text, candidate))
            except requests.RequestException:
                continue
    except (PlaywrightTimeout, PlaywrightError):
        pass
    finally:
        context.close()
    return jobs


def discover_company(slug, url, session=None, browser=None):
    checked_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    result = {
        "careers_url": url,
        "checked_at": checked_at,
        "method": "none",
        "accessible": False,
        "open_jobs": [],
        "error": None,
    }
    client = session or requests
    try:
        response = client.get(
            url,
            timeout=10,
            allow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.8"},
        )
        result["accessible"] = 200 <= response.status_code < 400 and bool(response.text.strip())
        html = response.text or ""
        jobs = jsonld_jobs(html, response.url)
        if jobs:
            result.update(method="json_ld", open_jobs=jobs)
            return result
        ats = ats_jobs(url, session=client)
        if ats:
            result.update(method="ats_api", open_jobs=ats)
            return result
        sitemap = sitemap_jobs(url, session=client)
        if sitemap:
            result.update(method="sitemap", open_jobs=sitemap)
            return result
        if browser:
            browser_result = browser_jobs(url, browser)
            if browser_result:
                result.update(method="browser", open_jobs=browser_result)
                return result
        result["error"] = "no_jobs_found"
    except (requests.RequestException, ValueError) as error:
        result["error"] = type(error).__name__
    return result


def discover_all(companies_csv, output_file, workers=12, browser_fallback=True):
    with companies_csv.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    targets = [(row["slug"], row["careers_url"]) for row in rows]
    results = {}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(discover_company, slug, url): slug
            for slug, url in targets
        }
        for future in as_completed(futures):
            results[futures[future]] = future.result()
    if browser_fallback:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            for index, (slug, result) in enumerate(results.items(), start=1):
                if result["open_jobs"]:
                    continue
                if index % 25 == 0:
                    print(f"Browser fallback progress: {index}/{len(results)}", file=sys.stderr)
                try:
                    browser_result = browser_jobs(result["careers_url"], browser)
                except (PlaywrightTimeout, PlaywrightError, OSError):
                    result["error"] = "browser_error"
                    continue
                if browser_result:
                    result.update(method="browser", open_jobs=browser_result)
                    result["error"] = None
            browser.close()

    document = {
        "last_run": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "companies": {slug: results[slug] for slug in sorted(results)},
    }
    output_file.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_file.with_suffix(output_file.suffix + ".tmp")
    temporary.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(output_file)
    return document


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    try:
        document = discover_all(
            root / "data" / "companies.csv",
            root / "data" / "discovered_jobs.json",
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Job discovery failed: {error}", file=sys.stderr)
        sys.exit(1)
    print(
        f"Job discovery checked {len(document['companies'])} companies; "
        f"{sum(len(item['open_jobs']) for item in document['companies'].values())} jobs found."
    )
