"""NSE sector metadata for indexed instruments (used by query-time scope filtering)."""

from typing import Dict, Iterable, List, Optional

INSTRUMENT_SECTORS: Dict[str, str] = {
    # Indices
    "^NSEI": "Indices",
    "^NSEBANK": "Indices",
    "^BSESN": "Indices",
    "^CNXIT": "Indices",
    "^NSEMDCP50": "Indices",
    # Auto
    "MARUTI.NS": "Auto",
    "M&M.NS": "Auto",
    "BAJAJ-AUTO.NS": "Auto",
    "EICHERMOT.NS": "Auto",
    "TMPV.NS": "Auto",
    # Banking
    "HDFCBANK.NS": "Banking",
    "ICICIBANK.NS": "Banking",
    "SBIN.NS": "Banking",
    "KOTAKBANK.NS": "Banking",
    "AXISBANK.NS": "Banking",
    "INDUSINDBK.NS": "Banking",
    # Financial Services
    "BAJFINANCE.NS": "Financial Services",
    "BAJAJFINSV.NS": "Financial Services",
    "HDFCLIFE.NS": "Financial Services",
    "SBILIFE.NS": "Financial Services",
    "JIOFIN.NS": "Financial Services",
    "SHRIRAMFIN.NS": "Financial Services",
    "BSE.NS": "Financial Services",
    # IT
    "TCS.NS": "IT",
    "INFY.NS": "IT",
    "HCLTECH.NS": "IT",
    "TECHM.NS": "IT",
    "WIPRO.NS": "IT",
    # Pharma & Healthcare
    "SUNPHARMA.NS": "Pharma & Healthcare",
    "CIPLA.NS": "Pharma & Healthcare",
    "DRREDDY.NS": "Pharma & Healthcare",
    "APOLLOHOSP.NS": "Pharma & Healthcare",
    "MAXHEALTH.NS": "Pharma & Healthcare",
    "DIVISLAB.NS": "Pharma & Healthcare",
    # FMCG
    "HINDUNILVR.NS": "FMCG",
    "ITC.NS": "FMCG",
    "NESTLEIND.NS": "FMCG",
    "TATACONSUM.NS": "FMCG",
    "BRITANNIA.NS": "FMCG",
    # Energy & Utilities
    "RELIANCE.NS": "Energy & Utilities",
    "ONGC.NS": "Energy & Utilities",
    "NTPC.NS": "Energy & Utilities",
    "POWERGRID.NS": "Energy & Utilities",
    "COALINDIA.NS": "Energy & Utilities",
    # Metals & Mining
    "TATASTEEL.NS": "Metals & Mining",
    "JSWSTEEL.NS": "Metals & Mining",
    "HINDALCO.NS": "Metals & Mining",
    "VEDL.NS": "Metals & Mining",
    # Infra & Industrials
    "LT.NS": "Infra & Industrials",
    "ADANIENT.NS": "Infra & Industrials",
    "ADANIPORTS.NS": "Infra & Industrials",
    "GRASIM.NS": "Infra & Industrials",
    "ULTRACEMCO.NS": "Infra & Industrials",
    "BEL.NS": "Infra & Industrials",
    "HAL.NS": "Infra & Industrials",
    # Consumer & Services
    "TITAN.NS": "Consumer & Services",
    "ASIANPAINT.NS": "Consumer & Services",
    "TRENT.NS": "Consumer & Services",
    "ETERNAL.NS": "Consumer & Services",
    "INDIGO.NS": "Consumer & Services",
    "DMART.NS": "Consumer & Services",
    # Telecom
    "BHARTIARTL.NS": "Telecom",
}


def get_sector(symbol: str) -> Optional[str]:
    if not symbol:
        return None
    return INSTRUMENT_SECTORS.get(symbol.strip().upper())


def instruments_for_sector(
    sector: str, available_instruments: Iterable[str]
) -> List[str]:
    target = sector.strip().lower()
    if not target:
        return []
    matched: List[str] = []
    for inst in available_instruments:
        sec = get_sector(inst)
        if sec and sec.lower() == target:
            matched.append(inst)
    return matched


def build_instrument_sector_map(
    available_instruments: Iterable[str],
) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    for inst in available_instruments:
        sec = get_sector(inst)
        if sec:
            mapping[inst] = sec
    return mapping
