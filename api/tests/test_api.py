import csv
from datetime import date, timedelta
import json
import math
import os
import sys
import tempfile
from typing import List, Tuple
from unittest.mock import patch

from fastapi.testclient import TestClient
import pandas as pd
import pytest

# Add the api directory to sys.path to import local modules
API_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, API_DIR)

import auth  # noqa: E402
from fin_search_bind import FinSearchCore  # noqa: E402
import main  # noqa: E402
from price_store import (  # noqa: E402
    CsvPriceStore,
    assemble_matches,
    load_bars_from_ohlcv_csv,
    validate_canonical_ohlcv_csv,
)

client = TestClient(main.app)

ADMIN_KEY = "test-admin-key"
FREE_KEY = "test-free-key"
SHOWCASE_KEY = "test-showcase-key"


def _write_ohlcv_csv(
    path: str,
    rows: List[Tuple[str, float, float, float, float, float]],
    header: List[str] = None,
) -> None:
    if header is None:
        header = ["Date", "Open", "High", "Low", "Close", "Volume"]
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


def _generate_rows(
    num_days: int,
    start: date = date(2020, 1, 1),
    base_close: float = 100.0,
    step: float = 1.0,
    volume: float = 1000.0,
    pattern_fn=None,
) -> List[Tuple[str, float, float, float, float, float]]:
    rows = []
    for i in range(num_days):
        d_str = (start + timedelta(days=i)).isoformat()
        if pattern_fn is not None:
            o, h, l, c, v = pattern_fn(i)
        else:
            c = base_close + i * step
            o = c - 0.5
            h = c + 2.0
            l = c - 2.0
            v = volume + (i % 7) * 50.0
        rows.append((d_str, float(o), float(h), float(l), float(c), float(v)))
    return rows


@pytest.fixture(autouse=True)
def isolated_app_state(monkeypatch):
    """Isolate C++ core, PriceStore, auth key store, and rate limits per test."""
    monkeypatch.setenv("FINSEARCH_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("FINSEARCH_API_KEYS", FREE_KEY)
    monkeypatch.setenv("FINSEARCH_SHOWCASE_API_KEY", SHOWCASE_KEY)
    monkeypatch.setenv("FINSEARCH_RATE_LIMIT_DAILY", "100")
    monkeypatch.setenv("FINSEARCH_SHOWCASE_IP_DAILY_LIMIT", "100")
    monkeypatch.setenv("FINSEARCH_ALLOW_PUBLIC_KEY_ISSUANCE", "false")
    monkeypatch.setenv("FINSEARCH_TRUST_PROXY", "false")
    monkeypatch.delenv("FINSEARCH_KEYS_FILE", raising=False)
    monkeypatch.delenv("FIN_INDEX_PATH", raising=False)
    auth.auth_service.reload_from_env()

    try:
        main.core = FinSearchCore()
    except Exception:
        main.core = None
    main.price_store = CsvPriceStore()
    main.price_store_ready = False
    main.index_loaded = False
    main.vector_count = 0
    main.active_window_size = 60
    main.active_feature_count = 2

    yield

    main.price_store = CsvPriceStore()
    main.price_store_ready = False
    main.index_loaded = False
    main.vector_count = 0
    main.active_window_size = 60
    main.active_feature_count = 2


def _require_core() -> None:
    if not main.core:
        pytest.skip("C++ Core not loaded, skipping integration tests.")


# ── PriceStore unit tests ─────────────────────────────────────────────────────


def test_csv_price_store_dedup_sort_and_roundtrip(tmp_path):
    store = CsvPriceStore()
    store.add_bars(
        "^NSEI",
        [
            {"time": "2023-01-03", "open": 103, "high": 106, "low": 101, "close": 105, "volume": 300},
            {"time": "2023-01-01", "open": 100, "high": 102, "low": 99, "close": 101, "volume": 100},
            {"time": "2023-01-02", "open": 101, "high": 104, "low": 100, "close": 103, "volume": 200},
            # Duplicate timestamp: last write wins
            {"time": "2023-01-02", "open": 111, "high": 114, "low": 110, "close": 113, "volume": 250},
        ],
    )
    assert store.has_data() is True
    assert store.instruments() == ["^NSEI"]

    bars = store.get_bars("^NSEI", "2023-01-01", "2023-01-03")
    assert [b["time"] for b in bars] == ["2023-01-01", "2023-01-02", "2023-01-03"]
    assert bars[1]["close"] == 113.0

    after = store.get_bars_after("^NSEI", "2023-01-01", 2)
    assert [b["time"] for b in after] == ["2023-01-02", "2023-01-03"]

    prices_file = str(tmp_path / "test.faiss.prices.csv")
    store.save(prices_file)

    reloaded = CsvPriceStore()
    reloaded.load(prices_file)
    assert reloaded.instruments() == ["^NSEI"]
    assert reloaded.get_bars("^NSEI", "2023-01-01", "2023-01-03") == bars


def test_csv_layout_validator_and_nan_handling(tmp_path):
    bad_csv = str(tmp_path / "bad_order.csv")
    _write_ohlcv_csv(
        bad_csv,
        [("2023-01-01", 100, 101, 102, 99, 500)],
        header=["Date", "Close", "High", "Low", "Open", "Volume"],
    )
    with pytest.raises(ValueError, match="canonical OHLCV order"):
        validate_canonical_ohlcv_csv(bad_csv)

    nan_csv = str(tmp_path / "with_nans.csv")
    with open(nan_csv, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Date", "Open", "High", "Low", "Close", "Volume"])
        writer.writerow(["2023-01-01", "100", "105", "95", "102", ""])
        writer.writerow(["2023-01-02", "nan", "105", "95", "102", "500"])
        writer.writerow(["2023-01-03", "103", "106", "101", "104", "600"])

    validate_canonical_ohlcv_csv(nan_csv)
    bars = load_bars_from_ohlcv_csv(nan_csv)
    assert [b["time"] for b in bars] == ["2023-01-01", "2023-01-03"]
    assert bars[0]["volume"] == 0.0
    assert bars[1]["volume"] == 600.0


def test_assemble_matches_strips_index_and_handles_zero_open():
    store = CsvPriceStore()
    store.add_bars(
        "^NSEI",
        [
            {"time": "2023-01-01", "open": 100, "high": 101, "low": 99, "close": 100, "volume": 10},
            {"time": "2023-01-02", "open": 0.0, "high": 105, "low": 95, "close": 102, "volume": 20},
            {"time": "2023-01-03", "open": 102, "high": 106, "low": 101, "close": 105, "volume": 30},
        ],
    )
    matches = assemble_matches(
        [
            {
                "index": 42,
                "instrument": "^NSEI",
                "start_date": "2023-01-01",
                "end_date": "2023-01-01",
                "distance": 0.1,
                "confidence_score": 95.0,
            }
        ],
        store,
        outcome_days=2,
    )
    assert len(matches) == 1
    assert "index" not in matches[0]
    assert matches[0]["outcome"] is not None
    assert matches[0]["outcome"]["pct"] == 0.0


# ── #3, #4, #5 Integration Tests ──────────────────────────────────────────────


def test_index_instrument_validation_and_disk_safety(tmp_path, monkeypatch):
    _require_core()
    # Seed an on-disk index + .prices.csv via FIN_INDEX_PATH and ensure POST /index never overwrites it
    seed_csv = str(tmp_path / "seed.csv")
    _write_ohlcv_csv(seed_csv, _generate_rows(80, start=date(2020, 1, 1)))
    seed_core = FinSearchCore()
    assert seed_core.build_index_from_csv(seed_csv, "SEED", 60) == 0
    idx_path = str(tmp_path / "disk.faiss")
    assert seed_core.save_index(idx_path) == 0
    disk_store = CsvPriceStore()
    disk_store.add_bars("SEED", load_bars_from_ohlcv_csv(seed_csv))
    prices_path = f"{idx_path}.prices.csv"
    disk_store.save(prices_path)
    with open(prices_path, "r", encoding="utf-8") as handle:
        original_prices_content = handle.read()

    monkeypatch.setenv("FIN_INDEX_PATH", idx_path)
    main.load_startup_index()

    csv_path = str(tmp_path / "inst.csv")
    _write_ohlcv_csv(csv_path, _generate_rows(80, start=date(2021, 1, 1)))

    # Empty / whitespace / comma instrument rejected with 422
    for bad_inst in ("", "   ", "BAD,INST"):
        resp = client.post(
            "/index",
            headers={"X-Admin-Key": ADMIN_KEY},
            json={"source_path": csv_path, "instrument": bad_inst, "window_size": 60},
        )
        assert resp.status_code == 422

    # Non-canonical CSV column order rejected with 400
    bad_csv = str(tmp_path / "non_canonical.csv")
    _write_ohlcv_csv(
        bad_csv,
        _generate_rows(80),
        header=["Date", "Close", "High", "Low", "Open", "Volume"],
    )
    resp = client.post(
        "/index",
        headers={"X-Admin-Key": ADMIN_KEY},
        json={"source_path": bad_csv, "instrument": "BAD_CSV", "window_size": 60},
    )
    assert resp.status_code == 400

    # Non-admin key rejected with 403
    resp = client.post(
        "/index",
        headers={"X-API-Key": FREE_KEY},
        json={"source_path": csv_path, "instrument": "^NSEI", "window_size": 60},
    )
    assert resp.status_code == 403

    # Missing file rejected with 400
    resp = client.post(
        "/index",
        headers={"X-Admin-Key": ADMIN_KEY},
        json={"source_path": "/invalid/path.csv", "instrument": "^NSEI", "window_size": 60},
    )
    assert resp.status_code == 400

    # Valid indexing updates in-memory store without modifying disk .prices.csv
    resp = client.post(
        "/index",
        headers={"X-Admin-Key": ADMIN_KEY},
        json={"source_path": csv_path, "instrument": "^NSEI", "window_size": 60},
    )
    assert resp.status_code == 200
    with open(prices_path, "r", encoding="utf-8") as handle:
        assert handle.read() == original_prices_content

    health = client.get("/health")
    assert health.status_code == 200
    hdata = health.json()
    assert hdata["index_loaded"] is True
    assert hdata["price_history_loaded"] is True
    assert hdata["instruments"] == ["SEED", "^NSEI"]
    assert hdata["vectors"] == 42


def test_two_instruments_sharing_dates_return_matched_instrument_bars(tmp_path):
    """#4 regression: two instruments share dates; query matches B -> returns B's bars and no index field."""
    _require_core()

    # Instrument A: alternating up/down sawtooth with constant volume
    def pattern_a(i: int):
        c = 500.0 + (20.0 if i % 2 == 0 else -20.0)
        return c - 1.0, c + 5.0, c - 5.0, c, 1000.0

    # Instrument B: distinct smooth wave in close and volume
    def pattern_b(i: int):
        c = 2000.0 + math.sin(i / 5.0) * 150.0 + i * 2.0
        v = 50000.0 + math.cos(i / 4.0) * 10000.0
        return c - 3.0, c + 8.0, c - 8.0, c, v

    rows_a = _generate_rows(120, start=date(2021, 1, 1), pattern_fn=pattern_a)
    rows_b = _generate_rows(120, start=date(2021, 1, 1), pattern_fn=pattern_b)

    csv_a = str(tmp_path / "inst_a.csv")
    csv_b = str(tmp_path / "inst_b.csv")
    _write_ohlcv_csv(csv_a, rows_a)
    _write_ohlcv_csv(csv_b, rows_b)

    assert (
        client.post(
            "/index",
            headers={"X-Admin-Key": ADMIN_KEY},
            json={"source_path": csv_a, "instrument": "INST_A", "window_size": 60},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/index",
            headers={"X-Admin-Key": ADMIN_KEY},
            json={"source_path": csv_b, "instrument": "INST_B", "window_size": 60},
        ).status_code
        == 200
    )

    # Query using the first 60 bars of INST_B
    window_b = rows_b[:60]
    q_close = [r[4] for r in window_b]
    q_vol = [r[5] for r in window_b]

    resp = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={
            "query_features": [q_close, q_vol],
            "k_neighbors": 3,
            "window_size": 60,
            "outcome_days": 20,
        },
    )
    assert resp.status_code == 200
    results = resp.json()["results"]
    assert len(results) > 0

    top = results[0]
    assert "index" not in top
    assert top["instrument"] == "INST_B"
    assert top["start_date"] == window_b[0][0]
    assert top["end_date"] == window_b[-1][0]
    assert len(top["bars"]) == 60
    assert [b["close"] for b in top["bars"]] == pytest.approx(q_close)
    assert [b["open"] for b in top["bars"]] == pytest.approx([r[1] for r in window_b])


def test_outcome_calculation_sensitivity_and_end_of_history_null(tmp_path):
    """#5: exact outcome.pct math, outcome_days sensitivity, and null at end of history."""
    _require_core()

    # Non-linear close & volume so each 60-day window has a distinct Z-score pattern
    def pattern_unique(i: int):
        c = 100.0 + i * 1.5 + math.sin(i / 6.0) * 15.0 + (i ** 1.3) * 0.2
        v = 1000.0 + math.cos(i / 5.0) * 300.0 + i * 10.0
        return c - 1.0, c + 3.0, c - 3.0, c, v

    rows = _generate_rows(110, start=date(2022, 1, 1), pattern_fn=pattern_unique)
    csv_path = str(tmp_path / "outcome.csv")
    _write_ohlcv_csv(csv_path, rows)

    assert (
        client.post(
            "/index",
            headers={"X-Admin-Key": ADMIN_KEY},
            json={"source_path": csv_path, "instrument": "^NSEI", "window_size": 60},
        ).status_code
        == 200
    )

    # Query window 0..59 -> plenty of history after index 59 (50 bars remain)
    first_window = rows[:60]
    q_close = [r[4] for r in first_window]
    q_vol = [r[5] for r in first_window]

    resp_10 = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={
            "query_features": [q_close, q_vol],
            "k_neighbors": 1,
            "window_size": 60,
            "outcome_days": 10,
        },
    )
    assert resp_10.status_code == 200
    top_10 = resp_10.json()["results"][0]
    expected_after_10 = rows[60:70]
    expected_pct_10 = ((expected_after_10[-1][4] - expected_after_10[0][1]) / expected_after_10[0][1]) * 100.0
    assert top_10["outcome"] is not None
    assert len(top_10["outcome"]["bars"]) == 10
    assert top_10["outcome"]["pct"] == pytest.approx(expected_pct_10, rel=1e-6)

    resp_20 = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={
            "query_features": [q_close, q_vol],
            "k_neighbors": 1,
            "window_size": 60,
            "outcome_days": 20,
        },
    )
    assert resp_20.status_code == 200
    top_20 = resp_20.json()["results"][0]
    expected_after_20 = rows[60:80]
    expected_pct_20 = ((expected_after_20[-1][4] - expected_after_20[0][1]) / expected_after_20[0][1]) * 100.0
    assert top_20["outcome"] is not None
    assert len(top_20["outcome"]["bars"]) == 20
    assert top_20["outcome"]["pct"] == pytest.approx(expected_pct_20, rel=1e-6)
    assert top_20["outcome"]["pct"] != pytest.approx(top_10["outcome"]["pct"], rel=1e-4)

    # Query the final window (end of history: 0 bars follow) -> outcome must be None
    last_window = rows[-60:]
    resp_end = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={
            "query_features": [[r[4] for r in last_window], [r[5] for r in last_window]],
            "k_neighbors": 1,
            "window_size": 60,
            "outcome_days": 20,
        },
    )
    assert resp_end.status_code == 200
    top_end = resp_end.json()["results"][0]
    assert top_end["start_date"] == last_window[0][0]
    assert top_end["end_date"] == last_window[-1][0]
    assert len(top_end["bars"]) == 60
    assert top_end["outcome"] is None


def test_missing_price_history_returns_503(tmp_path, monkeypatch):
    """Saved FAISS + v2 meta without .prices.csv must fail search with 503."""
    _require_core()
    csv_path = str(tmp_path / "src.csv")
    _write_ohlcv_csv(csv_path, _generate_rows(80))

    temp_core = FinSearchCore()
    assert temp_core.build_index_from_csv(csv_path, "^NSEI", 60) == 0
    idx_path = str(tmp_path / "incomplete.faiss")
    assert temp_core.save_index(idx_path) == 0
    assert os.path.exists(idx_path)
    assert os.path.exists(f"{idx_path}.meta")
    assert not os.path.exists(f"{idx_path}.prices.csv")

    monkeypatch.setenv("FIN_INDEX_PATH", idx_path)
    main.load_startup_index()

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["index_loaded"] is True
    assert health.json()["price_history_loaded"] is False
    assert health.json()["vectors"] == 21

    resp_search = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={"query_features": [[100.0] * 60, [1000.0] * 60], "window_size": 60},
    )
    assert resp_search.status_code == 503
    assert resp_search.json()["detail"] == "index incomplete — rebuild with pre_index.py"

    resp_symbol = client.post(
        "/search/symbol",
        headers={"X-API-Key": FREE_KEY},
        json={"symbol": "^NSEI", "window_size": 60},
    )
    assert resp_symbol.status_code == 503
    assert resp_symbol.json()["detail"] == "index incomplete — rebuild with pre_index.py"


def test_search_and_search_symbol_shape_and_dimension_mismatch(tmp_path):
    _require_core()
    csv_path = str(tmp_path / "data.csv")
    rows = _generate_rows(90)
    _write_ohlcv_csv(csv_path, rows)

    assert (
        client.post(
            "/index",
            headers={"X-Admin-Key": ADMIN_KEY},
            json={"source_path": csv_path, "instrument": "^NSEI", "window_size": 60},
        ).status_code
        == 200
    )

    # Dimension mismatch on /search -> 400
    resp_mismatch = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={
            "query_features": [[100.0] * 30, [1000.0] * 30],
            "k_neighbors": 2,
            "window_size": 30,
        },
    )
    assert resp_mismatch.status_code == 400

    # Non-finite float on /search -> 422
    bad_payload = json.dumps(
        {
            "query_features": [[100.0] * 60, [1000.0] * 59 + [float("nan")]],
            "k_neighbors": 2,
            "window_size": 60,
        }
    )
    resp_nan = client.post(
        "/search",
        headers={"Content-Type": "application/json", "X-API-Key": FREE_KEY},
        content=bad_payload,
    )
    assert resp_nan.status_code == 422

    # Compare /search and /search/symbol Match schemas
    resp_raw = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={
            "query_features": [[r[4] for r in rows[:60]], [r[5] for r in rows[:60]]],
            "k_neighbors": 2,
            "window_size": 60,
            "outcome_days": 10,
        },
    )
    assert resp_raw.status_code == 200
    raw_match = resp_raw.json()["results"][0]

    dates = pd.date_range("2023-01-01", periods=70)
    df = pd.DataFrame(
        {
            "Open": [100.0 + i for i in range(70)],
            "High": [105.0 + i for i in range(70)],
            "Low": [95.0 + i for i in range(70)],
            "Close": [101.0 + i for i in range(70)],
            "Volume": [1000.0] * 70,
        },
        index=dates,
    )
    with patch("main.yf.download", return_value=df):
        resp_sym = client.post(
            "/search/symbol",
            headers={"X-API-Key": FREE_KEY},
            json={
                "symbol": "RELIANCE.NS",
                "window_size": 60,
                "k_neighbors": 2,
                "outcome_days": 10,
            },
        )
    assert resp_sym.status_code == 200
    sym_match = resp_sym.json()["results"][0]

    expected_keys = {
        "instrument",
        "start_date",
        "end_date",
        "distance",
        "confidence_score",
        "bars",
        "outcome",
    }
    assert set(raw_match.keys()) == expected_keys
    assert set(sym_match.keys()) == expected_keys


def test_search_symbol_and_ohlcv(tmp_path):
    _require_core()
    csv_path = str(tmp_path / "seed.csv")
    _write_ohlcv_csv(csv_path, _generate_rows(90))
    assert (
        client.post(
            "/index",
            headers={"X-Admin-Key": ADMIN_KEY},
            json={"source_path": csv_path, "instrument": "^NSEI", "window_size": 60},
        ).status_code
        == 200
    )

    dates = pd.date_range("2023-01-01", periods=102)
    opens = [100.0] * 100 + [float("nan"), 102.0]
    closes = [100.0 + i for i in range(100)] + [101.0, float("nan")]
    vols = [float("nan")] + [1000.0] * 101
    df = pd.DataFrame(
        {
            "Open": opens,
            "High": [105.0] * 102,
            "Low": [95.0] * 102,
            "Close": closes,
            "Volume": vols,
        },
        index=dates,
    )

    with patch("main.yf.download", return_value=df):
        resp = client.post(
            "/search/symbol",
            headers={"X-API-Key": FREE_KEY},
            json={
                "symbol": "RELIANCE.NS",
                "window_size": 60,
                "k_neighbors": 2,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "results" in data
        assert len(data["results"]) > 0
        assert "index" not in data["results"][0]

        resp_ohlcv = client.get(
            "/ohlcv?symbol=RELIANCE.NS",
            headers={"Authorization": f"Bearer {FREE_KEY}"},
        )
        assert resp_ohlcv.status_code == 200
        ohlcv_data = resp_ohlcv.json()
        assert isinstance(ohlcv_data, list)
        # 2 rows with NaN in Open/Close are dropped; first row's NaN volume becomes 0.0
        assert len(ohlcv_data) == 100
        assert ohlcv_data[0]["volume"] == 0.0
        assert "time" in ohlcv_data[0]
        assert "close" in ohlcv_data[0]


def test_input_validation():
    # /index validation (with admin key)
    resp = client.post(
        "/index",
        headers={"X-Admin-Key": ADMIN_KEY},
        json={"source_path": "dummy.csv", "instrument": "^NSEI", "window_size": -5},
    )
    assert resp.status_code == 422

    resp = client.post(
        "/index",
        headers={"X-Admin-Key": ADMIN_KEY},
        json={"source_path": "dummy.csv", "instrument": "^NSEI", "window_size": 150},
    )
    assert resp.status_code == 422

    # /search validation (with API key)
    resp = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={
            "query_features": [[1.0] * 10],
            "k_neighbors": 5,
            "window_size": 60,
        },
    )
    assert resp.status_code == 422

    # /search/symbol validation (with API key)
    resp = client.post(
        "/search/symbol",
        headers={"X-API-Key": FREE_KEY},
        json={
            "symbol": "AAPL",
            "window_size": -1,
            "k_neighbors": 5,
        },
    )
    assert resp.status_code == 422

    resp = client.post(
        "/search/symbol",
        headers={"X-API-Key": FREE_KEY},
        json={
            "symbol": "AAPL",
            "window_size": 30,
            "k_neighbors": 5,
        },
    )
    assert resp.status_code == 400

    # /ohlcv validation (with API key)
    resp = client.get(
        "/ohlcv?symbol=AAPL&from_date=invalid-date",
        headers={"X-API-Key": FREE_KEY},
    )
    assert resp.status_code == 422

    resp = client.get(
        "/ohlcv?symbol=AAPL&from_date=2023-12-31&to_date=2023-01-01",
        headers={"X-API-Key": FREE_KEY},
    )
    assert resp.status_code == 400


# ── #6 Auth & Rate-Limiting Tests ─────────────────────────────────────────────


def test_auth_enforced_and_health_public():
    assert client.get("/health").status_code == 200

    for method, url, payload in [
        ("POST", "/search", {"query_features": [[1.0] * 60], "window_size": 60}),
        ("POST", "/search/symbol", {"symbol": "^NSEI", "window_size": 60}),
        ("POST", "/index", {"source_path": "x.csv", "instrument": "^NSEI"}),
        ("GET", "/ohlcv?symbol=^NSEI", None),
    ]:
        resp_missing = client.request(method, url, json=payload)
        assert resp_missing.status_code == 401

        resp_invalid = client.request(
            method, url, headers={"X-API-Key": "bogus-key"}, json=payload
        )
        assert resp_invalid.status_code == 401


def test_api_key_issuance_modes_and_persistence(tmp_path, monkeypatch):
    # 1. With FINSEARCH_ADMIN_KEY set: requires admin key
    keys_file = str(tmp_path / "keys.json")
    monkeypatch.setenv("FINSEARCH_KEYS_FILE", keys_file)
    auth.auth_service.reload_from_env()

    assert client.post("/api/keys", json={"label": "unauth"}).status_code == 401
    assert (
        client.post(
            "/api/keys", headers={"X-API-Key": FREE_KEY}, json={"label": "nonadmin"}
        ).status_code
        == 403
    )

    resp_ok = client.post(
        "/api/keys", headers={"X-Admin-Key": ADMIN_KEY}, json={"label": "reddit-user"}
    )
    assert resp_ok.status_code == 201
    issued = resp_ok.json()
    assert issued["api_key"].startswith("fs_")
    assert issued["tier"] == "free"
    assert issued["label"] == "reddit-user"
    assert issued["daily_limit"] == 100

    # Reload from FINSEARCH_KEYS_FILE and verify issued key persists and works
    auth.auth_service.reload_from_env()
    with patch("main.yf.download", return_value=pd.DataFrame()):
        resp_auth = client.get(
            "/ohlcv?symbol=RELIANCE.NS",
            headers={"Authorization": f"Bearer {issued['api_key']}"},
        )
    assert resp_auth.status_code == 200

    # 2. Without FINSEARCH_ADMIN_KEY & public issuance disabled: fail closed 403
    monkeypatch.delenv("FINSEARCH_ADMIN_KEY", raising=False)
    monkeypatch.setenv("FINSEARCH_ALLOW_PUBLIC_KEY_ISSUANCE", "false")
    auth.auth_service.reload_from_env()
    assert client.post("/api/keys", json={"label": "blocked"}).status_code == 403

    # 3. With public issuance enabled: allowed up to 10/IP/day then 429
    monkeypatch.setenv("FINSEARCH_ALLOW_PUBLIC_KEY_ISSUANCE", "true")
    auth.auth_service.reload_from_env()
    for i in range(10):
        r = client.post("/api/keys", json={"label": f"pub-{i}"})
        assert r.status_code == 201
        assert r.headers["X-RateLimit-Limit"] == "10"
        assert r.headers["X-RateLimit-Remaining"] == str(9 - i)

    r_blocked = client.post("/api/keys", json={"label": "pub-10"})
    assert r_blocked.status_code == 429
    assert r_blocked.headers["X-RateLimit-Limit"] == "10"
    assert r_blocked.headers["X-RateLimit-Remaining"] == "0"
    assert int(r_blocked.headers["Retry-After"]) > 0


def test_free_tier_daily_rate_limit(monkeypatch):
    monkeypatch.setenv("FINSEARCH_API_KEYS", "key-alpha,key-beta")
    monkeypatch.setenv("FINSEARCH_RATE_LIMIT_DAILY", "2")
    auth.auth_service.reload_from_env()

    with patch("main.yf.download", return_value=pd.DataFrame()):
        r1 = client.get("/ohlcv?symbol=^NSEI", headers={"X-API-Key": "key-alpha"})
        assert r1.status_code == 200
        assert r1.headers["X-RateLimit-Limit"] == "2"
        assert r1.headers["X-RateLimit-Remaining"] == "1"

        r2 = client.get("/ohlcv?symbol=^NSEI", headers={"X-API-Key": "key-alpha"})
        assert r2.status_code == 200
        assert r2.headers["X-RateLimit-Limit"] == "2"
        assert r2.headers["X-RateLimit-Remaining"] == "0"

        r3 = client.get("/ohlcv?symbol=^NSEI", headers={"X-API-Key": "key-alpha"})
        assert r3.status_code == 429
        assert r3.headers["X-RateLimit-Limit"] == "2"
        assert r3.headers["X-RateLimit-Remaining"] == "0"
        assert int(r3.headers["Retry-After"]) > 0

        # Separate free key still has full quota
        r_beta = client.get("/ohlcv?symbol=^NSEI", headers={"X-API-Key": "key-beta"})
        assert r_beta.status_code == 200
        assert r_beta.headers["X-RateLimit-Remaining"] == "1"


def test_showcase_key_fail_closed_and_ip_anti_spoofing(monkeypatch):
    # Fail closed when FINSEARCH_SHOWCASE_API_KEY is unset/empty
    monkeypatch.delenv("FINSEARCH_SHOWCASE_API_KEY", raising=False)
    auth.auth_service.reload_from_env()
    assert (
        client.get("/ohlcv?symbol=^NSEI", headers={"X-API-Key": SHOWCASE_KEY}).status_code
        == 401
    )

    # Configured showcase key enforces per-X-Showcase-Client-IP limit, ignoring spoofed X-Forwarded-For
    monkeypatch.setenv("FINSEARCH_SHOWCASE_API_KEY", SHOWCASE_KEY)
    monkeypatch.setenv("FINSEARCH_SHOWCASE_IP_DAILY_LIMIT", "2")
    auth.auth_service.reload_from_env()

    with patch("main.yf.download", return_value=pd.DataFrame()):
        r1 = client.get(
            "/ohlcv?symbol=^NSEI",
            headers={
                "X-API-Key": SHOWCASE_KEY,
                "X-Showcase-Client-IP": "203.0.113.10",
                "X-Forwarded-For": "198.51.100.1",
            },
        )
        assert r1.status_code == 200
        assert r1.headers["X-RateLimit-Limit"] == "2"
        assert r1.headers["X-RateLimit-Remaining"] == "1"

        r2 = client.get(
            "/ohlcv?symbol=^NSEI",
            headers={
                "X-API-Key": SHOWCASE_KEY,
                "X-Showcase-Client-IP": "203.0.113.10",
                "X-Forwarded-For": "198.51.100.2",
            },
        )
        assert r2.status_code == 200
        assert r2.headers["X-RateLimit-Remaining"] == "0"

        # Even with a newly spoofed X-Forwarded-For, same X-Showcase-Client-IP is rate-limited
        r3 = client.get(
            "/ohlcv?symbol=^NSEI",
            headers={
                "X-API-Key": SHOWCASE_KEY,
                "X-Showcase-Client-IP": "203.0.113.10",
                "X-Forwarded-For": "198.51.100.3",
            },
        )
        assert r3.status_code == 429
        assert r3.headers["X-RateLimit-Remaining"] == "0"

        # Different trusted visitor IP still succeeds
        r_other_ip = client.get(
            "/ohlcv?symbol=^NSEI",
            headers={
                "X-API-Key": SHOWCASE_KEY,
                "X-Showcase-Client-IP": "203.0.113.11",
            },
        )
        assert r_other_ip.status_code == 200
        assert r_other_ip.headers["X-RateLimit-Remaining"] == "1"


# ── Gate 2 Regression Tests ───────────────────────────────────────────────────


def test_search_rejects_wrong_feature_count_with_400(tmp_path):
    """Bug 1 regression: 1-feature and 3-feature /search queries must return 400."""
    _require_core()
    csv_path = str(tmp_path / "feat.csv")
    _write_ohlcv_csv(csv_path, _generate_rows(80))

    assert (
        client.post(
            "/index",
            headers={"X-Admin-Key": ADMIN_KEY},
            json={"source_path": csv_path, "instrument": "^NSEI", "window_size": 60},
        ).status_code
        == 200
    )

    resp_1 = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={
            "query_features": [[100.0 + i for i in range(60)]],
            "k_neighbors": 2,
            "window_size": 60,
        },
    )
    assert resp_1.status_code == 400

    resp_3 = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={
            "query_features": [
                [100.0 + i for i in range(60)],
                [1000.0 + i for i in range(60)],
                [50.0 + i for i in range(60)],
            ],
            "k_neighbors": 2,
            "window_size": 60,
        },
    )
    assert resp_3.status_code == 400


def test_search_symbol_respects_dynamic_active_window_size(tmp_path):
    """Bug 1 regression: POST /index with window_size=30 makes /search/symbol with 60 return 400."""
    _require_core()
    csv_path = str(tmp_path / "w30.csv")
    _write_ohlcv_csv(csv_path, _generate_rows(60))

    assert (
        client.post(
            "/index",
            headers={"X-Admin-Key": ADMIN_KEY},
            json={"source_path": csv_path, "instrument": "^NSEI", "window_size": 30},
        ).status_code
        == 200
    )

    resp_60 = client.post(
        "/search/symbol",
        headers={"X-API-Key": FREE_KEY},
        json={"symbol": "^NSEI", "window_size": 60, "k_neighbors": 2},
    )
    assert resp_60.status_code == 400

    dates = pd.date_range("2023-01-01", periods=50)
    df = pd.DataFrame(
        {
            "Open": [100.0 + i for i in range(50)],
            "High": [105.0 + i for i in range(50)],
            "Low": [95.0 + i for i in range(50)],
            "Close": [101.0 + i for i in range(50)],
            "Volume": [1000.0] * 50,
        },
        index=dates,
    )
    with patch("main.yf.download", return_value=df):
        resp_30 = client.post(
            "/search/symbol",
            headers={"X-API-Key": FREE_KEY},
            json={"symbol": "^NSEI", "window_size": 30, "k_neighbors": 2},
        )
    assert resp_30.status_code == 200
    assert len(resp_30.json()["results"][0]["bars"]) == 30


def test_index_rejects_non_monotonic_and_duplicate_timestamps(tmp_path):
    """Bug 2 regression: descending or duplicate timestamps must fail POST /index with 400."""
    _require_core()

    # Descending timestamps
    rows_desc = list(reversed(_generate_rows(70)))
    desc_csv = str(tmp_path / "desc.csv")
    _write_ohlcv_csv(desc_csv, rows_desc)
    resp_desc = client.post(
        "/index",
        headers={"X-Admin-Key": ADMIN_KEY},
        json={"source_path": desc_csv, "instrument": "^NSEI", "window_size": 60},
    )
    assert resp_desc.status_code == 400

    # Duplicate timestamps
    rows_dup = _generate_rows(70)
    rows_dup[10] = rows_dup[9]
    dup_csv = str(tmp_path / "dup.csv")
    _write_ohlcv_csv(dup_csv, rows_dup)
    resp_dup = client.post(
        "/index",
        headers={"X-Admin-Key": ADMIN_KEY},
        json={"source_path": dup_csv, "instrument": "^NSEI", "window_size": 60},
    )
    assert resp_dup.status_code == 400


def test_index_rejects_non_finite_and_unparseable_values(tmp_path):
    """Bug 3 regression: nan/inf/-inf or unparseable values must fail POST /index with 400."""
    _require_core()

    base_rows = _generate_rows(70)
    for bad_label, col_idx, bad_val in [
        ("nan_close", 4, "nan"),
        ("inf_open", 1, "inf"),
        ("neginf_vol", 5, "-inf"),
        ("empty_vol", 5, ""),
        ("text_close", 4, "not_a_number"),
    ]:
        bad_csv = str(tmp_path / f"{bad_label}.csv")
        with open(bad_csv, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["Date", "Open", "High", "Low", "Close", "Volume"])
            for idx, r in enumerate(base_rows):
                row_list = list(r)
                if idx == 5:
                    row_list[col_idx] = bad_val
                writer.writerow(row_list)

        resp = client.post(
            "/index",
            headers={"X-Admin-Key": ADMIN_KEY},
            json={"source_path": bad_csv, "instrument": "^NSEI", "window_size": 60},
        )
        assert resp.status_code == 400, f"Expected 400 for {bad_label}, got {resp.status_code}"


def test_symbol_autocomplete_requires_auth_and_prioritizes_nse():
    """GET /symbols/search requires API key, prioritizes NSE/BSE, and caches results."""
    unauth = client.get("/symbols/search", params={"q": "hdfc"})
    assert unauth.status_code == 401

    class _FakeSearch:
        def __init__(self, query, max_results=12):
            self.quotes = [
                {"symbol": "HDB", "shortname": "HDFC Bank Limited", "exchDisp": "NYSE", "quoteType": "EQUITY"},
                {"symbol": "HDFCBANK.BO", "shortname": "HDFC BANK LTD.", "exchDisp": "Bombay", "quoteType": "EQUITY"},
                {"symbol": "HDFCBANK.NS", "shortname": "HDFC BANK LTD", "exchDisp": "NSE", "quoteType": "EQUITY"},
                {"symbol": "HDFCOPT", "shortname": "Ignored Option", "exchDisp": "NSE", "quoteType": "OPTION"},
            ]

    main._symbol_search_cache.clear()
    with patch("main.yf.Search", side_effect=_FakeSearch) as mock_search:
        resp = client.get(
            "/symbols/search",
            params={"q": "hdfc", "limit": 5},
            headers={"X-API-Key": FREE_KEY},
        )
        assert resp.status_code == 200
        results = resp.json()["results"]
        assert [r["symbol"] for r in results] == ["HDFCBANK.NS", "HDFCBANK.BO", "HDB"]
        assert results[0]["exchange"] == "NSE"
        assert results[1]["exchange"] == "BSE"

        # Second call hits cache without invoking yf.Search again
        resp2 = client.get(
            "/symbols/search",
            params={"q": "HDFC", "limit": 5},
            headers={"X-API-Key": FREE_KEY},
        )
        assert resp2.status_code == 200
        assert mock_search.call_count == 1


# ── Self-Match Exclusion & /ohlcv Period/Dedup Tests ──────────────────────────


def _extract_exclusion_args(call_args) -> Tuple[object, object, object]:
    args, kwargs = call_args
    excl_inst = kwargs.get("exclude_instrument", args[3] if len(args) > 3 else None)
    excl_start = kwargs.get("exclude_start_date", args[4] if len(args) > 4 else None)
    excl_end = kwargs.get("exclude_end_date", args[5] if len(args) > 5 else None)
    return excl_inst, excl_start, excl_end


def test_search_forwards_and_validates_exclusion(tmp_path):
    """POST /search supports optional exclusion fields, validates dates, and preserves backward compat."""
    _require_core()

    def pattern_unique(i: int):
        c = 200.0 + math.sin(i / 4.0) * 25.0 + (i % 7) * 3.0
        v = 10000.0 + math.cos(i / 3.0) * 2500.0
        return c - 1.0, c + 4.0, c - 4.0, c, v

    # Index RELIANCE.NS with 130 days (windows 0..70) and INFY.NS with identical 60-day shape on same tail dates
    rows_rel = _generate_rows(130, start=date(2024, 1, 1), pattern_fn=pattern_unique)
    tail_rows = rows_rel[-60:]
    rows_infy = list(tail_rows)

    csv_rel = str(tmp_path / "rel.csv")
    csv_infy = str(tmp_path / "infy.csv")
    _write_ohlcv_csv(csv_rel, rows_rel)
    _write_ohlcv_csv(csv_infy, rows_infy)

    for inst, path in (("RELIANCE.NS", csv_rel), ("INFY.NS", csv_infy)):
        assert (
            client.post(
                "/index",
                headers={"X-Admin-Key": ADMIN_KEY},
                json={"source_path": path, "instrument": inst, "window_size": 60},
            ).status_code
            == 200
        )

    q_close = [r[4] for r in tail_rows]
    q_vol = [r[5] for r in tail_rows]
    q_start = tail_rows[0][0]
    q_end = tail_rows[-1][0]

    # 1. Backward compatibility when exclusion fields omitted: self-match on RELIANCE.NS is returned
    resp_unfiltered = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={"query_features": [q_close, q_vol], "k_neighbors": 5, "window_size": 60},
    )
    assert resp_unfiltered.status_code == 200
    assert any(
        m["instrument"] == "RELIANCE.NS" and m["start_date"] == q_start and m["end_date"] == q_end
        for m in resp_unfiltered.json()["results"]
    )

    # 2. With instrument + query_start_date + query_end_date: overlapping RELIANCE.NS excluded, INFY.NS kept
    with patch.object(main.core, "search", wraps=main.core.search) as spy_search:
        resp_excl = client.post(
            "/search",
            headers={"X-API-Key": FREE_KEY},
            json={
                "query_features": [q_close, q_vol],
                "k_neighbors": 5,
                "window_size": 60,
                "instrument": "  RELIANCE.NS ",
                "query_start_date": q_start,
                "query_end_date": q_end,
            },
        )
    assert resp_excl.status_code == 200
    excl_inst, excl_s, excl_e = _extract_exclusion_args(spy_search.call_args)
    assert excl_inst == "RELIANCE.NS"
    assert excl_s == q_start
    assert excl_e == q_end

    results_excl = resp_excl.json()["results"]
    assert len(results_excl) > 0
    for m in results_excl:
        if m["instrument"] == "RELIANCE.NS":
            assert not (m["start_date"] <= q_end and m["end_date"] >= q_start)
    assert any(m["instrument"] == "INFY.NS" for m in results_excl)

    # 3. With instrument only (both dates omitted): excludes entire RELIANCE.NS instrument
    resp_inst_only = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={
            "query_features": [q_close, q_vol],
            "k_neighbors": 5,
            "window_size": 60,
            "instrument": "RELIANCE.NS",
        },
    )
    assert resp_inst_only.status_code == 200
    results_inst = resp_inst_only.json()["results"]
    assert len(results_inst) == 1
    assert results_inst[0]["instrument"] == "INFY.NS"

    # 4. Validation errors (422)
    invalid_payloads = [
        # Only query_start_date without query_end_date
        {
            "query_features": [q_close, q_vol],
            "window_size": 60,
            "instrument": "RELIANCE.NS",
            "query_start_date": q_start,
        },
        # Only query_end_date without query_start_date
        {
            "query_features": [q_close, q_vol],
            "window_size": 60,
            "instrument": "RELIANCE.NS",
            "query_end_date": q_end,
        },
        # query_start_date > query_end_date
        {
            "query_features": [q_close, q_vol],
            "window_size": 60,
            "instrument": "RELIANCE.NS",
            "query_start_date": q_end,
            "query_end_date": q_start,
        },
        # Malformed date pattern
        {
            "query_features": [q_close, q_vol],
            "window_size": 60,
            "instrument": "RELIANCE.NS",
            "query_start_date": "2024/01/01",
            "query_end_date": q_end,
        },
    ]
    for bad_body in invalid_payloads:
        r = client.post("/search", headers={"X-API-Key": FREE_KEY}, json=bad_body)
        assert r.status_code == 422


def test_search_symbol_extracts_dates_and_excludes_self_match(tmp_path):
    """POST /search/symbol sorts/dedups df, forwards q_start/q_end to core.search, and excludes self-matches."""
    _require_core()

    def pattern_unique(i: int):
        c = 300.0 + math.sin(i / 5.0) * 40.0 + i * 0.5
        v = 5000.0 + math.cos(i / 4.0) * 1500.0
        return c - 2.0, c + 5.0, c - 5.0, c, v

    rows_rel = _generate_rows(120, start=date(2024, 1, 1), pattern_fn=pattern_unique)
    tail_rows = rows_rel[-60:]
    rows_tcs = list(tail_rows)

    csv_rel = str(tmp_path / "rel.csv")
    csv_tcs = str(tmp_path / "tcs.csv")
    _write_ohlcv_csv(csv_rel, rows_rel)
    _write_ohlcv_csv(csv_tcs, rows_tcs)

    for inst, path in (("RELIANCE.NS", csv_rel), ("TCS.NS", csv_tcs)):
        assert (
            client.post(
                "/index",
                headers={"X-Admin-Key": ADMIN_KEY},
                json={"source_path": path, "instrument": inst, "window_size": 60},
            ).status_code
            == 200
        )

    # Provide unsorted + duplicate dates in yfinance DataFrame to verify sorting/dedup before .tail(60)
    tail_with_extra = rows_rel[-65:]
    shuffled = list(reversed(tail_with_extra)) + [tail_with_extra[-1]]
    df_shuffled = pd.DataFrame(
        {
            "Open": [r[1] for r in shuffled],
            "High": [r[2] for r in shuffled],
            "Low": [r[3] for r in shuffled],
            "Close": [r[4] for r in shuffled],
            "Volume": [r[5] for r in shuffled],
        },
        index=pd.to_datetime([r[0] for r in shuffled]),
    )

    expected_start = tail_rows[0][0]
    expected_end = tail_rows[-1][0]

    with patch("main.yf.download", return_value=df_shuffled):
        with patch.object(main.core, "search", wraps=main.core.search) as spy_search:
            resp = client.post(
                "/search/symbol",
                headers={"X-API-Key": FREE_KEY},
                json={
                    "symbol": "RELIANCE.NS",
                    "window_size": 60,
                    "k_neighbors": 5,
                    "outcome_days": 10,
                },
            )

    assert resp.status_code == 200
    excl_inst, excl_s, excl_e = _extract_exclusion_args(spy_search.call_args)
    assert excl_inst == "RELIANCE.NS"
    assert excl_s == expected_start
    assert excl_e == expected_end

    results = resp.json()["results"]
    assert len(results) > 0
    for m in results:
        if m["instrument"] == "RELIANCE.NS":
            assert not (m["start_date"] <= expected_end and m["end_date"] >= expected_start)
    assert any(m["instrument"] == "TCS.NS" for m in results)

    # Fallback: DataFrame without parseable dates passes None for exclude_start_date / exclude_end_date
    df_no_dates = pd.DataFrame(
        {
            "Open": [r[1] for r in tail_rows],
            "High": [r[2] for r in tail_rows],
            "Low": [r[3] for r in tail_rows],
            "Close": [r[4] for r in tail_rows],
            "Volume": [r[5] for r in tail_rows],
        },
        index=[f"bar_{i}" for i in range(60)],
    )
    with patch("main.yf.download", return_value=df_no_dates):
        with patch.object(main.core, "search", wraps=main.core.search) as spy_search_fallback:
            resp_fb = client.post(
                "/search/symbol",
                headers={"X-API-Key": FREE_KEY},
                json={"symbol": "RELIANCE.NS", "window_size": 60, "k_neighbors": 2},
            )

    assert resp_fb.status_code == 200
    fb_inst, fb_s, fb_e = _extract_exclusion_args(spy_search_fallback.call_args)
    assert fb_inst == "RELIANCE.NS"
    assert fb_s is None
    assert fb_e is None


@pytest.mark.parametrize(
    "query_period,expected_yf_period",
    [
        (None, "1y"),
        ("6mo", "6mo"),
        ("6m", "6mo"),
        ("6M", "6mo"),
        ("1y", "1y"),
        ("3y", "3y"),
        ("5y", "5y"),
        ("5Y", "5y"),
    ],
)
def test_ohlcv_period_support_and_validation(query_period, expected_yf_period):
    dates = pd.date_range("2024-01-01", periods=3)
    df = pd.DataFrame(
        {
            "Open": [100.0, 101.0, 102.0],
            "High": [105.0, 106.0, 107.0],
            "Low": [95.0, 96.0, 97.0],
            "Close": [101.0, 102.0, 103.0],
            "Volume": [1000.0, 1100.0, 1200.0],
        },
        index=dates,
    )
    url = "/ohlcv?symbol=^NSEI" + (f"&period={query_period}" if query_period else "")
    with patch("main.yf.download", return_value=df) as mock_dl:
        resp = client.get(url, headers={"X-API-Key": FREE_KEY})
    assert resp.status_code == 200
    mock_dl.assert_called_once_with("^NSEI", period=expected_yf_period, progress=False)


def test_ohlcv_invalid_period_from_to_priority_and_dedup():
    # Invalid periods rejected with 422
    for bad_period in ("2w", "10y", "1d", "invalid"):
        resp = client.get(
            f"/ohlcv?symbol=^NSEI&period={bad_period}",
            headers={"X-API-Key": FREE_KEY},
        )
        assert resp.status_code == 422

    # from_date + to_date take priority over period, and duplicate/unsorted timestamps are sorted & deduped (keep last)
    df_dup_unsorted = pd.DataFrame(
        {
            "Open": [103.0, 101.0, 100.0, 201.0],
            "High": [106.0, 104.0, 102.0, 205.0],
            "Low": [101.0, 100.0, 99.0, 199.0],
            "Close": [105.0, 102.0, 101.0, 222.0],
            "Volume": [300.0, 200.0, 100.0, 999.0],
        },
        index=pd.to_datetime(["2024-01-03", "2024-01-02", "2024-01-01", "2024-01-02"]),
    )

    with patch("main.yf.download", return_value=df_dup_unsorted) as mock_dl:
        resp = client.get(
            "/ohlcv?symbol=^NSEI&from_date=2024-01-01&to_date=2024-01-10&period=5y",
            headers={"X-API-Key": FREE_KEY},
        )

    assert resp.status_code == 200
    mock_dl.assert_called_once_with(
        "^NSEI", start="2024-01-01", end="2024-01-10", progress=False
    )
    bars = resp.json()
    assert [b["time"] for b in bars] == ["2024-01-01", "2024-01-02", "2024-01-03"]
    assert bars[1]["close"] == 222.0
    assert bars[1]["volume"] == 999.0


def test_query_time_scope_and_instrument_filtering(tmp_path):
    """Issue #29: Same Stock, Same Sector, and explicit instruments allowlists filter cleanly."""
    _require_core()

    # Build a 3-instrument index: MARUTI.NS (Auto), M&M.NS (Auto), INFY.NS (IT)
    rows_maruti = _generate_rows(140, start=date(2023, 1, 1), base_close=100.0)
    rows_mm = _generate_rows(80, start=date(2023, 6, 1), base_close=200.0)
    rows_infy = _generate_rows(80, start=date(2023, 6, 1), base_close=300.0)

    maruti_csv = str(tmp_path / "maruti.csv")
    mm_csv = str(tmp_path / "mm.csv")
    infy_csv = str(tmp_path / "infy.csv")
    _write_ohlcv_csv(maruti_csv, rows_maruti)
    _write_ohlcv_csv(mm_csv, rows_mm)
    _write_ohlcv_csv(infy_csv, rows_infy)

    for csv_path, inst in [
        (maruti_csv, "MARUTI.NS"),
        (mm_csv, "M&M.NS"),
        (infy_csv, "INFY.NS"),
    ]:
        r = client.post(
            "/index",
            headers={"X-Admin-Key": ADMIN_KEY},
            json={"source_path": csv_path, "instrument": inst, "window_size": 60},
        )
        assert r.status_code == 200

    # /health includes instrument_sectors mapping
    health = client.get("/health").json()
    assert health["instrument_sectors"]["MARUTI.NS"] == "Auto"
    assert health["instrument_sectors"]["M&M.NS"] == "Auto"
    assert health["instrument_sectors"]["INFY.NS"] == "IT"

    # Build a yfinance-like DataFrame matching the last 60 rows of MARUTI.NS
    tail_rows = rows_maruti[-60:]
    df_maruti = pd.DataFrame(
        {
            "Open": [r[1] for r in tail_rows],
            "High": [r[2] for r in tail_rows],
            "Low": [r[3] for r in tail_rows],
            "Close": [r[4] for r in tail_rows],
            "Volume": [r[5] for r in tail_rows],
        },
        index=pd.to_datetime([r[0] for r in tail_rows]),
    )

    with patch("main.yf.download", return_value=df_maruti):
        # 1. same_stock returns only non-overlapping earlier MARUTI.NS windows
        resp_stock = client.post(
            "/search/symbol",
            headers={"X-API-Key": FREE_KEY},
            json={
                "symbol": "MARUTI.NS",
                "window_size": 60,
                "k_neighbors": 5,
                "outcome_days": 20,
                "scope": "same_stock",
            },
        )
        assert resp_stock.status_code == 200
        body_stock = resp_stock.json()
        assert body_stock["scope"] == "same_stock"
        assert body_stock["sector"] == "Auto"
        assert len(body_stock["results"]) > 0
        for m in body_stock["results"]:
            assert m["instrument"] == "MARUTI.NS"
            assert m["end_date"] < tail_rows[0][0]

        # 2. same_sector returns only Auto instruments (MARUTI.NS or M&M.NS), never INFY.NS
        resp_sector = client.post(
            "/search/symbol",
            headers={"X-API-Key": FREE_KEY},
            json={
                "symbol": "MARUTI.NS",
                "window_size": 60,
                "k_neighbors": 5,
                "outcome_days": 20,
                "scope": "same_sector",
            },
        )
        assert resp_sector.status_code == 200
        body_sector = resp_sector.json()
        assert body_sector["sector"] == "Auto"
        assert len(body_sector["results"]) > 0
        for m in body_sector["results"]:
            assert m["instrument"] in {"MARUTI.NS", "M&M.NS"}

    # 3. Direct POST /search supports explicit instruments allowlist and sector filter
    q_close = [float(r[4]) for r in tail_rows]
    q_vol = [float(r[5]) for r in tail_rows]
    resp_direct = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={
            "query_features": [q_close, q_vol],
            "k_neighbors": 3,
            "window_size": 60,
            "sector": "IT",
        },
    )
    assert resp_direct.status_code == 200
    direct_results = resp_direct.json()["results"]
    assert len(direct_results) > 0
    assert all(m["instrument"] == "INFY.NS" for m in direct_results)

    # 4. Explicit unknown instrument allowlist returns empty cleanly (never unfiltered)
    resp_empty = client.post(
        "/search",
        headers={"X-API-Key": FREE_KEY},
        json={
            "query_features": [q_close, q_vol],
            "k_neighbors": 3,
            "window_size": 60,
            "instruments": ["UNKNOWN.NS"],
        },
    )
    assert resp_empty.status_code == 200
    assert resp_empty.json()["results"] == []


def test_universal_on_the_fly_same_stock_and_bse_sector_alias(tmp_path):
    """Any unindexed symbol (e.g. GOOG) supports same_stock on the fly; .BO resolves .NS sector."""
    _require_core()

    # Index only IRCTC.NS (Defense & Railways)
    rows_irctc = _generate_rows(150, start=date(2023, 1, 1), base_close=700.0)
    irctc_csv = str(tmp_path / "irctc.csv")
    _write_ohlcv_csv(irctc_csv, rows_irctc)
    r = client.post(
        "/index",
        headers={"X-Admin-Key": ADMIN_KEY},
        json={"source_path": irctc_csv, "instrument": "IRCTC.NS", "window_size": 60},
    )
    assert r.status_code == 200

    # 1. GOOG is NOT in the index -> scope=same_stock runs on-the-fly over 5y self-history
    rows_goog = _generate_rows(180, start=date(2023, 1, 1), base_close=120.0)
    df_goog = pd.DataFrame(
        {
            "Open": [row[1] for row in rows_goog],
            "High": [row[2] for row in rows_goog],
            "Low": [row[3] for row in rows_goog],
            "Close": [row[4] for row in rows_goog],
            "Volume": [row[5] for row in rows_goog],
        },
        index=pd.to_datetime([row[0] for row in rows_goog]),
    )
    main._self_history_cache.clear()
    with patch("main.yf.download", return_value=df_goog) as mock_dl:
        resp_goog = client.post(
            "/search/symbol",
            headers={"X-API-Key": FREE_KEY},
            json={
                "symbol": "GOOG",
                "window_size": 60,
                "k_neighbors": 3,
                "outcome_days": 20,
                "scope": "same_stock",
            },
        )
        assert resp_goog.status_code == 200
        body = resp_goog.json()
        assert body["scope"] == "same_stock"
        assert body["sector"] is None
        assert len(body["results"]) == 3
        query_start = rows_goog[-60][0]
        for match in body["results"]:
            assert match["instrument"] == "GOOG"
            assert match["end_date"] < query_start
            assert len(match["bars"]) == 60
            assert match["outcome"] is not None
            assert len(match["outcome"]["bars"]) == 20

        # Second call hits 15-min cache (no extra yf.download)
        resp_goog2 = client.post(
            "/search/symbol",
            headers={"X-API-Key": FREE_KEY},
            json={
                "symbol": "GOOG",
                "window_size": 60,
                "k_neighbors": 5,
                "outcome_days": 10,
                "scope": "same_stock",
            },
        )
        assert resp_goog2.status_code == 200
        assert len(resp_goog2.json()["results"]) == 5
        assert mock_dl.call_count == 1

    # 2. IRCTC.BO resolves to IRCTC.NS's sector (Defense & Railways) under same_sector
    tail_irctc = rows_irctc[-60:]
    df_irctc_bo = pd.DataFrame(
        {
            "Open": [row[1] for row in tail_irctc],
            "High": [row[2] for row in tail_irctc],
            "Low": [row[3] for row in tail_irctc],
            "Close": [row[4] for row in tail_irctc],
            "Volume": [row[5] for row in tail_irctc],
        },
        index=pd.to_datetime([row[0] for row in tail_irctc]),
    )
    with patch("main.yf.download", return_value=df_irctc_bo):
        resp_bo = client.post(
            "/search/symbol",
            headers={"X-API-Key": FREE_KEY},
            json={
                "symbol": "IRCTC.BO",
                "window_size": 60,
                "k_neighbors": 3,
                "outcome_days": 20,
                "scope": "same_sector",
            },
        )
        assert resp_bo.status_code == 200
        bo_body = resp_bo.json()
        assert bo_body["sector"] == "Defense & Railways"
        assert len(bo_body["results"]) == 3
        bo_query_start = tail_irctc[0][0]
        assert all(m["instrument"] == "IRCTC.NS" for m in bo_body["results"])
        assert all(m["end_date"] < bo_query_start for m in bo_body["results"])

    # 3. Recent IPO with only 80 bars (< 2 * window_size) returns empty cleanly on same_stock
    rows_ipo = _generate_rows(80, start=date(2025, 1, 1), base_close=100.0)
    df_ipo = pd.DataFrame(
        {
            "Open": [row[1] for row in rows_ipo],
            "High": [row[2] for row in rows_ipo],
            "Low": [row[3] for row in rows_ipo],
            "Close": [row[4] for row in rows_ipo],
            "Volume": [row[5] for row in rows_ipo],
        },
        index=pd.to_datetime([row[0] for row in rows_ipo]),
    )
    main._self_history_cache.clear()
    with patch("main.yf.download", return_value=df_ipo):
        resp_ipo = client.post(
            "/search/symbol",
            headers={"X-API-Key": FREE_KEY},
            json={
                "symbol": "FRESHIPO.NS",
                "window_size": 60,
                "k_neighbors": 3,
                "outcome_days": 20,
                "scope": "same_stock",
            },
        )
        assert resp_ipo.status_code == 200
        assert resp_ipo.json()["results"] == []
