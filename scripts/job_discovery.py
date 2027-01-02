import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, time, timezone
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
JOB_DETAIL_PATH_RE = re.compile(
    r"/(?:jobs?|openings?|positions?|vacancies|requisitions?)/[^/?#]+",
    re.I,
)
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
SEARCH_DOMAINS = (
    "google.com",
    "google.co.in",
    "bing.com",
    "search.yahoo.com",
    "duckduckgo.com",
)


def is_search_page(url):
    host = (urlparse(str(url or "").strip()).hostname or "").lower()
    return any(host == domain or host.endswith(f".{domain}") for domain in SEARCH_DOMAINS)


def is_ats_board_url(url):
    parsed = urlparse(str(url or "").strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        return False
    return host in {
        "boards.greenhouse.io",
        "job-boards.greenhouse.io",
        "jobs.lever.co",
        "jobs.ashbyhq.com",
        "apply.workable.com",
        "jobs.smartrecruiters.com",
    } or any(host.endswith(suffix) for suffix in (
        ".recruitee.com",
        ".myworkdayjobs.com",
    ))


def ats_board_urls(html, base_url):
    text = str(html or "").replace("\\/", "/")
    candidates = [base_url]
    for match in re.finditer(
        r"""(?:href|src)\s*=\s*(?:"([^"]+)"|'([^']+)'|([^\s>]+))""",
        text,
        re.I,
    ):
        candidates.append(next(value for value in match.groups() if value))
    candidates.extend(re.findall(r"https?://[^\"'<>\s]+", text, re.I))
    results = []
    seen = set()
    for candidate in candidates:
        url = urljoin(base_url, candidate)
        if not is_ats_board_url(url):
            continue
        parsed = urlparse(url)
        normalized = parsed._replace(fragment="").geturl()
        if normalized not in seen:
            seen.add(normalized)
            results.append(normalized)
    return results


def location_text(value):
    if isinstance(value, dict):
        parts = [
            value.get("addressLocality"),
            value.get("addressRegion"),
            value.get("addressCountry"),
            value.get("city"),
            value.get("region"),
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
    parsed_apply_url = urlparse(apply_url)
    if (
        not title
        or not region
        or parsed_apply_url.scheme not in {"http", "https"}
        or not parsed_apply_url.netloc
        or re.search(r"""[\s{}<>"']""", apply_url)
        or is_search_page(apply_url)
    ):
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
    seen = set()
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
                if "JobPosting" in types and not posting_is_expired(item.get("validThrough")):
                    posting_url = item.get("url")
                    if not isinstance(posting_url, str) or not posting_url.strip():
                        page_ref = item.get("mainEntityOfPage")
                        if isinstance(page_ref, dict):
                            posting_url = page_ref.get("@id") or page_ref.get("url")
                        elif isinstance(page_ref, str):
                            posting_url = page_ref
                    if not isinstance(posting_url, str) or not posting_url.strip():
                        stack.extend(item.values())
                        continue
                    job = normalize_job(
                        item.get("title"),
                        item.get("jobLocation"),
                        urljoin(base_url, posting_url.strip()),
                        "json_ld",
                    )
                    if job and job["apply_url"] not in seen:
                        seen.add(job["apply_url"])
                        jobs.append(job)
                stack.extend(item.values())
    return jobs


def posting_is_expired(valid_through, now=None):
    if not valid_through:
        return False
    value = str(valid_through).strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            deadline = datetime.combine(
                date.fromisoformat(value),
                time.max,
                tzinfo=timezone.utc,
            )
        else:
            deadline = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return True
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return deadline < now


def dom_jobs(page, base_url):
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
            or not JOB_TITLE_RE.search(text)
            or not JOB_DETAIL_PATH_RE.search(urlparse(href).path)
        ):
            continue
        location = parse_location(f"{text} {parent}")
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


def response_json(response):
    if response.status_code >= 400:
        raise requests.HTTPError(f"HTTP {response.status_code}")
    return response.json()


def posting_list(payload, key, source):
    if not isinstance(payload, dict) or not isinstance(payload.get(key), list):
        raise ValueError(f"Unexpected {source} response structure")
    return payload[key]


def normalize_postings(postings, source, title_field, location_field, url_field, base_url=""):
    jobs = []
    seen = set()
    for item in postings:
        if not isinstance(item, dict):
            continue
        url_fields = url_field if isinstance(url_field, tuple) else (url_field,)
        apply_url = next(
            (item.get(field) for field in url_fields if item.get(field)),
            "",
        )
        job = normalize_job(
            item.get(title_field),
            item.get(location_field),
            urljoin(base_url, str(apply_url or "")),
            source,
        )
        if job and job["apply_url"] not in seen:
            seen.add(job["apply_url"])
            jobs.append(job)
    return jobs


def ats_jobs(url, session=None):
    if not is_ats_board_url(url):
        return None
    client = session or requests
    parsed = urlparse(url)
    host = parsed.hostname.lower()
    path = parsed.path.strip("/")
    token = path.split("/")[0] if path else ""
    headers = {"Accept": "application/json"}
    page_size = 100

    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io"}:
        payload = response_json(client.get(
            f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true",
            timeout=12,
            headers=headers,
        ))
        return greenhouse_jobs(payload), True

    if host == "jobs.lever.co":
        postings = []
        complete = False
        for page in range(20):
            skip = page * page_size
            payload = response_json(client.get(
                f"https://api.lever.co/v0/postings/{token}"
                f"?mode=json&skip={skip}&limit={page_size}",
                timeout=12,
                headers=headers,
            ))
            if not isinstance(payload, list):
                raise ValueError("Unexpected Lever response structure")
            postings.extend(payload)
            if len(payload) < page_size:
                complete = True
                break
        return lever_jobs(postings), complete

    if host == "jobs.ashbyhq.com":
        payload = response_json(client.get(
            f"https://api.ashbyhq.com/posting-api/job-board/{token}",
            timeout=12,
            headers=headers,
        ))
        postings = posting_list(payload, "jobPostings", "Ashby")
        return normalize_postings(
            postings, "ashby", "title", "location", "jobUrl"
        ), True

    if host == "apply.workable.com":
        payload = response_json(client.get(
            f"https://apply.workable.com/api/v3/accounts/{token}/jobs",
            timeout=12,
            headers=headers,
        ))
        postings = posting_list(payload, "results", "Workable")
        return normalize_postings(
            postings, "workable", "title", "location",
            ("application_url", "url"),
        ), len(postings) < page_size

    if host.endswith(".recruitee.com"):
        token = host.split(".")[0]
        payload = response_json(client.get(
            f"https://{token}.recruitee.com/api/offers/",
            timeout=12,
            headers=headers,
        ))
        postings = posting_list(payload, "offers", "Recruitee")
        jobs = []
        for item in postings:
            if not isinstance(item, dict):
                continue
            job = normalize_job(
                item.get("title"),
                item.get("city") or item.get("location"),
                item.get("careers_url") or item.get("url"),
                "recruitee",
            )
            if job:
                jobs.append(job)
        return jobs, len(postings) < page_size

    if host == "jobs.smartrecruiters.com":
        postings = []
        complete = False
        for page in range(20):
            offset = page * page_size
            payload = response_json(client.get(
                "https://api.smartrecruiters.com/v1/postings?"
                f"companyIdentifier={token}&limit={page_size}&offset={offset}",
                timeout=12,
                headers=headers,
            ))
            page_postings = posting_list(payload, "content", "SmartRecruiters")
            postings.extend(page_postings)
            total = payload.get("totalFound")
            if isinstance(total, int) and len(postings) >= total:
                complete = True
                break
            if len(page_postings) < page_size:
                complete = True
                break
        return normalize_postings(
            postings, "smartrecruiters", "name", "location", ("applyUrl", "ref")
        ), complete

    if host.endswith(".myworkdayjobs.com"):
        tenant = host.split(".")[0]
        site = path.split("/")[0]
        postings = []
        complete = False
        for page in range(20):
            offset = page * page_size
            response = client.post(
                f"https://{host}/wday/cxs/{tenant}/{site}/jobs",
                json={
                    "appliedFacets": {},
                    "limit": page_size,
                    "offset": offset,
                    "searchText": "",
                },
                timeout=12,
                headers={**headers, "Content-Type": "application/json"},
            )
            payload = response_json(response)
            page_postings = posting_list(payload, "jobPostings", "Workday")
            postings.extend(page_postings)
            total = payload.get("total")
            if isinstance(total, int) and len(postings) >= total:
                complete = True
                break
            if len(page_postings) < page_size:
                complete = True
                break
        jobs = []
        for item in postings:
            if not isinstance(item, dict):
                continue
            job = normalize_job(
                item.get("title"),
                item.get("locationsText"),
                urljoin(url, str(item.get("externalPath") or "")),
                "workday",
            )
            if job:
                jobs.append(job)
        return jobs, complete

    return None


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
        links = page.eval_on_selector_all(
            "a[href]",
            "elements => elements.map(element => element.href)",
        )
        link_markup = "".join(
            f'<a href="{link}"></a>' for link in links if isinstance(link, str)
        )
        candidates = ats_board_urls(link_markup, page.url)
        for candidate in candidates:
            try:
                snapshot = ats_jobs(candidate)
            except (requests.RequestException, ValueError, json.JSONDecodeError):
                continue
            if snapshot is not None:
                jobs.extend(snapshot[0])
        candidates.extend(
            link for link in links
            if isinstance(link, str)
            and JOB_LINK_RE.search(link)
            and JOB_DETAIL_PATH_RE.search(urlparse(link).path)
        )
        for candidate in candidates[:20]:
            try:
                response = requests.get(
                    candidate,
                    timeout=8,
                    headers={"User-Agent": USER_AGENT},
                )
                if response.status_code < 400:
                    jobs.extend(jsonld_jobs(response.text, candidate))
            except requests.RequestException:
                continue
    except (PlaywrightTimeout, PlaywrightError):
        pass
    finally:
        context.close()
    deduplicated = {job["apply_url"]: job for job in jobs}
    return list(deduplicated.values())


def discover_company(slug, url, session=None, browser=None):
    checked_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    result = {
        "careers_url": url,
        "checked_at": checked_at,
        "method": "none",
        "accessible": False,
        "status": "unknown",
        "complete": False,
        "open_jobs": [],
        "error": None,
    }
    if is_search_page(url):
        result["error"] = "search_engine_url_not_official"
        return result
    client = session or requests
    try:
        response = client.get(
            url,
            timeout=10,
            allow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.8"},
        )
        result["accessible"] = 200 <= response.status_code < 400 and bool(response.text.strip())
        if not result["accessible"]:
            result["error"] = "careers_page_unavailable"
            return result
        html = response.text or ""
        jobs = jsonld_jobs(html, response.url)
        if jobs:
            result.update(method="json_ld", status="open", open_jobs=jobs)
            return result

        board_urls = ats_board_urls(html, response.url)
        board_jobs = []
        found_board = False
        complete = True
        for board_url in board_urls:
            try:
                snapshot = ats_jobs(board_url, session=client)
            except (requests.RequestException, ValueError, json.JSONDecodeError):
                complete = False
                continue
            if snapshot is None:
                continue
            found_board = True
            jobs, board_complete = snapshot
            board_jobs.extend(jobs)
            complete = complete and board_complete
        if board_jobs:
            deduplicated = {job["apply_url"]: job for job in board_jobs}
            result.update(
                method="ats_api",
                status="open",
                complete=complete,
                open_jobs=list(deduplicated.values()),
            )
            return result
        if found_board and complete:
            result.update(method="ats_api", status="none", complete=True)
            return result

        sitemap = sitemap_jobs(url, session=client)
        if sitemap:
            result.update(method="sitemap", status="open", open_jobs=sitemap)
            return result
        if browser:
            browser_result = browser_jobs(url, browser)
            if browser_result:
                result.update(method="browser", status="open", open_jobs=browser_result)
                return result
        result["error"] = "no_verified_jobs_found"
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
    if len(results) != len(targets):
        raise RuntimeError(
            f"Job discovery covered {len(results)} of {len(targets)} company rows"
        )
    if browser_fallback:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            for index, (slug, result) in enumerate(results.items(), start=1):
                if result["status"] in {"open", "none"}:
                    continue
                if not result["accessible"] or is_search_page(result["careers_url"]):
                    continue
                if index % 25 == 0:
                    print(f"Browser fallback progress: {index}/{len(results)}", file=sys.stderr)
                try:
                    browser_result = browser_jobs(result["careers_url"], browser)
                except (PlaywrightTimeout, PlaywrightError, OSError):
                    result["error"] = "browser_error"
                    continue
                if browser_result:
                    result.update(method="browser", status="open", open_jobs=browser_result)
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
        f"{sum(len(item['open_jobs']) for item in document['companies'].values())} "
        f"verified local jobs found; "
        f"{sum(item.get('status') == 'none' for item in document['companies'].values())} "
        f"complete feeds had no local openings; "
        f"{sum(item.get('status') == 'unknown' for item in document['companies'].values())} "
        "companies remain Not confirmed."
    )
