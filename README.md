# FinSearch

**Reverse search for stock charts — retrieve historical price & volume shapes that match today, and inspect how they played out.**

👉 **Live demo (free, no login):** [https://finsearch-orpin.vercel.app/](https://finsearch-orpin.vercel.app/)

Pick any stock or index (NSE, BSE, or global like `AAPL` / `MSFT`). FinSearch compares its last **60 trading days** of price & volume shape against **5 years of historical data across 104 Indian stocks & indices (15 sectors, ~115,000 windows)**, overlays the closest past setups, and shows how each matched stock actually moved `5–60` trading days later.

> **Note:** FinSearch is a **time-series retrieval & chart search engine**, not a price predictor or investment advice.

---

## Highlights

- **Single-pass C++ FAISS engine:** Z-score normalization compares chart *shape* regardless of ₹/$ price level, with `faiss::IDSelector` query-time filtering.
- **Same Sector / Same Stock / All:** Filter matches to the same NSE industry (Banking, IT, Auto, New-Age Tech, Defense & Railways, Pharma, FMCG, Real Estate, etc.) or the stock's own past history — with automatic self-match exclusion.
- **What happened later:** Overlays each historical match's actual post-match follow-through (`20d later` by default) right on the chart.
- **TradingView-style chart:** Zoom/pan, fullscreen (`⤢`), crosshair OHLCV & `%` readouts, and `6M / 1Y / 3Y / 5Y` price history.
- **Fast API + frictionless web UI:** Direct REST endpoints protected by API keys & daily rate limits; public web demo proxied server-side with zero login.

---

## Run Locally

```bash
docker compose up --build -d
```

Open **[http://localhost:3000](http://localhost:3000)** in your browser.
Stop with `docker compose down`.

---

<details>
<summary><strong>Developer Reference (Architecture, API, Env Vars & Tests)</strong></summary>

### Stack
- **C++ Core (`src/`):** FAISS FlatL2 index, Z-score normalization, `v2` metadata, single-pass `faiss::IDSelector` instrument allowlist & self-match overlap exclusion, exposed via C ABI.
- **Python API (`api/`):** FastAPI server, `yfinance` live quotes & autocomplete, `CsvPriceStore`, NSE sector metadata (`api/sectors.py`), API key auth & daily UTC rate limiting.
- **Frontend (`frontend/`):** Next.js 16 + TradingView Lightweight Charts + server-side BFF proxy (`/api/backend/*`).

### Key Endpoints
| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| `GET` | `/health` | Public | Index, instrument & sector metadata |
| `POST` | `/search/symbol` | `X-API-Key` | Search by ticker (`scope`: `all`, `same_sector`, `same_stock`; or `instruments`/`sector`) |
| `POST` | `/search` | `X-API-Key` | Search raw `[close, volume]` features with optional `instruments`, `sector`, and self-match exclusion |
| `GET` | `/ohlcv` | `X-API-Key` | OHLCV candles (`period`: `6mo`, `1y`, `3y`, `5y`) |
| `GET` | `/symbols/search` | `X-API-Key` | Live NSE/BSE/global ticker autocomplete |
| `POST` | `/index` | `X-Admin-Key` | Index a CSV for an instrument |
| `POST` | `/api/keys` | `X-Admin-Key` | Issue a rate-limited API key |

### Environment Variables
- **Backend:** `FINSEARCH_SHOWCASE_API_KEY`, `FINSEARCH_ADMIN_KEY`, `FINSEARCH_TRUST_PROXY=true`, optional `FINSEARCH_API_KEYS`, `FINSEARCH_RATE_LIMIT_DAILY` (default `100`), `FINSEARCH_SHOWCASE_IP_DAILY_LIMIT` (default `100`).
- **Frontend:** `API_URL`, `FINSEARCH_SHOWCASE_API_KEY` (server-only, never `NEXT_PUBLIC_*`).

### Deployment & CI
- GitHub Actions (`.github/workflows/ci.yml`) runs frontend lint/build, C++ GTest + Python pytest in Docker, and publishes `ghcr.io/amartyaamp/finsearch:latest` (plus triggers optional `RENDER_DEPLOY_HOOK_URL`).
- Container / service configs included in `Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `railway.toml`, and `frontend/railway.toml`.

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
