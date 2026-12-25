'use client';
// ============================================================
// src/components/Chart/PatternOverlayChart.tsx
// Overlays the query pattern against top-3 historical matches
// (plus any selected match) as normalised (base 100) lines,
// with post-match outcome continuations ("What happened next"),
// edge-locked timeScale, crosshair base-100 % readout, and
// fullscreen viewport overlay.
// ============================================================

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ZoomIn, ZoomOut, RotateCcw, Maximize2, Minimize2 } from 'lucide-react';
import type { OHLCVBar, SearchMatch } from '@/lib/api';
import { THEME, getInstrumentDisplayName } from '@/lib/constants';
import {
  hexToRgba,
  normalizeBarsToBase,
  normalizeBarsWithRatio,
  barsToLineSeries,
  generateFutureTradingDates,
  formatShortDateRange,
  getMatchColour,
  formatChartTime,
  EXTRA_MATCH_COLOUR,
} from '@/lib/chartUtils';
import styles from './CandlestickChart.module.css';

interface Props {
  activeSymbol?: string;
  queryBars: OHLCVBar[];
  matches: SearchMatch[];
  outcomeDays?: number;
  selectedMatchIdx?: number | null;
  onSelectMatch?: (idx: number) => void;
  height?: number;
}

interface OverlayEntry {
  match: SearchMatch;
  rankIndex: number;
  colour: string;
  isSelected: boolean;
  key: string;
}

interface LogicalRange {
  from: number;
  to: number;
}

interface LineSeriesLike {
  setData: (d: unknown) => void;
  setMarkers?: (m: unknown[]) => void;
  createPriceLine?: (opts: unknown) => void;
}

interface CrosshairParamLike {
  time?: unknown;
  seriesData?: {
    get: (series: unknown) => unknown;
  };
}

interface ChartLike {
  remove: () => void;
  applyOptions: (opts: unknown) => void;
  addLineSeries: (opts: unknown) => LineSeriesLike;
  subscribeCrosshairMove: (cb: (param: CrosshairParamLike) => void) => void;
  timeScale: () => {
    fitContent: () => void;
    getVisibleLogicalRange: () => LogicalRange | null;
    setVisibleLogicalRange: (range: LogicalRange) => void;
  };
}

interface HudSeriesValue {
  label: string;
  colour: string;
  pct: number | null;
}

interface HudSnapshot {
  date: string;
  queryPct: number | null;
  items: HudSeriesValue[];
}

function formatPctFromBase100(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '—';
  return `${value >= 0 ? '+' : ''}${value.toFixed(1)}%`;
}

export function PatternOverlayChart({
  activeSymbol = '',
  queryBars,
  matches,
  outcomeDays = 20,
  selectedMatchIdx = null,
  onSelectMatch,
  height = 380,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<ChartLike | null>(null);
  const lastDataSigRef = useRef<string>('');
  const savedRangeRef = useRef<LogicalRange | null>(null);
  const totalBarsRef = useRef<number>(0);

  const [showOutcome, setShowOutcome] = useState(true);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [hoverHud, setHoverHud] = useState<HudSnapshot | null>(null);

  const hasAnyOutcome = useMemo(
    () => matches.some((m) => m.outcome !== null && m.outcome.bars.length > 0),
    [matches],
  );

  const overlayEntries = useMemo<OverlayEntry[]>(() => {
    const topCount = Math.min(3, matches.length);
    const entries: OverlayEntry[] = [];

    for (let i = 0; i < topCount; i += 1) {
      const match = matches[i];
      entries.push({
        match,
        rankIndex: i,
        colour: getMatchColour(i),
        isSelected: selectedMatchIdx === i,
        key: `${match.instrument}-${match.start_date}-${i}`,
      });
    }

    if (
      selectedMatchIdx !== null &&
      selectedMatchIdx >= topCount &&
      selectedMatchIdx < matches.length
    ) {
      const selectedMatch = matches[selectedMatchIdx];
      entries.push({
        match: selectedMatch,
        rankIndex: selectedMatchIdx,
        colour: EXTRA_MATCH_COLOUR,
        isSelected: true,
        key: `${selectedMatch.instrument}-${selectedMatch.start_date}-${selectedMatchIdx}`,
      });
    }

    return entries;
  }, [matches, selectedMatchIdx]);

  // Default end-of-window / end-of-outcome HUD when cursor is not hovering
  const defaultHud = useMemo<HudSnapshot>(() => {
    const queryNorm = normalizeBarsToBase(queryBars, 100);
    const lastQuery = queryNorm[queryNorm.length - 1];
    const queryPct = lastQuery ? lastQuery.close - 100 : null;
    const todayDate = lastQuery?.time ?? '';

    const items: HudSeriesValue[] = overlayEntries.map(({ match, rankIndex, colour }) => {
      let pct: number | null = null;
      if (match.bars && match.bars.length > 0 && match.bars[0].close) {
        const ratio = 100 / match.bars[0].close;
        if (showOutcome && match.outcome && match.outcome.bars.length > 0) {
          const lastOut = match.outcome.bars[match.outcome.bars.length - 1];
          pct = lastOut.close * ratio - 100;
        } else {
          const lastBar = match.bars[match.bars.length - 1];
          pct = lastBar.close * ratio - 100;
        }
      }
      return {
        label: `#${rankIndex + 1}`,
        colour,
        pct,
      };
    });

    return {
      date: showOutcome && hasAnyOutcome ? `${todayDate} → +${outcomeDays}d` : todayDate,
      queryPct,
      items,
    };
  }, [queryBars, overlayEntries, showOutcome, hasAnyOutcome, outcomeDays]);

  // Signature representing underlying data (excludes highlight-only selection changes)
  const dataSignature = useMemo(() => {
    const firstBar = queryBars[0]?.time ?? '';
    const lastBar = queryBars[queryBars.length - 1]?.time ?? '';
    const matchKey = matches
      .slice(0, 3)
      .map((m) => `${m.instrument}:${m.start_date}:${m.outcome?.bars.length ?? 0}`)
      .join('|');
    return `${activeSymbol}|${firstBar}|${lastBar}|${queryBars.length}|${showOutcome}|${matchKey}`;
  }, [activeSymbol, queryBars, matches, showOutcome]);

  const handleZoom = useCallback((factor: number) => {
    const chart = chartRef.current;
    if (!chart) return;
    const ts = chart.timeScale();
    const range = ts.getVisibleLogicalRange();
    if (!range) return;

    const totalBars = totalBarsRef.current;
    if (totalBars <= 0) return;

    const span = range.to - range.from;
    const minSpan = Math.min(8, totalBars);
    const nextSpan = Math.max(minSpan, Math.min(totalBars, span * factor));
    const center = (range.from + range.to) / 2;

    let from = center - nextSpan / 2;
    let to = center + nextSpan / 2;

    if (from < 0) {
      to = Math.min(totalBars - 1, to - from);
      from = 0;
    }
    if (to > totalBars - 1) {
      from = Math.max(0, from - (to - (totalBars - 1)));
      to = totalBars - 1;
    }

    ts.setVisibleLogicalRange({ from, to });
  }, []);

  const handleResetZoom = useCallback(() => {
    savedRangeRef.current = null;
    chartRef.current?.timeScale().fitContent();
  }, []);

  // Body scroll lock & Escape handler while fullscreen is active
  useEffect(() => {
    if (!isFullscreen) return;

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setIsFullscreen(false);
      }
    }
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [isFullscreen]);

  // Sync chart dimensions whenever fullscreen toggles
  useEffect(() => {
    const raf = requestAnimationFrame(() => {
      const el = containerRef.current;
      const chart = chartRef.current;
      if (el && chart && el.clientWidth > 0 && el.clientHeight > 0) {
        chart.applyOptions({ width: el.clientWidth, height: el.clientHeight });
      }
    });
    return () => cancelAnimationFrame(raf);
  }, [isFullscreen]);

  useEffect(() => {
    if (!containerRef.current || queryBars.length === 0) return;

    let isMounted = true;
    let resizeObserver: ResizeObserver | null = null;
    const dataChanged = lastDataSigRef.current !== dataSignature;

    // Save current zoom/pan if only highlight selection changed
    if (!dataChanged && chartRef.current) {
      savedRangeRef.current = chartRef.current.timeScale().getVisibleLogicalRange();
    } else {
      savedRangeRef.current = null;
    }
    lastDataSigRef.current = dataSignature;
    setHoverHud(null);

    (async () => {
      const { createChart, CrosshairMode, LineStyle } = await import('lightweight-charts');
      if (!isMounted || !containerRef.current) return;

      if (chartRef.current) {
        chartRef.current.remove();
        chartRef.current = null;
      }

      const initialHeight = containerRef.current.clientHeight || height;
      const chart = createChart(containerRef.current, {
        width: containerRef.current.clientWidth,
        height: initialHeight,
        layout: {
          background: { color: THEME.chart.bg },
          textColor: THEME.chart.text,
          fontFamily: "'JetBrains Mono', monospace",
        },
        grid: {
          vertLines: { color: THEME.chart.grid },
          horzLines: { color: THEME.chart.grid },
        },
        crosshair: {
          mode: CrosshairMode.Normal,
          vertLine: { color: THEME.chart.crosshair, width: 1, style: LineStyle.Dotted },
          horzLine: { color: THEME.chart.crosshair, width: 1, style: LineStyle.Dotted },
        },
        handleScroll: {
          mouseWheel: true,
          pressedMouseMove: true,
          horzTouchDrag: true,
          vertTouchDrag: true,
        },
        handleScale: {
          mouseWheel: true,
          pinch: true,
          axisPressedMouseMove: { time: true, price: true },
          axisDoubleClickReset: { time: true, price: true },
        },
        rightPriceScale: { borderColor: THEME.chart.grid },
        timeScale: {
          borderColor: THEME.chart.grid,
          timeVisible: false,
          rightOffset: 0,
          minBarSpacing: 1.5,
          fixLeftEdge: true,
          fixRightEdge: true,
        },
        leftPriceScale: { visible: false },
      }) as unknown as ChartLike;

      chartRef.current = chart;

      // ── Query pattern (current 60-day window) ───────────
      const queryNorm = normalizeBarsToBase(queryBars, 100);
      const queryLine = barsToLineSeries(queryNorm);
      const queryTimestamps = queryLine.map((d) => d.time);
      const todayTime = queryTimestamps[queryTimestamps.length - 1];

      const querySeries = chart.addLineSeries({
        color: '#818cf8',
        lineWidth: 3,
        title: activeSymbol ? getInstrumentDisplayName(activeSymbol) : 'Current',
        priceLineVisible: false,
        lastValueVisible: true,
      });
      querySeries.setData(queryLine as unknown[]);

      // Horizontal 100 baseline so gains/losses from Day 1 are immediate
      querySeries.createPriceLine?.({
        price: 100,
        color: '#334155',
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: 'Day 1 = 100',
      });

      // Precompute synthetic weekday slots after Today for outcome continuations
      const maxOutcomeBars = showOutcome
        ? overlayEntries.reduce(
            (max, entry) => Math.max(max, entry.match.outcome?.bars.length ?? 0),
            0,
          )
        : 0;
      const futureDates =
        maxOutcomeBars > 0 && todayTime
          ? generateFutureTradingDates(todayTime, maxOutcomeBars)
          : [];

      // Mark "Today" at the end of the query window
      if (todayTime) {
        querySeries.setMarkers?.([
          {
            time: todayTime,
            position: 'aboveBar',
            color: '#818cf8',
            shape: 'circle',
            text:
              showOutcome && hasAnyOutcome && maxOutcomeBars > 0
                ? `Today | Past +${maxOutcomeBars}d`
                : 'Today',
          },
        ]);
      }

      totalBarsRef.current = queryTimestamps.length + futureDates.length;

      // Track series references for crosshair hover HUD
      const trackedOverlays: {
        rankIndex: number;
        colour: string;
        matchSeries: LineSeriesLike;
        outcomeSeries: LineSeriesLike | null;
      }[] = [];

      // ── Historical matches + optional post-match outcome ─
      const hasSelection = selectedMatchIdx !== null;

      overlayEntries.forEach(({ match, rankIndex, colour, isSelected }) => {
        if (!match.bars || match.bars.length === 0) return;

        const firstClose = match.bars[0].close;
        if (!firstClose) return;
        const ratio = 100 / firstClose;

        const normalised = normalizeBarsWithRatio(match.bars, ratio);
        const remapped = normalised
          .slice(0, queryTimestamps.length)
          .map((bar, idx) => ({
            time: queryTimestamps[idx],
            value: bar.close,
          }))
          .filter((d) => Boolean(d.time));

        if (remapped.length === 0) return;

        const friendlyName = getInstrumentDisplayName(match.instrument);
        const dimmed = hasSelection && !isSelected;
        const lineColour = dimmed ? hexToRgba(colour, 0.3) : colour;

        // Matched 60-day historical window
        const matchSeries = chart.addLineSeries({
          color: lineColour,
          lineWidth: isSelected ? 3 : 2,
          lineStyle: isSelected ? LineStyle.Solid : LineStyle.Dashed,
          title: `#${rankIndex + 1} ${friendlyName}`,
          priceLineVisible: false,
          lastValueVisible: !(showOutcome && match.outcome && match.outcome.bars.length > 0),
        });
        matchSeries.setData(remapped as unknown[]);

        let outcomeSeries: LineSeriesLike | null = null;

        // Post-match outcome continuation ("what happened next")
        if (
          showOutcome &&
          match.outcome &&
          match.outcome.bars.length > 0 &&
          futureDates.length > 0 &&
          todayTime
        ) {
          const lastMatchPoint = remapped[remapped.length - 1];
          const outcomeNorm = normalizeBarsWithRatio(match.outcome.bars, ratio);
          const outcomePoints = [
            { time: todayTime, value: lastMatchPoint.value },
            ...outcomeNorm
              .slice(0, futureDates.length)
              .map((bar, idx) => ({
                time: futureDates[idx],
                value: bar.close,
              })),
          ];

          const pctLabel = `${match.outcome.pct >= 0 ? '+' : ''}${match.outcome.pct.toFixed(1)}%`;
          outcomeSeries = chart.addLineSeries({
            color: lineColour,
            lineWidth: isSelected ? 3 : 2,
            lineStyle: LineStyle.Dotted,
            title: `#${rankIndex + 1} (${pctLabel})`,
            priceLineVisible: false,
            lastValueVisible: true,
          });
          outcomeSeries.setData(outcomePoints as unknown[]);
        }

        trackedOverlays.push({
          rankIndex,
          colour,
          matchSeries,
          outcomeSeries,
        });
      });

      chart.subscribeCrosshairMove((param) => {
        if (!isMounted) return;
        const dateStr = formatChartTime(param.time);
        if (!dateStr || !param.seriesData) {
          setHoverHud(null);
          return;
        }

        const qPoint = param.seriesData.get(querySeries) as { value?: number } | undefined;
        const queryPct = typeof qPoint?.value === 'number' ? qPoint.value - 100 : null;

        const items: HudSeriesValue[] = trackedOverlays.map(
          ({ rankIndex, colour, matchSeries, outcomeSeries }) => {
            const mPoint = param.seriesData?.get(matchSeries) as { value?: number } | undefined;
            const oPoint = outcomeSeries
              ? (param.seriesData?.get(outcomeSeries) as { value?: number } | undefined)
              : undefined;
            const rawValue =
              typeof mPoint?.value === 'number'
                ? mPoint.value
                : typeof oPoint?.value === 'number'
                  ? oPoint.value
                  : null;
            return {
              label: `#${rankIndex + 1}`,
              colour,
              pct: rawValue !== null ? rawValue - 100 : null,
            };
          },
        );

        setHoverHud({
          date: dateStr,
          queryPct,
          items,
        });
      });

      if (savedRangeRef.current) {
        chart.timeScale().setVisibleLogicalRange(savedRangeRef.current);
      } else {
        chart.timeScale().fitContent();
      }

      resizeObserver = new ResizeObserver(() => {
        if (containerRef.current && chartRef.current) {
          const w = containerRef.current.clientWidth;
          const h = containerRef.current.clientHeight;
          if (w > 0 && h > 0) {
            chartRef.current.applyOptions({ width: w, height: h });
          }
        }
      });
      resizeObserver.observe(containerRef.current);
    })();

    return () => {
      isMounted = false;
      resizeObserver?.disconnect();
      if (chartRef.current) {
        chartRef.current.remove();
        chartRef.current = null;
      }
    };
  }, [activeSymbol, queryBars, overlayEntries, dataSignature, height, showOutcome, hasAnyOutcome, selectedMatchIdx]);

  const activeName = activeSymbol ? getInstrumentDisplayName(activeSymbol) : 'Current';
  const hud = hoverHud ?? defaultHud;

  return (
    <>
      {isFullscreen && (
        <div
          className={styles.fullscreenBackdrop}
          onClick={() => setIsFullscreen(false)}
          aria-hidden="true"
        />
      )}
      <div className={`${styles.wrapper} ${isFullscreen ? styles.wrapperFullscreen : ''}`}>
        {/* Compact toolbar */}
        <div className={styles.toolbar}>
          <div className={styles.toolbarLeft}>
            <span className={styles.toolbarTitle}>Day 1 = 100 Shape Overlay</span>
            <span className={styles.toolbarMeta}>{queryBars.length}d query window</span>
          </div>

          <div className={styles.chartControls}>
            {hasAnyOutcome && (
              <label className={styles.outcomeToggle}>
                <input
                  type="checkbox"
                  checked={showOutcome}
                  onChange={(e) => setShowOutcome(e.target.checked)}
                />
                <span>+{outcomeDays}d outcome</span>
              </label>
            )}
            <div className={styles.zoomGroup} role="group" aria-label="Chart zoom controls">
              <button
                type="button"
                className={styles.zoomBtn}
                onClick={() => handleZoom(0.7)}
                title="Zoom in"
                aria-label="Zoom in"
              >
                <ZoomIn size={14} />
              </button>
              <button
                type="button"
                className={styles.zoomBtn}
                onClick={() => handleZoom(1.4)}
                title="Zoom out"
                aria-label="Zoom out"
              >
                <ZoomOut size={14} />
              </button>
              <button
                type="button"
                className={styles.zoomBtn}
                onClick={handleResetZoom}
                title="Reset zoom & pan"
                aria-label="Reset zoom"
              >
                <RotateCcw size={13} />
              </button>
            </div>
            <button
              type="button"
              className={styles.fullscreenBtn}
              onClick={() => setIsFullscreen((prev) => !prev)}
              title={isFullscreen ? 'Exit fullscreen (Esc)' : 'Expand chart'}
              aria-label={isFullscreen ? 'Exit fullscreen' : 'Expand chart to fullscreen'}
              aria-pressed={isFullscreen}
            >
              {isFullscreen ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
            </button>
          </div>
        </div>

        {/* Crosshair base-100 % readout HUD */}
        <div className={styles.hudBar} aria-live="off">
          <span className={styles.hudDate}>{hud.date || '—'}</span>
          <span className={styles.hudItem}>
            <span className={styles.hudSwatch} style={{ background: '#818cf8' }} />
            <span>Query</span>
            <span
              className={
                hud.queryPct === null
                  ? styles.hudMuted
                  : hud.queryPct >= 0
                    ? styles.hudPos
                    : styles.hudNeg
              }
            >
              {formatPctFromBase100(hud.queryPct)}
            </span>
          </span>
          {hud.items.map((item) => (
            <span key={item.label} className={styles.hudItem}>
              <span className={styles.hudSwatch} style={{ background: item.colour }} />
              <span>{item.label}</span>
              <span
                className={
                  item.pct === null
                    ? styles.hudMuted
                    : item.pct >= 0
                      ? styles.hudPos
                      : styles.hudNeg
                }
              >
                {formatPctFromBase100(item.pct)}
              </span>
            </span>
          ))}
        </div>

        {/* Interactive color-coded legend */}
        <div className={styles.legend}>
          <span
            className={styles.legendPillStatic}
            style={{ '--colour': '#818cf8' } as React.CSSProperties}
            title="Searched instrument's most recent 60 trading days, rebased to 100"
          >
            <span className={styles.legendSolidLine} />
            <span className={styles.legendPillLabel}>
              {activeName} ({queryBars.length}d)
            </span>
          </span>

          {overlayEntries.map(({ match, rankIndex, colour, isSelected, key }) => {
            const friendlyName = getInstrumentDisplayName(match.instrument);
            const dateRange = formatShortDateRange(match.start_date, match.end_date);
            const pctStr =
              match.outcome !== null
                ? `${match.outcome.pct >= 0 ? '+' : ''}${match.outcome.pct.toFixed(1)}%`
                : null;

            return (
              <button
                key={key}
                type="button"
                onClick={() => onSelectMatch?.(rankIndex)}
                className={`${styles.legendPill} ${isSelected ? styles.legendPillSelected : ''}`}
                style={{ '--colour': colour } as React.CSSProperties}
                title={`Click to ${isSelected ? 'clear highlight on' : 'highlight'} #${rankIndex + 1} ${friendlyName} (${match.instrument})`}
              >
                <span className={isSelected ? styles.legendSolidLine : styles.legendDashedLine} />
                <span className={styles.legendPillLabel}>
                  #{rankIndex + 1} {friendlyName} · {dateRange}
                </span>
                {pctStr && (
                  <span
                    className={
                      match.outcome && match.outcome.pct >= 0
                        ? styles.legendOutcomePos
                        : styles.legendOutcomeNeg
                    }
                  >
                    {pctStr}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <div
          ref={containerRef}
          className={`${styles.chartCanvas} ${isFullscreen ? styles.chartCanvasFullscreen : ''}`}
          style={isFullscreen ? undefined : { height }}
        />
      </div>
    </>
  );
}
