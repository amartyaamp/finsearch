# FinSearch

**Find historical stock chart shapes that match today — and see what actually happened next.**

👉 **Try it live (free, no login):** [https://finsearch-orpin.vercel.app/](https://finsearch-orpin.vercel.app/)

Pick any stock or index (NSE, BSE, or global like `AAPL` / `MSFT`). FinSearch compares its last **60 trading days** of price & volume shape against **5 years of historical data** (Nifty 50 companies, Nifty 50, and Bank Nifty — ~60,000 windows), overlays the closest past setups, and shows how each matched stock actually moved over the following 5–60 trading days.

> **Note:** FinSearch is a **historical base-rate explorer**, not a price predictor or investment advice.

---

## Highlights

- **Shape-based matching:** Z-score normalization compares chart *shape* regardless of ₹/$ price level, powered by a fast C++ FAISS index.
- **No self-matches:** Automatically excludes overlapping windows on the same stock.
- **What happened later:** Overlays each historical match's actual post-match follow-through (`20d later` by default) right on the chart.
- **TradingView-style chart:** Zoom/pan, fullscreen (`⤢`), crosshair OHLCV & `%` readouts, and `6M / 1Y / 3Y / 5Y` price history.
- **No login required:** Public web UI routes through a rate-limited server-side proxy while keeping direct API access protected by API keys.

---

## Run Locally

```bash
docker compose up --build -d
```

Open **[http://localhost:3000](http://localhost:3000)** in your browser.
Stop with `docker compose down`.

---

## Deploy Free ($0/mo)

- **Backend (Render Free — Existing Docker Image):** Pulls the pre-built public image `ghcr.io/amartyaamp/finsearch:latest` (built by GitHub Actions, ~148 MiB runtime RAM) with `FINSEARCH_SHOWCASE_API_KEY`, `FINSEARCH_ADMIN_KEY`, and `FINSEARCH_TRUST_PROXY=true`.
- **Frontend (Vercel Hobby — free):** Import this repo with Root Directory set to `frontend`, and set `API_URL` + `FINSEARCH_SHOWCASE_API_KEY`.
- *(Railway configs are also included in `railway.toml` and `frontend/railway.toml`.)*

---

<details>
<summary><strong>Developer Reference (Architecture, API, Env Vars & Tests)</strong></summary>

### Stack
- **C++ Core (`src/`):** FAISS FlatL2 index, Z-score normalization, `v2` metadata, overlap-based self-match exclusion, exposed via C ABI.
- **Python API (`api/`):** FastAPI server, `yfinance` live quotes & autocomplete, `CsvPriceStore`, API key auth & daily UTC rate limiting.
- **Frontend (`frontend/`):** Next.js 16 + TradingView Lightweight Charts + server-side BFF proxy (`/api/backend/*`).

### Key Endpoints
| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| `GET` | `/health` | Public | Index & instrument status |
| `POST` | `/search/symbol` | `X-API-Key` | Search by ticker (returns matches, bars, outcomes) |
| `GET` | `/ohlcv` | `X-API-Key` | OHLCV candles (`period`: `6mo`, `1y`, `3y`, `5y`) |
| `GET` | `/symbols/search` | `X-API-Key` | Live NSE/BSE/global ticker autocomplete |
| `POST` | `/index` | `X-Admin-Key` | Index a CSV for an instrument |
| `POST` | `/api/keys` | `X-Admin-Key` | Issue a rate-limited API key |

### Environment Variables
- **Backend:** `FINSEARCH_SHOWCASE_API_KEY`, `FINSEARCH_ADMIN_KEY`, `FINSEARCH_TRUST_PROXY=true`, optional `FINSEARCH_API_KEYS`, `FINSEARCH_RATE_LIMIT_DAILY` (default `100`), `FINSEARCH_SHOWCASE_IP_DAILY_LIMIT` (default `100`).
- **Frontend:** `API_URL`, `FINSEARCH_SHOWCASE_API_KEY` (server-only, never `NEXT_PUBLIC_*`).

### Tests
```bash
# C++ + Python API tests inside Docker
./scripts/run_local_ci.sh

# Frontend lint & production build
cd frontend && npm ci && npm run lint && npm run build
```

</details>

---

## Roadmap & Docs

- Product roadmap: [docs/roadmap.md](docs/roadmap.md) · Open tasks: [GitHub Issues](https://github.com/amartyaamp/finsearch/issues)
- Domain glossary: [CONTEXT.md](CONTEXT.md) · Architecture notes: [docs/adr/](docs/adr/)
