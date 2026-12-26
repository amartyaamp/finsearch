'use client';
// ============================================================
// src/components/SymbolSearch/SymbolSearchBar.tsx
// Controlled symbol input with instant local filtering +
// debounced live Yahoo Finance type-ahead, keyboard navigation,
// and one-click sample chips.
// ============================================================

import { useState, useRef, useEffect, useMemo } from 'react';
import { Search, ChevronDown, X, Sparkles } from 'lucide-react';
import {
  POPULAR_SYMBOLS,
  QUICK_TRY_SYMBOLS,
  SYMBOL_CATALOG,
  type SymbolOption,
} from '@/lib/constants';
import { searchSymbols } from '@/lib/api';
import styles from './SymbolSearchBar.module.css';

interface Props {
  value: string;
  activeSymbol?: string;
  onChange: (value: string) => void;
  onSubmit: (symbol: string) => void;
  isLoading?: boolean;
}

function filterLocalCatalog(query: string): SymbolOption[] {
  const q = query.trim().toLowerCase();
  if (!q) return [...POPULAR_SYMBOLS];
  const qCompact = q.replace(/\s+/g, '');

  const scored: { score: number; item: SymbolOption }[] = [];
  for (const item of SYMBOL_CATALOG) {
    const sym = item.symbol.toLowerCase();
    const symBase = sym.replace(/^\^/, '').replace(/\.(ns|bo)$/, '');
    const name = item.name.toLowerCase();
    const nameCompact = name.replace(/\s+/g, '');
    const aliases = (item.aliases ?? []).map((a) => a.toLowerCase());
    const aliasesCompact = aliases.map((a) => a.replace(/\s+/g, ''));

    if (
      sym === q ||
      symBase === q ||
      aliases.includes(q) ||
      aliasesCompact.includes(qCompact)
    ) {
      scored.push({ score: 0, item });
    } else if (
      symBase.startsWith(q) ||
      sym.startsWith(q) ||
      aliases.some((a) => a.startsWith(q)) ||
      aliasesCompact.some((a) => a.startsWith(qCompact))
    ) {
      scored.push({ score: 1, item });
    } else if (name.startsWith(q) || nameCompact.startsWith(qCompact)) {
      scored.push({ score: 2, item });
    } else if (name.split(/[\s&()/-]+/).some((word) => word.startsWith(q))) {
      scored.push({ score: 3, item });
    } else if (
      sym.includes(q) ||
      name.includes(q) ||
      nameCompact.includes(qCompact) ||
      aliases.some((a) => a.includes(q)) ||
      aliasesCompact.some((a) => a.includes(qCompact))
    ) {
      scored.push({ score: 4, item });
    }
  }

  scored.sort((a, b) => a.score - b.score || a.item.name.localeCompare(b.item.name));
  return scored.slice(0, 8).map((s) => s.item);
}

export function SymbolSearchBar({
  value,
  activeSymbol = '',
  onChange,
  onSubmit,
  isLoading = false,
}: Props) {
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [remoteResults, setRemoteResults] = useState<SymbolOption[]>([]);
  const [isFetchingRemote, setIsFetchingRemote] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  const localResults = useMemo(() => filterLocalCatalog(value), [value]);

  // Debounced live lookup via backend Yahoo Finance autocomplete
  useEffect(() => {
    const q = value.trim();
    if (!open || q.length < 2) {
      setRemoteResults([]);
      setIsFetchingRemote(false);
      return;
    }

    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setIsFetchingRemote(true);
      try {
        const fetched = await searchSymbols(q, 8, controller.signal);
        if (!controller.signal.aborted) {
          setRemoteResults(
            fetched.map((item) => ({
              symbol: item.symbol,
              name: item.name,
              exchange: item.exchange,
              type: item.type,
            })),
          );
        }
      } catch {
        if (!controller.signal.aborted) {
          setRemoteResults([]);
        }
      } finally {
        if (!controller.signal.aborted) {
          setIsFetchingRemote(false);
        }
      }
    }, 260);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [value, open]);

  // Merge local + remote suggestions without duplicates
  const suggestions = useMemo<SymbolOption[]>(() => {
    const q = value.trim();
    if (!q) return localResults;

    const merged: SymbolOption[] = [];
    const seen = new Set<string>();

    for (const item of localResults) {
      const key = item.symbol.toUpperCase();
      if (!seen.has(key)) {
        seen.add(key);
        merged.push(item);
      }
    }
    for (const item of remoteResults) {
      const key = item.symbol.toUpperCase();
      if (!seen.has(key)) {
        seen.add(key);
        merged.push(item);
      }
    }
    return merged.slice(0, 10);
  }, [value, localResults, remoteResults]);

  // Reset highlighted index when suggestion list changes
  useEffect(() => {
    setActiveIndex(-1);
  }, [suggestions.length, value]);

  // Close dropdown on outside click
  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  function handleSelect(sym: string) {
    onChange(sym);
    setOpen(false);
    setActiveIndex(-1);
    onSubmit(sym);
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (!open) setOpen(true);
      setActiveIndex((prev) => (suggestions.length === 0 ? -1 : (prev + 1) % suggestions.length));
      return;
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (!open) setOpen(true);
      setActiveIndex((prev) =>
        suggestions.length === 0 ? -1 : prev <= 0 ? suggestions.length - 1 : prev - 1,
      );
      return;
    }
    if (e.key === 'Enter') {
      if (open && activeIndex >= 0 && activeIndex < suggestions.length) {
        e.preventDefault();
        handleSelect(suggestions[activeIndex].symbol);
        return;
      }
      if (value.trim()) {
        e.preventDefault();
        setOpen(false);
        onSubmit(value.trim().toUpperCase());
      }
      return;
    }
    if (e.key === 'Escape') {
      setOpen(false);
      setActiveIndex(-1);
    }
  }

  const hasQuery = value.trim().length > 0;

  return (
    <div ref={ref} className={styles.wrapper}>
      <div className={styles.inputRow}>
        <Search className={styles.searchIcon} size={18} />
        <input
          id="symbol-input"
          type="text"
          className={styles.input}
          placeholder="Search by company or ticker — e.g. Reliance, HDFC, Bank Nifty, HAL"
          value={value}
          onChange={(e) => {
            onChange(e.target.value);
            setOpen(true);
          }}
          onKeyDown={handleKeyDown}
          onFocus={() => setOpen(true)}
          autoComplete="off"
          spellCheck={false}
          role="combobox"
          aria-expanded={open}
          aria-controls="symbol-suggestions-listbox"
          aria-autocomplete="list"
        />
        {value && (
          <button
            type="button"
            className={styles.clearBtn}
            onClick={() => {
              onChange('');
              setRemoteResults([]);
              setOpen(true);
            }}
            aria-label="Clear"
          >
            <X size={14} />
          </button>
        )}
        <button
          type="button"
          className={styles.toggleBtn}
          onClick={() => setOpen((o) => !o)}
          aria-label="Toggle symbol suggestions"
        >
          <ChevronDown size={14} className={open ? styles.chevronOpen : ''} />
        </button>
        <button
          id="search-btn"
          type="button"
          className={styles.searchBtn}
          onClick={() => {
            if (!value.trim()) return;
            setOpen(false);
            // If user typed a company name that unambiguously matches top suggestion, use its ticker
            const trimmed = value.trim();
            const exactTicker = suggestions.find(
              (s) => s.symbol.toUpperCase() === trimmed.toUpperCase(),
            );
            const target = exactTicker
              ? exactTicker.symbol
              : /\s/.test(trimmed) && suggestions.length > 0
                ? suggestions[0].symbol
                : trimmed.toUpperCase();
            onChange(target);
            onSubmit(target);
          }}
          disabled={!value.trim() || isLoading}
        >
          {isLoading ? <span className={styles.spinner} /> : 'Search'}
        </button>
      </div>

      {/* One-click try chips */}
      <div className={styles.quickRow} aria-label="Quick example stocks">
        <span className={styles.quickLabel}>
          <Sparkles size={11} /> Try:
        </span>
        {QUICK_TRY_SYMBOLS.map((item) => {
          const isActive = activeSymbol.toUpperCase() === item.symbol.toUpperCase();
          return (
            <button
              key={item.symbol}
              type="button"
              className={`${styles.quickChip} ${isActive ? styles.quickChipActive : ''}`}
              onClick={() => handleSelect(item.symbol)}
              disabled={isLoading}
            >
              {item.name}
            </button>
          );
        })}
      </div>

      {open && (
        <ul
          id="symbol-suggestions-listbox"
          role="listbox"
          className={hasQuery ? styles.dropdownList : styles.dropdownGrid}
        >
          <li className={styles.dropdownLabel}>
            <span>
              {hasQuery
                ? `Matches for "${value.trim()}"`
                : 'Popular Indian Indices & Stocks'}
            </span>
            {isFetchingRemote && (
              <span className={styles.dropdownHint}>Searching NSE / BSE…</span>
            )}
          </li>

          {suggestions.length > 0 ? (
            suggestions.map((s, idx) => (
              <li key={s.symbol} role="option" aria-selected={idx === activeIndex}>
                <button
                  type="button"
                  className={`${styles.dropdownItem} ${idx === activeIndex ? styles.dropdownItemActive : ''}`}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => handleSelect(s.symbol)}
                >
                  <div className={styles.dropdownTop}>
                    <span className={styles.dropdownNamePrimary}>{s.name}</span>
                    <span className={styles.exchangeBadge}>{s.exchange}</span>
                  </div>
                  <span className={styles.dropdownSymbol}>{s.symbol}</span>
                </button>
              </li>
            ))
          ) : (
            <li className={styles.dropdownEmpty}>
              {isFetchingRemote
                ? 'Searching Yahoo Finance for NSE / BSE tickers…'
                : 'No suggestions found — press Enter to search the exact ticker (add .NS for NSE stocks).'}
            </li>
          )}
        </ul>
      )}
    </div>
  );
}
