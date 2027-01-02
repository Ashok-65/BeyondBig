# BeyondBig

BeyondBig is a Hyderabad-focused directory for Core and IT companies, official careers pages, and hiring status. It uses Flask, Jinja, plain CSS and JavaScript, CSV company data, and checked job-board feeds.

## Company and hiring data

The public directory shows 273 candidate company records. A listing is not proof that a company still has an office in Hyderabad or is hiring. All records remain `verified=false`; check each company's own website for current details.

The scheduled workflow attempts careers-page checks and job discovery for all 273 listed companies twice a day. The careers-page check reports reachability; it does not prove that a company is hiring. Six verified Greenhouse feeds provide complete structured results: Zenoti, Yext, HighRadius, Druva, Turing, and Fulcrum GT. Discovery also recognizes structured job postings and supported ATS boards linked from company career pages. Only verified job evidence is shown as Open. A successful empty ATS/feed scan can show No openings; blocked pages, Google search-result links, unsupported systems, and incomplete scans remain Not confirmed. The home page distinguishes the six verified feeds from all-company scan coverage. These roles are not automatically classified as fresher jobs.

The careers-link checker has reported broken links and cross-domain redirects that still need review. Blocked requests, timeouts, and robots.txt restrictions are manual checks, not confirmed broken links. See [PRELAUNCH_REPORT.md](./PRELAUNCH_REPORT.md) for launch blockers.

## Pages and features

- Home: company tracks, search suggestions, a count-only top-of-page hiring indicator, current hiring cards with job links and check dates, confirmed fresher openings, verified-feed and all-company scan coverage, company types, and areas.
- Companies: searchable directory, Core/IT and company-profile filters, advanced filters, removable filter chips, cards/table views, sorting, pagination, and recent searches.
- Company details: company fields, hiring status and check time, careers link, and similar companies.
- Saved: browser-local company shortlist and application-stage tracking.
- About: hiring-check policy, non-affiliation notice, and job-safety guidance.
- `/health`, `/api/companies`, `/api/hiring-status`, `/robots.txt`, and `/sitemap.xml` provide operational, data, and crawler endpoints. `/health` returns HTTP 200 only when every configured automatic feed and all 273 careers/discovery scans have recent results from the last 36 hours.

## Run locally (PowerShell)

```powershell
Set-Location "C:\path\to\fresher-guide"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m flask --app app run --host 127.0.0.1 --port 5000
```

Open `http://127.0.0.1:5000`. Do not expose Flask's development server to the public internet.

To show the support button, set `PAYMENT_LINK` to a secure HTTPS payment page before starting Flask. Razorpay Payment Links, Cashfree payment pages, Buy Me a Coffee, or another gateway can use this setting. The footer button opens the link in a new tab. For example, in PowerShell:

```powershell
$env:PAYMENT_LINK = "https://rzp.io/l/your-payment-link"
python -m flask --app app run --host 127.0.0.1 --port 5000
```

`PAYMENT_LINK` is preferred. If it is empty, `BUY_ME_A_COFFEE_URL` can be set to a public profile URL such as `https://www.buymeacoffee.com/yourusername`; that fallback is validated as a Buy Me a Coffee profile. When no `PAYMENT_LINK` is set, the support button opens a setup modal instead of sending users to a dead placeholder. Replace the placeholder with your real public payment URL before publishing. Secret API keys/passwords are not required by this site. Copy `.env.example` as a reference for the variable names; Flask reads these variables from the process environment.

For direct UPI, set `UPI_ID` to your verified public UPI ID (for example `beyongbig@axl`) and optional `UPI_PAYEE_NAME`. The donation modal generates the QR and mobile UPI intent automatically. Direct UPI is UPI-only; cards/net banking/wallets require Razorpay/Cashfree.

## Tests and checks

```powershell
python -m pytest -q
python scripts\validate.py
python scripts\check_links.py
python scripts\jobs_update.py
python -m pip_audit -r requirements.txt
```

`check_links.py` makes live requests to careers URLs and can exit nonzero when links are broken or redirect to another domain. Review blocked and redirected entries by hand. The updater uses saved API fixtures in tests. Add a source only after confirming its board link on the company's own careers page. The checked-in `data/sources.json` currently configures verified Greenhouse boards for Zenoti, Yext, HighRadius, Druva, Turing, and Fulcrum GT.

## Data trust rules

Only rows with `visible=yes` are eligible for public display. A visible candidate is not necessarily verified. Manual hiring statuses need a date and evidence and expire after 14 days. Automatic feed and discovery statuses expire after 48 hours. Missing, stale, blocked, incomplete, or unsupported status is shown as Not confirmed. Never infer Open from a careers link or use a general job feed to claim a fresher role. Users should apply only on the employer's official site and never pay to apply, register, train, or get placed.
