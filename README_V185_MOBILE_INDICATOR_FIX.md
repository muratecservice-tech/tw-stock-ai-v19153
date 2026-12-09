# V1.8.5 Android 技術指標顯示修正

本版以 V1.8.4 為基礎，主要修正手機 K 線工作台未呈現成交量、MACD、KD 面板的問題。

## 修改內容
- 將價格 K 線與技術指標拆成獨立卡片，確保手機垂直排列。
- 加強手機 CSS，強制顯示成交量、MACD、KD canvas 與數值卡。
- 增加 `ensureChartIndicatorPanels()`：若舊版頁面缺少指標 canvas，開啟 K 線工作台時自動補上。
- 更新 Service Worker cache 名稱，避免沿用 V1.8.4 舊快取。
- 不修改 TWSE TOP 10 評分公式、雲端排名、歷史資料或 IndexedDB schema。

## 更新檔案
替換：`app.js`、`index.html`、`styles.css`、`sw.js`、`manifest.webmanifest`。
保留：`data/`、`.github/`、`icons/`、`build_ranking.py`、`cloud_history.py`、`cloud_update.py` 及 GitHub Secrets。

## 驗收
部署後使用原 GitHub Pages 網址，重新整理或關閉後重開 PWA。K 線工作台應依序顯示價格 K 線、成交量、MACD、KD、數值卡。
