# V1.9.11｜TWSE 最新官方來源選擇與診斷修正

## 為什麼需要 V1.9.11
V1.9.10 的 GitHub Actions 完整日誌已確認：
- TWSE OpenAPI `STOCK_DAY_ALL` 回傳 `2026-12-03`
- TWSE RWD `MI_INDEX` 回傳 `2026-12-04`
- V1.9.10 強制要求兩來源日期相同，因此連續六次拒絕發布，TOP 10 與資料發布步驟未執行。

這是主要來源延遲、第二官方來源已出現較新交易日；不是 Python 安裝錯誤，也不是排名程式錯誤。

## 本版修正
1. 若兩個官方來源交易日相同：保留原有交叉驗證，至少 500 檔重疊股票且 OHLC 比對率至少 98% 才發布。
2. 若兩來源日期不同：比較日期，選擇日期較新的完整官方上市股票快照。舊日期來源不再阻擋較新資料。
3. 若選用較新來源，`data/latest.json` 會註明採用來源、落後來源日期，並標記未執行同日 OHLC 交叉比對；不會宣稱兩來源已完成同日價格驗證。
4. 新增每個步驟的時間戳記與進度日誌。
5. 每個 HTTP 請求逾時 12 秒；整體最多重試 3 次，間隔 60 秒。
6. 日期倒退、來源資料不完整或兩來源同日但價格比對失敗時，保留最後成功發布資料。

## 保留
- 短線、突破、強勢 TOP 10 既有評分與排序公式。
- 歷史日 K、三年回測資料、Supabase、追蹤清單、PWA、IndexedDB。
- TWSE 上市股票範圍及原 GitHub Pages 網址。
- 不需要 FinMind Token。

## 部署
1. 備份原 GitHub Repository。
2. 解壓縮 ZIP，將專案根目錄所有檔案覆蓋到原 Repository 根目錄。
3. 確認 `.github/workflows/daily-twse.yml` 已更新。
4. 推送後，到 GitHub Actions 手動執行 `Daily TWSE close snapshot`。
5. 若兩來源日期不同，日誌會顯示 `Official sources differ... selecting newer complete source...`。
6. 成功後確認 `data/latest.json`、`data/status.json`、`data/ranking.json` 的 `trade_date` 一致。

## 測試及限制
- Python 編譯、JavaScript 語法、JSON 與 ZIP 完整性檢查。
- 已使用合成資料測試「OpenAPI 12/03、MI_INDEX 12/04」時選用 MI_INDEX 的分支。
- 已使用同日合成資料測試原有 98% OHLC 交叉驗證分支。
- 本環境未執行即時 TWSE API 請求；部署後仍需由 GitHub Actions 做實際連線驗證。
