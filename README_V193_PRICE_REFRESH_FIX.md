# V1.9.3 股價更新修正包

## 本次修正
- 修正「進場評估」仍只顯示歷史收盤價、未嘗試更新盤中報價的問題。
- TOP 10 收盤價旁顯示其日 K 資料日期，避免把舊快照誤認為今日價格。
- 追蹤股自訂評估直接以該股票本機完整日 K 計算，避免引用其他股票或舊排名物件。
- 盤中評估會嘗試 TWSE MIS 報價；只有報價日期符合台灣當日且成交價有效時才採用。失敗時明確顯示原因並回退最近官方收盤價。
- 盤中價格只影響目前價格、觀察區距離與策略狀態；MA、KD、MACD、分數與技術指標仍使用完整日 K，原評分公式不變。
- 每日 TWSE 收盤更新排程提前至台灣時間 14:05，另保留 15:20 備援排程；更新程式拒絕用較舊日期覆蓋較新快照。

## 重要限制
- TWSE MIS 盤中資料由瀏覽器直接讀取時，仍可能受來源端 CORS、網路及行情服務狀態影響。若瀏覽器無法取得，畫面會標示回退原因；本版本不會將舊收盤價冒充盤中報價。
- GitHub Actions 排程可能延遲，14:05 執行並不保證 14:05 立刻完成；15:20 為備援。可在 GitHub Actions 手動執行 `Daily TWSE close snapshot`。
- 盤中行情不寫入歷史日 K，也不重算或修改原有評分公式。

## 更新
1. 備份 GitHub Repository。
2. 將 ZIP 內資料夾內容更新到原 Repository 根目錄。
3. 保留 `data/`、`.github/`、`icons/`、`cloud_history.py`、`build_ranking.py` 及原歷史資料；以 ZIP 中新版 `app.js`、`cloud_update.py`、`.github/workflows/daily-twse.yml`、`sw.js` 覆蓋同名檔案。
4. 等 GitHub Pages 部署完成，重新整理網頁。不要清除 IndexedDB 或瀏覽器網站資料。
5. 在 GitHub Actions 手動執行一次 `Daily TWSE close snapshot`，確認 `data/latest.json` 與 `data/ranking.json` 的 `trade_date` 已更新。
