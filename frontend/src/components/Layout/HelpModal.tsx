'use client';
// ============================================================
// src/components/Layout/HelpModal.tsx
// Consolidated methodology, chart-reading guide, and honest
// base-rate disclaimer. Rendered outside <nav> so backdrop-filter
// never traps its fixed positioning.
// ============================================================

import { useEffect } from 'react';
import { X, HelpCircle, GitBranch, ShieldAlert, Layers } from 'lucide-react';
import styles from './HelpModal.module.css';

interface Props {
  isOpen: boolean;
  onClose: () => void;
}

export function HelpModal({ isOpen, onClose }: Props) {
  useEffect(() => {
    if (!isOpen) return;

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        onClose();
      }
    }

    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div
      className={styles.backdrop}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        id="finsearch-help-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="help-modal-title"
        className={styles.dialog}
      >
        <div className={styles.header}>
          <div className={styles.titleRow}>
            <HelpCircle size={18} className={styles.titleIcon} />
            <h2 id="help-modal-title" className={styles.title}>
              How FinSearch Works
            </h2>
          </div>
          <button
            type="button"
            className={styles.closeBtn}
            onClick={onClose}
            aria-label="Close help dialog"
          >
            <X size={16} />
          </button>
        </div>

        <div className={styles.body}>
          {/* 1. How it works */}
          <section className={styles.section}>
            <h3 className={styles.sectionTitle}>
              <Layers size={14} className={styles.sectionIcon} />
              3-Step Historical Analogue Search
            </h3>
            <ol className={styles.stepList}>
              <li>
                <strong>Pick any instrument:</strong> Search NSE/BSE stocks, Nifty 50, Bank Nifty,
                or global tickers by company name or symbol.
              </li>
              <li>
                <strong>Z-score shape search:</strong> We normalize the last 60 trading days of
                close price &amp; volume (comparing pattern shape rather than raw ₹ level) and
                query a FAISS index spanning 5 years of Nifty 50, Bank Nifty, and all 50 Nifty 50
                constituents.
              </li>
              <li>
                <strong>Inspect base-rate outcomes:</strong> Each card&apos;s{' '}
                <code>20d later</code> badge shows the matched stock&apos;s actual historical move
                over the N trading days immediately after its matched date range (from next-day open
                to Nth-day close) — never a forecast.
              </li>
            </ol>
          </section>

          {/* 2. Reading the Pattern Overlay */}
          <section className={styles.section}>
            <h3 className={styles.sectionTitle}>
              <GitBranch size={14} className={styles.sectionIcon} />
              Reading the Pattern Overlay
            </h3>
            <ul className={styles.legendList}>
              <li>
                <span className={styles.swatchSolid} />
                <span>
                  <strong>Solid indigo line:</strong> Current 60-day query window rebased so{' '}
                  <code>Day 1 = 100</code>.
                </span>
              </li>
              <li>
                <span className={styles.swatchDashed} />
                <span>
                  <strong>Dashed coloured lines:</strong> Historical 60-day matches rebased to{' '}
                  <code>Day 1 = 100</code> for direct shape comparison.
                </span>
              </li>
              <li>
                <span className={styles.swatchDotted} />
                <span>
                  <strong>Dotted tail (right of Today):</strong> Actual post-match price path over
                  the selected outcome horizon.
                </span>
              </li>
            </ul>
            <p className={styles.noteText}>
              <strong>Confidence score (0–100%)</strong> measures geometric shape similarity (inverse
              Z-score L2 distance), not future probability. Overlapping windows on the same
              instrument (self-matches) are automatically excluded.
            </p>
          </section>

          {/* 3. Methodology & Disclaimer */}
          <section className={styles.disclaimerBox}>
            <div className={styles.disclaimerHeader}>
              <ShieldAlert size={15} className={styles.disclaimerIcon} />
              <span>Methodology &amp; Disclaimer</span>
            </div>
            <p>
              FinSearch is a <strong>Historical Base-Rate &amp; Pattern Explorer</strong> powered by
              FAISS L2 nearest-neighbor search over Z-score normalized OHLCV features. Historical
              base rates describe what happened after past setups — they do not forecast future
              prices and are <strong>not investment or trading advice</strong>.
            </p>
          </section>
        </div>
      </div>
    </div>
  );
}
