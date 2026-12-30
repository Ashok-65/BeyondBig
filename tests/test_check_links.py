import csv

import requests

from scripts import check_links


class Response:
    def __init__(self, status=200, url="", text="User-agent: *\nAllow: /\n"):
        self.status_code = status
        self.url = url
        self.text = text


def write_links(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["name", "careers_url"])
        writer.writeheader()
        writer.writerows(rows)


def test_link_check_honors_robots_and_distinguishes_broken_and_redirected(tmp_path, monkeypatch):
    path = tmp_path / "companies.csv"
    write_links(path, [
        {"name": "Allowed", "careers_url": "https://allowed.example/careers"},
        {"name": "Blocked", "careers_url": "https://blocked.example/careers"},
        {"name": "Broken", "careers_url": "https://broken.example/careers"},
        {"name": "Redirect", "careers_url": "https://redirect.example/careers"},
        {"name": "Blocked", "careers_url": "https://blocked-response.example/careers"},
    ])

    def get(url, **_kwargs):
        if "blocked.example" in url:
            return Response(text="User-agent: *\nDisallow: /careers\n")
        return Response(status=404 if "broken.example" in url else 200)

    def head(url, **_kwargs):
        if "broken.example" in url:
            return Response(status=404, url=url)
        if "blocked-response.example" in url:
            return Response(status=406, url=url)
        if "redirect.example" in url:
            return Response(status=200, url="https://other.example/careers")
        return Response(status=200, url=url)

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(requests, "head", head)
    results = {name: state for _, name, state, _detail in check_links.check_links(path)}
    assert results == {
        "Allowed": "ok",
        "Blocked": "manual",
        "Broken": "broken",
        "Redirect": "redirect",
        "Blocked": "manual",
    }


def test_unreachable_robots_is_check_by_hand_not_broken(tmp_path, monkeypatch):
    path = tmp_path / "companies.csv"
    write_links(path, [{"name": "Blocked", "careers_url": "https://blocked.example/careers"}])

    def fail(_url, **_kwargs):
        raise requests.Timeout("timeout")

    monkeypatch.setattr(requests, "get", fail)
    results = check_links.check_links(path)
    assert results[0][2] == "manual"
    assert "check by hand" in results[0][3]
