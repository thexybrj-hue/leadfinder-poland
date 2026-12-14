# LeadFinder Poland

**Autonomous B2B prospect discovery and evidence-based qualification for AI automation services.**

An MVP for a technical recruitment assignment. Starting target: real estate agencies in Poznań, Poland. The pipeline discovers companies, checks public website signals, scores observable fit, stores unique prospects, and produces a dashboard, CSV and execution summary. Optional LLM enrichment proposes conditional automation use cases. No outreach is performed.

## Quick start (Docker + n8n)

Requirements: Docker Desktop (or Docker Engine with Compose), internet for downloading images/dependencies; no API key for demo. Open a terminal in this directory (the directory with `compose.yaml`).

```bash
docker compose up -d --build
docker compose ps
```

1. Open http://localhost:8000/health — expect `{"status":"ok"}`.
2. Open http://localhost:5678 and create a local n8n owner account if prompted.
3. Create a workflow → menu → Import from File → choose `workflows/leadfinder.n8n.json`.
4. Open **Search Configuration**. Default is `mode: 'demo'`, city `poznan`, batch 6, refresh 7 days, AI off. Keep this for the first run.
5. Click Execute workflow (Manual Trigger). Open the **Check Run and Summarize** node output.
6. Open http://localhost:8000/ (refresh if already open). Expand evidence and optionally export CSV.
7. Execute again. In a clean database the first run finds 5 source records, 1 duplicate, 4 new companies, and 1 expected robots restriction; the second run stores 0 new and skips 4 fresh records.
8. For actual discovery, set `mode: 'live'` in the configuration node, keep `ai: false`, and execute once. Open http://localhost:8000/?mode=live. Check source policy and availability before using live mode. If live works, publish/activate the workflow to run daily at 09:00 Europe/Warsaw. The containers must be running; do not activate demo for real use.

The `http://lead-api:8000/run` URL is the Docker network service name. It is not the host browser URL. If running n8n outside Docker, change it to the reachable API host (for a host-local n8n use `http://127.0.0.1:8000/run`). n8n Cloud cannot reach your local service without a secure deployment; do not expose this unauthenticated MVP to the internet.

To stop: `docker compose down` (retains named volumes). **Only for resetting all local demo data and the n8n account/workflow**, `docker compose down -v` deletes volumes; re-import afterward. Prefer `refresh_days: 0` for a reanalysis instead of deleting data.

## Run without Docker or n8n

Python 3.11+ (local tests used Python 3.13; Docker uses 3.12). Create an environment:

```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell (instead of the line above)
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m leadfinder --mode demo
python -m leadfinder --mode demo
python -m uvicorn leadfinder.app:app --host 127.0.0.1 --port 8000
```

Open http://localhost:8000/ for the stored results. Open http://localhost:8000/docs to invoke `POST /run` interactively (Try it out). Or in a separate terminal:

```bash
curl -X POST http://localhost:8000/run -H 'Content-Type: application/json' -d '{"mode":"demo","city":"poznan","max_leads":6,"refresh_days":7,"ai":false}'
```

On Windows PowerShell use Swagger UI to avoid shell quoting differences. CLI and API share `data/leads.sqlite3` by default; run only one writer at a time (the server serializes its own `/run` requests, not independent CLI processes).

## Live mode and optional AI

### Live discovery using local OpenStreetMap extracts

The default Docker configuration uses local OpenStreetMap
PBF extracts from Geofabrik.

To prepare live discovery for Poznań, run the following
commands in Windows PowerShell:

```powershell
New-Item -ItemType Directory -Force -Path .\osm-data
curl.exe -L "https://download.geofabrik.de/europe/poland/wielkopolskie-latest.osm.pbf" -o ".\osm-data\wielkopolskie-latest.osm.pbf"
docker compose up -d --build
```

The dataset is mounted as a read-only Docker volume.
The osmium library processes local OpenStreetMap data.

Set the n8n Search Configuration to:

- mode: live
- city: poznan
- max_leads: 6
- refresh_days: 7
- ai: false

### Verified live results

- 24 unique candidates discovered
- 6 companies processed in the initial batch
- 3 high-priority prospects
- 2 prospects requiring review
- 1 prospect with insufficient website data
- Initial execution time: 94.27 seconds

The pipeline handles unavailable websites without losing
other results. Local OSM extracts require periodic updates.

Live discovery has been verified for Poznań.

Optional: copy `.env.example` to `.env`, add your own `OPENAI_API_KEY` and optionally `OPENAI_MODEL`, then `docker compose up -d --build` and set `ai: true` in the workflow. For local Python, export those environment variables in your shell (the app does not load `.env` automatically). OpenAI API billing is separate from ChatGPT subscriptions. Set `refresh_days: 0` for a one-time re-analysis of previously cached records, then return it to 7. AI runs only for live, sufficiently evidenced leads with opportunity signals; it receives only predefined evidence labels, no raw HTML, company names, URLs or contact details. If missing key, invalid model output or API error, rule-based hypotheses remain. AI never calculates the score. Demo does not call the model even if enabled.

## Architecture

```mermaid
flowchart TD
  A[Manual trigger] --> C[Configuration]
  B[Schedule 09:00 Europe/Warsaw] --> C
  C --> D[n8n HTTP POST /run]
  D --> E[Python: OSM discovery]
  E --> F[Normalize, deduplicate, skip fresh]
  F --> G[Bounded website evidence]
  G --> H[Deterministic scoring]
  H --> I[Optional LLM hypotheses]
  I --> J[(SQLite upsert + run history)]
  J --> K[Dashboard / JSON / CSV]
  J --> L[n8n summary / failure status]
```

n8n owns the trigger, input configuration and orchestration. Python owns testable domain logic and data persistence. SQLite avoids an additional database server for this single-instance MVP. The read-only FastAPI dashboard is the output for a sales or BA user, not an extra CRM dependency.

| Score feature | Points | Interpretation |
|---|---:|---|
| Matching source category | 25 | Real estate agency tag, not independently verified |
| Public HTML homepage retrieved | 10 | Inspectable website |
| Listing/offer link | 25 | Potential catalogue workflow |
| Multi-field HTML form | 20 | Possible incoming enquiry workflow; may be another kind of form |
| Alternate language links | 10 | Potential multilingual service |
| Contact link | 10 | Public contact channel |

Score is a heuristic observed-fit index (not probability of purchase, not verified demand). `high` ≥70 with accessible data; `review` <70 with accessible data; `insufficient_data` for missing/unreachable/partially inspected websites. Even 100 means all heuristic signals were observed, not a confirmed sale. The score is a sum of source-linked evidence, making it explainable and reproducible. Initial weights are hypotheses, not a trained or validated commercial model.

## API

| Method | Route | Description |
|---|---|---|
| GET | `/health` | Process readiness |
| POST | `/run` | Discovery and qualification; returns run summary |
| GET | `/leads?mode=demo` | Structured data |
| GET | `/runs?mode=demo` | Last 20 run summaries |
| GET | `/export.csv?mode=demo` | Spreadsheet-compatible export |
| GET | `/?mode=demo` | HTML dashboard (`mode=live` for actual data) |

`POST /run` accepts `mode`, `city`, `max_leads` (1–12), `refresh_days` (0–90), `ai` (boolean). A running job returns 409 to a concurrent request; source failures return a persisted summary with status `failed` (n8n throws on it); partial results are saved and labeled. Keep the single API worker.

## Tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests cover deduplication, scoring, missing/blocked websites, reanalysis, batch progress, source failure, mocked live source, one-candidate isolation, private IP checks, mocked AI and fallback, API validation, concurrency guard, CSV. `examples/` contains actual locally generated **synthetic** run outputs and a static dashboard snapshot. These are not verified real prospects.

## Trade-offs and limitations

- OSM data may be stale, incomplete or incorrect. A bounding box can include neighboring towns. Domain-based deduplication may merge branches sharing a site, miss duplicate companies with multiple domains, or create a separate entry if a previously website-less agency later gets a domain. Production needs legal-entity identifiers or identity resolution and lifecycle rules.
- Static HTML only; JavaScript-rendered content, some languages, PDFs and unusual links are missed. Forms may not be lead forms. No inferred absence of automation. No external outreach, no automated sales communications.
- Website crawling is bounded (robots check, max homepage + one contact page, 3 concurrent companies, redirects restricted to same normalized domain, request timeout and size limit). The MVP's robots parser is basic and shares a policy for same-domain www redirects; site-specific terms and more complete origin-specific policy need review. Never bypass blocks. Public business names/domains can still identify sole proprietors; data minimization is not a legal determination.
- Network checks reject private/non-global resolved addresses; DNS can change between validation and the HTTP connection, so this is not hardened SSRF protection. Before production, add an egress proxy / network policy and IP pinning, authentication, rate limiting, secret management, observability and retention controls. Localhost binding only; no public service deployment. No credentials in source.
- Only one API process is supported. A partial website is cached for the same 7-day TTL as other records; improve with error-specific retry scheduling. n8n records run summaries, but there is no alerting integration. No validated lead conversion metrics, production SLA, or legal approval. Actual website/source response times vary; timeouts are best-effort, not a whole-job hard deadline.
- Docker, n8n, local OSM discovery and live website qualification have been verified on Windows Docker Desktop. OpenAI enrichment and unattended scheduled execution remain unverified. This is a functional MVP, not a production-ready service.

## Documentation and references

- `docs/START_UA.md` — Ukrainian quick start and acceptance checklist.
- https://wiki.openstreetmap.org/wiki/Tag:office%3Destate_agent
- https://www.openstreetmap.org/copyright (OSM attribution, ODbL)
- https://dev.overpass-api.de/overpass-doc/en/preface/commons.html (resource policy)
- https://wiki.openstreetmap.org/wiki/Overpass_API (instance-specific policy)
- https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.scheduletrigger/
- https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.httprequest/
- https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses

Source data attribution: © OpenStreetMap contributors; ODbL. Review obligations for redistributed databases and derived datasets separately from code. The bundled demo records are synthetic. AI assisted in design, implementation and documentation; review and reproduce the code before presenting it as your work.
