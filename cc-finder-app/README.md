# Async Transfer Finder — Santa Ana / Santiago Canyon (RSCCD)

Find fully-online, asynchronous community-college sections that satisfy Cal-GETC/IGETC
requirements, with RateMyProfessors ratings attached. Includes a progress audit:
enter your AP scores + completed courses and see which GE areas you've cleared and
what's left, each gap paired with open sections.

## What's inside

```
backend/                 FastAPI service (does the scraping browsers can't)
  app.py                 API endpoints
  colleges/              one adapter per district — add colleges here
    base.py              interface every college implements
    rsccd.py             Santa Ana + Santiago Canyon (Ellucian Colleague)
  assist_client.py       assist.org Cal-GETC/IGETC course lists
  rmp.py                 RateMyProfessors lookup  (see ToS note below)
  ge_audit.py            AP + course -> fulfilled/remaining areas
frontend/index.html      single-page UI that calls the backend
render.yaml              one-click-ish deploy to Render
```

## Run locally

```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # optional
pip install -r requirements.txt
uvicorn app:app --reload --port 8099
```

Then open **http://localhost:8099** in your browser — the backend serves the page
*and* the data on that one address, so there's nothing else to start.

Interactive API docs: http://localhost:8099/docs

## Deploy (free, one service)

The backend serves the frontend too, so you deploy a single service and get one URL.

1. Put this project on GitHub (the repo root should contain `render.yaml`, `backend/`,
   and `frontend/`).
2. On Render (render.com, free, no card): **New → Blueprint**, pick the repo. It reads
   `render.yaml` and deploys everything. Wait for the build to finish.
3. Open the service URL Render gives you — the app is live. Share that URL.

Free tier sleeps after ~15 min idle; the first request after a nap takes 30–60s while
it wakes up. Also runs anywhere that takes a Dockerfile (Fly.io, Railway, Cloud Run) —
see `backend/Dockerfile`.

## Add another college later (e.g. Ohlone)

1. Create `backend/colleges/ohlone.py` with an `OhloneAdapter(CollegeAdapter)` that
   fills `list_terms()` and `search_sections()` plus a `CollegeMeta`.
2. Register it in `backend/colleges/__init__.py` (two commented lines show where).
3. Nothing else changes — the API and UI pick it up automatically.

Note: Ohlone's registration server (port 8443) refused connections from common cloud
IPs during testing. You may need to run that adapter from a residential IP / proxy, or
have the browser fetch it. That's the open engineering task for Ohlone specifically.

## Important caveats

- **RateMyProfessors** has no official public API; `rmp.py` uses their site's GraphQL
  endpoint, which is against their Terms of Service. Fine-ish for personal/small use;
  reconsider before running a high-traffic public service, or make RMP optional.
- These are **unofficial scraped endpoints**. If RSCCD or assist.org change their
  sites, the matching adapter needs a patch. Budget for occasional maintenance.
- **Not official advice.** Always confirm against assist.org and a counselor before
  registering. Area 4 "two different disciplines" and major-prep AP substitutions in
  particular deserve a human check.
- Data is cached (sections 30 min, assist lists 24 h) to be polite to the upstreams.
```
