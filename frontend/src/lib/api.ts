// ============================================================
// src/lib/api.ts
// Centralised API client — all backend calls live here.
// Change NEXT_PUBLIC_API_BASE in .env.local to point at a
// different environment without touching any component.
// ============================================================

import axios from 'axios';

const BASE_URL = process.env.NEXT_PUBLIC_API_BASE ?? '/api/backend';

export const apiClient = axios.create({
  baseURL: BASE_URL,
  timeout: 30_000,
  headers: { 'Content-Type': 'application/json' },
});

// ─── Types ────────────────────────────────────────────────

export type OHLCVPeriod = '6mo' | '1y' | '3y' | '5y';
export type MatchScope = 'all' | 'same_sector' | 'same_stock';

export interface OHLCVBar {
  time: string;   // "YYYY-MM-DD"
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface MatchOutcome {
  pct: number;
  bars: OHLCVBar[];
}

export interface SearchMatch {
  instrument: string;
  start_date: string;
  end_date: string;
  distance: number;
  confidence_score: number;
  bars: OHLCVBar[];
  outcome: MatchOutcome | null;
}

export interface SearchResponse {
  status: string;
  scope?: MatchScope;
  sector?: string | null;
  results: SearchMatch[];
}

export interface HealthResponse {
  status: string;
  index_loaded: boolean;
  price_history_loaded: boolean;
  vectors: number;
  instruments: string[];
  instrument_sectors?: Record<string, string>;
}

export interface SymbolSuggestion {
  symbol: string;
  name: string;
  exchange: string;
  type: string;
}

interface SymbolSearchResponse {
  results: SymbolSuggestion[];
}

// ─── API Functions ────────────────────────────────────────

/**
 * Live type-ahead symbol lookup via backend Yahoo Finance autocomplete.
 */
export async function searchSymbols(
  query: string,
  limit: number = 8,
  signal?: AbortSignal,
): Promise<SymbolSuggestion[]> {
  const cleaned = query.trim();
  if (!cleaned) return [];
  const { data } = await apiClient.get<SymbolSearchResponse>('/symbols/search', {
    params: { q: cleaned, limit },
    signal,
    timeout: 8_000,
  });
  return Array.isArray(data?.results) ? data.results : [];
}

/**
 * Fetch OHLCV candlestick data for a symbol over a date range or period.
 * Omit fromDate / toDate and period to get the last year ("1y") of data.
 */
export async function fetchOHLCV(
  symbol: string,
  fromDate?: string,
  toDate?: string,
  period?: OHLCVPeriod,
  signal?: AbortSignal,
): Promise<OHLCVBar[]> {
  const params: Record<string, string> = { symbol };
  if (fromDate) params.from_date = fromDate;
  if (toDate) params.to_date = toDate;
  if (period) params.period = period;

  const { data } = await apiClient.get<OHLCVBar[]>('/ohlcv', { params, signal });
  return data;
}

/**
 * Fetch backend health & indexed instrument/sector metadata.
 */
export async function fetchHealth(): Promise<HealthResponse> {
  const { data } = await apiClient.get<HealthResponse>('/health', { timeout: 5_000 });
  return data;
}

/**
 * Run a pattern search for a symbol.
 * Returns matched historical windows sorted by confidence,
 * with instrument, bars, and outcome populated by the backend.
 */
export async function searchSymbol(
  symbol: string,
  windowSize: number = 60,
  kNeighbors: number = 5,
  outcomeDays: number = 20,
  scope: MatchScope = 'all',
): Promise<SearchResponse> {
  const { data } = await apiClient.post<SearchResponse>('/search/symbol', {
    symbol,
    window_size: windowSize,
    k_neighbors: kNeighbors,
    outcome_days: outcomeDays,
    scope,
  });
  return data;
}
