'use client';
// ============================================================
// src/app/page.tsx
// Root page — composes all feature components into the
// FinSearch dashboard. All data-fetching logic lives here;
// child components stay purely presentational.
// ============================================================

import { useState, useCallback, useEffect, useMemo, useRef } from 'react';
import axios from 'axios';
import { BarChart2, GitBranch, TrendingUp, TrendingDown } from 'lucide-react';

import { SymbolSearchBar } from '@/components/SymbolSearch/SymbolSearchBar';
import { SearchControls } from '@/components/SymbolSearch/SearchControls';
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
  // ── Form state ────────────────────────────────────────
  const [symbol, setSymbol] = useState('');
  const windowSize = DEFAULT_WINDOW_SIZE;
  const [kNeighbors, setKNeighbors] = useState(DEFAULT_K_NEIGHBORS);
  const [outcomeDays, setOutcomeDays] = useState(DEFAULT_OUTCOME_DAYS);

  // Track parameters used for the currently displayed results
  const [matchScope, setMatchScope] = useState<MatchScope>('all');
  const [lastSearchedK, setLastSearchedK] = useState(DEFAULT_K_NEIGHBORS);
  const [lastSearchedOutcomeDays, setLastSearchedOutcomeDays] = useState(DEFAULT_OUTCOME_DAYS);
  const [lastSearchedScope, setLastSearchedScope] = useState<MatchScope>('all');

  // Indexed universe metadata from /health (for sector & same-stock scope availability)
  const [indexedInstruments, setIndexedInstruments] = useState<Set<string>>(new Set());
  const [instrumentSectors, setInstrumentSectors] = useState<Record<string, string>>({});
  const [activeSector, setActiveSector] = useState<string | null>(null);

  // ── Data state (searchOhlcv decoupled from priceChartBars) ─
  const [searchOhlcv, setSearchOhlcv] = useState<OHLCVBar[]>([]);
  const [priceChartBars, setPriceChartBars] = useState<OHLCVBar[]>([]);
  const [pricePeriod, setPricePeriod] = useState<OHLCVPeriod>('1y');
  const [isPriceChartLoading, setIsPriceChartLoading] = useState(false);
  const [priceChartError, setPriceChartError] = useState<string | null>(null);
  const [matches, setMatches] = useState<SearchMatch[]>([]);
  const [activeSymbol, setActiveSymbol] = useState<string>('');

  // ── UI state ──────────────────────────────────────────
  const [isSearching, setIsSearching] = useState(false);
  const [isUpdatingMatches, setIsUpdatingMatches] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>('overlay');
  const [selectedMatchIdx, setSelectedMatchIdx] = useState<number | null>(null);

  const resultsRef = useRef<HTMLDivElement>(null);
  const searchSeqRef = useRef(0);
  const priceSeqRef = useRef(0);
  const priceAbortRef = useRef<AbortController | null>(null);
  const ohlcvCacheRef = useRef<Map<string, OHLCVBar[]>>(new Map());

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((data) => {
        if (!active) return;
        const instSet = new Set((data.instruments ?? []).map((s) => s.toUpperCase()));
        setIndexedInstruments(instSet);
        const normalizedSectors: Record<string, string> = {};
        for (const [k, v] of Object.entries(data.instrument_sectors ?? {})) {
          normalizedSectors[k.toUpperCase()] = v;
        }
        setInstrumentSectors(normalizedSectors);
      })
      .catch(() => {
        // Non-blocking: Navbar already displays offline indicator
      });
    return () => {
      active = false;
      priceAbortRef.current?.abort();
    };
  }, []);

  // ── Search handler ────────────────────────────────────
  const handleSearch = useCallback(async (sym: string) => {
    if (!sym) return;
    const seq = ++searchSeqRef.current;

    // Cancel any in-flight Price Chart timeframe request from a prior symbol/period
    priceAbortRef.current?.abort();
    priceSeqRef.current += 1;
    setIsPriceChartLoading(false);
    setPriceChartError(null);
    setPricePeriod('1y');

    setError(null);
    setMatches([]);
    setSelectedMatchIdx(null);
    setMatchScope('all');
    setLastSearchedScope('all');
    setActiveSector(instrumentSectors[sym.toUpperCase()] ?? null);
    setIsSearching(true);
    setIsUpdatingMatches(false);
    setActiveSymbol(sym);
    setActiveTab('overlay');

    try {
      const [ohlcvData, searchRes] = await Promise.all([
        fetchOHLCV(sym, undefined, undefined, '1y'),
        searchSymbol(sym, windowSize, kNeighbors, outcomeDays, 'all'),
      ]);
      if (seq !== searchSeqRef.current) return;

      ohlcvCacheRef.current.set(`${sym.toUpperCase()}|1y`, ohlcvData);
      setSearchOhlcv(ohlcvData);
      setPriceChartBars(ohlcvData);
      setMatches(searchRes.results);
      if (searchRes.sector !== undefined) {
        setActiveSector(searchRes.sector);
      }
      setLastSearchedK(kNeighbors);
      setLastSearchedOutcomeDays(outcomeDays);
      setLastSearchedScope('all');

      setTimeout(() => resultsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 100);
    } catch (err: unknown) {
      if (seq !== searchSeqRef.current) return;
      setSearchOhlcv([]);
      setPriceChartBars([]);
      setMatches([]);
      setError(formatSearchError(sym, err));
    } finally {
      if (seq === searchSeqRef.current) {
        setIsSearching(false);
      }
    }
  }, [windowSize, kNeighbors, outcomeDays, instrumentSectors]);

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

  // ── Live-update matches when sliders or scope change after a search ──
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
  // Strictly derived from search-time 1y bars; unaffected by Price Chart timeframe switching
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
  const showActiveRawTicker =
    Boolean(activeSymbol) &&
    activeFriendlyName.toUpperCase() !== activeSymbol.toUpperCase();
  const isSymbolIndexed =
    Boolean(activeSymbol) && indexedInstruments.has(activeSymbol.toUpperCase());
  const resolvedSector =
    activeSector ?? (activeSymbol ? (instrumentSectors[activeSymbol.toUpperCase()] ?? null) : null);
  const canFilterSameSector = Boolean(resolvedSector);
  const canFilterSameStock = isSymbolIndexed;

  const handleToggleSelectMatch = useCallback((idx: number) => {
    setSelectedMatchIdx((prev) => (prev === idx ? null : idx));
    setActiveTab('overlay');
  }, []);

  return (
    <>
      <Navbar />

      <main className={styles.main}>
        {/* ── Hero section ── */}
        <section className={styles.hero}>
          <div className={styles.heroBadge}>
            <span className={styles.heroBadgeDot} />
            Time-Series Similarity Search · 5Y Nifty 50 &amp; Bank Nifty
          </div>
          <h1 className={styles.heroTitle}>
            Reverse search for&nbsp;
            <span className={styles.heroAccent}>stock charts</span>
          </h1>
          <p className={styles.heroSubtitle}>
            Retrieve the closest {windowSize}-day historical price &amp; volume windows across
            Nifty 50 — and inspect how they played out.
          </p>

          {/* ── Search bar ── */}
          <SymbolSearchBar
            value={symbol}
            onChange={setSymbol}
            onSubmit={handleSearch}
            isLoading={isSearching}
          />

          {/* ── Parameter controls ── */}
          <SearchControls
            windowSize={windowSize}
            kNeighbors={kNeighbors}
            outcomeDays={outcomeDays}
            onKNeighborsChange={setKNeighbors}
            onOutcomeDaysChange={setOutcomeDays}
          />
        </section>

        {/* ── Error ── */}
        {error && (
          <div className={styles.errorWrapper}>
            <ErrorBanner message={error} onDismiss={() => setError(null)} />
          </div>
        )}

        {/* ── Results ── */}
        {(searchOhlcv.length > 0 || isSearching) && (
          <section ref={resultsRef} className={styles.results}>
            {/* Section header + minimal 3-pill scope filter */}
            {activeSymbol && (
              <div className={styles.sectionHeaderRow}>
                <div className={styles.sectionHeader}>
                  <h2 className={styles.sectionTitle}>
                    <span>{activeFriendlyName}</span>
                    {showActiveRawTicker && (
                      <span className={styles.sectionSymbol}>{activeSymbol}</span>
                    )}
                  </h2>
                  <p className={styles.sectionSubtitle}>
                    {matches.length} historical match{matches.length !== 1 ? 'es' : ''} ·{' '}
                    {lastSearchedScope === 'same_stock'
                      ? `${activeFriendlyName} history`
                      : lastSearchedScope === 'same_sector' && resolvedSector
                        ? `${resolvedSector} sector`
                        : 'All Nifty 50 & Bank Nifty'}
                    {isUpdatingMatches && ' · Updating…'}
                  </p>
                </div>

                <div
                  className={styles.scopeGroup}
                  role="group"
                  aria-label="Match universe scope"
                >
                  <button
                    type="button"
                    className={`${styles.scopePill} ${matchScope === 'all' ? styles.scopePillActive : ''}`}
                    onClick={() => setMatchScope('all')}
                  >
                    All
                  </button>
                  <button
                    type="button"
                    className={`${styles.scopePill} ${matchScope === 'same_sector' ? styles.scopePillActive : ''}`}
                    onClick={() => setMatchScope('same_sector')}
                    disabled={!canFilterSameSector}
                    title={
                      canFilterSameSector
                        ? `Filter matches to ${resolvedSector} sector stocks`
                        : 'Sector filter available for Nifty 50 stocks'
                    }
                  >
                    {resolvedSector ? `Same Sector (${resolvedSector})` : 'Same Sector'}
                  </button>
                  <button
                    type="button"
                    className={`${styles.scopePill} ${matchScope === 'same_stock' ? styles.scopePillActive : ''}`}
                    onClick={() => setMatchScope('same_stock')}
                    disabled={!canFilterSameStock}
                    title={
                      canFilterSameStock
                        ? `Match only against ${activeFriendlyName}'s own past history`
                        : 'Same-stock history available for Nifty 50 indexed symbols'
                    }
                  >
                    Same Stock
                  </button>
                </div>
              </div>
            )}

            {/* ── Historical Retrieval Summary Banner ── */}
            {outcomeSummary && !isSearching && (
              <div className={styles.summaryBanner}>
                <div className={styles.summaryMain}>
                  <span
                    className={`${styles.summaryIcon} ${
                      outcomeSummary.avgPct >= 0 ? styles.summaryIconPos : styles.summaryIconNeg
                    }`}
                  >
                    {outcomeSummary.avgPct >= 0 ? (
                      <TrendingUp size={18} />
                    ) : (
                      <TrendingDown size={18} />
                    )}
                  </span>
                  <div className={styles.summaryTextWrap}>
                    <p className={styles.summaryHeadline}>
                      <strong>{outcomeSummary.totalWithOutcome}</strong> matched setups ·{' '}
                      <strong>
                        {outcomeSummary.positiveCount}/{outcomeSummary.totalWithOutcome}
                      </strong>{' '}
                      positive <strong>{lastSearchedOutcomeDays}d later</strong>
                    </p>
                    <p className={styles.summaryNote}>
                      Historical chart retrieval only — not a price prediction or financial advice.
                    </p>
                  </div>
                </div>

                <div className={styles.summaryStats}>
                  <div className={styles.summaryStat}>
                    <span className={styles.summaryStatLabel}>Avg Move</span>
                    <span
                      className={`${styles.summaryStatValue} ${
                        outcomeSummary.avgPct >= 0 ? styles.textPos : styles.textNeg
                      }`}
                    >
                      {outcomeSummary.avgPct >= 0 ? '+' : ''}
                      {outcomeSummary.avgPct.toFixed(2)}%
                    </span>
                  </div>
                  <div className={styles.summaryStat}>
                    <span className={styles.summaryStatLabel}>Best</span>
                    <span className={`${styles.summaryStatValue} ${styles.textPos}`}>
                      {outcomeSummary.bestPct >= 0 ? '+' : ''}
                      {outcomeSummary.bestPct.toFixed(2)}%
                    </span>
                  </div>
                  <div className={styles.summaryStat}>
                    <span className={styles.summaryStatLabel}>Worst</span>
                    <span
                      className={`${styles.summaryStatValue} ${
                        outcomeSummary.worstPct >= 0 ? styles.textPos : styles.textNeg
                      }`}
                    >
                      {outcomeSummary.worstPct >= 0 ? '+' : ''}
                      {outcomeSummary.worstPct.toFixed(2)}%
                    </span>
                  </div>
                </div>
              </div>
            )}

            {/* ── Chart area ── */}
            {searchOhlcv.length > 0 && (
              <div className={styles.chartSection}>
                {/* Tab switcher — Pattern Overlay first */}
                <div className={styles.tabs}>
                  {matches.length > 0 && (
                    <button
                      id="tab-overlay"
                      type="button"
                      className={`${styles.tab} ${activeTab === 'overlay' ? styles.tabActive : ''}`}
                      onClick={() => setActiveTab('overlay')}
                    >
                      <GitBranch size={14} />
                      Pattern Overlay &amp; Outcome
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

                {activeTab === 'overlay' && matches.length > 0 && (
                  <PatternOverlayChart
                    activeSymbol={activeSymbol}
                    queryBars={queryBars}
                    matches={matches}
                    outcomeDays={lastSearchedOutcomeDays}
                    selectedMatchIdx={selectedMatchIdx}
                    onSelectMatch={handleToggleSelectMatch}
                    height={380}
                  />
                )}
                {activeTab === 'candlestick' && (
                  <CandlestickChart
                    bars={priceChartBars}
                    period={pricePeriod}
                    onPeriodChange={handlePeriodChange}
                    isLoading={isPriceChartLoading}
                    error={priceChartError}
                    height={380}
                  />
                )}
              </div>
            )}

            {/* ── Match cards ── */}
            <div className={styles.matchSection}>
              <div className={styles.matchHeader}>
                <h3 className={styles.matchTitle}>Historical Pattern Matches</h3>
                <span className={styles.matchHint}>
                  Click any card to focus its line on the overlay chart
                </span>
              </div>
              {!isSearching && !isUpdatingMatches && matches.length === 0 && matchScope !== 'all' ? (
                <div className={styles.emptyScope}>
                  <span>
                    No non-overlapping historical matches found under this filter.
                  </span>
                  <button
                    type="button"
                    className={styles.scopeResetBtn}
                    onClick={() => setMatchScope('all')}
                  >
                    Search all Nifty 50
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
          </section>
        )}
      </main>
    </>
  );
}
