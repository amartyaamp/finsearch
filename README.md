# FinSearch — Historical Base-Rate & Pattern Explorer

A similarity search engine for financial time series data. FinSearch uses **FAISS** vector indexing and **Z-score normalization** on close and volume to find historical windows across indexed instruments that match the *shape* of a query window, returning each match's `instrument`, `bars`, and empirical forward `outcome` base rates directly from the backend. FinSearch is an analytical base-rate explorer, not a price predictor or investment advice.

---

## Architecture Overview

```
┌───────────────────────────────────────────────────────┐
│        Next.js Frontend & BFF Showcase Proxy          │
│  frontend/src/app/api/backend/[...path]/route.ts      │
│  Injects FINSEARCH_SHOWCASE_API_KEY & Client IP       │
└───────────────────────┬───────────────────────────────┘
                        │ HTTP + X-API-Key
┌───────────────────────▼───────────────────────────────┐
│                    REST API Layer                     │
│          FastAPI (Python) — api/main.py               │
│  auth.py (API keys & rate limits) · price_store.py    │
│  Routes: /health, /api/keys, /index, /search,         │
│          /search/symbol, /ohlcv                       │
└───────────────────────┬───────────────────────────────┘
                        │ ctypes FFI
┌───────────────────────▼───────────────────────────────┐
│               C++ Service Core (libfin_search_core)   │
│  service_core  ←→  engine  ←→  faiss_index_backend    │
│  (thread-safe)     (Z-score)      (FAISS + v2 .meta)  │
└───────────────────────┬───────────────────────────────┘
                        │
┌───────────────────────▼───────────────────────────────┐
│                  CLI (fin_search)                     │
│    index <csv> <out.faiss> <instrument>               │
│    search <index.faiss> <query.csv>                   │
└───────────────────────────────────────────────────────┘
```

### Key Features

- **Complete Matches (`#3`–`#5`)**: Every search match includes `instrument`, `start_date`, `end_date`, `distance`, `confidence_score`, `bars` (from `<index_path>.prices.csv` via `PriceStore`), and `outcome` (`{ pct, bars }` over `outcome_days`, or `null` if fewer than `outcome_days` bars follow in stored history).
- **Nifty 50 Pre-indexed Universe**: `scripts/pre_index.py` builds a 5-year index across **52 instruments** — Nifty 50 (`^NSEI`), Bank Nifty (`^NSEBANK`), and all 50 Nifty 50 constituents (`nifty.faiss`, `v2` `nifty.faiss.meta`, and `nifty.faiss.prices.csv`) during the backend Docker build.
- **Self-Match Exclusion (`#19`)**: Overlap-based self-match filtering in C++ (`QueryExclusion`) and FastAPI ensures querying an indexed instrument excludes its own current or overlapping window.
- **Minimalistic Chart UX**: Consolidated `?` help popover, edge-locked base-100 Pattern Overlay (`fixLeftEdge` / `fixRightEdge`), `⤢` fullscreen mode, crosshair OHLCV and `%` readouts, `6M / 1Y / 3Y / 5Y` Price Chart timeframes, and mobile-responsive layouts (`375px+`).
- **API Key Auth & Rate Limiting (`#6`)**: Direct API endpoints (`/search`, `/search/symbol`, `/ohlcv`) require `X-API-Key` or `Authorization: Bearer <key>` with per-key daily UTC rate limits. Admin endpoints (`/index`, `/api/keys`) require `FINSEARCH_ADMIN_KEY`.
- **Frictionless Public Showcase**: The Next.js BFF route (`/api/backend/*`) proxies `GET /health`, `GET /ohlcv`, `GET /symbols/search`, and `POST /search/symbol` using the server-side `FINSEARCH_SHOWCASE_API_KEY` and enforces per-visitor-IP daily limits (`X-Showcase-Client-IP`), so web visitors never need an API key.

### Source Layout

```
finsearch/
├── src/
│   ├── main.cpp                    # CLI entry point (index / search commands)
│   ├── engine.cpp / .h             # Z-score normalisation + window slicing
│   ├── faiss_index_backend.cpp/.h  # FAISS FlatL2 index + v2 metadata
│   ├── index_backend.h             # Abstract IndexBackend interface
│   ├── service_core.cpp / .h       # Thread-safe C++ service wrapper
│   ├── c_api.cpp / .h              # C ABI exposed for Python FFI
│   ├── csv_parser.cpp / .h         # CSV row parsing
│   ├── csv_data_source.cpp/.h      # DataSource impl reading from CSV
│   └── data_source.h               # Abstract DataSource interface
├── api/
│   ├── main.py                     # FastAPI application
│   ├── auth.py                     # API key issuance, auth & rate limiting
│   ├── price_store.py              # PriceStore seam, CsvPriceStore & match assembly
│   ├── fin_search_bind.py          # Python ctypes bindings to libfin_search_core
│   ├── requirements.txt            # Python runtime & test dependencies
│   └── tests/
│       └── test_api.py             # Python API integration tests
├── frontend/
│   ├── src/                        # Next.js 16 showcase UI + BFF proxy route
│   ├── Dockerfile                  # Standalone Next.js production container
│   └── railway.toml                # Frontend Railway service config
├── docs/
│   └── research/
│       └── indian-retail-positioning.md  # Market research & positioning notes
├── scripts/
│   ├── pre_index.py                # Pre-indexes 5y Nifty 50, Bank Nifty & constituents
│   └── run_local_ci.sh             # One-shot local Docker build + test script
├── tests/                          # C++ GoogleTest suite
├── Dockerfile                      # Backend image (FAISS + C++ + Python + pre-index)
├── docker-compose.yml              # Full-stack local backend + frontend containers
└── railway.toml                    # Backend Railway service config
```

---

## Quick Start — Local Full Stack (Docker Compose)

1. Build and start both backend (`:8000`) and frontend (`:3000`):
   ```bash
   docker compose up --build -d
   ```
2. Open the showcase UI at **[http://localhost:3000](http://localhost:3000)** (no API key required).
3. Verify the API endpoints:
   ```bash
   # Public health check
   curl -sf http://localhost:8000/health

   # Direct API requires an API key (returns 401)
   curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:8000/search/symbol \
     -H "Content-Type: application/json" -d '{"symbol":"^NSEI"}'

   # Public showcase BFF proxy works without a user key (returns 200)
   curl -sf -X POST http://localhost:3000/api/backend/search/symbol \
     -H "Content-Type: application/json" \
     -d '{"symbol":"^NSEI","window_size":60,"k_neighbors":3,"outcome_days":20}'
   ```
4. Stop containers:
   ```bash
   docker compose down
   ```

---

## Quick Start — Local CI (Docker)

Builds the backend image (including `scripts/pre_index.py`) and runs both `fin_search_test` and `pytest /workspace/api/tests/test_api.py`:

```bash
chmod +x scripts/run_local_ci.sh
./scripts/run_local_ci.sh
```

Or run manually:
```bash
docker build -t fin_search .
docker run --rm fin_search
```

For frontend lint & production build:
```bash
cd frontend && npm ci && npm run lint && npm run build
```

---

## Environment Variables

### Backend (`api/main.py` & `api/auth.py`)

| Variable | Description | Default |
|---|---|---|
| `FIN_INDEX_PATH` | Path to `.faiss` index (expects `.meta` and `.prices.csv` alongside) | `/app/nifty.faiss` |
| `FINSEARCH_SHOWCASE_API_KEY` | Server-only shared key accepted from the Next.js BFF | *(unset — fail closed)* |
| `FINSEARCH_ADMIN_KEY` | Admin key protecting `POST /index` and `POST /api/keys` (`X-Admin-Key`) | *(unset — fail closed)* |
| `FINSEARCH_API_KEYS` | Optional comma-separated static `free`-tier API keys | `""` |
| `FINSEARCH_RATE_LIMIT_DAILY` | Daily UTC request limit per `free`-tier API key | `100` |
| `FINSEARCH_SHOWCASE_IP_DAILY_LIMIT` | Daily UTC request limit per visitor IP via showcase proxy | `100` |
| `FINSEARCH_ALLOW_PUBLIC_KEY_ISSUANCE` | Set `true` to allow rate-limited unauthenticated `POST /api/keys` when `FINSEARCH_ADMIN_KEY` is unset | `false` |
| `FINSEARCH_KEYS_FILE` | Optional JSON file path to persist dynamically issued keys | *(in-memory)* |

### Frontend (`frontend/src/app/api/backend/[...path]/route.ts`)

| Variable | Description | Default |
|---|---|---|
| `API_URL` | Internal backend base URL used by the Next.js BFF | `http://localhost:8000` |
| `FINSEARCH_SHOWCASE_API_KEY` | Server-only shared secret forwarded as `X-API-Key` (never `NEXT_PUBLIC_*`) | *(unset — returns 503)* |

> `docker-compose.yml` supplies `local-dev-showcase-key` and `local-dev-admin-key` defaults for local development; override them with strong random secrets in production.

---

## REST API Reference

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | Public | Returns `index_loaded`, `price_history_loaded`, `vectors`, and `instruments` |
| `POST` | `/api/keys` | Admin (`X-Admin-Key`) | Issues a new `free`-tier API key (`fs_...`) |
| `POST` | `/index` | Admin (`X-Admin-Key`) | Indexes canonical OHLCV CSV (`Date,Open,High,Low,Close,Volume`) for an `instrument` |
| `POST` | `/search` | `X-API-Key` | Searches raw `[close, volume]` query features with optional self-match exclusion; returns complete matches |
| `POST` | `/search/symbol` | `X-API-Key` | Fetches recent bars via `yfinance`, excludes overlapping self-matches, and returns complete matches |
| `GET` | `/ohlcv` | `X-API-Key` | Fetches deduplicated OHLCV bars (`period`: `6mo`, `1y`, `3y`, `5y`, or `from_date`/`to_date`) |

### `POST /search/symbol` Example
```json
{
  "symbol": "^NSEI",
  "window_size": 60,
  "k_neighbors": 5,
  "outcome_days": 20
}
```

**Response:**
```json
{
  "status": "success",
  "results": [
    {
      "instrument": "^NSEI",
      "start_date": "2023-03-01",
      "end_date": "2023-05-26",
      "distance": 1.23,
      "confidence_score": 87.5,
      "bars": [{ "time": "2023-03-01", "open": 17360.1, "high": 17467.75, "low": 17345.25, "close": 17450.9, "volume": 280000 }],
      "outcome": { "pct": 4.12, "bars": [] }
    }
  ]
}
```

---

## Railway Deployment

FinSearch includes dedicated Railway service configurations:
- **Backend service** (repo root): configured by `railway.toml` (`Dockerfile`, `startCommand`, `healthcheckPath = "/health"`). Set `FINSEARCH_SHOWCASE_API_KEY` and `FINSEARCH_ADMIN_KEY` as service variables.
- **Frontend service** (`frontend/` root directory): configured by `frontend/railway.toml` (`frontend/Dockerfile`, `healthcheckPath = "/"`). Set `API_URL` (e.g. `http://<backend-private-domain>:<port>`) and the matching `FINSEARCH_SHOWCASE_API_KEY`.

---

## CI/CD

GitHub Actions (`.github/workflows/ci.yml`) runs on every push and pull request:
- **Frontend job**: `npm ci`, `npm run lint`, and `npm run build` in `frontend/`.
- **Backend job**: builds `Dockerfile` (including C++ build and `scripts/pre_index.py`) and runs `fin_search_test && pytest /workspace/api/tests/test_api.py`.
