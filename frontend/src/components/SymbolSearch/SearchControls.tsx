'use client';
// ============================================================
// src/components/SymbolSearch/SearchControls.tsx
// Compact search parameter controls shown below the search bar.
// Pattern Window is fixed at 60d to match the active index;
// Top Matches and Outcome Window update results live.
// ============================================================

import { Lock } from 'lucide-react';
import styles from './SearchControls.module.css';

interface Props {
  windowSize: number;
  kNeighbors: number;
  outcomeDays: number;
  onKNeighborsChange: (v: number) => void;
  onOutcomeDaysChange: (v: number) => void;
}

export function SearchControls({
  windowSize,
  kNeighbors,
  outcomeDays,
  onKNeighborsChange,
  onOutcomeDaysChange,
}: Props) {
  return (
    <div className={styles.wrapper}>
      <div className={styles.field} aria-label={`Pattern Window fixed at ${windowSize} days`}>
        <div className={styles.fieldHeader}>
          <span className={styles.fieldLabel}>Pattern Window</span>
          <span className={styles.fieldValue}>
            {windowSize}<span className={styles.fieldUnit}>d</span>
          </span>
        </div>
        <div className={styles.fixedBadge}>
          <Lock size={11} />
          <span>Fixed by 5Y index</span>
        </div>
      </div>

      <SliderField
        id="k-neighbors-slider"
        label="Top Matches"
        value={kNeighbors}
        min={1}
        max={10}
        step={1}
        unit="matches"
        onChange={onKNeighborsChange}
      />

      <SliderField
        id="outcome-days-slider"
        label="Outcome Horizon"
        value={outcomeDays}
        min={5}
        max={60}
        step={5}
        unit="d"
        onChange={onOutcomeDaysChange}
      />
    </div>
  );
}

interface SliderFieldProps {
  id: string;
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  unit: string;
  onChange: (v: number) => void;
}

function SliderField({ id, label, value, min, max, step, unit, onChange }: SliderFieldProps) {
  const pct = ((value - min) / (max - min)) * 100;
  return (
    <div className={styles.field}>
      <div className={styles.fieldHeader}>
        <label htmlFor={id} className={styles.fieldLabel}>{label}</label>
        <span className={styles.fieldValue}>
          {value}<span className={styles.fieldUnit}>{unit === 'd' ? 'd' : ` ${unit}`}</span>
        </span>
      </div>
      <div className={styles.sliderWrapper}>
        <input
          id={id}
          type="range"
          min={min}
          max={max}
          step={step}
          value={value}
          onChange={(e) => onChange(Number(e.target.value))}
          className={styles.slider}
          style={{ '--pct': `${pct}%` } as React.CSSProperties}
        />
      </div>
    </div>
  );
}
