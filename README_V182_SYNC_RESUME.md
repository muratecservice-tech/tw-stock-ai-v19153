# V1.8.2 更新說明

## 本版重點
- 歷史日 K 使用 gzip 串流解壓縮及逐行 JSON 解析，避免一次將整批約 25 萬筆資料載入記憶體。
- 每 1,000 筆寫入 IndexedDB，顯示目前批次及已寫入筆數。
- 每批完成後記錄 manifest 的 updated_at 與 rows；再次同步時會略過已完成且版本相符的批次。
- 中斷批次會安全重跑；prices 使用 stock_id + date 作為 id，重複寫入會覆蓋相同日期，不清除既有資料。
- 掃描按鈕改稱「使用本機已同步資料重新掃描」，並說明不同裝置資料覆蓋不同時排名可能不同。
- Service Worker cache 版本升級，讓瀏覽器取得 V1.8.2 檔案。

## 更新方式
只替換 app.js、index.html、styles.css、sw.js、manifest.webmanifest。保留 data/、.github/、icons/、cloud_history.py、cloud_update.py 與 GitHub Secrets。

## 重要限制
本版讓同步更省記憶體、批次可續跑，但仍由各裝置在本機執行相同評分規則。它不會自動把某一台裝置的本機掃描結果發布成中央排名檔；要保證手機與電腦在任何資料缺漏情況下仍顯示完全相同排名，需另行建立雲端統一計分輸出流程。請確保兩台裝置同步相同雲端行情及完整歷史資料後再比較排名。
