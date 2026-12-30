import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests


TIMEOUT = 8
USER_AGENT = "BeyondBigLinkChecker"
MAX_WORKERS = 8
MULTI_LABEL_SUFFIXES = {
    "ac.in", "co.in", "com.in", "edu.in", "firm.in", "gen.in", "gov.in",
    "ind.in", "net.in", "org.in", "bank.in", "co.uk", "org.uk", "com.au",
    "co.nz", "co.jp", "co.za", "com.br", "com.sg", "com.my", "com.ph",
    "com.hk", "com.cn", "com.tw",
}


def _origin(url):
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def _registrable_domain(host):
    labels = host.lower().strip(".").split(".")
    if len(labels) < 2:
        return host.lower()
    suffix = ".".join(labels[-2:])
    label_count = 3 if suffix in MULTI_LABEL_SUFFIXES and len(labels) >= 3 else 2
    return ".".join(labels[-label_count:])


def _read_robots(origin):
    robots_url = urljoin(origin, "/robots.txt")
    try:
        response = requests.get(
            robots_url,
            timeout=TIMEOUT,
            headers={"User-Agent": USER_AGENT},
            allow_redirects=True,
        )
    except requests.RequestException as error:
        return None, f"check by hand: robots.txt request failed ({error})"
    if response.status_code == 404:
        parser = RobotFileParser()
        parser.parse([])
        return parser, None
    if not 200 <= response.status_code < 300:
        return None, f"check by hand: robots.txt returned HTTP {response.status_code}"
    parser = RobotFileParser()
    parser.parse(response.text.splitlines())
    return parser, None


def _check_allowed_link(item, robots):
    line, name, url = item
    origin = _origin(url)
    parser, robots_error = robots[origin]
    if robots_error:
        return line, name, "manual", robots_error
    if not parser.can_fetch(USER_AGENT, url):
        return line, name, "manual", "check by hand: robots.txt disallows this URL"
    try:
        response = requests.head(
            url,
            timeout=TIMEOUT,
            headers={"User-Agent": USER_AGENT},
            allow_redirects=True,
        )
    except requests.RequestException as error:
        return line, name, "manual", f"check by hand: request failed ({error})"
    original_host = (urlparse(url).hostname or "").lower()
    final_host = (urlparse(response.url).hostname or "").lower()
    if (
        original_host
        and final_host
        and _registrable_domain(original_host) != _registrable_domain(final_host)
    ):
        return line, name, "redirect", f"redirected to different domain: {final_host}"
    if response.status_code in {404, 410}:
        try:
            confirmation = requests.get(
                url,
                timeout=TIMEOUT,
                headers={"User-Agent": USER_AGENT},
                allow_redirects=True,
                stream=True,
            )
        except requests.RequestException as error:
            return line, name, "manual", f"check by hand: GET confirmation failed ({error})"
        try:
            confirmed_host = (urlparse(confirmation.url).hostname or "").lower()
            if (
                original_host
                and confirmed_host
                and _registrable_domain(original_host) != _registrable_domain(confirmed_host)
            ):
                return line, name, "redirect", f"redirected to different domain: {confirmed_host}"
            if confirmation.status_code in {404, 410}:
                return line, name, "broken", f"HTTP {confirmation.status_code} on HEAD and GET"
            if confirmation.status_code >= 400:
                return line, name, "manual", f"check by hand: GET returned HTTP {confirmation.status_code}"
            return line, name, "ok", "reachable on GET"
        finally:
            close = getattr(confirmation, "close", None)
            if close:
                close()
    if response.status_code in {401, 403, 405, 406, 408, 429, 451} or response.status_code >= 500:
        return line, name, "manual", f"check by hand: HTTP {response.status_code}"
    if response.status_code >= 400:
        return line, name, "broken", f"HTTP {response.status_code}"
    return line, name, "ok", "reachable"


def check_links(path):
    links = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for line, row in enumerate(csv.DictReader(handle), start=2):
            url = (row.get("careers_url") or "").strip()
            if not url:
                links.append((line, row.get("name", ""), "broken", "missing URL"))
            elif urlparse(url).scheme not in {"http", "https"} or not urlparse(url).netloc:
                links.append((line, row.get("name", ""), "broken", "invalid HTTP(S) URL"))
            else:
                links.append((line, row.get("name", ""), url))

    valid_links = [item for item in links if len(item) == 3]
    origins = sorted({_origin(url) for _, _, url in valid_links})
    workers = min(MAX_WORKERS, max(1, len(origins)))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        robot_results = list(executor.map(_read_robots, origins))
    robots = dict(zip(origins, robot_results))

    results = [item for item in links if len(item) == 4]
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        results.extend(executor.map(lambda item: _check_allowed_link(item, robots), valid_links))
    return sorted(results, key=lambda item: item[0])


if __name__ == "__main__":
    data_path = Path(__file__).resolve().parents[1] / "data" / "companies.csv"
    results = check_links(data_path)
    for line, name, state, detail in results:
        if state != "ok":
            print(f"Line {line}: {name}: {state}: {detail}")
    counts = {
        state: sum(result[2] == state for result in results)
        for state in ("ok", "broken", "redirect", "manual")
    }
    print(
        "Career link check: "
        + ", ".join(f"{state}={count}" for state, count in counts.items())
    )
    if counts["broken"] or counts["redirect"]:
        sys.exit(1)
