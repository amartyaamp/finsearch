// ============================================================
// src/lib/constants.ts
// App-wide constants — single source of truth for defaults,
// popular symbol lists, and theme tokens.
// ============================================================

export const DEFAULT_WINDOW_SIZE = 60;
export const DEFAULT_K_NEIGHBORS = 5;
export const DEFAULT_OUTCOME_DAYS = 20;
export const DEFAULT_DEMO_SYMBOL = 'HDFCBANK.NS';
export const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE ?? '/api/backend';

export interface SymbolOption {
  symbol: string;
  name: string;
  exchange: string;
  type?: string;
  aliases?: readonly string[];
}

/** Curated Indian (NSE/BSE) & global catalog for instant 0ms type-ahead */
export const SYMBOL_CATALOG: readonly SymbolOption[] = [
  // Indian Indices
  { symbol: '^NSEI', name: 'Nifty 50 Index', exchange: 'NSE INDEX', type: 'INDEX' },
  { symbol: '^NSEBANK', name: 'Bank Nifty Index', exchange: 'NSE INDEX', type: 'INDEX' },
  { symbol: '^BSESN', name: 'BSE Sensex', exchange: 'BSE INDEX', type: 'INDEX' },
  { symbol: '^CNXIT', name: 'Nifty IT Index', exchange: 'NSE INDEX', type: 'INDEX' },
  { symbol: '^NSEMDCP50', name: 'Nifty Midcap 50', exchange: 'NSE INDEX', type: 'INDEX' },
  // Nifty 50 Constituents & Popular NSE Stocks
  { symbol: 'RELIANCE.NS', name: 'Reliance Industries', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'HDFCBANK.NS', name: 'HDFC Bank', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'ICICIBANK.NS', name: 'ICICI Bank', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'TCS.NS', name: 'Tata Consultancy Services (TCS)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'INFY.NS', name: 'Infosys', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'SBIN.NS', name: 'State Bank of India (SBI)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'BHARTIARTL.NS', name: 'Bharti Airtel', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'ITC.NS', name: 'ITC Limited', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'LT.NS', name: 'Larsen & Toubro (L&T)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'KOTAKBANK.NS', name: 'Kotak Mahindra Bank', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'AXISBANK.NS', name: 'Axis Bank', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'BAJFINANCE.NS', name: 'Bajaj Finance', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'BAJAJFINSV.NS', name: 'Bajaj Finserv', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'HINDUNILVR.NS', name: 'Hindustan Unilever (HUL)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'MARUTI.NS', name: 'Maruti Suzuki', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'M&M.NS', name: 'Mahindra & Mahindra', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'BAJAJ-AUTO.NS', name: 'Bajaj Auto', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'EICHERMOT.NS', name: 'Eicher Motors', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'TATASTEEL.NS', name: 'Tata Steel', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'TMPV.NS', name: 'Tata Motors Passenger Vehicles', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'TATACONSUM.NS', name: 'Tata Consumer Products', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'TATAPOWER.NS', name: 'Tata Power', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'SUNPHARMA.NS', name: 'Sun Pharmaceutical', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'TITAN.NS', name: 'Titan Company', exchange: 'NSE', type: 'EQUITY', aliases: ['Tanishq', 'Fastrack'] },
  { symbol: 'WIPRO.NS', name: 'Wipro', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'HCLTECH.NS', name: 'HCL Technologies', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'TECHM.NS', name: 'Tech Mahindra', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'NTPC.NS', name: 'NTPC Limited', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'POWERGRID.NS', name: 'Power Grid Corp', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'ONGC.NS', name: 'Oil & Natural Gas Corp (ONGC)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'COALINDIA.NS', name: 'Coal India', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'ADANIENT.NS', name: 'Adani Enterprises', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'ADANIPORTS.NS', name: 'Adani Ports & SEZ', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'ASIANPAINT.NS', name: 'Asian Paints', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'ULTRACEMCO.NS', name: 'UltraTech Cement', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'JSWSTEEL.NS', name: 'JSW Steel', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'HINDALCO.NS', name: 'Hindalco Industries', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'GRASIM.NS', name: 'Grasim Industries', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'DRREDDY.NS', name: "Dr. Reddy's Laboratories", exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'CIPLA.NS', name: 'Cipla', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'APOLLOHOSP.NS', name: 'Apollo Hospitals', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'MAXHEALTH.NS', name: 'Max Healthcare', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'DIVISLAB.NS', name: "Divi's Laboratories", exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'NESTLEIND.NS', name: 'Nestle India', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'BRITANNIA.NS', name: 'Britannia Industries', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'INDUSINDBK.NS', name: 'IndusInd Bank', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'HDFCLIFE.NS', name: 'HDFC Life Insurance', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'SBILIFE.NS', name: 'SBI Life Insurance', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'SHRIRAMFIN.NS', name: 'Shriram Finance', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'INDIGO.NS', name: 'InterGlobe Aviation (IndiGo)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'TRENT.NS', name: 'Trent', exchange: 'NSE', type: 'EQUITY', aliases: ['Zudio', 'Westside'] },
  { symbol: 'BEL.NS', name: 'Bharat Electronics (BEL)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'BSE.NS', name: 'BSE Ltd.', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'HAL.NS', name: 'Hindustan Aeronautics (HAL)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'IRCTC.NS', name: 'IRCTC', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'JIOFIN.NS', name: 'Jio Financial Services', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'ETERNAL.NS', name: 'Eternal (Zomato / Blinkit)', exchange: 'NSE', type: 'EQUITY', aliases: ['Zomato', 'Blinkit'] },
  { symbol: 'DMART.NS', name: 'Avenue Supermarts (DMart)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'HONASA.NS', name: 'Honasa Consumer (Mamaearth)', exchange: 'NSE', type: 'EQUITY', aliases: ['Mamaearth', 'Mama Earth', 'Derma Co'] },
  { symbol: 'NYKAA.NS', name: 'Nykaa (FSN E-Commerce)', exchange: 'NSE', type: 'EQUITY', aliases: ['Nykaa', 'FSN'] },
  { symbol: 'PAYTM.NS', name: 'Paytm (One97 Communications)', exchange: 'NSE', type: 'EQUITY', aliases: ['Paytm', 'One 97'] },
  { symbol: 'POLICYBZR.NS', name: 'PB Fintech (Policybazaar)', exchange: 'NSE', type: 'EQUITY', aliases: ['Policybazaar', 'Policy Bazaar', 'Paisabazaar'] },
  { symbol: 'SWIGGY.NS', name: 'Swiggy', exchange: 'NSE', type: 'EQUITY', aliases: ['Instamart'] },
  { symbol: 'FIRSTCRY.NS', name: 'Brainbees Solutions (FirstCry)', exchange: 'NSE', type: 'EQUITY', aliases: ['FirstCry', 'First Cry'] },
  { symbol: 'OLAELEC.NS', name: 'Ola Electric Mobility', exchange: 'NSE', type: 'EQUITY', aliases: ['Ola Electric', 'Ola'] },
  { symbol: 'DELHIVERY.NS', name: 'Delhivery', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'NAUKRI.NS', name: 'Info Edge (Naukri)', exchange: 'NSE', type: 'EQUITY', aliases: ['Naukri', '99acres', 'Jeevansathi'] },
  { symbol: 'JUBLFOOD.NS', name: "Jubilant FoodWorks (Domino's)", exchange: 'NSE', type: 'EQUITY', aliases: ['Dominos', "Domino's"] },
  { symbol: 'KALYANKJIL.NS', name: 'Kalyan Jewellers', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'BANKBARODA.NS', name: 'Bank of Baroda', exchange: 'NSE', type: 'EQUITY', aliases: ['BOB'] },
  { symbol: 'PNB.NS', name: 'Punjab National Bank (PNB)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'MCX.NS', name: 'Multi Commodity Exchange (MCX)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'ANGELONE.NS', name: 'Angel One', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'COFORGE.NS', name: 'Coforge', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'PERSISTENT.NS', name: 'Persistent Systems', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'KPITTECH.NS', name: 'KPIT Technologies', exchange: 'NSE', type: 'EQUITY', aliases: ['KPIT'] },
  { symbol: 'HEROMOTOCO.NS', name: 'Hero MotoCorp', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'TVSMOTOR.NS', name: 'TVS Motor', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'DABUR.NS', name: 'Dabur India', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'MARICO.NS', name: 'Marico', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'VBL.NS', name: 'Varun Beverages (PepsiCo India)', exchange: 'NSE', type: 'EQUITY', aliases: ['Pepsi'] },
  { symbol: 'LUPIN.NS', name: 'Lupin', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'AUROPHARMA.NS', name: 'Aurobindo Pharma', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'ADANIGREEN.NS', name: 'Adani Green Energy', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'BPCL.NS', name: 'Bharat Petroleum (BPCL)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'COCHINSHIP.NS', name: 'Cochin Shipyard', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'BDL.NS', name: 'Bharat Dynamics (BDL)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'RVNL.NS', name: 'Rail Vikas Nigam (RVNL)', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'AMBUJACEM.NS', name: 'Ambuja Cements', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'GODREJPROP.NS', name: 'Godrej Properties', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'LODHA.NS', name: 'Macrotech Developers (Lodha)', exchange: 'NSE', type: 'EQUITY', aliases: ['Lodha'] },
  { symbol: 'OBEROIRLTY.NS', name: 'Oberoi Realty', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'INDUSTOWER.NS', name: 'Indus Towers', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'IDEA.NS', name: 'Vodafone Idea (Vi)', exchange: 'NSE', type: 'EQUITY', aliases: ['Vodafone', 'Vi'] },
  { symbol: 'TATACOMM.NS', name: 'Tata Communications', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'PIDILITIND.NS', name: 'Pidilite Industries', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'DLF.NS', name: 'DLF Limited', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'VEDL.NS', name: 'Vedanta', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'SUZLON.NS', name: 'Suzlon Energy', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'MAZDOCK.NS', name: 'Mazagon Dock Shipbuilders', exchange: 'NSE', type: 'EQUITY' },
  { symbol: 'CDSL.NS', name: 'Central Depository Services (CDSL)', exchange: 'NSE', type: 'EQUITY' },
  // Global Benchmarks
  { symbol: 'AAPL', name: 'Apple Inc.', exchange: 'NASDAQ', type: 'EQUITY' },
  { symbol: 'NVDA', name: 'NVIDIA Corp.', exchange: 'NASDAQ', type: 'EQUITY' },
  { symbol: 'TSLA', name: 'Tesla Inc.', exchange: 'NASDAQ', type: 'EQUITY' },
  { symbol: 'SPY', name: 'S&P 500 ETF', exchange: 'NYSE', type: 'ETF' },
  { symbol: 'QQQ', name: 'Nasdaq 100 ETF', exchange: 'NASDAQ', type: 'ETF' },
] as const;

/** One-click sample chips shown beneath the search bar */
export const QUICK_TRY_SYMBOLS: readonly SymbolOption[] = [
  { symbol: 'HDFCBANK.NS', name: 'HDFC Bank', exchange: 'NSE' },
  { symbol: 'MARUTI.NS', name: 'Maruti', exchange: 'NSE' },
  { symbol: '^NSEI', name: 'Nifty 50', exchange: 'NSE INDEX' },
  { symbol: '^NSEBANK', name: 'Bank Nifty', exchange: 'NSE INDEX' },
  { symbol: 'RELIANCE.NS', name: 'Reliance', exchange: 'NSE' },
  { symbol: 'TCS.NS', name: 'TCS', exchange: 'NSE' },
] as const;

/** Popular NSE / BSE / US symbols shown when input is empty */
export const POPULAR_SYMBOLS = SYMBOL_CATALOG.slice(0, 12);

const INSTRUMENT_NAME_MAP: Record<string, string> = {
  ...Object.fromEntries(SYMBOL_CATALOG.map((item) => [item.symbol, item.name])),
  '^NSEI': 'Nifty 50',
  '^NSEBANK': 'Bank Nifty',
  '^BSESN': 'BSE Sensex',
  '^CNXIT': 'Nifty IT',
  '^NSEMDCP50': 'Nifty Midcap 50',
};

/**
 * Returns a human-friendly display name for raw Yahoo Finance symbols
 * (e.g., "^NSEBANK" -> "Bank Nifty", "^NSEI" -> "Nifty 50").
 */
export function getInstrumentDisplayName(symbol: string): string {
  const upper = symbol.trim().toUpperCase();
  if (INSTRUMENT_NAME_MAP[upper]) {
    return INSTRUMENT_NAME_MAP[upper];
  }
  if (upper.endsWith('.NS')) {
    return upper.slice(0, -3);
  }
  if (upper.endsWith('.BO')) {
    return upper.slice(0, -3);
  }
  return upper;
}

/**
 * Formats an instrument as "Bank Nifty (^NSEBANK)" when a friendly name exists,
 * or returns the raw ticker if already human-readable.
 */
export function formatInstrumentWithTicker(symbol: string): string {
  const upper = symbol.trim().toUpperCase();
  const friendly = getInstrumentDisplayName(upper);
  if (friendly.toUpperCase() === upper) {
    return upper;
  }
  return `${friendly} (${upper})`;
}

/** Theme colour tokens */
export const THEME = {
  bg: '#0a0e1a',
  surface: '#111827',
  surfaceElevated: '#1a2233',
  border: '#1f2d47',
  accent: '#6366f1',  // indigo
  accentGlow: 'rgba(99,102,241,0.25)',
  textPrimary: '#f1f5f9',
  textSecondary: '#94a3b8',
  textMuted: '#475569',
  green: '#10b981',
  red: '#ef4444',
  amber: '#f59e0b',
  purple: '#a78bfa',
  chart: {
    up: '#10b981',
    down: '#ef4444',
    wick: '#475569',
    grid: '#1f2d47',
    bg: '#0d1424',
    crosshair: '#334155',
    text: '#94a3b8',
  },
} as const;
