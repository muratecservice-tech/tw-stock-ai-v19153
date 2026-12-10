# 台股 AI 智慧投資儀表板 V1.9.15 — 完整市場評估版

## 本版定位
以已修正前端的 V1.9.14.1 為基礎，整合大盤環境、產業強度、個股雙層評分、資料品質及三年產業歷史評估。保留既有功能及資料結構。

## V1.9.15 新增
1. **全市場環境評估**：全上市普通股上漲／下跌／平盤家數、站上 MA20／MA60 比例、20 日報酬中位數、平均成交金額變化，產生 0–100 描述性環境分數。
2. **資料品質診斷**：行情筆數、具備至少 61 根日K股票數、歷史起訖日、排名日期一致性、官方產業分類覆蓋率。
3. **三年產業歷史比較**：使用歷史日K建立產業等權日報酬序列，顯示累積報酬、年化報酬、最大回撤、正報酬月份比例。
4. **整合首頁與研究頁**：首頁顯示市場環境摘要；美股／產業頁顯示市場資料品質與產業歷史比較；三年回測頁增加產業歷史分析。
5. **資料發布**：每日 TWSE workflow 在官方行情驗證、原始排名及產業模型後，新增執行 `build_market_assessment.py`，並發布 `market_assessment.json`、`industry_history_3y.json`。
6. **PWA 快取更新**：更新 Service Worker cache key，所有 `/data/*.json` 使用 no-store 讀取，避免手機載入舊資料。

## 原有功能與限制
- `build_ranking.py` 未修改；原始短線／波段評分、原始 TOP 10、突破排名與既有三年策略回測規則保留。
- 產業加權仍是獨立輔助排名，最高 +5／最低 -5；不取代原始個股評分。
- 既有 `data/history/` 全部保留；不清除 IndexedDB、localStorage、自選股或手機資料。
- 三年產業歷史比較是「產業等權歷史績效分析」，不是新產業加權選股策略的完整逐日投資組合回測；不能將其誤讀為策略勝率。
- 產業指數未納入股利、交易成本及成分股定期調整；使用目前可取得的歷史股票資料，存在存活者偏差及產業分類誤差。
- 市場環境 0–100 分為描述性指標，不是預測或買賣訊號。
- 官方分類來源若無法取得，會以備援關鍵字分類；畫面及 JSON 會顯示官方分類覆蓋率，避免把備援分類當成完整官方分類。
- Yahoo Finance 美股資料仍為非官方免費端點；資料日期可能與台股不同。

## 部署
1. 下載 ZIP，解壓縮後更新原 Repository `main` 分支。
2. 保留整個 `data/history/`、原有 workflow、icons、Supabase、PWA 及所有設定。
3. GitHub Actions 手動執行 **Daily TWSE close snapshot**。
4. 確認以下步驟成功：
   - Build canonical TOP 10 ranking
   - Build full-market industry strength and auxiliary rankings
   - Build full-market assessment and three-year industry history
5. 確認 Repository 更新：
   - `data/industry_strength.json`
   - `data/market_assessment.json`
   - `data/industry_history_3y.json`
6. 等待 GitHub Pages 部署成功，桌面 Chrome 使用 `Ctrl + Shift + R`；Android PWA 關閉後重新開啟。

## 驗收重點
- 首頁「全市場環境評估」顯示資料日期、廣度、MA20／MA60。
- 「美股／產業輪動」顯示資料品質、官方產業分類覆蓋率及三年產業歷史比較。
- 「三年回測」保留既有自選股票策略回測，並增加三年產業歷史比較。
- 原始 TOP 10、短線／波段原始分數應與 V1.9.14.1 相同（同一資料日及相同本機資料前提）。


## V1.9.15.2 — US market refresh and freshness fix
- Rescheduled US daily snapshot to 22:30 UTC Tuesday–Saturday (06:30 Taiwan time Wednesday–Sunday), after the US cash-market close in both standard and daylight time.
- Added core-index date-consistency and output validation to the US workflow.
- Added `freshness` metadata to `data/us_market.json` (calendar age, label, and core-index date agreement).
- Prevents an older Yahoo response from overwriting a newer published US snapshot.
- The UI now displays data freshness and core-index date agreement beside the US market date.
- Updated visible app version, app.js query version, and service-worker cache key to refresh Android PWA assets.
- Existing TWSE scorer, three-year history, local IndexedDB and watchlist data are unchanged.
- Yahoo Finance remains an unofficial free endpoint; market holidays and endpoint delays can still make the newest available close older than one calendar day.


## V2.0 — Industry and strategy selection (parallel module)
- See `README_V200.md` for the new independent V2.0 scoring engine and industry-specific breakout/pullback/growth rankings.
- V2.0 output: `data/v2_ranking.json`; it does not replace the V1.9.15 `data/ranking.json`.
- Current V2.0 universe is TWSE listed stocks only. TPEx/OTC data integration remains pending.
- Fundamental quality is marked `NOT_AVAILABLE` until point-in-time financial data is connected.


## V2.1 上市櫃整合與繁體中文介面
- 詳見 `README_V210.md`。
- V2.1 使用 `TaiwanStockInfo` 最新市場別整合 TWSE／TPEx，並分批取得日行情、月營收與季報。
- 正式排名需完成所有建庫批次及同一交易日刷新；基本面不回填歷史回測。
