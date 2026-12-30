import csv
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

if __package__:
    from .jobs_update import UpdateRejected, validate_document
else:
    from jobs_update import UpdateRejected, validate_document


REQUIRED = [
    "name", "slug", "track", "company_type", "company_category", "city", "area",
    "website", "careers_url", "branches", "fresher_indicator", "opened_on",
    "hires", "fresher_status", "experienced_status", "evidence_url", "fresher_role",
    "fresher_evidence_url", "fresher_deadline", "checked_on", "visible", "verified", "verified_on",
]
HTTP_FIELDS = ("website", "careers_url", "evidence_url", "fresher_evidence_url")
STATUSES = {"open", "none", "unknown"}


def valid_http_url(value):
    parsed = urlparse((value or "").strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def validate(path, public_slugs=None, jobs_path=None, today=None):
    errors = []
    today = today or date.today()
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            missing = [column for column in REQUIRED if column not in (reader.fieldnames or [])]
            if missing:
                errors.append(f"Missing columns: {', '.join(missing)}")
                return errors

            seen_names = set()
            seen_slugs = set()
            for line, row in enumerate(reader, start=2):
                name = (row.get("name") or "").strip()
                slug = (row.get("slug") or "").strip()
                if not name:
                    errors.append(f"Line {line}: missing name")
                elif name.casefold() in seen_names:
                    errors.append(f"Line {line}: duplicate name '{name}'")
                seen_names.add(name.casefold())

                if not slug:
                    errors.append(f"Line {line}: missing slug")
                elif slug.casefold() in seen_slugs:
                    errors.append(f"Line {line}: duplicate slug '{slug}'")
                seen_slugs.add(slug.casefold())
                if slug and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
                    errors.append(f"Line {line}: invalid slug")

                for field in ("name", "slug", "company_type", "company_category", "city", "area", "careers_url", "hires"):
                    if not (row.get(field) or "").strip():
                        errors.append(f"Line {line}: missing {field}")

                if row.get("track", "").strip().lower() not in {"core", "it", "both"}:
                    errors.append(f"Line {line}: invalid track")

                for field in HTTP_FIELDS:
                    value = (row.get(field) or "").strip()
                    if value and not valid_http_url(value):
                        errors.append(f"Line {line}: invalid {field}")
                    if field in {"website", "careers_url", "evidence_url"} and not value:
                        errors.append(f"Line {line}: missing {field}")

                verified = (row.get("verified") or "").strip().lower()
                if verified not in {"true", "false"}:
                    errors.append(f"Line {line}: verified must be true or false")
                visible = (row.get("visible") or "").strip().lower()
                if visible not in {"yes", "no"}:
                    errors.append(f"Line {line}: visible must be yes or no")
                if public_slugs is None:
                    is_public = visible == "yes"
                else:
                    is_public = slug in public_slugs
                if is_public and visible != "yes":
                    errors.append(f"Line {line}: company is publicly listed while visible is not yes")
                if verified == "true":
                    if not (row.get("verified_on") or "").strip():
                        errors.append(f"Line {line}: verified_on is required for a verified company")

                statuses = {}
                for field in ("fresher_status", "experienced_status"):
                    status = (row.get(field) or "").strip().lower()
                    statuses[field] = status
                    if status not in STATUSES:
                        errors.append(f"Line {line}: invalid {field}")

                if statuses.get("fresher_status") == "open":
                    if not (row.get("fresher_role") or "").strip():
                        errors.append(f"Line {line}: fresher_role is required for an open fresher status")
                    if not (row.get("fresher_evidence_url") or "").strip():
                        errors.append(f"Line {line}: fresher_evidence_url is required for an open fresher status")
                if any(status in {"open", "none"} for status in statuses.values()):
                    if not (row.get("evidence_url") or "").strip():
                        errors.append(f"Line {line}: evidence_url is required for confirmed hiring status")
                    checked_on = (row.get("checked_on") or "").strip()
                    if not checked_on:
                        errors.append(f"Line {line}: checked_on is required for confirmed hiring status")

                for field in ("opened_on", "checked_on", "verified_on"):
                    value = (row.get(field) or "").strip()
                    if value:
                        try:
                            field_date = datetime.strptime(value, "%Y-%m-%d").date()
                            if field_date > today:
                                errors.append(f"Line {line}: {field} cannot be in the future")
                        except ValueError:
                            errors.append(f"Line {line}: {field} must use YYYY-MM-DD")

                deadline = (row.get("fresher_deadline") or "").strip()
                if deadline:
                    try:
                        datetime.strptime(deadline, "%Y-%m-%d")
                    except ValueError:
                        errors.append(f"Line {line}: fresher_deadline must use YYYY-MM-DD")
        if jobs_path is not None:
            try:
                document = json.loads(jobs_path.read_text(encoding="utf-8"))
                validate_document(document, now=datetime.now().astimezone())
            except (OSError, json.JSONDecodeError, UpdateRejected, TypeError, ValueError) as error:
                errors.append(f"Invalid jobs data: {error}")
    except OSError as error:
        errors.append(f"Could not read company data: {error}")
    return errors


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    data_path = root / "data" / "companies.csv"
    jobs_path = root / "data" / "jobs.json"
    sys.path.insert(0, str(root))
    from data_loader import load_companies

    public_slugs = {company["slug"] for company in load_companies()}
    problems = validate(data_path, public_slugs=public_slugs, jobs_path=jobs_path)
    if problems:
        print("\n".join(problems))
        sys.exit(1)
    print("Company and jobs data are valid.")
