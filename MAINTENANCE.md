# BeyondBig maintenance

## Current operating state

The public directory shows 273 candidate records. All remain `verified=false`, and a company listing does not mean the details or hiring are confirmed. Six automatic Greenhouse feeds are configured: Zenoti, Yext, HighRadius, Druva, Turing, and Fulcrum GT; check `data/sources.json` before changing monitor coverage.

## Daily

- Check the GitHub Actions scheduled update and test jobs. Confirm the update ran on the default branch and inspect its commit; confirm the connected Vercel deployment uses that commit.
- Check `/health`. HTTP 200 means every configured feed has a successful result in the last 36 hours. No configured feeds or stale/failed checks return HTTP 503.
- Review every Open status and its evidence. Automatic statuses expire after 48 hours; manual evidence expires after 14 days or its deadline.

## Weekly

- Run `python -m pytest -q`, `python scripts\validate.py`, `python scripts\check_links.py`, and `python scripts\careers_check.py`.
- Review confirmed broken links and redirects to different domains. Check blocked, timed-out, rate-limited, or robots-disallowed URLs manually; do not call those broken based on the automated check.
- Review candidate rows before changing verification or hiring fields. Do not mark a hiring status Open based only on the presence of a careers page.

## Monthly

- Reconfirm company presence and official careers links from the company's own site.
- Audit pinned Python packages with `python -m pip_audit -r requirements.txt`.
- Check responsive layouts at 360, 768, and 1280 pixels; keyboard access, focus, contrast, status wording, and security headers.
- Run Lighthouse against the deployed site and record actual results. Do not substitute estimates.

## When an update fails

1. Keep the existing `data/jobs.json`; the updater validates the full replacement before its atomic replace.
2. Read the workflow log and the updater's explicit rejection reason.
3. Check source ownership, timeouts, HTTP status, content type, response structure, date values, failure ratio, and total-job drop. A failed company must not turn into No openings.
4. Fix or remove only a source that has been rechecked from the company's official site; never guess a board token.
5. Re-run `python -m pytest -q`, `python scripts\validate.py`, `python scripts\jobs_update.py`, and `python scripts\careers_check.py` with verified configuration before allowing another publish.
6. If a valid update cannot be produced, leave the prior file in place and let stale statuses become Not confirmed.
