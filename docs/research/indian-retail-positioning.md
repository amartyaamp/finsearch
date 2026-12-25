# Indian Retail Trader Positioning & Market Research

## 1. Competitive Landscape (Indian Retail Tools)

| Tool | Primary Workflow | Gaps for Visual Analogue & Base-Rate Discovery |
|---|---|---|
| **TradingView & Zerodha Kite** | Charting, manual technical analysis, Pine Script backtesting, and *Bar Replay*. | Intraday replay is paywalled; discretionary replay is manual, memory-biased, and single-chart — it cannot search across 50+ instruments for similar price-and-volume shapes. |
| **Chartink** | Boolean indicator and volume screeners across NSE/BSE (e.g., RSI + DMA crosses). | Requires translating chart intuition into boolean rules and manually opening charts in TradingView; paid backtests evaluate fixed indicator conditions rather than raw price-shape similarity. |
| **Trendlyne** | Fundamental + technical research, DVM scores, F&O analytics, and multi-factor screeners. | Research- and screening-heavy (~₹1,500–₹3,000+/yr tiers); not built for visual shape-analogue matching or post-match base-rate distributions. |
| **Streak** | No-code indicator rule backtesting and broker-linked deployment. | Subscription-tiered with strategy/backtest caps; rigid indicator rules often encourage overfitting while masking slippage, STT, and impact costs. |

## 2. Why Indian Retail Traders Would Try FinSearch

- **Fills the shape-analogue gap**: Existing tools test boolean indicator rules (Chartink/Streak) or rely on manual single-chart replay (TradingView). None let a trader pick an NSE instrument and immediately ask: *"When in the past 5 years did a price-and-volume shape resemble the last 60 sessions, and what followed over the next K sessions?"*
- **Zero-friction workflow**: No Pine Script, no boolean query syntax, no paywall, and no broker login. Traders get an immediate base-100 Pattern Overlay and empirical outcome base rates (win rate, median, mean, and min/max outcomes across matches).

## 3. Common Objections (`r/IndianStockMarket` & `r/StockMarketIndia`)

1. **"Another AI price predictor / finfluencer crystal ball"**: Strong skepticism toward any tool implying price prediction or guaranteed alpha, heightened by SEBI's crackdown on unregistered finfluencers and misleading return claims.
2. **Self-matching (`100%` match / `"No outcome yet"`)**: If searching an indexed instrument returns its own current or overlapping window, technical traders immediately dismiss the engine as broken or misleading.
3. **Bull-run, recency, and survivorship bias**: Experienced participants check whether analogues come only from recent rallies, overlook regime shifts, or exclude weaker historical setups.
4. **Look-ahead bias, overfitting, and missing execution costs**: Retail quants scrutinize look-ahead leakage, data adjustments, and the gap between raw historical index outcomes and net realized returns after brokerage/STT/slippage.
5. **Mobile friction**: Reddit traffic is heavily mobile (`375px`–`390px`); verbose walls of text or horizontally overflowing charts cause instant bounce.

## 4. Honest Positioning & Release Product Decisions

- **Core positioning**: Frame FinSearch strictly as a **Historical Base-Rate & Pattern Explorer** — never a price predictor, forecast engine, or advisory signal. Avoid terms like *predict*, *forecast*, *AI signal*, *buy/sell*, or *accuracy*; describe results using *Confidence score* (shape similarity), *Match*, and empirical *Outcome* base rates.
- **Minimal, uncluttered UI + `?` help popover**: Move verbose explanations and the *"Historical base rates only — not financial advice"* disclosure out of the main canvas into a collapsible `?` help popover and a subtle one-line banner note.
- **Expanded Nifty 50 coverage (`scripts/pre_index.py`)**: Index `^NSEI`, `^NSEBANK`, and all 50 Nifty 50 constituents (52 instruments, ~61k windows) so users can discover cross-instrument and historical analogues across India's flagship large-cap universe.
- **Overlap-based self-match exclusion**: Filter out matches overlapping the query window on the same instrument inside the C++ FAISS search core so users never see bogus `100%` self-matches.
- **Deferred extensions**: Past-date backtesting and a same-stock vs. cross-stock filter toggle are intentionally deferred post-launch to keep the first-run UX minimal and avoid empty or confusing states when querying non-indexed instruments.
