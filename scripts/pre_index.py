import os
import sys
import tempfile
import time
from typing import Optional

import pandas as pd
import yfinance as yf

# Add api to path so we can import local bindings and price store
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "api"))

from fin_search_bind import FinSearchCore
from price_store import CsvPriceStore, load_bars_from_ohlcv_csv, validate_index_csv

CANONICAL_COLUMNS = ["Date", "Open", "High", "Low", "Close", "Volume"]
CORE_SYMBOLS = ["^NSEI", "^NSEBANK", "^BSESN"]
CONSTITUENT_SYMBOLS = [
    # Nifty 50 + High-Interest Indian Sectors (101 NSE stocks across 14 sectors)
    "ADANIENT.NS",
    "ADANIGREEN.NS",
    "ADANIPORTS.NS",
    "AMBUJACEM.NS",
    "ANGELONE.NS",
    "APOLLOHOSP.NS",
    "ASIANPAINT.NS",
    "AUROPHARMA.NS",
    "AXISBANK.NS",
    "BAJAJ-AUTO.NS",
    "BAJAJFINSV.NS",
    "BAJFINANCE.NS",
    "BANKBARODA.NS",
    "BDL.NS",
    "BEL.NS",
    "BHARTIARTL.NS",
    "BPCL.NS",
    "BRITANNIA.NS",
    "BSE.NS",
    "CDSL.NS",
    "CIPLA.NS",
    "COALINDIA.NS",
    "COCHINSHIP.NS",
    "COFORGE.NS",
    "DABUR.NS",
    "DELHIVERY.NS",
    "DIVISLAB.NS",
    "DLF.NS",
    "DMART.NS",
    "DRREDDY.NS",
    "EICHERMOT.NS",
    "ETERNAL.NS",
    "FIRSTCRY.NS",
    "GODREJPROP.NS",
    "GRASIM.NS",
    "HAL.NS",
    "HCLTECH.NS",
    "HDFCBANK.NS",
    "HDFCLIFE.NS",
    "HEROMOTOCO.NS",
    "HINDALCO.NS",
    "HINDUNILVR.NS",
    "HONASA.NS",
    "ICICIBANK.NS",
    "IDEA.NS",
    "INDIGO.NS",
    "INDUSINDBK.NS",
    "INDUSTOWER.NS",
    "INFY.NS",
    "IRCTC.NS",
    "ITC.NS",
    "JIOFIN.NS",
    "JSWSTEEL.NS",
    "JUBLFOOD.NS",
    "KALYANKJIL.NS",
    "KOTAKBANK.NS",
    "KPITTECH.NS",
    "LODHA.NS",
    "LT.NS",
    "LUPIN.NS",
    "M&M.NS",
    "MARICO.NS",
    "MARUTI.NS",
    "MAXHEALTH.NS",
    "MAZDOCK.NS",
    "MCX.NS",
    "NAUKRI.NS",
    "NESTLEIND.NS",
    "NTPC.NS",
    "NYKAA.NS",
    "OBEROIRLTY.NS",
    "OLAELEC.NS",
    "ONGC.NS",
    "PAYTM.NS",
    "PERSISTENT.NS",
    "PIDILITIND.NS",
    "PNB.NS",
    "POLICYBZR.NS",
    "POWERGRID.NS",
    "RELIANCE.NS",
    "RVNL.NS",
    "SBILIFE.NS",
    "SBIN.NS",
    "SHRIRAMFIN.NS",
    "SUNPHARMA.NS",
    "SUZLON.NS",
    "SWIGGY.NS",
    "TATACOMM.NS",
    "TATACONSUM.NS",
    "TATAPOWER.NS",
    "TATASTEEL.NS",
    "TCS.NS",
    "TECHM.NS",
    "TITAN.NS",
    "TMPV.NS",
    "TRENT.NS",
    "TVSMOTOR.NS",
    "ULTRACEMCO.NS",
    "VBL.NS",
    "VEDL.NS",
    "WIPRO.NS",
]
SYMBOLS = CORE_SYMBOLS + CONSTITUENT_SYMBOLS
PERIOD = "5y"
WINDOW_SIZE = 60
MAX_RETRIES = 3
INTER_SYMBOL_DELAY = 0.08
MIN_CONSTITUENTS = 90


def download_with_retries(
    symbol: str, period: str, max_retries: int = MAX_RETRIES
) -> Optional[pd.DataFrame]:
    last_error: Optional[Exception] = None
    for attempt in range(1, max_retries + 1):
        try:
            print(
                f"Fetching {period} of data for {symbol} (attempt {attempt}/{max_retries})..."
            )
            df = yf.download(symbol, period=period, progress=False)
            if df is not None and not df.empty:
                return df
            print(f"Warning: Empty dataset returned for {symbol} on attempt {attempt}")
        except Exception as exc:
            last_error = exc
            print(f"Warning: yfinance failed for {symbol} on attempt {attempt}: {exc}")
        if attempt < max_retries:
            backoff_seconds = 2 ** (attempt - 1)
            time.sleep(backoff_seconds)
    if last_error is not None:
        print(f"Error: Exhausted retries for {symbol}: {last_error}", file=sys.stderr)
    return None


def normalize_ohlcv_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.droplevel(1)

    df = df.reset_index()

    date_col = (
        "Date"
        if "Date" in df.columns
        else "Datetime" if "Datetime" in df.columns else df.columns[0]
    )
    df["Date"] = pd.to_datetime(df[date_col], errors="coerce").dt.strftime("%Y-%m-%d")
    df = df.dropna(subset=["Date"])

    for col in ("Open", "High", "Low", "Close"):
        if col not in df.columns:
            raise ValueError(f"Missing required OHLC column: {col}")
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=["Open", "High", "Low", "Close"])

    if "Volume" in df.columns:
        df["Volume"] = pd.to_numeric(df["Volume"], errors="coerce").fillna(0)
    else:
        df["Volume"] = 0

    df = df[CANONICAL_COLUMNS]
    df = df.drop_duplicates(subset=["Date"], keep="last").sort_values("Date")
    return df.reset_index(drop=True)


def fetch_and_save_data(symbol: str, period: str, filename: str) -> bool:
    df = download_with_retries(symbol, period)
    if df is None or df.empty:
        print(f"Failed to fetch data for {symbol}", file=sys.stderr)
        return False

    try:
        cleaned = normalize_ohlcv_dataframe(df)
    except Exception as exc:
        print(f"Failed to normalize OHLCV data for {symbol}: {exc}", file=sys.stderr)
        return False

    if len(cleaned) < WINDOW_SIZE:
        print(
            f"Not enough valid rows for {symbol}: got {len(cleaned)}, need {WINDOW_SIZE}",
            file=sys.stderr,
        )
        return False

    cleaned.to_csv(filename, index=False)
    print(f"Saved {len(cleaned)} rows to {filename}")
    return True


def main() -> int:
    try:
        core = FinSearchCore()
    except Exception as exc:
        print(f"Failed to load FinSearchCore: {exc}", file=sys.stderr)
        print("Make sure you have compiled the C++ core library.", file=sys.stderr)
        return 1

    price_store = CsvPriceStore()
    core_set = set(CORE_SYMBOLS)
    core_succeeded = 0
    constituent_succeeded = 0
    failed_constituents: list[str] = []

    with tempfile.TemporaryDirectory(prefix="finsearch_preindex_") as tmp_dir:
        for idx, symbol in enumerate(SYMBOLS):
            if idx > 0 and INTER_SYMBOL_DELAY > 0:
                time.sleep(INTER_SYMBOL_DELAY)

            is_core = symbol in core_set
            safe_name = symbol.replace("^", "").replace(".", "_")
            csv_path = os.path.join(tmp_dir, f"{safe_name}.csv")
            if not fetch_and_save_data(symbol, PERIOD, csv_path):
                if is_core:
                    print(f"Error: Core index {symbol} failed to download.", file=sys.stderr)
                    return 1
                failed_constituents.append(symbol)
                continue

            # Validate and load bars BEFORE mutating C++ FAISS index so FAISS and PriceStore stay synchronized.
            try:
                validate_index_csv(csv_path)
                bars = load_bars_from_ohlcv_csv(csv_path)
            except Exception as exc:
                print(
                    f"Error validating/loading bars for {symbol}: {exc}",
                    file=sys.stderr,
                )
                if is_core:
                    return 1
                failed_constituents.append(symbol)
                continue

            if len(bars) < WINDOW_SIZE:
                print(
                    f"Error: Loaded only {len(bars)} bars for {symbol} (need {WINDOW_SIZE})",
                    file=sys.stderr,
                )
                if is_core:
                    return 1
                failed_constituents.append(symbol)
                continue

            print(f"Indexing {symbol}...")
            ret = core.build_index_from_csv(csv_path, symbol, WINDOW_SIZE)
            if ret < 0:
                print(f"Error indexing {symbol}: code {ret}", file=sys.stderr)
                if is_core:
                    return 1
                failed_constituents.append(symbol)
                continue

            price_store.add_bars(symbol, bars)
            if is_core:
                core_succeeded += 1
            else:
                constituent_succeeded += 1
            print(f"Successfully indexed {symbol} ({len(bars)} bars).")

    if core_succeeded < len(CORE_SYMBOLS):
        print(
            f"Error: Only {core_succeeded}/{len(CORE_SYMBOLS)} core indices succeeded.",
            file=sys.stderr,
        )
        return 1

    if constituent_succeeded < MIN_CONSTITUENTS:
        print(
            f"Error: Only {constituent_succeeded}/{len(CONSTITUENT_SYMBOLS)} constituents "
            f"succeeded (minimum required: {MIN_CONSTITUENTS}). Failed: {failed_constituents}",
            file=sys.stderr,
        )
        return 1

    if failed_constituents:
        print(
            f"Warning: {len(failed_constituents)} constituent(s) skipped: {failed_constituents}",
            file=sys.stderr,
        )

    output_path = os.path.join(REPO_ROOT, "nifty.faiss")
    meta_path = f"{output_path}.meta"
    prices_path = f"{output_path}.prices.csv"

    print(
        f"Saving combined index ({core_succeeded} core + {constituent_succeeded} constituents) "
        f"to {output_path}..."
    )
    ret = core.save_index(output_path)
    if ret < 0:
        print(f"Error saving index: code {ret}", file=sys.stderr)
        return 1

    try:
        price_store.save(prices_path)
    except Exception as exc:
        print(f"Error saving price store to {prices_path}: {exc}", file=sys.stderr)
        return 1

    for artifact in (output_path, meta_path, prices_path):
        if not os.path.exists(artifact) or os.path.getsize(artifact) == 0:
            print(f"Error: Expected output artifact missing or empty: {artifact}", file=sys.stderr)
            return 1

    print(
        f"Combined index, v2 metadata, and price history saved successfully "
        f"({output_path}, {meta_path}, {prices_path})."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
