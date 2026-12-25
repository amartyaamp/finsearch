from abc import ABC, abstractmethod
from bisect import bisect_left, bisect_right
import csv
import math
import os
import tempfile
import threading
from typing import Any, Dict, List, Optional


_CANONICAL_DATE_HEADERS = {"date", "time", "timestamp", "datetime"}
_PRICES_CSV_HEADER = ["instrument", "time", "open", "high", "low", "close", "volume"]


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _parse_finite_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _normalize_bar(bar: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    time_val = bar.get("time")
    if not isinstance(time_val, str) or not time_val.strip():
        return None

    open_val = _parse_finite_float(bar.get("open"))
    high_val = _parse_finite_float(bar.get("high"))
    low_val = _parse_finite_float(bar.get("low"))
    close_val = _parse_finite_float(bar.get("close"))
    if open_val is None or high_val is None or low_val is None or close_val is None:
        return None

    volume_val = _parse_finite_float(bar.get("volume"))
    if volume_val is None:
        volume_val = 0.0

    return {
        "time": time_val,
        "open": open_val,
        "high": high_val,
        "low": low_val,
        "close": close_val,
        "volume": volume_val,
    }


def validate_canonical_ohlcv_csv(csv_path: str) -> None:
    """Validate that a CSV header matches CsvDataSource::default_ohlcv_config() layout.

    CsvDataSource reads positional columns 0=date, 4=close, 5=volume, so the
    first 6 columns must be Date/Time, Open, High, Low, Close, Volume in order.
    """
    with open(csv_path, "r", newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ValueError("CSV file is empty and missing header") from exc

    normalized = [col.strip().lower() for col in header]
    if len(normalized) < 6:
        raise ValueError(
            "CSV must contain at least 6 columns in canonical order: "
            "Date,Open,High,Low,Close,Volume"
        )
    if (
        normalized[0] not in _CANONICAL_DATE_HEADERS
        or normalized[1] != "open"
        or normalized[2] != "high"
        or normalized[3] != "low"
        or normalized[4] != "close"
        or normalized[5] != "volume"
    ):
        raise ValueError(
            "CSV columns must match canonical OHLCV order: "
            "Date,Open,High,Low,Close,Volume"
        )


def validate_index_csv(csv_path: str) -> None:
    """Strictly validate an OHLCV CSV for POST /index so C++ and PriceStore stay in sync."""
    validate_canonical_ohlcv_csv(csv_path)

    with open(csv_path, "r", newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        next(reader)  # header already validated

        prev_time: Optional[str] = None
        row_count = 0
        for line_num, row in enumerate(reader, start=2):
            if not row or not any(cell.strip() for cell in row):
                continue
            if len(row) < 6:
                raise ValueError(
                    f"CSV row {line_num} has fewer than 6 columns (expected Date,Open,High,Low,Close,Volume)"
                )

            time_str = row[0]
            if not time_str or not time_str.strip():
                raise ValueError(f"CSV row {line_num} has empty timestamp")
            if prev_time is not None and time_str <= prev_time:
                raise ValueError(
                    f"CSV row {line_num} timestamp '{time_str}' is not strictly increasing "
                    f"(previous '{prev_time}')"
                )
            prev_time = time_str

            for col_idx, col_name in (
                (1, "Open"),
                (2, "High"),
                (3, "Low"),
                (4, "Close"),
                (5, "Volume"),
            ):
                if _parse_finite_float(row[col_idx]) is None:
                    raise ValueError(
                        f"CSV row {line_num} has non-finite or unparseable {col_name} value: '{row[col_idx]}'"
                    )

            row_count += 1

    if row_count == 0:
        raise ValueError("CSV file contains no valid data rows")


def load_bars_from_ohlcv_csv(csv_path: str) -> List[Dict[str, Any]]:
    """Load OHLCV bars from a CSV file, preserving exact timestamp strings."""
    with open(csv_path, "r", newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ValueError("CSV file is empty and missing header") from exc

        col_map: Dict[str, int] = {}
        for idx, raw_name in enumerate(header):
            name = raw_name.strip().lower()
            if name in _CANONICAL_DATE_HEADERS and "time" not in col_map:
                col_map["time"] = idx
            elif name in {"open", "high", "low", "close", "volume"} and name not in col_map:
                col_map[name] = idx

        required = ("time", "open", "high", "low", "close")
        missing = [req for req in required if req not in col_map]
        if missing:
            raise ValueError(f"CSV is missing required OHLCV columns: {', '.join(missing)}")

        bars: List[Dict[str, Any]] = []
        max_required_idx = max(col_map[req] for req in required)
        vol_idx = col_map.get("volume")

        for row in reader:
            if not row or len(row) <= max_required_idx:
                continue
            time_str = row[col_map["time"]]
            if not time_str or not time_str.strip():
                continue

            open_val = _parse_finite_float(row[col_map["open"]])
            high_val = _parse_finite_float(row[col_map["high"]])
            low_val = _parse_finite_float(row[col_map["low"]])
            close_val = _parse_finite_float(row[col_map["close"]])
            if open_val is None or high_val is None or low_val is None or close_val is None:
                continue

            volume_val = 0.0
            if vol_idx is not None and vol_idx < len(row):
                parsed_vol = _parse_finite_float(row[vol_idx])
                if parsed_vol is not None:
                    volume_val = parsed_vol

            bars.append(
                {
                    "time": time_str,
                    "open": open_val,
                    "high": high_val,
                    "low": low_val,
                    "close": close_val,
                    "volume": volume_val,
                }
            )

        return bars


class PriceStore(ABC):
    """Abstract interface seam for storing and querying instrument price history."""

    @abstractmethod
    def add_bars(self, instrument: str, bars: List[Dict[str, Any]]) -> None:
        raise NotImplementedError

    @abstractmethod
    def save(self, path: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def load(self, path: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_bars(self, instrument: str, start_date: str, end_date: str) -> List[Dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def get_bars_after(self, instrument: str, end_date: str, count: int) -> List[Dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def has_data(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def instruments(self) -> List[str]:
        raise NotImplementedError


class CsvPriceStore(PriceStore):
    """Thread-safe in-memory + CSV-backed PriceStore persisted at <index_path>.prices.csv."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._by_instrument: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self._sorted_times: Dict[str, List[str]] = {}
        self._sorted_bars: Dict[str, List[Dict[str, Any]]] = {}

    def _rebuild_sorted_locked(self, instrument: str) -> None:
        time_map = self._by_instrument.get(instrument)
        if not time_map:
            self._sorted_times.pop(instrument, None)
            self._sorted_bars.pop(instrument, None)
            return
        ordered_times = sorted(time_map.keys())
        self._sorted_times[instrument] = ordered_times
        self._sorted_bars[instrument] = [time_map[t] for t in ordered_times]

    def add_bars(self, instrument: str, bars: List[Dict[str, Any]]) -> None:
        if not isinstance(instrument, str) or not instrument.strip():
            raise ValueError("instrument must be a non-empty string")
        cleaned_instrument = instrument.strip()

        with self._lock:
            time_map = self._by_instrument.setdefault(cleaned_instrument, {})
            for raw_bar in bars:
                normalized = _normalize_bar(raw_bar)
                if normalized is not None:
                    # Deduplicate on (instrument, time) with last write wins.
                    time_map[normalized["time"]] = normalized
            self._rebuild_sorted_locked(cleaned_instrument)

    def save(self, path: str) -> None:
        with self._lock:
            parent_dir = os.path.dirname(os.path.abspath(path))
            os.makedirs(parent_dir, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(
                prefix=".prices_", suffix=".tmp", dir=parent_dir
            )
            try:
                with os.fdopen(fd, "w", newline="", encoding="utf-8") as handle:
                    writer = csv.writer(handle)
                    writer.writerow(_PRICES_CSV_HEADER)
                    for instrument in sorted(self._sorted_bars.keys()):
                        for bar in self._sorted_bars[instrument]:
                            writer.writerow(
                                [
                                    instrument,
                                    bar["time"],
                                    bar["open"],
                                    bar["high"],
                                    bar["low"],
                                    bar["close"],
                                    bar["volume"],
                                ]
                            )
                os.replace(tmp_path, path)
            except Exception:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
                raise

    def load(self, path: str) -> None:
        new_by_instrument: Dict[str, Dict[str, Dict[str, Any]]] = {}
        with open(path, "r", newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                raise ValueError(f"Prices CSV at {path} is missing header")
            fieldnames = {name.strip().lower() for name in reader.fieldnames if name}
            if not set(_PRICES_CSV_HEADER).issubset(fieldnames):
                raise ValueError(
                    f"Prices CSV at {path} must have header {','.join(_PRICES_CSV_HEADER)}"
                )

            for row in reader:
                instrument = (row.get("instrument") or "").strip()
                if not instrument:
                    continue
                normalized = _normalize_bar(row)
                if normalized is None:
                    continue
                inst_map = new_by_instrument.setdefault(instrument, {})
                inst_map[normalized["time"]] = normalized

        with self._lock:
            self._by_instrument = new_by_instrument
            self._sorted_times = {}
            self._sorted_bars = {}
            for instrument in self._by_instrument:
                self._rebuild_sorted_locked(instrument)

    def get_bars(
        self, instrument: str, start_date: str, end_date: str
    ) -> List[Dict[str, Any]]:
        if not instrument or start_date > end_date:
            return []
        with self._lock:
            times = self._sorted_times.get(instrument)
            bars = self._sorted_bars.get(instrument)
            if not times or not bars:
                return []
            lo = bisect_left(times, start_date)
            hi = bisect_right(times, end_date)
            return [dict(bar) for bar in bars[lo:hi]]

    def get_bars_after(
        self, instrument: str, end_date: str, count: int
    ) -> List[Dict[str, Any]]:
        if not instrument or count <= 0:
            return []
        with self._lock:
            times = self._sorted_times.get(instrument)
            bars = self._sorted_bars.get(instrument)
            if not times or not bars:
                return []
            idx = bisect_right(times, end_date)
            return [dict(bar) for bar in bars[idx : idx + count]]

    def has_data(self) -> bool:
        with self._lock:
            return any(bool(bars) for bars in self._sorted_bars.values())

    def instruments(self) -> List[str]:
        with self._lock:
            return sorted(inst for inst, bars in self._sorted_bars.items() if bars)


def assemble_matches(
    raw_results: List[Dict[str, Any]],
    price_store: PriceStore,
    outcome_days: int = 20,
) -> List[Dict[str, Any]]:
    """Attach stored bars and forward outcome to raw C++ search results."""
    matches: List[Dict[str, Any]] = []
    for raw in raw_results:
        instrument = str(raw.get("instrument", ""))
        start_date = str(raw.get("start_date", ""))
        end_date = str(raw.get("end_date", ""))
        distance = _safe_float(raw.get("distance", 0.0))
        confidence_score = _safe_float(raw.get("confidence_score", 0.0))

        bars = price_store.get_bars(instrument, start_date, end_date)
        after = price_store.get_bars_after(instrument, end_date, outcome_days)

        if len(after) < outcome_days:
            outcome = None
        else:
            entry_open = _safe_float(after[0].get("open"), 0.0)
            exit_close = _safe_float(after[-1].get("close"), 0.0)
            if entry_open != 0.0 and math.isfinite(entry_open) and math.isfinite(exit_close):
                pct = ((exit_close - entry_open) / entry_open) * 100.0
                if not math.isfinite(pct):
                    pct = 0.0
            else:
                pct = 0.0
            outcome = {
                "pct": pct,
                "bars": after,
            }

        matches.append(
            {
                "instrument": instrument,
                "start_date": start_date,
                "end_date": end_date,
                "distance": distance,
                "confidence_score": confidence_score,
                "bars": bars,
                "outcome": outcome,
            }
        )

    return matches
