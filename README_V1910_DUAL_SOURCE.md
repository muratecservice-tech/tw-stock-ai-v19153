# V1.9.10｜TWSE 雙官方來源收盤行情驗證

## 本版目的
修正 V1.9.9 只能確認快照日期一致、卻無法辨識主要行情 API 延遲發布的問題。

## 行情擷取與驗證
1. 主要來源：TWSE OpenAPI `STOCK_DAY_ALL`，取得全體上市股票當日 OHLC、成交量與成交金額。
2. 第二來源：TWSE 官網 RWD `MI_INDEX`，使用指定日期查詢「全部（不含權證）」收盤行情表。
3. 第二來源會由台灣日期往前查找最近可用交易日（最多 15 個日曆日），並確認回傳資料表包含股票代號、開盤價及收盤價等欄位。
4. 兩來源交易日必須一致，且至少 500 檔股票重疊；重疊股票 OHLC 四價至少 98% 相符，才允許發布。
5. 任一來源逾時、日期不同、資料筆數不足或價格交叉驗證未通過，GitHub Actions 會重試；全部失敗時保留舊版 `data/latest.json`，不會以不完整資料覆蓋。
6. 通過驗證後才更新 `data/latest.json`、`data/status.json`，再執行既有 `build_ranking.py` 產生三種 TOP 10。

## 保留項目
- 原短線、突破、強勢評分公式及排序條件不變。
- 保留 20 日均成交額門檻、歷史日 K、三年回測、Supabase、追蹤清單、PWA 與既有資料庫結構。
- 不清除 IndexedDB、不更換 GitHub Pages 網址、不需要 FinMind Token。
- 僅使用 TWSE 上市股票，不加入 TPEx 上櫃股票。

## GitHub Actions 排程
工作日安排台灣時間約 14:15、15:30、16:30 執行，並保留手動 `workflow_dispatch`。GitHub Actions 的排程可能延遲，這些時間是啟動時間，不是保證發布時間。

## 部署
1. 先備份目前 GitHub Repository。
2. 解壓縮本 ZIP，將專案根目錄檔案覆蓋到原 Repository 根目錄。
3. 確認 `.github/workflows/daily-twse.yml` 有一併更新。
4. 推送後到 GitHub Actions 執行 `Daily TWSE close snapshot`。
5. 成功日誌應出現 `dual-source OHLC match=...`，並顯示 `Published ... for YYYY-MM-DD`。
6. 確認 `data/latest.json`、`data/status.json`、`data/ranking.json` 的 `trade_date` 相同，再以原網址重新整理 PWA。

## 重要限制
- 本次已完成程式語法、資料結構與模擬交叉驗證測試；此執行環境無法連線即時呼叫 TWSE，因此尚未完成實際 GitHub Actions 上線測試。
- 雙來源驗證比單一 API 更嚴格；若 TWSE 官網 RWD 欄位格式變更或其中一方尚未發布，系統會保留最後成功日期並報錯，不會猜測當日行情。
- 若官方當日資料尚未發布，任何程式都不能安全地將前一交易日行情冒充今日收盤。
