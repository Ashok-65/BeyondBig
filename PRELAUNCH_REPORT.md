# BeyondBig pre-launch report

## Verdict: NOT READY

The public directory now shows all 251 company records as candidates, without marking them verified. One official Zenoti Greenhouse feed is connected and its latest check found 30 Hyderabad jobs; no role matched the entry-level signal, so none is presented as a confirmed fresher job. Launch is still blocked: company details and careers links need review, and workflow/Vercel deployment cannot be proven from this workspace.

## Repository inventory

- **Pages and routes:** `/` home; `/companies` directory; `/companies/<slug>` detail; `/saved`; `/about`; `/health`; `/api/companies`; `/api/hiring-status/<slug>`; `/robots.txt`; `/sitemap.xml`; framework 404 and 500 pages.
- **Page features:** Core/IT browsing; text and fuzzy suggestions; recent searches; company type/group, track, category, area, hiring, hire-type and branch filters; removable filters; card/table views; sorting and pagination; company details and similar companies; browser-local shortlist and application stages; About/trust information. No report-delivery or suggest-a-company form is configured.
- **Templates:** `base.html`, `home.html`, `companies.html`, `company.html`, `saved.html`, `about.html`, `_company_card.html`, `_icons.html`, `404.html`, `500.html`.
- **Browser assets:** `app.js`, `theme.js`, `style.css`, `brand-mark.svg`.
- **Data:** `data/companies.csv`, `data/jobs.json`, and `data/sources.json`. Six Greenhouse sources are configured: Zenoti, Yext, HighRadius, Druva, Turing, and Fulcrum GT; Greenhouse and Lever JSON fixtures are test-only.
- **Scripts:** `scripts/jobs_update.py`, `scripts/validate.py`, `scripts/check_links.py`. The unused legacy `scripts/check_jobs.py` was removed because it guessed board identifiers from careers URLs and could label “no title match” as “No openings.”
- **Tests:** `test_app.py`, `test_jobs_update.py`, `test_validate.py`, `test_check_links.py`; saved fixtures `greenhouse_jobs.json` and `lever_postings.json`.
- **Workflow:** `.github/workflows/check.yml`, with tests, `schedule` twice daily (`17 1,13 * * *` UTC), `workflow_dispatch`, least-privilege job permissions, concurrency control, default-branch gate, and a jobs-data commit step.
- **Deployment:** No Git metadata, `vercel.json`, or deployment evidence exists in this workspace.

## Hiring data today

**Current file evidence:** 251 CSV rows are public candidate listings; all 251 retain `verified=false` and fresher status `unknown`. `jobs.json` has 250 manual records with unknown status and one Greenhouse record for Zenoti. Its latest successful run found 30 Hyderabad jobs. None matches the updater's entry-level title/description signals, so this feed does not support a confirmed fresher-job claim.

`data_loader.py` exposes rows marked `visible=yes`, merges fresh automatic statuses and jobs from `jobs.json`, and hides stale job lists. Manual fresher/experienced statuses remain independent from the overall live hiring status. The updater uses only configured official Greenhouse/Lever sources, explicit location and entry-level parsing, bounded retries/timeouts, per-company failure isolation, run/drop thresholds, full validation and atomic replacement.

The saved JSON fixtures are sample API responses for offline tests only. They are not current job data. The deleted legacy checker is not part of the current data flow.

## Check results

| Area / check | Result | Proof |
|---|---|---|
| Public directory and hiring claims | **PASS / PARTIAL** | All 251 candidates display with unconfirmed company verification. The Zenoti feed supports 30 current Hyderabad jobs, but no confirmed fresher job; the remaining 250 companies are not automatically monitored. |
| Page/route inventory and basic error pages | **PASS** | Route declarations in `app.py`; `python -m pytest -q`: 86 passed, including live-feed integration, expiry, health and page tests. |
| Automatic sources and verified board ownership | **PASS / LIMITED** | Zenoti, Yext, HighRadius, Druva, Turing, and Fulcrum GT boards are configured from their official careers pages. Other companies remain manual or unverified. |
| Status age, deadlines, location and entry-level rules | **PASS** | Offline tests cover automatic 47/49-hour and manual 14/15-day boundaries, deadline expiry, Hyderabad/remote classification, “Internal” vs “Intern”, and senior-graduate exclusions. |
| Failure handling and preserving good data | **PASS** | Offline tests cover timeout, 403/404/429/500, HTML/invalid JSON/changed structure, malformed manual dates, duplicate/removed jobs, retained `first_seen`, updated `last_seen`, single-source failure, mass source failure and mass job drop. |
| `/health` | **PASS** | Health now requires every configured feed and the last run to be fresh within 36 hours. Tests cover stale feed records even when `last_run` itself is recent. |
| GitHub workflow configuration | **PASS** | `.github/workflows/check.yml` contains requested schedule/dispatch, permissions, concurrency and default-branch condition. |
| Workflow commit and Vercel deploy of that commit | **NOT TESTED** | No repository metadata, connected Vercel project or deployment credentials/logs are available. |
| Data validator | **PASS** | `python scripts\validate.py` → `Company and jobs data are valid.` It checks schema, duplicates, URLs, statuses, public verification, evidence and date validity. |
| Careers links | **FAIL** | `python scripts\check_links.py` exited 1: `ok=151, broken=30, redirect=20, manual=50` across 251 candidates. Broken entries were confirmed with GET after HEAD; cross-domain redirects need review. Blocked, timed-out, rate-limited and robots-disallowed entries are manual checks, not called broken. |
| Search, suggestions and filters | **PASS** | Unit tests: case/space normalization, exact/partial and keyword search, special/long input and combined filters. Browser: typo `Skyrot` suggested Skyroot; arrow/Enter, mouse click and Escape worked; Core+Startup returned 4 results; refresh preserved filters; Clear removed them. |
| Back, refresh and result scroll | **PASS** | Browser restored Core+Startup filter results and 600px scroll after Back; opening a visible company from 900px restored the directory and 900px. Direct filter URL and refresh preserved selected filters. |
| Company detail, live jobs and unknown states | **PASS** | Unit tests cover details, current monitored jobs, missing values, 404 and stale/unknown states. |
| Saved list, safe text and link schemes | **PASS** | Browser saved a company and expanded its card. A mocked API name containing `<img ...>` rendered as text, created no image/script node, and a `javascript:` careers URL rendered as unavailable. Public JS has no `innerHTML` use. |
| Report/suggestion delivery | **FAIL** | Company pages explicitly say “Problem reporting unavailable”; there is no configured recipient or suggestion form. |
| Mobile and laptop layout | **PASS / PARTIAL** | Browser checked the updated home at 390px and 1440px; no horizontal overflow at phone width. Laptop footer columns and empty-area text measure were refined. Full route-by-route responsive checks remain outstanding. |
| Keyboard, focus and contrast | **PASS / PARTIAL** | Fuzzy suggestions passed mouse and keyboard interaction; focus-visible styling exists. Lighthouse accessibility score was 100 after fixing the reported contrast and accessible-name issues. Full keyboard-only and screen-reader testing remains untested. |
| Touch behavior | **NOT TESTED** | No touch-device test was run. |
| JavaScript-disabled behavior | **NOT TESTED** | No JavaScript-disabled browser context was available. |
| Security headers, CSP and debug | **PASS** | Tests verify security headers and a CSP without `unsafe-inline`; `app.debug` is `False`. External dynamic URLs are restricted to HTTP(S) and new-window links use `noopener noreferrer`. |
| Dependency audit | **PASS** | `python -m pip_audit -r requirements.txt` → `No known vulnerabilities found`. Requirements are pinned with `==`. |
| Lighthouse / SEO | **PARTIAL** | Lighthouse 13.9.1 local public-preview output: Accessibility 100, Best Practices 100, SEO 100. Performance was unscored because Lighthouse reported `NO_NAVSTART`; do not treat it as a performance result. |
| Trust and SEO endpoints | **PASS** | About page contains non-affiliation and never-pay guidance; tests cover robots.txt and sitemap references. Lighthouse SEO score was 100. |
| Secrets in Git history | **NOT TESTED** | This workspace is not a Git repository, so history cannot be inspected. `.gitignore` excludes `.env`; `data/sources.json` contains a public board identifier, not a credential. |

## Repeat commands (PowerShell)

```powershell
Set-Location "C:\Users\Test profile\Desktop\I Help You\fresher-guide"
python -m pytest -q
python scripts\validate.py
python scripts\check_links.py
python -m pip_audit -r requirements.txt
node --check public\app.js
node --check public\theme.js
python -m flask --app app run --host 127.0.0.1 --port 5003
```

`scripts\check_links.py` makes live requests and exits nonzero while confirmed broken links or cross-domain redirects remain. `scripts\jobs_update.py` writes `data/jobs.json` from configured sources and does not prove that GitHub commits the result or that Vercel deploys it.

Lighthouse command used (requires Chrome and a running preview):

```powershell
npm exec --yes --package=lighthouse@13.9.1 -- lighthouse "http://127.0.0.1:5003/" "--chrome-path=C:\Program Files\Google\Chrome\Application\chrome.exe" "--chrome-flags=--headless=new --no-sandbox --disable-gpu" --only-categories=performance,accessibility,best-practices,seo
```

## Manual checks required before launch

1. Verify each candidate's Hyderabad presence and official careers link; review the 30 confirmed broken links and 20 cross-domain redirects.
2. Recheck all six Greenhouse links on the official careers pages, then test scheduled and manually dispatched default-branch runs. Add other feeds only after confirming their board links on the companies' own careers pages.
3. Prove the workflow commit is deployed by Vercel; verify `/health` on that deployment.
4. Configure and test a real problem-report recipient if reporting is required.
5. Test touch, JavaScript-disabled states, full keyboard navigation, and screen-reader behavior.
6. Re-run Lighthouse after resolving `NO_NAVSTART`; record a real Performance score.
7. Inspect Git history for secrets once the actual repository is available.

## Verdict rationale

**NOT READY.** The 251 public records are candidates, not independently verified company profiles. One company feed is connected, but the other 250 are not automatically monitored. The last recorded careers-link audit found 30 broken links and 20 cross-domain redirects; reporting is not delivered; and workflow-to-Vercel deployment remains unproven.
