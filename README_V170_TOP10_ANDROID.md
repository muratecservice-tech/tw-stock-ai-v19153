# 台股 AI V1.7 Android｜起漲型短線 TOP 10

- 僅追蹤 TWSE 上市股票；上櫃（TPEX）不納入股票池、排行榜及 CSV 匯入。
- 首頁與選股頁只呈現短線評分前 10 名。
- 排名排除 20 日均成交金額低於新台幣 3,000 萬元的股票。
- 操作週期：5–20 個交易日；中等風險。
- 保留每日快照、歷史日 K 建庫、手機 IndexedDB、K 線與回測功能。

## 更新方式
1. 先在手機設定頁匯出完整 JSON 備份。
2. 將本 ZIP 內容更新至原 GitHub Pages Repository，保持原本網址及路徑。
3. 保留 `.github/workflows/`、`cloud_history.py`、`cloud_update.py`、`data/` 與 `icons/`；本包內同名檔案可覆蓋。
4. 不要刪除 GitHub `data/history/` 的已完成 part 檔，也不要清除手機網站資料或 IndexedDB。
5. 手機關閉 PWA 後重新開啟原網址，等待 Service Worker 更新。

## 上市／上櫃隔離
- 掃描、股票選單、排行榜只使用 `market_type=twse` 的股票池。
- CSV 匯入只接受目前 TWSE 股票清單內的代碼；上櫃及其他市場資料不匯入。
- 舊 IndexedDB 若留有上櫃歷史記錄，原始資料保留但不納入掃描與排名。

## 注意
- TOP 10 使用既有 V1.6.7 短線規則分數排序；不是獲利保證。
- 正式起漲策略新權重及三年回測仍需另行開發與驗證。
- 股票需至少 65 根有效日 K，且 20 日均成交金額至少 NT$30,000,000 才能入榜。
