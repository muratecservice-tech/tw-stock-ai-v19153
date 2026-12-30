# 台股 AI 智慧投資｜V1.9.17 ＋ V2.0 ＋ 紅黃綠燈決策儀表盤（完整整合包）

目標 GitHub 儲存庫：
https://github.com/muratecservice-tech/tw-stock-ai-v19153

## 壓縮包內容與 GitHub 對應路徑（共 11 檔）

| 壓縮包內路徑 | GitHub 儲存庫放置路徑 | 說明 |
| :--- | :--- | :--- |
| `index.html` | `index.html`（根目錄） | 保留原 V1.9.17 全部 9 個分頁與 153 個原始 DOM ID，新增 **`決策儀表盤`**（紅黃綠燈＋狙擊點位）與 **`ETF 追蹤`** 共 **11 個分頁**，並整合新聞哨兵、指數／夜盤、風險儀表、融資維持率／三大法人與自選股三面向（含匯出／匯入同步代碼） |
| `manifest.webmanifest` | `manifest.webmanifest`（根目錄） | 保留原本 PWA 名稱、主題色 `#14243a` 與圖示路徑 |
| `sw.js` | `sw.js`（根目錄） | 升級快取版號至 `tw-stock-monitor-v2.1.0`，網路優先並自動淘汰舊快取 |
| `data/daily_signals.json` | `data/daily_signals.json` | 決策儀表盤初始結構檔（無假股價；執行 `daily-twse.yml` 後自動寫入最新收盤決策） |
| `scripts/build_daily_decision.py` | `scripts/build_daily_decision.py` | 每日紅黃綠燈決策模型（乖離防追高、漲停不追、自動排除 ETN／DR、買點／停損／目標計算、支援 Telegram／Discord／Email 推播與選填 Gemini AI 解讀） |
| `scripts/fetch_market_v2.py` | `scripts/fetch_market_v2.py` | 每日 22:00 CST 抓取大盤／櫃買／台指夜盤、三大法人、融資維持率（MA20 乖離估算）、個股三面向與 ETF 市價 |
| `scripts/news_sentinel.py` | `scripts/news_sentinel.py` | 平日每小時掃描 Google News RSS 重大事件、去重、寫入 `data/news_alerts.json` 並推播 |
| `.github/workflows/daily-twse.yml` | `.github/workflows/daily-twse.yml` | 週一至週五 **21:30 CST**（UTC `13:30`）自動執行每日紅黃綠燈決策與推播 |
| `.github/workflows/update_market.yml` | `.github/workflows/update_market.yml` | 週一至週五 **22:00 CST**（UTC `14:00`）自動更新 V2.0 大盤／個股／ETF 數據 |
| `.github/workflows/news_sentinel.yml` | `.github/workflows/news_sentinel.yml` | 週一至週五 **08:05–23:05 CST** 每小時第 5 分鐘執行新聞哨兵 |
| `README_更新說明.md` | 不用上傳（本機對照用） | 安裝路徑、Secrets 與啟用步驟說明 |

## 必須保留在 GitHub、不要刪除的原有檔案

- `app.js`、`styles.css`、`supabase-config.js`
- `icons/icon-192.png`、`icons/icon-512.png`
- `data/` 內原本既有的排行與歷史資料檔

## 上傳與啟用步驟

1. **先在電腦解壓縮**：GitHub 網頁版不會自動解壓 `.zip`；確認 `scripts`、`data`、`.github` 資料夾維持全小寫。
2. **依路徑上傳並 `Commit changes`**：
   - 根目錄覆蓋上傳 `index.html`、`manifest.webmanifest`、`sw.js`。
   - `scripts/` 拖曳上傳 `build_daily_decision.py`、`fetch_market_v2.py`、`news_sentinel.py`。
   - `data/` 上傳 `daily_signals.json`。
   - `.github/workflows/` 上傳或建立 `daily-twse.yml`、`update_market.yml`、`news_sentinel.yml`。
3. **設定推播與選填 Secrets**（`Settings → Secrets and variables → Actions`）：
   - Telegram：`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`
   - Discord：`DISCORD_WEBHOOK_URL`
   - Email（選填）：`SMTP_HOST`、`SMTP_PORT`、`SMTP_USER`、`SMTP_PASS`、`ALERT_EMAIL_TO`
   - AI 一句話解讀（選填）：`GEMINI_API_KEY`、`GEMINI_MODEL`
   - 自訂排除代號（選填，設於 Variables）：`DSA_EXCLUDED_CODES`（逗號分隔）
4. **手動執行一次排程**：到 `Actions` 分頁依序對以下三個工作流程各按一次 `Run workflow`：
   - `Daily TWSE Decision Dashboard (DSA 21:30 CST)`
   - `Update Stock Monitor V2.0 (22:00 CST)`
   - `Hourly News Sentinel & Push Alert`
5. **重新整理看盤網址**（電腦與手機共用）：
   https://muratecservice-tech.github.io/tw-stock-ai-v19153/
   （手機 Chrome 若仍見舊畫面，點網址列左側設定圖示 →「網站設定」→「清除並重設」後重整。）
