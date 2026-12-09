# 台股 AI V1.6.6 Android TWSE Only

## 架構
- GitHub Actions：台灣時間交易日約 15:20 執行 `cloud_update.py`。
- 資料來源：TWSE OpenAPI `STOCK_DAY_ALL`，一次取得最新交易日上市股票快照，不呼叫 FinMind。
- GitHub Pages：發布 `data/latest.json` 與 `data/status.json`。
- Android Chrome/PWA：開啟時立即檢查雲端資料；前景期間每 10 分鐘檢查；資料同步到 IndexedDB。
- 技術指標、短線／波段評分、K 線與回測仍在手機本機執行。

## 更新 GitHub Pages
1. 將本資料夾內所有檔案（包含隱藏的 `.github` 資料夾）上傳到既有 Repository 根目錄，選擇覆蓋同名檔案。
2. 確認 Settings → Pages 仍為 `main` / `/(root)`。
3. Settings → Actions → General 確認 Workflow permissions 允許 `Read and write permissions`（如不可修改，請檢查組織政策）。
4. Actions → Daily TWSE close snapshot → Run workflow，可手動測試。
5. 執行成功後，確認 `data/latest.json` 已建立，手機開啟頁面並按「立即同步雲端最新行情」。

## 注意
- 本版本只做每日最新交易日快照；不會自動補齊三年歷史。三年歷史仍需另行分批匯入/補抓。
- TWSE 快照只包含最新交易日仍有資料的上市證券；排除 ETF、指數、權證、債券等名稱項目。歷史資料仍保存在手機，但掃描只使用目前 TWSE 清單中的股票。
- FinMind Token 不會被寫入 GitHub，也不需要放進 Actions Secret。FinMind 僅供手機端手動歷史補抓使用。
- 更新完成通知：手機已開啟且同步到新的交易日資料時顯示系統通知；App 完全關閉時不會收到背景即時推播。要達成關閉 App 仍推播，需要額外設定 Web Push Server / VAPID 金鑰及訂閱儲存服務。
- GitHub Pages Repository 是 Public，`data/latest.json` 為公開市場行情資料；不要將 Token、私人備份或個人交易資料上傳。
- 排程為交易日 15:20 台灣時間；GitHub Actions 排程可能延遲，遇到休市或 TWSE 尚未發布時會重試 5 分鐘間隔，失敗會在 Actions 顯示紅色失敗。
