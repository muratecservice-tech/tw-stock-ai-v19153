# V1.9.15.1 Workflow Fix

This maintenance release fixes the daily GitHub Actions workflow deployment gap.

Changes:
- Explicitly runs `python build_market_assessment.py` after the canonical ranking and industry-strength builders.
- Validates that `data/market_assessment.json` and `data/industry_history_3y.json` exist, contain valid JSON, and have ready/non-empty results before publishing.
- Force-adds the two new assessment JSON outputs so repository ignore rules cannot silently omit them.
- Raises workflow timeout to 30 minutes to accommodate the full three-year history scan.
- Keeps `build_ranking.py`, the original individual-stock scoring formulas, existing historical files, and all existing data unchanged.

After updating the repository, run `Daily TWSE close snapshot` manually. The Actions log should show:
1. Build full-market assessment and three-year industry history
2. Validate V1.9.15 assessment outputs
3. Publish latest snapshot, rankings and V1.9.15 assessment reports

Expected published files:
- `data/market_assessment.json`
- `data/industry_history_3y.json`
