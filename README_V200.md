# AI Stock Dashboard V2.0 — Industry & Strategy Rankings

V2.0 is added alongside the existing V1.9.15 stable features. It does not replace or rewrite the V1.9.15 canonical ranking, backtest logic, watchlist, IndexedDB, Supabase, or PWA storage.

## Added
- `build_v2_selection.py`: independent strategy scoring engine.
- `data/v2_ranking.json`: full-market and per-industry strategy rankings.
- New `V2.0產業選股` page:
  - Full-market overall TOP 10.
  - Industry strength overview.
  - Select an industry and view separate breakout, pullback, and growth TOP 10.
- Daily TWSE workflow builds and validates the V2.0 JSON before publishing.
- Service-worker cache key bumped to V2.0.

## V2.0 scoring
Technical score is normalized over the currently available 85 points:
- Trend quality: 20
- Relative strength vs market: 15
- Breakout quality: 20
- Money/turnover momentum: 15
- Risk/reward: 15

Fundamental quality is planned for 15 points but is explicitly `NOT_AVAILABLE` because the current repository snapshot does not contain point-in-time revenue and financial-statement data. The UI and JSON disclose this; no fabricated fundamental score is assigned.

Three strategy scores:
- `breakout_score`: resistance breakout, volume confirmation, close-location value, trend and relative strength.
- `pullback_score`: uptrend, controlled pullback near MA20/ATR, volume contraction, RSI and risk/reward.
- `growth_score`: 20/60-day momentum, relative strength, trend, turnover and volatility.

Each industry receives its own strategy TOP 10, with low-liquidity stocks excluded from candidate rankings.

## Data coverage and limitations
- Current V2.0 universe is TWSE listed common stocks available in `data/latest.json` with at least 65 daily bars.
- **OTC stocks are not included yet.** OTC daily snapshot and historical data pipeline must be integrated and validated before the universe can be called TWSE+TPEx.
- Official industry CSV is fetched in GitHub Actions; keyword fallback is used when official classification is unavailable. Coverage is reported.
- The current project snapshot does not provide point-in-time fundamentals; fundamental score is unavailable.
- RS uses equal-weighted eligible-stock market/industry baselines; this is a transparent relative-strength proxy, not an official market index return.
- ATR stop/target references are technical reference levels, not personalized trading instructions.
- Rankings are research candidates, not buy/sell signals.
- Backtest with point-in-time constituents, corporate actions, dividends, costs, slippage and out-of-sample validation remains required before strategy-performance claims.

## Build locally
```bash
V1915_SKIP_CLASSIFICATION_FETCH=1 python build_v2_selection.py
```
This uses the script's keyword fallback classification and current local history. For production, GitHub Actions attempts the official issuer-industry CSV.

## Deployment
1. Preserve the existing repository files and data/history.
2. Commit the V2.0 files and workflow changes.
3. Run `Daily TWSE close snapshot` manually.
4. Confirm `Build V2.0 strategy and per-industry rankings` and `Validate V2.0 ranking output` pass.
5. Confirm `data/v2_ranking.json` is published.
6. Refresh the PWA. The service-worker cache key has been updated.

## Acceptance checks
- Existing V1.9.15 ranking and backtest remain unchanged.
- V2.0 page loads `data/v2_ranking.json`.
- Industry selector shows each available industry.
- Strategy selector changes among breakout, pullback and growth rankings.
- Fundamental availability, classification coverage and market scope are disclosed.
