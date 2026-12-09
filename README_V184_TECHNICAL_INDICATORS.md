# V1.8.4 技術指標工作台更新

本版以 V1.8.3 為基礎，保留既有 TOP 10、GitHub Actions、歷史日 K 同步與本機 IndexedDB 資料格式。

## 更新內容
- K 線工作台明確呈現成交量、MACD、KD 三個指標圖。
- 新增最新成交量、5 日均量、MACD DIF/訊號線/柱狀體、KD K/D 數值摘要與狀態。
- 切換股票、分析週期、顯示期間及視窗尺寸時重繪圖表。
- 加強手機版指標圖的顯示高度與排版。
- 更新 Service Worker cache 名稱，促使瀏覽器載入新介面。

## GitHub 更新
在既有 Repository 根目錄替換：`app.js`、`index.html`、`styles.css`、`sw.js`、`manifest.webmanifest`。
保留 `data/`、`.github/`、`icons/`、`cloud_history.py`、`cloud_update.py`、`build_ranking.py` 及既有 Actions Secrets。

## 驗收
更新後開啟 K 線工作台，選擇 TOP 10 股票，確認 K 線下方依序出現成交量、MACD、KD 圖，以及最新指標數值卡。此版不改變原有選股評分公式或自動下單行為。
