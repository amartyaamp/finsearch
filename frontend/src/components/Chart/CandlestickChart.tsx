'use client';
// ============================================================
// src/components/Chart/CandlestickChart.tsx
// Renders an OHLCV candlestick chart using TradingView
// Lightweight Charts with timeframe switcher (6M/1Y/3Y/5Y),
// OHLCV crosshair HUD readout, zoom controls, and fullscreen mode.
// ============================================================

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ZoomIn, ZoomOut, RotateCcw, Maximize2, Minimize2 } from 'lucide-react';
import type { OHLCVBar, OHLCVPeriod } from '@/lib/api';
import { THEME } from '@/lib/constants';
import {
  dedupeAndSortBars,
  formatChartTime,
  formatCompactVolume,
} from '@/lib/chartUtils';
import styles from './CandlestickChart.module.css';

interface Props {
  bars: OHLCVBar[];
  period: OHLCVPeriod;
  onPeriodChange: (period: OHLCVPeriod) => void;
  isLoading?: boolean;
  error?: string | null;
  height?: number;
}

const TIMEFRAMES: { label: string; period: OHLCVPeriod }[] = [
  { label: '6M', period: '6mo' },
  { label: '1Y', period: '1y' },
  { label: '3Y', period: '3y' },
  { label: '5Y', period: '5y' },
];

interface LogicalRange {
  from: number;
  to: number;
}

interface CandlestickSeriesLike {
  setData: (d: unknown) => void;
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
  addCandlestickSeries: (opts: unknown) => CandlestickSeriesLike;
  subscribeCrosshairMove: (cb: (param: CrosshairParamLike) => void) => void;
  timeScale: () => {
    fitContent: () => void;
    getVisibleLogicalRange: () => LogicalRange | null;
    setVisibleLogicalRange: (range: LogicalRange) => void;
  };
}

function formatPrice(val: number): string {
  if (!Number.isFinite(val)) return '—';
  return val >= 1000
    ? val.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : val.toFixed(2);
}

export function CandlestickChart({
  bars,
  period,
  onPeriodChange,
  isLoading = false,
  error = null,
  height = 380,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<ChartLike | null>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [hoveredBar, setHoveredBar] = useState<OHLCVBar | null>(null);

  const sortedBars = useMemo(() => dedupeAndSortBars(bars), [bars]);

  const barMap = useMemo(() => {
    const map = new Map<string, OHLCVBar>();
    for (const bar of sortedBars) {
      map.set(bar.time, bar);
    }
    return map;
  }, [sortedBars]);

  const latestBar = sortedBars.length > 0 ? sortedBars[sortedBars.length - 1] : null;
  const activeBar = hoveredBar ?? latestBar;

  const handleZoom = useCallback(
    (factor: number) => {
      const chart = chartRef.current;
      if (!chart) return;
      const ts = chart.timeScale();
      const range = ts.getVisibleLogicalRange();
      if (!range) return;

      const totalBars = sortedBars.length;
      if (totalBars <= 0) return;

      const span = range.to - range.from;
      const minSpan = Math.min(10, totalBars);
      const nextSpan = Math.max(minSpan, Math.min(totalBars, span * factor));
      const center = (range.from + range.to) / 2;

      ts.setVisibleLogicalRange({
        from: center - nextSpan / 2,
        to: center + nextSpan / 2,
      });
    },
    [sortedBars.length],
  );

  const handleResetZoom = useCallback(() => {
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
    if (!containerRef.current || sortedBars.length === 0) return;

    let isMounted = true;
    let resizeObserver: ResizeObserver | null = null;
    setHoveredBar(null);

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
        rightPriceScale: {
          borderColor: THEME.chart.grid,
          textColor: THEME.chart.text,
        },
        timeScale: {
          borderColor: THEME.chart.grid,
          timeVisible: false,
          rightOffset: 2,
          minBarSpacing: 1.5,
          fixLeftEdge: true,
          fixRightEdge: true,
        },
      }) as unknown as ChartLike;

      chartRef.current = chart;

      const series = chart.addCandlestickSeries({
        upColor: THEME.chart.up,
        downColor: THEME.chart.down,
        borderUpColor: THEME.chart.up,
        borderDownColor: THEME.chart.down,
        wickUpColor: THEME.chart.up,
        wickDownColor: THEME.chart.down,
      });

      series.setData(sortedBars as unknown[]);
      chart.timeScale().fitContent();

      chart.subscribeCrosshairMove((param) => {
        if (!isMounted) return;
        const timeStr = formatChartTime(param.time);
        if (!timeStr) {
          setHoveredBar(null);
          return;
        }
        const fromMap = barMap.get(timeStr);
        if (fromMap) {
          setHoveredBar(fromMap);
          return;
        }
        const seriesBar = param.seriesData?.get(series) as
          | { open?: number; high?: number; low?: number; close?: number }
          | undefined;
        if (
          seriesBar &&
          typeof seriesBar.open === 'number' &&
          typeof seriesBar.high === 'number' &&
          typeof seriesBar.low === 'number' &&
          typeof seriesBar.close === 'number'
        ) {
          setHoveredBar({
            time: timeStr,
            open: seriesBar.open,
            high: seriesBar.high,
            low: seriesBar.low,
            close: seriesBar.close,
            volume: 0,
          });
        } else {
          setHoveredBar(null);
        }
      });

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
  }, [sortedBars, barMap, height]);

  const isUp = activeBar ? activeBar.close >= activeBar.open : true;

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
        <div className={styles.toolbar}>
          <div className={styles.toolbarLeft}>
            <div className={styles.timeframeGroup} role="group" aria-label="Price chart timeframe">
              {TIMEFRAMES.map((tf) => (
                <button
                  key={tf.period}
                  type="button"
                  className={`${styles.timeframeBtn} ${
                    period === tf.period ? styles.timeframeBtnActive : ''
                  }`}
                  onClick={() => onPeriodChange(tf.period)}
                  disabled={isLoading && period === tf.period}
                  aria-pressed={period === tf.period}
                >
                  {tf.label}
                </button>
              ))}
            </div>
            <span className={styles.toolbarMeta}>
              {isLoading ? 'Loading…' : `${sortedBars.length} daily bars`}
            </span>
          </div>

          <div className={styles.chartControls}>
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

        {/* OHLCV crosshair readout HUD */}
        <div className={styles.hudBar} aria-live="off">
          {activeBar ? (
            <>
              <span className={styles.hudDate}>{activeBar.time}</span>
              <span className={styles.hudItem}>
                O <span className={isUp ? styles.hudPos : styles.hudNeg}>{formatPrice(activeBar.open)}</span>
              </span>
              <span className={styles.hudItem}>
                H <span className={isUp ? styles.hudPos : styles.hudNeg}>{formatPrice(activeBar.high)}</span>
              </span>
              <span className={styles.hudItem}>
                L <span className={isUp ? styles.hudPos : styles.hudNeg}>{formatPrice(activeBar.low)}</span>
              </span>
              <span className={styles.hudItem}>
                C <span className={isUp ? styles.hudPos : styles.hudNeg}>{formatPrice(activeBar.close)}</span>
              </span>
              <span className={styles.hudItem}>
                Vol <span className={styles.hudDate}>{formatCompactVolume(activeBar.volume)}</span>
              </span>
            </>
          ) : (
            <span className={styles.hudMuted}>No price bars loaded</span>
          )}
        </div>

        {error && (
          <div className={styles.inlineError} role="status">
            {error}
          </div>
        )}

        <div
          ref={containerRef}
          className={`${styles.chartCanvas} ${isFullscreen ? styles.chartCanvasFullscreen : ''}`}
          style={isFullscreen ? undefined : { height }}
        />
      </div>
    </>
  );
}
