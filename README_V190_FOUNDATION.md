# V1.9.0 雙模式架構與個人追蹤清單（Foundation）

## 本版已包含
- 沿用 V1.8.5 的 TOP 10、K 線、成交量、MACD、KD、歷史日 K 同步。
- 新增「自選個股評估」入口：使用本機已保存的 TWSE 日 K 計算短線／波段分析。
- 新增「我的追蹤」：新增、分類、備註、移除、匯出；先保存在本機 IndexedDB。
- 新增 Supabase Email/Password 登入及追蹤清單雲端同步程式。
- 新增 `supabase_v190_schema.sql`，以 RLS 限制使用者只能管理自己的清單。
- 盤中行情未配置資料源時明確顯示為未啟用，不會把收盤價冒充即時價。

## 必須完成的雲端設定（跨裝置同步才會啟用）
1. 建立 Supabase 專案。
2. 在 SQL Editor 執行 `supabase_v190_schema.sql`。
3. Authentication 開啟 Email/Password。
4. 在網站「我的追蹤」填入 Project URL 與 anon key，保存後登入。
5. 使用同一帳號在手機與電腦登入。

注意：anon key 可放前端；禁止使用 service_role key。此版本的清單同步為第一階段實作，刪除操作會先更新本機；跨裝置刪除同步及衝突合併仍需後續驗收完善。

## 盤中行情（重要限制）
本版尚未接入可確認免費且授權允許的 20 分鐘盤中行情來源，因此不會產生假即時資料。V1.9.0 保留 V1.8.5 收盤行情與歷史日 K 流程。盤中來源需完成合法性、可用性、更新頻率與 API 額度驗證後，才可啟用 TOP 10 + 50 檔候選 + 個人追蹤名單的盤中監控。

## 部署
- 保留 `data/`、`.github/`、`icons/`、`cloud_history.py`、`cloud_update.py`、`build_ranking.py`。
- 替換 `app.js`、`index.html`、`styles.css`、`sw.js`、`manifest.webmanifest`。
- 新增 `supabase-config.js`（可留空，亦可在介面輸入設定）。
- 新增 `supabase_v190_schema.sql` 作為資料庫初始化檔。
- 原有 IndexedDB 歷史資料不會因更新而清除；部署前仍建議匯出備份。
