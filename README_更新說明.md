# 台股量化監控 V2.0 + 每小時新聞哨兵 更新檔案包

請將下列檔案上傳至 GitHub 儲存庫：
https://github.com/muratecservice-tech/tw-stock-ai-v19153

## 檔案放置路徑對照表

| 檔案名稱 | 放進 GitHub 的路徑 | 用途 |
| :--- | :--- | :--- |
| `index.html` | 根目錄 `index.html` | V2.0 完整前端（含 6 大監控、新聞哨兵紀錄、自選股增刪與匯出匯入） |
| `sw.js` | 根目錄 `sw.js` | 網路優先快取策略（自動清除舊版 V1.9.17 快取） |
| `fetch_market_v2.py` | `scripts/fetch_market_v2.py` | 每日 22:00 抓指數、夜盤、法人、融資、個股三面向與 ETF 數據 |
| `news_sentinel.py` | `scripts/news_sentinel.py` | 平日每小時掃描 Google News RSS 重大事件、去重並推播 |
| `update_market.yml` | `.github/workflows/update_market.yml` | 週一至週五 22:00 CST 自動更新排程 |
| `news_sentinel.yml` | `.github/workflows/news_sentinel.yml` | 週一至週五 08:05–23:05 CST 每小時新聞哨兵排程 |

> 請保留原本儲存庫內的 `manifest.json` 與圖示檔（icons），不要刪除。

## 更新步驟

1. 上傳檔案至上述對應路徑並 `Commit changes`（在 GitHub 網頁版用 `Add file -> Upload files` 可直接拖曳上傳；若放進子資料夾，先點進資料夾再按 `Upload files`，或用 `Create new file` 輸入完整含斜線檔名如 `.github/workflows/news_sentinel.yml`）。
2. 設定推播通知 Secret（**Settings -> Secrets and variables -> Actions -> New repository secret**）：
   - Telegram：`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`
   - 或 Discord：`DISCORD_WEBHOOK_URL`
   - 選填 AI 摘要：`GEMINI_API_KEY`、`GEMINI_MODEL`
3. 到 **Actions** 分頁各手動執行一次：
   - `Update Stock Monitor V2.0 (22:00 CST)` -> `Run workflow`
   - `Hourly News Sentinel & Push Alert` -> `Run workflow`（先勾選 `test_notify` 測通知，再不勾選跑一次建立 `data/news_alerts.json`）
4. 完成後打開看盤網址並重新整理：
   https://muratecservice-tech.github.io/tw-stock-ai-v19153/
   （手機若仍看到 V1.9.17，至 Chrome 網址列左側設定 -> 網站設定 -> 清除並重設後重新整理）

## 注意事項
- `data/ranking.json` 若與你原本的排行 JSON 檔名不同，請修改 `index.html` 中 `fetch('./data/ranking.json?t=...')` 為實際檔名。
- ETF 淨值與成分股權重：目前 `fetch_market_v2.py` 未串接投信即時淨值端點，會安全顯示「待串接」與靜態參考權重，避免誤讀漲停價欄位。
- 大盤融資維持率為依 MA20 乖離率動態估算水位，非交易所官方精確維持率。
