'use client';
// ============================================================
// src/components/MatchCard/MatchCard.tsx
// Displays a single historical pattern match result with
// friendly instrument name, confidence score, date range,
// chart-color indicator, and post-match outcome.
// ============================================================

import { TrendingUp, TrendingDown, Minus, Calendar, Eye } from 'lucide-react';
import type { SearchMatch } from '@/lib/api';
import { getInstrumentDisplayName } from '@/lib/constants';
import { confidenceColour, formatDate, getMatchColour } from '@/lib/chartUtils';
import styles from './MatchCard.module.css';

interface Props {
  match: SearchMatch;
  rank: number;
  isSelected: boolean;
  onClick: () => void;
}

export function MatchCard({ match, rank, isSelected, onClick }: Props) {
  const colour = getMatchColour(rank - 1);
  const confColour = confidenceColour(match.confidence_score);
  const outcome = match.outcome;
  const outcomePositive = outcome !== null && outcome.pct >= 0;
  const friendlyName = getInstrumentDisplayName(match.instrument);
  const showRawTicker = friendlyName.toUpperCase() !== match.instrument.toUpperCase();
  const isPlottedByDefault = rank <= 3;

  return (
    <button
      id={`match-card-${rank}`}
      type="button"
      className={`${styles.card} ${isSelected ? styles.selected : ''}`}
      onClick={onClick}
      style={{ '--accent': colour } as React.CSSProperties}
      title={`Click to ${isSelected ? 'clear highlight' : 'highlight on Pattern Overlay chart'}`}
    >
      {/* Rank badge (matches line color on chart) */}
      <div className={styles.rankBadge} style={{ borderColor: colour, color: colour }}>
        <span className={styles.rankSwatch} style={{ background: colour }} />
        #{rank}
      </div>

      {/* Matched instrument badge — human-readable name + subtle ticker */}
      <div className={styles.instrumentBadge}>
        <span>{friendlyName}</span>
        {showRawTicker && <span className={styles.instrumentTicker}>{match.instrument}</span>}
      </div>

      {/* Confidence ring */}
      <div className={styles.scoreSection}>
        <ConfidenceRing score={match.confidence_score} colour={confColour} />
        <div className={styles.scoreLabel}>Shape Match</div>
      </div>

      {/* Date range */}
      <div className={styles.infoSection}>
        <div className={styles.infoRow}>
          <Calendar size={12} className={styles.infoIcon} />
          <span className={styles.infoText}>
            {formatDate(match.start_date)} → {formatDate(match.end_date)}
          </span>
        </div>
        <div className={styles.infoRow}>
          <Eye size={12} className={styles.infoIcon} />
          <span className={styles.infoText}>
            {isSelected
              ? 'Highlighted on chart'
              : isPlottedByDefault
                ? 'On chart · click to focus'
                : 'Click to plot on chart'}
          </span>
        </div>
      </div>

      {/* Outcome annotation */}
      {outcome !== null ? (
        <div
          className={`${styles.outcome} ${outcomePositive ? styles.outcomePos : styles.outcomeNeg}`}
          title={`Actual move of ${friendlyName} in the ${outcome.bars.length} trading days after ${formatDate(match.end_date)}`}
        >
          {outcomePositive ? <TrendingUp size={14} /> : <TrendingDown size={14} />}
          <span className={styles.outcomePct}>
            {outcomePositive ? '+' : ''}{outcome.pct.toFixed(2)}%
          </span>
          <span className={styles.outcomeLabel}>
            {outcome.bars.length}d later
          </span>
        </div>
      ) : (
        <div className={`${styles.outcome} ${styles.outcomeNeutral}`}>
          <Minus size={12} />
          <span className={styles.outcomeLabel}>No outcome yet</span>
        </div>
      )}
    </button>
  );
}

// ─── Confidence Ring (SVG arc) ────────────────────────────

function ConfidenceRing({ score, colour }: { score: number; colour: string }) {
  const radius = 28;
  const circumference = 2 * Math.PI * radius;
  const clampedScore = Math.max(0, Math.min(100, score));
  const offset = circumference - (clampedScore / 100) * circumference;

  return (
    <div className={styles.ring}>
      <svg width="72" height="72" viewBox="0 0 72 72">
        {/* Track */}
        <circle
          cx="36" cy="36" r={radius}
          fill="none" stroke="#1f2d47" strokeWidth="5"
        />
        {/* Progress */}
        <circle
          cx="36" cy="36" r={radius}
          fill="none" stroke={colour} strokeWidth="5"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          strokeLinecap="round"
          transform="rotate(-90 36 36)"
          style={{ transition: 'stroke-dashoffset 0.8s ease' }}
        />
      </svg>
      <span className={styles.ringValue} style={{ color: colour }}>
        {score.toFixed(0)}%
      </span>
    </div>
  );
}
