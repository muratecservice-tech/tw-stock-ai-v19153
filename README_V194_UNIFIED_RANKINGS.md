# V1.9.4 行情一致性與三種排名

## 本版目的
- 避免 `ranking.json` 與 `latest.json` 交易日期不一致時仍顯示舊雲端排名。
- 短線、突破、強勢三種排名共用同一份官方歷史日 K 資料。
- 保留原有短線與波段評分公式；新增突破分數與強勢分數獨立排序，不回寫原有評分。

## 三種排名
1. 短線型 TOP 10：沿用既有 `short_score`，原公式不變。
2. 突破型 TOP 10：篩選收盤價高於前 20 個交易日最高價，且成交量比至少 1.2 倍；依突破分數、量比及成交額排序。
3. 強勢型 TOP 10：篩選收盤價高於 MA20、MA20 高於 MA60，且 20 日與 60 日報酬皆為正；依強勢分數、20 日報酬及成交額排序。

## 行情日期一致性
- `syncCloudRanking()` 同時讀取 `data/ranking.json` 與 `data/latest.json`。
- 若排名日期與最新官方行情日期不同，拒絕使用雲端排名，改用本機最新日 K 排名，並顯示日期不一致訊息。
- 每筆排名列顯示日 K 日期；排名標題顯示雲端排名交易日或本機資料日期。
- GitHub Actions 每日先更新 `latest.json`，再執行 `build_ranking.py` 產生三種 TOP 10。

## 部署
1. 備份 Repository。
2. 將本 ZIP 內資料夾內容覆蓋到原 Repository 根目錄。
3. 保留 `data/` 歷史檔、`.github/` workflows、`icons/`、Supabase schema 與設定。
4. GitHub Actions 手動執行 `Daily TWSE close snapshot`；確認成功後檢查 `data/latest.json` 與 `data/ranking.json` 的 `trade_date` 相同。
5. Pages 部署完成後重新載入網站。不要清除 IndexedDB 或網站資料。

## 驗證界線
本版已完成程式語法與合成資料測試；需由使用者 GitHub Actions 實際取得 TWSE 當日資料後，才能確認真實市場資料更新與三種排名輸出。
