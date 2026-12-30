import csv
from datetime import date, timedelta

import pytest

from scripts.validate import REQUIRED, validate


def write_company_csv(
    path,
    *,
    checked_on="",
    fresher_status="unknown",
    fresher_role="Example role",
    fresher_evidence_url="https://example.com/fresher-role",
    fresher_deadline="",
):
    row = {field: "" for field in REQUIRED}
    row.update({
        "name": "Example Company",
        "slug": "example-company",
        "track": "it",
        "company_type": "product",
        "company_category": "MNC / IT",
        "city": "Hyderabad",
        "area": "Hyderabad",
        "website": "https://example.com",
        "careers_url": "https://example.com/careers",
        "evidence_url": "https://example.com/locations",
        "hires": "freshers",
        "fresher_role": fresher_role,
        "fresher_evidence_url": fresher_evidence_url,
        "fresher_deadline": fresher_deadline,
        "checked_on": checked_on,
        "visible": "no",
        "fresher_status": fresher_status,
        "experienced_status": "unknown",
        "verified": "false",
        "verified_on": "",
    })
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=REQUIRED)
        writer.writeheader()
        writer.writerow(row)


def write_rows(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=REQUIRED)
        writer.writeheader()
        writer.writerows(rows)


def read_rows(path):
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_hidden_candidates_are_not_publicly_validated(tmp_path):
    path = tmp_path / "companies.csv"
    write_company_csv(path)

    assert validate(path) == []
    assert validate(path, public_slugs=set()) == []


@pytest.mark.parametrize("value", ["", "true", "maybe"])
def test_invalid_visibility_values_fail_validation(tmp_path, value):
    path = tmp_path / "companies.csv"
    write_company_csv(path)
    rows = read_rows(path)
    rows[0]["visible"] = value
    write_rows(path, rows)

    assert any("visible must be yes or no" in error for error in validate(path))


def test_explicitly_visible_company_can_be_published_without_legacy_verification(tmp_path):
    path = tmp_path / "companies.csv"
    write_company_csv(path)
    rows = read_rows(path)
    rows[0]["visible"] = "yes"
    write_rows(path, rows)

    assert validate(path) == []
    assert validate(path, public_slugs={"example-company"}) == []


def test_hidden_company_cannot_be_in_public_slugs(tmp_path):
    path = tmp_path / "companies.csv"
    write_company_csv(path)

    assert any(
        "company is publicly listed while visible is not yes" in error
        for error in validate(path, public_slugs={"example-company"})
    )


def test_confirmed_hiring_status_requires_check_date(tmp_path):
    path = tmp_path / "companies.csv"
    write_company_csv(path, fresher_status="open")

    assert any("checked_on is required" in error for error in validate(path))


def test_verified_company_requires_a_verification_date(tmp_path):
    path = tmp_path / "companies.csv"
    write_company_csv(path)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
        fields = rows[0].keys()
    rows[0]["verified"] = "true"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    assert any("verified_on is required" in error for error in validate(path, public_slugs={"example-company"}))


def test_duplicate_name_and_slug_are_rejected(tmp_path):
    path = tmp_path / "companies.csv"
    write_company_csv(path)
    rows = read_rows(path)
    duplicate = dict(rows[0])
    duplicate["name"] = "Example Company"
    duplicate["slug"] = "example-company"
    write_rows(path, rows + [duplicate])

    errors = validate(path, public_slugs=set())
    assert any("duplicate name" in error for error in errors)
    assert any("duplicate slug" in error for error in errors)


@pytest.mark.parametrize(
    "field,value,expected",
    [
        ("track", "finance", "invalid track"),
        ("fresher_status", "maybe", "invalid fresher_status"),
        ("careers_url", "javascript:alert(1)", "invalid careers_url"),
        ("area", "", "missing area"),
        ("slug", "bad slug", "invalid slug"),
    ],
)
def test_invalid_required_fields_tracks_statuses_and_urls_fail(tmp_path, field, value, expected):
    path = tmp_path / "companies.csv"
    write_company_csv(path)
    rows = read_rows(path)
    rows[0][field] = value
    write_rows(path, rows)

    assert any(expected in error for error in validate(path, public_slugs=set()))


def test_future_open_check_and_verification_dates_are_rejected(tmp_path):
    path = tmp_path / "companies.csv"
    write_company_csv(path)
    rows = read_rows(path)
    future = (date.today() + timedelta(days=1)).isoformat()
    rows[0]["checked_on"] = future
    rows[0]["opened_on"] = future
    rows[0]["verified"] = "true"
    rows[0]["verified_on"] = future
    write_rows(path, rows)

    errors = validate(path, public_slugs={"example-company"})
    assert any("opened_on cannot be in the future" in error for error in errors)
    assert any("checked_on cannot be in the future" in error for error in errors)
    assert any("verified_on cannot be in the future" in error for error in errors)


def test_open_fresher_status_requires_role_evidence(tmp_path):
    path = tmp_path / "companies.csv"
    write_company_csv(
        path,
        checked_on="2026-12-29",
        fresher_status="open",
        fresher_role="",
        fresher_evidence_url="",
    )

    errors = validate(path)
    assert any("fresher_role is required" in error for error in errors)
    assert any("fresher_evidence_url is required" in error for error in errors)


def test_fresher_deadline_must_use_iso_date(tmp_path):
    path = tmp_path / "companies.csv"
    write_company_csv(path, fresher_deadline="2026/12/29")

    assert any("fresher_deadline must use YYYY-MM-DD" in error for error in validate(path))
