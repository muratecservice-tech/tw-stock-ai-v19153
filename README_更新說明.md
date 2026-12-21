# 台股 AI 智慧投資｜V1.9.17 ＋ V2.0 完整整合檔案包

目標 GitHub 儲存庫：
https://github.com/muratecservice-tech/tw-stock-ai-v19153

## 壓縮包內含檔案與上傳對應路徑

| 壓縮包內路徑 | GitHub 儲存庫目標路徑 | 說明 |
| :--- | :--- | :--- |
| `index.html` | `index.html`（根目錄） | 以你原本 V1.9.17 為底稿整合：保留全部 9 個舊分頁與 153 個原始 DOM ID，新增 `ETF 追蹤`（共 10 分頁），嵌入新聞哨兵、指數／夜盤、風險儀表、融資維持率（估算）與三大法人、自選股三面向（含匯出／匯入同步代碼） |
| `manifest.webmanifest` | `manifest.webmanifest`（根目錄） | 保留你原本的 PWA 名稱、主題色 `#14243a` 與圖示路徑 |
| `sw.js` | `sw.js`（根目錄） | 快取版本更新為 `tw-stock-monitor-v2.0.2`，採網路優先並自動清除舊快取，且略過含 `?t=` 的動態查詢請求以免快取膨脹 |
| `scripts/fetch_market_v2.py` | `scripts/fetch_market_v2.py` | 每日 22:00 CST 抓取加權／櫃買／台指夜盤、三大法人、融資維持率（MA20 乖離估算）、個股基本面／籌碼／技術線型與 ETF 市價（淨值尚未串接投信 PCF 端點） |
| `scripts/news_sentinel.py` | `scripts/news_sentinel.py` | 平日每小時掃描 Google News RSS 重大事件、去重、寫入 `data/news_alerts.json`，並透過 Telegram / Discord 推播 |
| `.github/workflows/update_market.yml` | `.github/workflows/update_market.yml` | 週一至週五 22:00 CST（UTC 14:00）自動執行更新排程 |
| `.github/workflows/news_sentinel.yml` | `.github/workflows/news_sentinel.yml` | 週一至週五 08:05–23:05 CST（UTC 00:05–15:05）每小時第 5 分鐘巡檢排程（內建 `test_notify` 與 `dry_run` 開關） |

## 必須保留在 GitHub、不要刪除的原有檔案

本壓縮包不包含以下原始專案檔案（請保留儲存庫內既有的版本，不要刪除）：
- `app.js`
- `styles.css`
- `supabase-config.js`
- `icons/icon-192.png`、`icons/icon-512.png`
- `data/` 資料夾與原本既有的排程／腳本

## 上傳與啟用步驟

1. **先解壓縮**：GitHub 網頁版不會自動解壓 `.zip`，請先在電腦解壓縮（請確認 `scripts` 與 `.github` 資料夾名稱維持全小寫）。
2. **依路徑上傳**：前往儲存庫 `Code` 頁面，覆蓋或新增上表 7 個檔案，再點 `Commit changes`。
   - 若網頁端拖曳看不到隱藏資料夾 `.github`，請點 `Add file → Create new file`，直接輸入 `.github/workflows/news_sentinel.yml` 與 `.github/workflows/update_market.yml` 貼上內容儲存。
3. **設定推播 Secrets（選填）**：到 `Settings → Secrets and variables → Actions → New repository secret` 新增：
   - Telegram：`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`
   - 或 Discord：`DISCORD_WEBHOOK_URL`
   - 選填 AI 摘要：`GEMINI_API_KEY`、`GEMINI_MODEL`
4. **手動執行一次排程產生資料**：到 `Actions` 分頁分別執行：
   - `Update Stock Monitor V2.0 (22:00 CST)` → `Run workflow`
   - `Hourly News Sentinel & Push Alert` → `Run workflow`（建議先勾選 `test_notify` 測推播，再取消勾選跑一次初始化 `data/news_alerts.json`）
5. **重新整理看盤網址**（電腦與手機共用）：
   https://muratecservice-tech.github.io/tw-stock-ai-v19153/
   - 若手機 Chrome 仍顯示舊畫面，點網址列左側設定圖示 →「網站設定」→「清除並重設」後重整。

## 數據限制提醒

- 融資維持率為依加權指數 MA20 乖離率動態估算水位，非交易所官方維持率。
- ETF 淨值與折溢價尚未串接投信官方 PCF 端點，會顯示「待串接」與 `--`；配息與成分股權重為靜態參考值。
- V2.0 自選股三面向清單獨立存於瀏覽器 `localStorage`（支援匯出／匯入代碼同步），不影響原本 `我的追蹤` 分頁的 IndexedDB／Supabase 資料。
- 原有 `TWSE historical backfill` 若持續失敗，需另外到 `Actions` 查看錯誤紀錄，此壓縮包未修改原本的回補流程。
