'use client';
// ============================================================
// src/app/page.tsx
// Sample 1 Minimalist Layout — compact Google-style search bar,
// bold 3-tab Match Scope bar (Same Sector default with smart
// fallback for external tickers), collapsible ⚙ settings,
// inline chart KPIs, and auto-loaded HDFC Bank first-visit demo.
// ============================================================

import { useState, useCallback, useEffect, useMemo, useRef } from 'react';
import axios from 'axios';
import { BarChart2, GitBranch, SlidersHorizontal, ChevronDown } from 'lucide-react';

import { SymbolSearchBar } from '@/components/SymbolSearch/SymbolSearchBar';
import { CandlestickChart } from '@/components/Chart/CandlestickChart';
import { PatternOverlayChart } from '@/components/Chart/PatternOverlayChart';
import { MatchCardList } from '@/components/MatchCard/MatchCardList';
import { ErrorBanner } from '@/components/ErrorBanner/ErrorBanner';
import { Navbar } from '@/components/Layout/Navbar';

import {
  fetchHealth,
  fetchOHLCV,
  searchSymbol,
  type MatchScope,
  type OHLCVBar,
  type OHLCVPeriod,
  type SearchMatch,
} from '@/lib/api';
import {
  DEFAULT_DEMO_SYMBOL,
  DEFAULT_WINDOW_SIZE,
  DEFAULT_K_NEIGHBORS,
  DEFAULT_OUTCOME_DAYS,
  getInstrumentDisplayName,
} from '@/lib/constants';
import styles from './page.module.css';

type TabId = 'overlay' | 'candlestick';

function formatSearchError(symbol: string, err: unknown): string {
  if (axios.isAxiosError(err)) {
    const status = err.response?.status;
    const rawDetail = (err.response?.data as { detail?: unknown } | undefined)?.detail;
    const detail = typeof rawDetail === 'string' && rawDetail.trim() ? rawDetail.trim() : null;

    if (status === 404) {
      return detail ?? `No price data found for "${symbol}". Try picking a stock from the dropdown suggestions (NSE stocks end in .NS).`;
    }
    if (status === 429) {
      return detail
        ? `${detail}. Please wait before running more searches.`
        : 'Daily search rate limit reached. Please try again later.';
    }
    if (status === 503) {
      return detail ?? 'The pattern search service is temporarily unavailable. Please try again shortly.';
    }
    if (status === 400 || status === 422) {
      return detail ?? `Invalid search parameters for "${symbol}".`;
    }
    if (detail) {
      return `Failed to search "${symbol}": ${detail}`;
    }
    return `Failed to search "${symbol}": ${err.message}`;
  }

  const msg = err instanceof Error ? err.message : 'Unexpected error';
  return `Failed to search "${symbol}": ${msg}`;
}

export default function HomePage() {
  // ── Form & filter state ───────────────────────────────
  const [symbol, setSymbol] = useState(DEFAULT_DEMO_SYMBOL);
  const windowSize = DEFAULT_WINDOW_SIZE;
  const [kNeighbors, setKNeighbors] = useState(DEFAULT_K_NEIGHBORS);
  const [outcomeDays, setOutcomeDays] = useState(DEFAULT_OUTCOME_DAYS);
  const [matchScope, setMatchScope] = useState<MatchScope>('same_sector');

  const [lastSearchedK, setLastSearchedK] = useState(DEFAULT_K_NEIGHBORS);
  const [lastSearchedOutcomeDays, setLastSearchedOutcomeDays] = useState(DEFAULT_OUTCOME_DAYS);
  const [lastSearchedScope, setLastSearchedScope] = useState<MatchScope>('same_sector');

  // Indexed universe metadata from /health
  const [instrumentSectors, setInstrumentSectors] = useState<Record<string, string>>({});
  const [activeSector, setActiveSector] = useState<string | null>('Banking');
  const [scopeNote, setScopeNote] = useState<string | null>(null);

  // ── Data state (searchOhlcv decoupled from priceChartBars) ─
  const [searchOhlcv, setSearchOhlcv] = useState<OHLCVBar[]>([]);
  const [priceChartBars, setPriceChartBars] = useState<OHLCVBar[]>([]);
  const [pricePeriod, setPricePeriod] = useState<OHLCVPeriod>('1y');
  const [isPriceChartLoading, setIsPriceChartLoading] = useState(false);
  const [priceChartError, setPriceChartError] = useState<string | null>(null);
  const [matches, setMatches] = useState<SearchMatch[]>([]);
  const [activeSymbol, setActiveSymbol] = useState<string>(DEFAULT_DEMO_SYMBOL);

  // ── UI state ──────────────────────────────────────────
  const [isSearching, setIsSearching] = useState(true);
  const [isUpdatingMatches, setIsUpdatingMatches] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>('overlay');
  const [selectedMatchIdx, setSelectedMatchIdx] = useState<number | null>(null);

  const searchSeqRef = useRef(0);
  const priceSeqRef = useRef(0);
  const priceAbortRef = useRef<AbortController | null>(null);
  const ohlcvCacheRef = useRef<Map<string, OHLCVBar[]>>(new Map());
  const instrumentSectorsRef = useRef<Record<string, string>>({});
  const hasBootstrappedRef = useRef(false);

  useEffect(() => {
    instrumentSectorsRef.current = instrumentSectors;
  }, [instrumentSectors]);

  // ── Search handler (smart Same Sector default + auto-fallback for external tickers) ─
  const runSearch = useCallback(
    async (sym: string, explicitScope?: MatchScope) => {
      const cleanedSym = sym.trim().toUpperCase();
      if (!cleanedSym) return;
      const seq = ++searchSeqRef.current;

      // Cancel any in-flight Price Chart timeframe request from a prior symbol/period
      priceAbortRef.current?.abort();
      priceSeqRef.current += 1;
      setIsPriceChartLoading(false);
      setPriceChartError(null);
      setPricePeriod('1y');

      const knownSectors = instrumentSectorsRef.current;
      const sectorsLoaded = Object.keys(knownSectors).length > 0;
      const lookupSector = (s: string): string | null => {
        if (knownSectors[s]) return knownSectors[s];
        if (s.endsWith('.BO')) {
          return knownSectors[`${s.slice(0, -3)}.NS`] ?? null;
        }
        return null;
      };
      const knownSector = lookupSector(cleanedSym);

      // 3-tier smart default:
      // 1) Mapped sector -> Same Sector
      // 2) Unmapped/global ticker (e.g. GOOG, AAPL) -> Same Stock (5y self-history)
      // 3) Fallback -> All Stocks (if a recent IPO lacks enough self-history)
      let targetScope: MatchScope;
      let nextNote: string | null = null;
      if (explicitScope) {
        targetScope = explicitScope;
      } else if (sectorsLoaded && !knownSector) {
        targetScope = 'same_stock';
        nextNote = `Showing Same Stock · 5y self-history (${cleanedSym} isn't in an indexed sector)`;
      } else {
        targetScope = 'same_sector';
      }

      setError(null);
      setMatches([]);
      setSelectedMatchIdx(null);
      setMatchScope(targetScope);
      setLastSearchedScope(targetScope);
      setScopeNote(nextNote);
      setActiveSector(knownSector);
      setIsSearching(true);
      setIsUpdatingMatches(false);
      setActiveSymbol(cleanedSym);
      setActiveTab('overlay');

      try {
        const [ohlcvData, initialSearchRes] = await Promise.all([
          fetchOHLCV(cleanedSym, undefined, undefined, '1y'),
          searchSymbol(cleanedSym, windowSize, kNeighbors, outcomeDays, targetScope),
        ]);
        if (seq !== searchSeqRef.current) return;

        let finalRes = initialSearchRes;
        let finalScope = targetScope;

        // If /health wasn't loaded yet and Same Sector had no sector, try Same Stock first
        if (
          !explicitScope &&
          targetScope === 'same_sector' &&
          !initialSearchRes.sector &&
          initialSearchRes.results.length === 0
        ) {
          finalScope = 'same_stock';
          nextNote = `Showing Same Stock · 5y self-history (${cleanedSym} isn't in an indexed sector)`;
          finalRes = await searchSymbol(cleanedSym, windowSize, kNeighbors, outcomeDays, 'same_stock');
          if (seq !== searchSeqRef.current) return;
        }

        // If Same Stock had no non-overlapping history (e.g. recent IPO < 120d), fall back to All Stocks
        if (!explicitScope && finalScope === 'same_stock' && finalRes.results.length === 0) {
          finalScope = 'all';
          nextNote = `Showing All Stocks · ${cleanedSym} has limited self-history`;
          finalRes = await searchSymbol(cleanedSym, windowSize, kNeighbors, outcomeDays, 'all');
          if (seq !== searchSeqRef.current) return;
        }

        ohlcvCacheRef.current.set(`${cleanedSym}|1y`, ohlcvData);
        setSearchOhlcv(ohlcvData);
        setPriceChartBars(ohlcvData);
        setMatches(finalRes.results);
        setActiveSector(finalRes.sector ?? knownSector ?? null);
        setMatchScope(finalScope);
        setLastSearchedScope(finalScope);
        setScopeNote(nextNote);
        setLastSearchedK(kNeighbors);
        setLastSearchedOutcomeDays(outcomeDays);
      } catch (err: unknown) {
        if (seq !== searchSeqRef.current) return;
        setSearchOhlcv([]);
        setPriceChartBars([]);
        setMatches([]);
        setError(formatSearchError(cleanedSym, err));
      } finally {
        if (seq === searchSeqRef.current) {
          setIsSearching(false);
        }
      }
    },
    [windowSize, kNeighbors, outcomeDays],
  );

  // ── Bootstrap: fetch /health sectors + auto-load HDFC Bank on first visit ──
  useEffect(() => {
    let active = true;

    fetchHealth()
      .then((data) => {
        if (!active) return;
        const normalizedSectors: Record<string, string> = {};
        for (const [k, v] of Object.entries(data.instrument_sectors ?? {})) {
          normalizedSectors[k.toUpperCase()] = v;
        }
        instrumentSectorsRef.current = normalizedSectors;
        setInstrumentSectors(normalizedSectors);
      })
      .catch(() => {
        // Non-blocking: Navbar already reflects offline status
      });

    if (!hasBootstrappedRef.current) {
      hasBootstrappedRef.current = true;
      runSearch(DEFAULT_DEMO_SYMBOL, 'same_sector');
    }

    return () => {
      active = false;
      priceAbortRef.current?.abort();
    };
  }, [runSearch]);

  // ── Price Chart timeframe switcher (decoupled from queryBars) ─
  const handlePeriodChange = useCallback(
    async (nextPeriod: OHLCVPeriod) => {
      if (!activeSymbol) return;
      setPricePeriod(nextPeriod);
      setPriceChartError(null);

      const cacheKey = `${activeSymbol.toUpperCase()}|${nextPeriod}`;
      const cached = ohlcvCacheRef.current.get(cacheKey);
      if (cached) {
        priceAbortRef.current?.abort();
        priceSeqRef.current += 1;
        setIsPriceChartLoading(false);
        setPriceChartBars(cached);
        return;
      }

      priceAbortRef.current?.abort();
      const controller = new AbortController();
      priceAbortRef.current = controller;
      const seq = ++priceSeqRef.current;
      const targetSym = activeSymbol;

      setIsPriceChartLoading(true);
      try {
        const bars = await fetchOHLCV(
          targetSym,
          undefined,
          undefined,
          nextPeriod,
          controller.signal,
        );
        if (seq !== priceSeqRef.current || controller.signal.aborted) return;

        ohlcvCacheRef.current.set(cacheKey, bars);
        setPriceChartBars(bars);
      } catch (err: unknown) {
        if (controller.signal.aborted || axios.isCancel(err)) return;
        if (seq !== priceSeqRef.current) return;
        setPriceChartError(
          `Could not load ${nextPeriod.toUpperCase()} bars for ${targetSym}. Showing previous bars.`,
        );
      } finally {
        if (seq === priceSeqRef.current) {
          setIsPriceChartLoading(false);
        }
      }
    },
    [activeSymbol],
  );

  // ── Live-update matches when scope or ⚙ sliders change ──
  useEffect(() => {
    if (!activeSymbol || searchOhlcv.length === 0 || isSearching) return;
    if (
      kNeighbors === lastSearchedK &&
      outcomeDays === lastSearchedOutcomeDays &&
      matchScope === lastSearchedScope
    ) {
      return;
    }

    const delayMs = matchScope !== lastSearchedScope ? 0 : 280;
    const timer = setTimeout(async () => {
      const seq = ++searchSeqRef.current;
      setIsUpdatingMatches(true);
      setError(null);
      try {
        const searchRes = await searchSymbol(
          activeSymbol,
          windowSize,
          kNeighbors,
          outcomeDays,
          matchScope,
        );
        if (seq !== searchSeqRef.current) return;
        setMatches(searchRes.results);
        if (searchRes.sector !== undefined) {
          setActiveSector(searchRes.sector);
        }
        setLastSearchedK(kNeighbors);
        setLastSearchedOutcomeDays(outcomeDays);
        setLastSearchedScope(matchScope);
        setSelectedMatchIdx((prev) =>
          prev !== null && prev < searchRes.results.length ? prev : null,
        );
      } catch (err: unknown) {
        if (seq !== searchSeqRef.current) return;
        setError(formatSearchError(activeSymbol, err));
      } finally {
        if (seq === searchSeqRef.current) {
          setIsUpdatingMatches(false);
        }
      }
    }, delayMs);

    return () => clearTimeout(timer);
  }, [
    activeSymbol,
    searchOhlcv.length,
    isSearching,
    windowSize,
    kNeighbors,
    outcomeDays,
    matchScope,
    lastSearchedK,
    lastSearchedOutcomeDays,
    lastSearchedScope,
  ]);

  // ── Derived data ──────────────────────────────────────
  const queryBars = useMemo(
    () => searchOhlcv.slice(-windowSize),
    [searchOhlcv, windowSize],
  );

  const outcomeSummary = useMemo(() => {
    const withOutcome = matches
      .map((m) => m.outcome)
      .filter((o): o is NonNullable<SearchMatch['outcome']> => o !== null);

    if (withOutcome.length === 0) return null;

    const pcts = withOutcome.map((o) => o.pct);
    const positiveCount = pcts.filter((p) => p >= 0).length;
    const avgPct = pcts.reduce((sum, p) => sum + p, 0) / pcts.length;
    const bestPct = Math.max(...pcts);
    const worstPct = Math.min(...pcts);

    return {
      totalWithOutcome: withOutcome.length,
      positiveCount,
      avgPct,
      bestPct,
      worstPct,
    };
  }, [matches]);

  const activeFriendlyName = activeSymbol ? getInstrumentDisplayName(activeSymbol) : '';
  const activeUpper = activeSymbol.toUpperCase();
  const resolvedSector =
    activeSector ??
    (activeUpper
      ? (instrumentSectors[activeUpper] ??
        (activeUpper.endsWith('.BO')
          ? (instrumentSectors[`${activeUpper.slice(0, -3)}.NS`] ?? null)
          : null))
      : null);
  const canFilterSameSector = Boolean(resolvedSector);

  const handleToggleSelectMatch = useCallback((idx: number) => {
    setSelectedMatchIdx((prev) => (prev === idx ? null : idx));
    setActiveTab('overlay');
  }, []);

  const handleScopeClick = useCallback((nextScope: MatchScope) => {
    setScopeNote(null);
    setMatchScope(nextScope);
  }, []);

  const kPct = ((kNeighbors - 1) / (10 - 1)) * 100;
  const dPct = ((outcomeDays - 5) / (60 - 5)) * 100;

  return (
    <>
      <Navbar />

      <main className={styles.main}>
        {/* ── Compact Search Bar + 1-line Try Chips ── */}
        <section className={styles.searchSection}>
          <SymbolSearchBar
            value={symbol}
            activeSymbol={activeSymbol}
            onChange={setSymbol}
            onSubmit={(sym) => runSearch(sym)}
            isLoading={isSearching}
          />

          {/* ── Prominent 3-Tab Scope Bar + Compact ⚙ Popover Toggle ── */}
          <div className={styles.scopeBarRow}>
            <div
              className={styles.scopeTabs}
              role="group"
              aria-label="Match scope"
            >
              <button
                type="button"
                className={`${styles.scopeBtn} ${matchScope === 'same_sector' ? styles.scopeBtnActive : ''}`}
                onClick={() => handleScopeClick('same_sector')}
                disabled={!canFilterSameSector}
                title={
                  canFilterSameSector
                    ? `Match against ${resolvedSector} sector stocks`
                    : 'Sector filter available for indexed NSE stocks'
                }
              >
                <span>Same Sector</span>
                {resolvedSector && (
                  <span className={styles.sectorBadge}>{resolvedSector}</span>
                )}
              </button>

              <button
                type="button"
                className={`${styles.scopeBtn} ${matchScope === 'same_stock' ? styles.scopeBtnActive : ''}`}
                onClick={() => handleScopeClick('same_stock')}
                title={`Match against ${activeFriendlyName}'s own 5-year history`}
              >
                Same Stock
              </button>

              <button
                type="button"
                className={`${styles.scopeBtn} ${matchScope === 'all' ? styles.scopeBtnActive : ''}`}
                onClick={() => handleScopeClick('all')}
              >
                All Stocks
              </button>
            </div>

            <button
              type="button"
              className={`${styles.gearBtn} ${settingsOpen ? styles.gearBtnOpen : ''}`}
              onClick={() => setSettingsOpen((prev) => !prev)}
              aria-expanded={settingsOpen}
              aria-controls="finsearch-settings-panel"
              title="Adjust match count and outcome horizon"
            >
              <SlidersHorizontal size={13} />
              <span>{kNeighbors} · {outcomeDays}d</span>
              <ChevronDown size={13} className={settingsOpen ? styles.chevronOpen : ''} />
            </button>
          </div>

          {/* Subtle smart-default scope cue */}
          {scopeNote && activeSymbol && !isSearching && (
            <div className={styles.fallbackCue}>
              <span className={styles.fallbackDot} />
              <span>{scopeNote}</span>
            </div>
          )}

          {/* Compact ⚙ Settings Popover */}
          {settingsOpen && (
            <div id="finsearch-settings-panel" className={styles.settingsPanel}>
              <div className={styles.sliderField}>
                <div className={styles.sliderHeader}>
                  <label htmlFor="k-neighbors-slider" className={styles.sliderLabel}>
                    Top Matches
                  </label>
                  <span className={styles.sliderValue}>{kNeighbors}</span>
                </div>
                <input
                  id="k-neighbors-slider"
                  type="range"
                  min={1}
                  max={10}
                  step={1}
                  value={kNeighbors}
                  onChange={(e) => setKNeighbors(Number(e.target.value))}
                  className={styles.slider}
                  style={{ '--pct': `${kPct}%` } as React.CSSProperties}
                />
              </div>

              <div className={styles.sliderField}>
                <div className={styles.sliderHeader}>
                  <label htmlFor="outcome-days-slider" className={styles.sliderLabel}>
                    Outcome Window
                  </label>
                  <span className={styles.sliderValue}>{outcomeDays}d later</span>
                </div>
                <input
                  id="outcome-days-slider"
                  type="range"
                  min={5}
                  max={60}
                  step={5}
                  value={outcomeDays}
                  onChange={(e) => setOutcomeDays(Number(e.target.value))}
                  className={styles.slider}
                  style={{ '--pct': `${dPct}%` } as React.CSSProperties}
                />
              </div>
            </div>
          )}
        </section>

        {/* ── Error ── */}
        {error && (
          <div className={styles.errorWrapper}>
            <ErrorBanner message={error} onDismiss={() => setError(null)} />
          </div>
        )}

        {/* ── Chart + Inline KPIs ── */}
        {(searchOhlcv.length > 0 || isSearching) && (
          <section className={styles.results}>
            {searchOhlcv.length > 0 && (
              <div className={styles.chartSection}>
                <div className={styles.chartHeaderBar}>
                  <div className={styles.tabs}>
                    {matches.length > 0 && (
                      <button
                        id="tab-overlay"
                        type="button"
                        className={`${styles.tab} ${activeTab === 'overlay' ? styles.tabActive : ''}`}
                        onClick={() => setActiveTab('overlay')}
                      >
                        <GitBranch size={14} />
                        Pattern Overlay
                      </button>
                    )}
                    <button
                      id="tab-candlestick"
                      type="button"
                      className={`${styles.tab} ${activeTab === 'candlestick' ? styles.tabActive : ''}`}
                      onClick={() => setActiveTab('candlestick')}
                    >
                      <BarChart2 size={14} />
                      Price Chart
                    </button>
                  </div>

                  {/* Compact inline KPI pills (replaces verbose Summary Banner) */}
                  <div className={styles.kpiStrip}>
                    {isUpdatingMatches && (
                      <span className={styles.updatingTag}>Updating…</span>
                    )}
                    {outcomeSummary && !isSearching && (
                      <>
                        <span className={styles.kpiPill}>
                          <strong>
                            {outcomeSummary.positiveCount}/{outcomeSummary.totalWithOutcome}
                          </strong>{' '}
                          up
                        </span>
                        <span className={styles.kpiPill}>
                          Avg{' '}
                          <strong
                            className={
                              outcomeSummary.avgPct >= 0 ? styles.textPos : styles.textNeg
                            }
                          >
                            {outcomeSummary.avgPct >= 0 ? '+' : ''}
                            {outcomeSummary.avgPct.toFixed(2)}%
                          </strong>
                        </span>
                        <span className={styles.kpiPill}>
                          <strong
                            className={
                              outcomeSummary.worstPct >= 0 ? styles.textPos : styles.textNeg
                            }
                          >
                            {outcomeSummary.worstPct >= 0 ? '+' : ''}
                            {outcomeSummary.worstPct.toFixed(1)}%
                          </strong>
                          {' / '}
                          <strong className={styles.textPos}>
                            {outcomeSummary.bestPct >= 0 ? '+' : ''}
                            {outcomeSummary.bestPct.toFixed(1)}%
                          </strong>
                        </span>
                      </>
                    )}
                  </div>
                </div>

                {activeTab === 'overlay' && matches.length > 0 && (
                  <PatternOverlayChart
                    activeSymbol={activeSymbol}
                    queryBars={queryBars}
                    matches={matches}
                    outcomeDays={lastSearchedOutcomeDays}
                    selectedMatchIdx={selectedMatchIdx}
                    onSelectMatch={handleToggleSelectMatch}
                    height={360}
                  />
                )}
                {activeTab === 'candlestick' && (
                  <CandlestickChart
                    bars={priceChartBars}
                    period={pricePeriod}
                    onPeriodChange={handlePeriodChange}
                    isLoading={isPriceChartLoading}
                    error={priceChartError}
                    height={360}
                  />
                )}
              </div>
            )}

            {/* ── Match cards ── */}
            <div className={styles.matchSection}>
              {!isSearching && !isUpdatingMatches && matches.length === 0 && matchScope !== 'all' ? (
                <div className={styles.emptyScope}>
                  <span>
                    No non-overlapping historical matches found under this filter.
                  </span>
                  <button
                    type="button"
                    className={styles.scopeResetBtn}
                    onClick={() => handleScopeClick('all')}
                  >
                    Search All Stocks
                  </button>
                </div>
              ) : (
                <MatchCardList
                  matches={matches}
                  isLoading={isSearching}
                  selectedIndex={selectedMatchIdx}
                  onSelect={handleToggleSelectMatch}
                />
              )}
            </div>

            <p className={styles.footerDisclaimer}>
              Historical chart retrieval ({windowSize}d shape) — not a price prediction or financial advice.
            </p>
          </section>
        )}
      </main>
    </>
  );
}
