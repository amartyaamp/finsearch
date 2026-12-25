// ============================================================
// src/lib/chartUtils.ts
// Pure utility functions for TradingView Lightweight Charts.
// No React deps — safe to import in non-component contexts.
// ============================================================

import type { OHLCVBar, SearchMatch } from './api';

/**
 * Converts a hex colour to an rgba string.
 */
export function hexToRgba(hex: string, alpha: number): string {
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

/**
 * Normalises an array of OHLCV bars to start at a base value
 * (useful when overlaying historical matches on a chart so they
 * share the same visual starting point as the query pattern).
 */
export function normalizeBarsToBase(bars: OHLCVBar[], baseValue: number = 100): OHLCVBar[] {
  if (bars.length === 0) return [];
  const firstClose = bars[0].close;
  if (firstClose === 0) return bars;
  const ratio = baseValue / firstClose;
  return normalizeBarsWithRatio(bars, ratio);
}

/**
 * Scales an array of OHLCV bars by a fixed ratio (used to keep
 * post-match outcome bars continuous with the rebased match window).
 */
export function normalizeBarsWithRatio(bars: OHLCVBar[], ratio: number): OHLCVBar[] {
  return bars.map((bar) => ({
    ...bar,
    open: bar.open * ratio,
    high: bar.high * ratio,
    low: bar.low * ratio,
    close: bar.close * ratio,
  }));
}

/**
 * Generates `count` synthetic weekday dates ("YYYY-MM-DD") strictly
 * after `lastDateStr`, used to plot historical post-match outcomes
 * smoothly to the right of "Today" on the Pattern Overlay chart.
 */
export function generateFutureTradingDates(lastDateStr: string, count: number): string[] {
  if (!lastDateStr || count <= 0) return [];
  const parsed = new Date(`${lastDateStr}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return [];

  const dates: string[] = [];
  const cursor = new Date(parsed.getTime());
  while (dates.length < count) {
    cursor.setUTCDate(cursor.getUTCDate() + 1);
    const day = cursor.getUTCDay();
    if (day === 0 || day === 6) continue; // skip weekends
    dates.push(cursor.toISOString().slice(0, 10));
  }
  return dates;
}

/**
 * Converts OHLCV bars to a simple line series (close prices).
 */
export function barsToLineSeries(bars: OHLCVBar[]): { time: string; value: number }[] {
  return bars.map((b) => ({ time: b.time, value: b.close }));
}

/**
 * Colours used for the top-3 match overlays on the chart.
 */
export const MATCH_COLOURS = ['#f59e0b', '#10b981', '#a78bfa'] as const;
export const EXTRA_MATCH_COLOUR = '#38bdf8';

/**
 * Returns the consistent colour assigned to a match at 0-based rank index.
 */
export function getMatchColour(rankIdx: number): string {
  if (rankIdx >= 0 && rankIdx < MATCH_COLOURS.length) {
    return MATCH_COLOURS[rankIdx];
  }
  return EXTRA_MATCH_COLOUR;
}

/**
 * Given a confidence score (0-100), returns a colour interpolated
 * from red → amber → green.
 */
export function confidenceColour(score: number): string {
  if (score >= 75) return '#10b981'; // emerald
  if (score >= 50) return '#f59e0b'; // amber
  return '#ef4444';                   // red
}

/**
 * Formats a date string to human-readable "DD MMM YYYY".
 */
export function formatDate(dateStr: string): string {
  try {
    return new Date(dateStr).toLocaleDateString('en-IN', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      timeZone: 'UTC',
    });
  } catch {
    return dateStr;
  }
}

/**
 * Short month-year range, e.g. "Mar–Jun 2024" or "Nov 2023–Feb 2024".
 */
export function formatShortDateRange(startStr: string, endStr: string): string {
  try {
    const start = new Date(startStr);
    const end = new Date(endStr);
    const sMonth = start.toLocaleDateString('en-IN', { month: 'short', timeZone: 'UTC' });
    const eMonth = end.toLocaleDateString('en-IN', { month: 'short', timeZone: 'UTC' });
    const sYear = start.getUTCFullYear();
    const eYear = end.getUTCFullYear();
    if (sYear === eYear) {
      return `${sMonth}–${eMonth} ${eYear}`;
    }
    return `${sMonth} ${sYear}–${eMonth} ${eYear}`;
  } catch {
    return `${startStr} → ${endStr}`;
  }
}

/**
 * Given a list of SearchMatch objects, extracts the top N by
 * confidence_score for chart overlay display.
 */
export function getTopMatches(matches: SearchMatch[], n: number = 3): SearchMatch[] {
  return [...matches]
    .sort((a, b) => b.confidence_score - a.confidence_score)
    .slice(0, n);
}

/**
 * Normalizes a lightweight-charts Time value (ISO string or BusinessDay object)
 * into a "YYYY-MM-DD" string for reliable Map lookups and display.
 */
export function formatChartTime(time: unknown): string | null {
  if (typeof time === 'string') return time;
  if (
    time &&
    typeof time === 'object' &&
    'year' in time &&
    'month' in time &&
    'day' in time
  ) {
    const bd = time as { year: number; month: number; day: number };
    const m = String(bd.month).padStart(2, '0');
    const d = String(bd.day).padStart(2, '0');
    return `${bd.year}-${m}-${d}`;
  }
  return null;
}

/**
 * Deduplicates OHLCV bars by `time` (keeping the last occurrence)
 * and sorts ascending by `time` so lightweight-charts never rejects data.
 */
export function dedupeAndSortBars(bars: OHLCVBar[]): OHLCVBar[] {
  const byTime = new Map<string, OHLCVBar>();
  for (const bar of bars) {
    if (bar && bar.time) {
      byTime.set(bar.time, bar);
    }
  }
  return Array.from(byTime.values()).sort((a, b) => a.time.localeCompare(b.time));
}

/**
 * Formats trading volume concisely for chart HUDs (e.g., 12.4M, 845K).
 */
export function formatCompactVolume(volume: number): string {
  if (!Number.isFinite(volume) || volume <= 0) return '—';
  if (volume >= 1_000_000_000) return `${(volume / 1_000_000_000).toFixed(2)}B`;
  if (volume >= 1_000_000) return `${(volume / 1_000_000).toFixed(2)}M`;
  if (volume >= 1_000) return `${(volume / 1_000).toFixed(1)}K`;
  return String(Math.round(volume));
}
