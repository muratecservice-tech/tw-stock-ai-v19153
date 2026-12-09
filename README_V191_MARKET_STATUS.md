# V1.9.1 行情資料狀態顯示

本更新以 V1.9.0 K 線修正版 3 為基礎，新增首頁行情資料狀態卡。

## 顯示內容
- 最新交易日（讀取 `data/status.json`，備援使用本機 IndexedDB 最近同步交易日）
- 最後成功發布時間（轉換為台灣時間）
- 上市股票筆數及 TWSE 資料來源
- 今日收盤已發布／等待新交易日資料／尚未取得資料
- 手動「檢查／同步更新」按鈕

## 更新機制
沿用 `.github/workflows/daily-twse.yml`：台灣時間平日約 15:20 執行 `cloud_update.py`，成功後寫入 `data/latest.json` 與 `data/status.json`，再更新排名。未修改排程、資料來源、歷史資料、Supabase 或選股評分公式。

## 注意
此卡顯示每日收盤日線資料，不提供盤中即時報價。排程時間不是保證完成時間；請以 `data/status.json` 的 `trade_date` 與 `updated_at` 為準。若官方資料未發布或 workflow 失敗，畫面保留最後成功發布的日期並提示尚未取得新資料。

## GitHub 更新
覆蓋 `index.html`、`app.js`、`styles.css`、`sw.js`。保留 `data/`、`.github/`、`icons/`、`cloud_update.py`、`cloud_history.py`、`build_ranking.py`、Supabase 設定及資料庫。
