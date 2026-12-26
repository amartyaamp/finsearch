"""NSE sector metadata for indexed instruments (used by query-time scope filtering)."""

from typing import Dict, Iterable, List, Optional

INSTRUMENT_SECTORS: Dict[str, str] = {
    # Indices (3)
    "^NSEI": "Indices",
    "^NSEBANK": "Indices",
    "^BSESN": "Indices",
    "^CNXIT": "Indices",
    "^NSEMDCP50": "Indices",
    # Banking (8)
    "HDFCBANK.NS": "Banking",
    "ICICIBANK.NS": "Banking",
    "SBIN.NS": "Banking",
    "KOTAKBANK.NS": "Banking",
    "AXISBANK.NS": "Banking",
    "INDUSINDBK.NS": "Banking",
    "BANKBARODA.NS": "Banking",
    "PNB.NS": "Banking",
    # Financial Services & Markets (10)
    "BAJFINANCE.NS": "Financial Services",
    "BAJAJFINSV.NS": "Financial Services",
    "HDFCLIFE.NS": "Financial Services",
    "SBILIFE.NS": "Financial Services",
    "JIOFIN.NS": "Financial Services",
    "SHRIRAMFIN.NS": "Financial Services",
    "BSE.NS": "Financial Services",
    "CDSL.NS": "Financial Services",
    "MCX.NS": "Financial Services",
    "ANGELONE.NS": "Financial Services",
    # IT (8)
    "TCS.NS": "IT",
    "INFY.NS": "IT",
    "HCLTECH.NS": "IT",
    "TECHM.NS": "IT",
    "WIPRO.NS": "IT",
    "COFORGE.NS": "IT",
    "PERSISTENT.NS": "IT",
    "KPITTECH.NS": "IT",
    # Auto & EV (8)
    "MARUTI.NS": "Auto",
    "M&M.NS": "Auto",
    "BAJAJ-AUTO.NS": "Auto",
    "EICHERMOT.NS": "Auto",
    "TMPV.NS": "Auto",
    "HEROMOTOCO.NS": "Auto",
    "TVSMOTOR.NS": "Auto",
    "OLAELEC.NS": "Auto",
    # New-Age & Consumer Tech (9)
    "ETERNAL.NS": "New-Age Tech",
    "NYKAA.NS": "New-Age Tech",
    "HONASA.NS": "New-Age Tech",
    "PAYTM.NS": "New-Age Tech",
    "POLICYBZR.NS": "New-Age Tech",
    "SWIGGY.NS": "New-Age Tech",
    "FIRSTCRY.NS": "New-Age Tech",
    "NAUKRI.NS": "New-Age Tech",
    "DELHIVERY.NS": "New-Age Tech",
    # Consumer & Retail (8)
    "TITAN.NS": "Consumer & Retail",
    "ASIANPAINT.NS": "Consumer & Retail",
    "TRENT.NS": "Consumer & Retail",
    "INDIGO.NS": "Consumer & Retail",
    "DMART.NS": "Consumer & Retail",
    "JUBLFOOD.NS": "Consumer & Retail",
    "KALYANKJIL.NS": "Consumer & Retail",
    "PIDILITIND.NS": "Consumer & Retail",
    # FMCG (8)
    "HINDUNILVR.NS": "FMCG",
    "ITC.NS": "FMCG",
    "NESTLEIND.NS": "FMCG",
    "TATACONSUM.NS": "FMCG",
    "BRITANNIA.NS": "FMCG",
    "DABUR.NS": "FMCG",
    "MARICO.NS": "FMCG",
    "VBL.NS": "FMCG",
    # Pharma & Healthcare (8)
    "SUNPHARMA.NS": "Pharma & Healthcare",
    "CIPLA.NS": "Pharma & Healthcare",
    "DRREDDY.NS": "Pharma & Healthcare",
    "APOLLOHOSP.NS": "Pharma & Healthcare",
    "MAXHEALTH.NS": "Pharma & Healthcare",
    "DIVISLAB.NS": "Pharma & Healthcare",
    "LUPIN.NS": "Pharma & Healthcare",
    "AUROPHARMA.NS": "Pharma & Healthcare",
    # Energy & Renewables (9)
    "RELIANCE.NS": "Energy & Power",
    "ONGC.NS": "Energy & Power",
    "NTPC.NS": "Energy & Power",
    "POWERGRID.NS": "Energy & Power",
    "COALINDIA.NS": "Energy & Power",
    "TATAPOWER.NS": "Energy & Power",
    "SUZLON.NS": "Energy & Power",
    "ADANIGREEN.NS": "Energy & Power",
    "BPCL.NS": "Energy & Power",
    # Defense & Railways (7)
    "BEL.NS": "Defense & Railways",
    "HAL.NS": "Defense & Railways",
    "MAZDOCK.NS": "Defense & Railways",
    "COCHINSHIP.NS": "Defense & Railways",
    "BDL.NS": "Defense & Railways",
    "RVNL.NS": "Defense & Railways",
    "IRCTC.NS": "Defense & Railways",
    # Infra & Materials (6)
    "LT.NS": "Infra & Materials",
    "ADANIENT.NS": "Infra & Materials",
    "ADANIPORTS.NS": "Infra & Materials",
    "GRASIM.NS": "Infra & Materials",
    "ULTRACEMCO.NS": "Infra & Materials",
    "AMBUJACEM.NS": "Infra & Materials",
    # Metals & Mining (4)
    "TATASTEEL.NS": "Metals & Mining",
    "JSWSTEEL.NS": "Metals & Mining",
    "HINDALCO.NS": "Metals & Mining",
    "VEDL.NS": "Metals & Mining",
    # Real Estate (4)
    "DLF.NS": "Real Estate",
    "GODREJPROP.NS": "Real Estate",
    "LODHA.NS": "Real Estate",
    "OBEROIRLTY.NS": "Real Estate",
    # Telecom (4)
    "BHARTIARTL.NS": "Telecom",
    "INDUSTOWER.NS": "Telecom",
    "IDEA.NS": "Telecom",
    "TATACOMM.NS": "Telecom",
}


def get_sector(symbol: str) -> Optional[str]:
    if not symbol:
        return None
    upper = symbol.strip().upper()
    if upper in INSTRUMENT_SECTORS:
        return INSTRUMENT_SECTORS[upper]
    # Resolve BSE (.BO) tickers to their NSE (.NS) twin when mapped (e.g. IRCTC.BO -> IRCTC.NS)
    if upper.endswith(".BO"):
        ns_twin = f"{upper[:-3]}.NS"
        if ns_twin in INSTRUMENT_SECTORS:
            return INSTRUMENT_SECTORS[ns_twin]
    return None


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
