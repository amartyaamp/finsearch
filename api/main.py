import math
import os
import sys
import threading
import time
from typing import Any, Dict, List, Literal, Optional, Tuple

from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import numpy as np
import pandas as pd
from pydantic import BaseModel, Field, field_validator, model_validator
import yfinance as yf

# Insert current directory into path so local modules import directly
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from auth import auth_service, require_admin_key, require_api_key, require_autocomplete_key
from fin_search_bind import FinSearchCore
from price_store import (
    CsvPriceStore,
    PriceStore,
    assemble_matches,
    load_bars_from_ohlcv_csv,
    validate_canonical_ohlcv_csv,
    validate_index_csv,
)
from sectors import (
    build_instrument_sector_map,
    get_sector,
    instruments_for_sector,
)

app = FastAPI(title="FinSearch API", description="Time Series Pattern Matcher Service")


def _sanitize_non_finite(obj: Any) -> Any:
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else str(obj)
    if isinstance(obj, dict):
        return {k: _sanitize_non_finite(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_non_finite(v) for v in obj]
    return obj


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    safe_errors = jsonable_encoder(_sanitize_non_finite(exc.errors()))
    return JSONResponse(status_code=422, content={"detail": safe_errors})

try:
    core: Optional[FinSearchCore] = FinSearchCore()
except Exception as e:
    core = None
    print(f"Warning: Failed to load libfin_search_core: {e}")

price_store: PriceStore = CsvPriceStore()
price_store_ready: bool = False
index_loaded: bool = False
vector_count: int = 0
active_window_size: int = 60
active_feature_count: int = 2


def _count_meta_vectors(meta_path: str) -> int:
    if not os.path.exists(meta_path):
        return 0
    try:
        with open(meta_path, "r", encoding="utf-8") as handle:
            lines = [line.strip() for line in handle]
        if not lines or lines[0] != "v2":
            return 0
        return sum(1 for line in lines[1:] if line)
    except OSError:
        return 0


def _resolve_index_candidates() -> List[str]:
    env_path = os.environ.get("FIN_INDEX_PATH", "").strip()
    if env_path:
        return [env_path]
    return [
        "/app/nifty.faiss",
        os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "nifty.faiss"
        ),
    ]


def load_startup_index() -> None:
    global price_store, price_store_ready, index_loaded, vector_count, active_window_size, active_feature_count
    price_store = CsvPriceStore()
    price_store_ready = False
    index_loaded = False
    vector_count = 0
    active_window_size = 60
    active_feature_count = 2

    if not core:
        return

    for idx_path in _resolve_index_candidates():
        if idx_path and os.path.exists(idx_path):
            ret = core.load_index(idx_path, 60)
            if ret == 0:
                index_loaded = True
                vector_count = _count_meta_vectors(f"{idx_path}.meta")
                prices_path = f"{idx_path}.prices.csv"
                if os.path.exists(prices_path):
                    try:
                        price_store.load(prices_path)
                        price_store_ready = price_store.has_data()
                    except Exception as exc:
                        print(
                            f"[FinSearch] Warning: Failed to load prices from {prices_path}: {exc}"
                        )
                        price_store_ready = False
                else:
                    print(
                        f"[FinSearch] Warning: Price history missing at {prices_path}; "
                        "index incomplete — rebuild with pre_index.py"
                    )
                    price_store_ready = False
                print(f"[FinSearch] Auto-loaded index from: {idx_path}")
            else:
                print(
                    f"[FinSearch] Warning: Failed to load index from {idx_path} (code {ret})"
                )
            break
    else:
        print("[FinSearch] No pre-built index found. Use POST /index to build one.")


load_startup_index()


class IndexRequest(BaseModel):
    source_path: str = Field(
        ..., min_length=1, description="Path to the source data file (e.g., CSV)"
    )
    instrument: str = Field(
        ..., min_length=1, description="Instrument identifier (e.g., ^NSEI)"
    )
    window_size: int = Field(60, ge=1, le=100)

    @field_validator("instrument")
    @classmethod
    def validate_instrument(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped or any(ch in value for ch in (",", "\n", "\r")):
            raise ValueError(
                "instrument must be a non-empty string without commas or newlines"
            )
        return stripped


class SearchRequest(BaseModel):
    query_features: List[List[float]] = Field(
        ..., description="List of feature sequences (e.g., [close_prices, volumes])"
    )
    k_neighbors: int = Field(5, ge=1, le=100)
    window_size: int = Field(60, ge=1, le=100)
    outcome_days: int = Field(20, ge=1, le=252)
    instrument: Optional[str] = None
    query_start_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    query_end_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    instruments: Optional[List[str]] = Field(
        None,
        description="Optional allowlist of indexed instruments to restrict matches to.",
    )
    sector: Optional[str] = Field(
        None,
        description="Optional sector name to restrict matches to (e.g., Auto, Banking, IT).",
    )

    @model_validator(mode="after")
    def validate_features(self) -> "SearchRequest":
        if not self.query_features:
            raise ValueError("query_features cannot be empty")
        for idx, feature_list in enumerate(self.query_features):
            if len(feature_list) != self.window_size:
                raise ValueError(
                    f"Feature list at index {idx} has length {len(feature_list)}, "
                    f"expected window_size {self.window_size}"
                )
            for val in feature_list:
                if not math.isfinite(val):
                    raise ValueError(
                        f"Feature list at index {idx} contains non-finite float value"
                    )

        if self.query_start_date is not None and self.query_end_date is not None:
            if self.query_start_date > self.query_end_date:
                raise ValueError(
                    "query_start_date must be less than or equal to query_end_date"
                )

        inst_cleaned = self.instrument.strip() if isinstance(self.instrument, str) else ""
        if inst_cleaned and (
            (self.query_start_date is None) != (self.query_end_date is None)
        ):
            raise ValueError(
                "Both query_start_date and query_end_date must be provided together "
                "when instrument date-range filtering is specified"
            )
        return self


class SymbolSearchRequest(BaseModel):
    symbol: str = Field(..., min_length=1)
    window_size: int = Field(60, ge=1, le=100)
    k_neighbors: int = Field(5, ge=1, le=100)
    outcome_days: int = Field(20, ge=1, le=252)
    scope: Literal["all", "same_sector", "same_stock"] = "all"
    instruments: Optional[List[str]] = None
    sector: Optional[str] = None

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("symbol must be a non-empty string")
        return stripped


class CreateKeyRequest(BaseModel):
    label: Optional[str] = Field(None, max_length=100)


@app.get("/health")
def health_check() -> Dict[str, Any]:
    instruments_list = price_store.instruments() if price_store_ready else []
    return {
        "status": "ok",
        "index_loaded": bool(core is not None and index_loaded),
        "price_history_loaded": bool(price_store_ready and price_store.has_data()),
        "vectors": int(vector_count),
        "instruments": instruments_list,
        "instrument_sectors": build_instrument_sector_map(instruments_list),
    }


@app.post("/api/keys", status_code=status.HTTP_201_CREATED)
def create_api_key(
    request: Request,
    response: Response,
    req: Optional[CreateKeyRequest] = Body(default=None),
) -> Dict[str, Any]:
    auth_service.authorize_key_issuance(request, response)
    label = req.label if req is not None else None
    return auth_service.issue_key(label=label)


@app.post("/index")
def build_index(
    req: IndexRequest,
    _auth: Dict[str, Any] = Depends(require_admin_key),
) -> Dict[str, Any]:
    global price_store_ready, index_loaded, vector_count, active_window_size, active_feature_count

    if not core:
        raise HTTPException(status_code=500, detail="C++ Core not loaded")
    if not os.path.exists(req.source_path):
        raise HTTPException(status_code=400, detail="Source file not found")

    try:
        validate_index_csv(req.source_path)
        bars = load_bars_from_ohlcv_csv(req.source_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if len(bars) < req.window_size:
        raise HTTPException(
            status_code=400,
            detail=f"Not enough valid rows ({len(bars)}) for window_size={req.window_size}",
        )

    try:
        ret = core.build_index_from_csv(req.source_path, req.instrument, req.window_size)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    if ret < 0:
        status_code = 400 if ret in (-1, -2) else 500
        raise HTTPException(
            status_code=status_code,
            detail=f"Failed to build index, error code: {ret}",
        )

    # Update in-memory PriceStore only (never overwrite pre-baked disk prices).
    price_store.add_bars(req.instrument, bars)
    price_store_ready = price_store.has_data()
    index_loaded = True
    active_window_size = req.window_size
    active_feature_count = 2
    vector_count += max(0, len(bars) - req.window_size + 1)

    return {
        "status": "success",
        "message": "Index built successfully",
        "instrument": req.instrument,
    }


def _resolve_allowed_instruments(
    explicit_instruments: Optional[List[str]],
    explicit_sector: Optional[str],
    available_instruments: List[str],
    scope: str = "all",
    query_symbol: Optional[str] = None,
) -> Tuple[Optional[List[str]], Optional[str]]:
    """Resolves query-time instrument allowlist from explicit filters or scope."""
    if explicit_instruments is not None:
        cleaned = [s.strip() for s in explicit_instruments if isinstance(s, str) and s.strip()]
        return cleaned, explicit_sector.strip() if isinstance(explicit_sector, str) and explicit_sector.strip() else None

    if explicit_sector and explicit_sector.strip():
        sec = explicit_sector.strip()
        return instruments_for_sector(sec, available_instruments), sec

    if scope == "same_stock" and query_symbol:
        return [query_symbol.strip()], get_sector(query_symbol)

    if scope == "same_sector" and query_symbol:
        sec = get_sector(query_symbol)
        if not sec:
            return [], None
        return instruments_for_sector(sec, available_instruments), sec

    return None, get_sector(query_symbol) if query_symbol else None


@app.post("/search")
def search_index(
    req: SearchRequest,
    _auth: Dict[str, Any] = Depends(require_api_key),
) -> Dict[str, Any]:
    if not core:
        raise HTTPException(status_code=500, detail="C++ Core not loaded")

    if (
        req.window_size != active_window_size
        or len(req.query_features) != active_feature_count
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Query dimension mismatch: expected {active_feature_count} "
                f"features of length {active_window_size}."
            ),
        )

    if not price_store_ready or not price_store.has_data():
        raise HTTPException(
            status_code=503,
            detail="index incomplete — rebuild with pre_index.py",
        )

    try:
        exclude_inst = (
            req.instrument.strip()
            if isinstance(req.instrument, str) and req.instrument.strip()
            else None
        )
        allowed_instruments, _applied_sector = _resolve_allowed_instruments(
            req.instruments,
            req.sector,
            price_store.instruments(),
        )
        search_kwargs: Dict[str, Any] = {}
        if exclude_inst:
            search_kwargs["exclude_instrument"] = exclude_inst
            search_kwargs["exclude_start_date"] = req.query_start_date
            search_kwargs["exclude_end_date"] = req.query_end_date
        if allowed_instruments is not None:
            search_kwargs["allowed_instruments"] = allowed_instruments

        raw_results = core.search(
            req.query_features,
            req.k_neighbors,
            req.window_size,
            **search_kwargs,
        )
        matches = assemble_matches(raw_results, price_store, outcome_days=req.outcome_days)
        return {"status": "success", "results": matches}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


def _clean_ohlcv_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.columns, pd.MultiIndex):
        df = df.copy()
        df.columns = df.columns.droplevel(1)
    else:
        df = df.copy()

    ohlc_cols = [col for col in ("Open", "High", "Low", "Close") if col in df.columns]
    if ohlc_cols:
        for col in ohlc_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df = df.dropna(subset=ohlc_cols)

    if "Volume" in df.columns:
        df["Volume"] = pd.to_numeric(df["Volume"], errors="coerce").fillna(0.0)
    else:
        df["Volume"] = 0.0

    return df


def _sort_and_dedupe_by_date(df: pd.DataFrame) -> Tuple[pd.DataFrame, Optional[List[str]]]:
    raw_dates: Any = None
    if "Date" in df.columns:
        raw_dates = df["Date"]
    elif "Datetime" in df.columns:
        raw_dates = df["Datetime"]
    elif isinstance(df.index, pd.DatetimeIndex):
        raw_dates = df.index
    elif not pd.api.types.is_numeric_dtype(df.index.dtype):
        raw_dates = df.index

    if raw_dates is None:
        return df, None

    parsed = pd.Series(pd.to_datetime(raw_dates, errors="coerce"), index=df.index)
    if not parsed.notna().any():
        return df, None

    valid_mask = parsed.notna()
    work = df.loc[valid_mask].copy()
    parsed_valid = parsed.loc[valid_mask]

    work["_finsearch_sort_ts"] = parsed_valid.values
    work["_finsearch_date_str"] = parsed_valid.dt.strftime("%Y-%m-%d").values
    work = work.sort_values("_finsearch_sort_ts", kind="mergesort")
    work = work.drop_duplicates(subset=["_finsearch_date_str"], keep="last")
    date_strings = work["_finsearch_date_str"].tolist()
    work = work.drop(columns=["_finsearch_sort_ts", "_finsearch_date_str"])
    return work, date_strings


_SELF_HISTORY_CACHE_TTL_SECONDS = 900.0
_SELF_HISTORY_CACHE_MAX_ENTRIES = 32
_self_history_cache: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_self_history_cache_lock = threading.Lock()


def _dataframe_to_ohlcv_bars(df: pd.DataFrame) -> List[Dict[str, Any]]:
    cleaned = _clean_ohlcv_dataframe(df)
    cleaned, date_strings = _sort_and_dedupe_by_date(cleaned)
    if cleaned.empty or not date_strings:
        return []

    bars: List[Dict[str, Any]] = []
    opens = cleaned["Open"].tolist()
    highs = cleaned["High"].tolist()
    lows = cleaned["Low"].tolist()
    closes = cleaned["Close"].tolist()
    volumes = cleaned["Volume"].tolist()

    for t_str, o, h, l, c, v in zip(date_strings, opens, highs, lows, closes, volumes):
        fo, fh, fl, fc, fv = float(o), float(h), float(l), float(c), float(v)
        if not (math.isfinite(fo) and math.isfinite(fh) and math.isfinite(fl) and math.isfinite(fc)):
            continue
        if not math.isfinite(fv):
            fv = 0.0
        bars.append(
            {
                "time": t_str,
                "open": fo,
                "high": fh,
                "low": fl,
                "close": fc,
                "volume": fv,
            }
        )
    return bars


def _get_cached_5y_bars(symbol: str) -> List[Dict[str, Any]]:
    key = symbol.strip().upper()
    now = time.monotonic()
    with _self_history_cache_lock:
        cached = _self_history_cache.get(key)
        if cached and (now - cached[0]) < _SELF_HISTORY_CACHE_TTL_SECONDS:
            return cached[1]

    df = yf.download(symbol, period="5y", progress=False)
    if df is None or df.empty:
        return []
    bars = _dataframe_to_ohlcv_bars(df)
    if bars:
        with _self_history_cache_lock:
            if len(_self_history_cache) >= _SELF_HISTORY_CACHE_MAX_ENTRIES:
                oldest = min(_self_history_cache.items(), key=lambda kv: kv[1][0])[0]
                _self_history_cache.pop(oldest, None)
            _self_history_cache[key] = (now, bars)
    return bars


def _normalize_windows_matrix(arr: np.ndarray, window_size: int) -> np.ndarray:
    """Vectorized Z-score normalization matching src/engine.cpp normalize_window."""
    windows = np.lib.stride_tricks.sliding_window_view(arr.astype(np.float64), window_size)
    means = windows.mean(axis=1, keepdims=True)
    stds = np.sqrt(((windows - means) ** 2).mean(axis=1, keepdims=True))
    stds = np.where(stds < 1e-5, 1.0, stds)
    return ((windows - means) / stds).astype(np.float32)


def _search_on_the_fly_same_stock(
    symbol: str,
    window_size: int,
    k_neighbors: int,
    outcome_days: int,
) -> List[Dict[str, Any]]:
    """Run exact C++-equivalent Z-score L2 search over a single stock's 5y history."""
    bars = _get_cached_5y_bars(symbol)
    if len(bars) < window_size:
        raise HTTPException(
            status_code=404,
            detail=f"Not enough historical data found for {symbol}",
        )

    # Need at least one non-overlapping earlier window before the last `window_size` bars
    max_start_idx = len(bars) - 2 * window_size
    if max_start_idx < 0:
        return []

    closes = np.array([b["close"] for b in bars], dtype=np.float64)
    volumes = np.array([b["volume"] for b in bars], dtype=np.float64)

    norm_c = _normalize_windows_matrix(closes, window_size)
    norm_v = _normalize_windows_matrix(volumes, window_size)
    all_vecs = np.concatenate([norm_c, norm_v], axis=1)  # shape: (n_windows, 2 * window_size)

    query_vec = all_vecs[-1]
    candidate_vecs = all_vecs[: max_start_idx + 1]

    # Exact squared L2 distance (matches FAISS IndexFlatL2)
    diff = candidate_vecs - query_vec
    dists = np.sum(diff * diff, axis=1, dtype=np.float64)

    k = min(k_neighbors, len(dists))
    if k <= 0:
        return []
    top_indices = np.argsort(dists)[:k]

    scale = float(2 * window_size)
    matches: List[Dict[str, Any]] = []
    norm_symbol = symbol.strip().upper()

    for idx_np in top_indices:
        idx = int(idx_np)
        dist = float(dists[idx])
        confidence = float(100.0 * math.exp(-dist / scale)) if scale > 0 else 0.0
        match_bars = bars[idx : idx + window_size]
        following = bars[idx + window_size : idx + window_size + outcome_days]

        outcome: Optional[Dict[str, Any]] = None
        if len(following) == outcome_days:
            first_open = float(following[0]["open"])
            last_close = float(following[-1]["close"])
            if first_open > 0 and math.isfinite(first_open) and math.isfinite(last_close):
                pct = ((last_close - first_open) / first_open) * 100.0
                outcome = {"pct": pct, "bars": following}

        matches.append(
            {
                "instrument": norm_symbol,
                "start_date": match_bars[0]["time"],
                "end_date": match_bars[-1]["time"],
                "distance": dist,
                "confidence_score": confidence,
                "bars": match_bars,
                "outcome": outcome,
            }
        )

    return matches


@app.post("/search/symbol")
def search_symbol(
    req: SymbolSearchRequest,
    _auth: Dict[str, Any] = Depends(require_api_key),
) -> Dict[str, Any]:
    if not core:
        raise HTTPException(status_code=500, detail="C++ Core not loaded")

    if req.window_size != active_window_size:
        raise HTTPException(
            status_code=400,
            detail=f"Only window_size={active_window_size} is currently supported by the active index.",
        )

    if not price_store_ready or not price_store.has_data():
        raise HTTPException(
            status_code=503,
            detail="index incomplete — rebuild with pre_index.py",
        )

    # Universal Same Stock: if symbol isn't pre-indexed, search its own 5y history on the fly
    indexed_upper = {inst.upper() for inst in price_store.instruments()}
    sym_upper = req.symbol.strip().upper()
    if (
        req.scope == "same_stock"
        and req.instruments is None
        and req.sector is None
        and sym_upper not in indexed_upper
    ):
        try:
            matches = _search_on_the_fly_same_stock(
                req.symbol, req.window_size, req.k_neighbors, req.outcome_days
            )
            return {
                "status": "success",
                "scope": req.scope,
                "sector": get_sector(req.symbol),
                "results": matches,
            }
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Failed to fetch data for symbol {req.symbol}: {str(exc)}",
            )

    try:
        df = yf.download(req.symbol, period="1y", progress=False)
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Failed to fetch data for symbol {req.symbol}: {str(exc)}",
        )

    if df is None or df.empty:
        raise HTTPException(
            status_code=404,
            detail=f"Not enough historical data found for {req.symbol}",
        )

    df = _clean_ohlcv_dataframe(df)
    df, date_strings = _sort_and_dedupe_by_date(df)
    if df.empty or len(df) < req.window_size:
        raise HTTPException(
            status_code=404,
            detail=f"Not enough historical data found for {req.symbol}",
        )

    df_window = df.tail(req.window_size)
    q_start_date: Optional[str] = None
    q_end_date: Optional[str] = None
    if date_strings and len(date_strings) >= req.window_size:
        window_dates = date_strings[-req.window_size:]
        q_start_date = window_dates[0]
        q_end_date = window_dates[-1]

    try:
        q_close = [float(val) for val in df_window["Close"].tolist()]
        q_vol = [float(val) for val in df_window["Volume"].tolist()]
    except KeyError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Required target columns missing from yfinance data: {str(exc)}",
        )

    if any(not math.isfinite(val) for val in q_close + q_vol):
        raise HTTPException(
            status_code=404,
            detail=f"Not enough finite historical data found for {req.symbol}",
        )

    query_features = [q_close, q_vol]

    try:
        allowed_instruments, resolved_sector = _resolve_allowed_instruments(
            req.instruments,
            req.sector,
            price_store.instruments(),
            scope=req.scope,
            query_symbol=req.symbol,
        )
        exclude_inst = req.symbol
        if sym_upper not in indexed_upper and sym_upper.endswith(".BO"):
            ns_twin = f"{sym_upper[:-3]}.NS"
            if ns_twin in indexed_upper:
                exclude_inst = ns_twin

        raw_results = core.search(
            query_features,
            req.k_neighbors,
            req.window_size,
            exclude_instrument=exclude_inst,
            exclude_start_date=q_start_date,
            exclude_end_date=q_end_date,
            allowed_instruments=allowed_instruments,
        )
        matches = assemble_matches(raw_results, price_store, outcome_days=req.outcome_days)
        return {
            "status": "success",
            "scope": req.scope,
            "sector": resolved_sector,
            "results": matches,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


_OHLCV_PERIOD_MAP: Dict[str, str] = {
    "6m": "6mo",
    "6mo": "6mo",
    "1y": "1y",
    "3y": "3y",
    "5y": "5y",
}


@app.get("/ohlcv")
def get_ohlcv(
    symbol: str = Query(..., min_length=1),
    from_date: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    to_date: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    period: Optional[str] = Query("1y"),
    _auth: Dict[str, Any] = Depends(require_api_key),
) -> List[Dict[str, Any]]:
    resolved_period = "1y"
    if period is not None:
        period_key = period.strip().lower()
        if period_key not in _OHLCV_PERIOD_MAP:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid period '{period}'. Allowed values: 6mo, 1y, 3y, 5y.",
            )
        resolved_period = _OHLCV_PERIOD_MAP[period_key]

    if from_date and to_date and from_date > to_date:
        raise HTTPException(
            status_code=400,
            detail="from_date must be less than or equal to to_date",
        )
    try:
        if from_date and to_date:
            df = yf.download(symbol, start=from_date, end=to_date, progress=False)
        else:
            df = yf.download(symbol, period=resolved_period, progress=False)

        if df is None or df.empty:
            return []

        df = _clean_ohlcv_dataframe(df)
        if df.empty:
            return []

        df = df.reset_index()

        records: List[Dict[str, Any]] = []
        date_col = (
            "Date"
            if "Date" in df.columns
            else "Datetime" if "Datetime" in df.columns else df.columns[0]
        )

        for _, row in df.iterrows():
            date_val = row[date_col]
            if isinstance(date_val, pd.Timestamp):
                time_str = date_val.strftime("%Y-%m-%d")
            else:
                time_str = str(date_val).split(" ")[0]

            open_val = float(row.get("Open", 0.0))
            high_val = float(row.get("High", 0.0))
            low_val = float(row.get("Low", 0.0))
            close_val = float(row.get("Close", 0.0))
            vol_val = float(row.get("Volume", 0.0))

            if not (
                math.isfinite(open_val)
                and math.isfinite(high_val)
                and math.isfinite(low_val)
                and math.isfinite(close_val)
            ):
                continue
            if not math.isfinite(vol_val):
                vol_val = 0.0

            records.append(
                {
                    "time": time_str,
                    "open": open_val,
                    "high": high_val,
                    "low": low_val,
                    "close": close_val,
                    "volume": vol_val,
                }
            )

        deduped_by_time: Dict[str, Dict[str, Any]] = {}
        for rec in records:
            deduped_by_time[rec["time"]] = rec
        return [deduped_by_time[t] for t in sorted(deduped_by_time.keys())]
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to fetch OHLCV: {str(exc)}")


_SYMBOL_SEARCH_CACHE_TTL_SECONDS = 600.0
_SYMBOL_SEARCH_CACHE_MAX_ENTRIES = 256
_symbol_search_cache: Dict[Tuple[str, int], Tuple[float, List[Dict[str, str]]]] = {}
_symbol_search_cache_lock = threading.Lock()
_ALLOWED_QUOTE_TYPES = {"EQUITY", "ETF", "INDEX"}


def _symbol_priority_score(symbol: str, exchange: str, query_lower: str) -> Tuple[int, int, str]:
    sym_upper = symbol.upper()
    exch_upper = exchange.upper()

    is_nse = sym_upper.endswith(".NS") or sym_upper.startswith("^NSE") or exch_upper in {"NSE", "NSI"}
    is_bse = sym_upper.endswith(".BO") or sym_upper == "^BSESN" or exch_upper in {"BSE", "BOM", "BOMBAY"}

    if is_nse:
        region_rank = 0
    elif is_bse:
        region_rank = 1
    else:
        region_rank = 2

    sym_base = sym_upper.split(".")[0].lstrip("^").lower()
    prefix_rank = 0 if sym_base.startswith(query_lower) else 1
    return (region_rank, prefix_rank, sym_upper)


def _format_exchange_label(symbol: str, raw_exchange: str) -> str:
    sym_upper = symbol.upper()
    exch_upper = raw_exchange.upper()
    if sym_upper.startswith("^NSE") or exch_upper in {"NSE", "NSI"} or sym_upper.endswith(".NS"):
        return "NSE"
    if sym_upper == "^BSESN" or exch_upper in {"BSE", "BOM", "BOMBAY"} or sym_upper.endswith(".BO"):
        return "BSE"
    return raw_exchange or "GLOBAL"


@app.get("/symbols/search")
def search_symbols(
    q: str = Query(..., min_length=1, max_length=60),
    limit: int = Query(8, ge=1, le=15),
    _auth: Dict[str, Any] = Depends(require_autocomplete_key),
) -> Dict[str, List[Dict[str, str]]]:
    cleaned = q.strip()
    if not cleaned:
        return {"results": []}

    cache_key = (cleaned.lower(), limit)
    now = time.monotonic()

    with _symbol_search_cache_lock:
        cached = _symbol_search_cache.get(cache_key)
        if cached and (now - cached[0]) < _SYMBOL_SEARCH_CACHE_TTL_SECONDS:
            return {"results": cached[1]}

    results: List[Dict[str, str]] = []
    try:
        search = yf.Search(cleaned, max_results=max(limit * 2, 12))
        quotes = getattr(search, "quotes", None) or []
    except Exception:
        return {"results": []}

    seen: set[str] = set()
    candidates: List[Tuple[Tuple[int, int, str], Dict[str, str]]] = []
    q_lower = cleaned.lower()

    for quote in quotes:
        if not isinstance(quote, dict):
            continue
        symbol = str(quote.get("symbol") or "").strip()
        if not symbol or symbol in seen:
            continue
        # Skip NSE block-deal / special-settlement series (e.g. HONASA-BL.NS)
        if symbol.upper().endswith(("-BL.NS", "-BE.NS")):
            continue
        quote_type = str(quote.get("quoteType") or "").upper()
        if quote_type and quote_type not in _ALLOWED_QUOTE_TYPES:
            continue

        name = str(
            quote.get("shortname")
            or quote.get("longname")
            or symbol
        ).strip()
        raw_exchange = str(quote.get("exchDisp") or quote.get("exchange") or "").strip()
        exchange = _format_exchange_label(symbol, raw_exchange)

        seen.add(symbol)
        priority = _symbol_priority_score(symbol, raw_exchange, q_lower)
        candidates.append(
            (
                priority,
                {
                    "symbol": symbol,
                    "name": name,
                    "exchange": exchange,
                    "type": quote_type or "EQUITY",
                },
            )
        )

    candidates.sort(key=lambda item: item[0])
    results = [item[1] for item in candidates[:limit]]

    with _symbol_search_cache_lock:
        if len(_symbol_search_cache) >= _SYMBOL_SEARCH_CACHE_MAX_ENTRIES:
            oldest_key = min(_symbol_search_cache.items(), key=lambda kv: kv[1][0])[0]
            _symbol_search_cache.pop(oldest_key, None)
        _symbol_search_cache[cache_key] = (now, results)

    return {"results": results}
