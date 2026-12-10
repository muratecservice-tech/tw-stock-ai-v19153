# V1.9.16 — ECC 精選起漲版（Precision Screener）

本版本依循 **affaan-m/ECC** 工程工作流（Plan → TDD → Implementation → Verification → Code Review）開發，在 **100% 保留原有短線／波段／突破／強勢評分公式** 的前提下，導入 4 項零額外 API 成本的精準濾網與大盤環境動態加權：

## 新增核心指標
1. **CLV（收盤強度）**：`(Close - Low) / (High - Low)`，過濾留長上影線的假突破出貨盤（`>= 0.70` 加分、`< 0.35` 扣分）。
2. **VCP（波動收斂比）**：`ATR5 / ATR20`，偵測突破前量縮整理壓縮型態（`<= 0.85` 加分）。
3. **BIAS20（20 日均線乖離率）**：`(Close - MA20) / MA20 * 100%`，鎖定 `0% ~ +8%` 起漲黃金區，超過 `15%` 扣分防追高。
4. **RS20（相對大盤強度）**：`個股 20 日報酬 - 全市場中位數 20 日報酬`，挑出大盤震盪時抗跌領漲的強勢股。
5. **大盤環境動態調整**：讀取 `data/market_assessment.json` 的市場環境分數，偏空環境（`< 45`）加重追高懲罰並獎勵低乖離高 RS 標的；偏多環境（`>= 65`）獎勵高 CLV 放量突破。

## 驗證指令
- Python 單元測試：`python3 tests/test_v1916_precision.py`
- 實測資料重算：`python3 build_ranking.py`
- JS 單元測試：`node tests/benchmark_verify.mjs`
