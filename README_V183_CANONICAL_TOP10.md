# V1.8.3 共用排名與技術指標

## 新增
- K 線工作台保留 TOP 10 下拉選單；切換股票、進入工作台或從 TOP 10 點選「看 K 線」時自動重繪。
- K 線下方新增成交量與 MA5、MACD（DIF／訊號線／柱狀體）、KD（K／D）三個指標面板。
- 新增 `build_ranking.py`：GitHub Actions 以 `data/history/` 已發布歷史批次及 `data/latest.json` 最新日行情，按與前端相同的短線評分規則計算共用 TOP 10，輸出 `data/ranking.json`。
- 手機與電腦優先讀取 `data/ranking.json`，同一交易日使用同一份雲端 TOP 10；若雲端排名尚未就緒，才退回本機掃描並顯示提示。
- Daily snapshot 與歷史批次更新後都會重建共用排名。

## GitHub 更新
將 ZIP 內資料夾的檔案更新至原 Repository 根目錄。保留 `data/history/`、`icons/`、GitHub Secrets；新增 `build_ranking.py`，並更新 `.github/workflows/`。

## 共用排名注意事項
- `data/ranking.json` 由 GitHub Actions 產生；必須有足夠歷史批次及最新行情才能發布 `status=ready`。
- 若歷史覆蓋率低於 95%，輸出會標示 `building`，前端暫時使用本機排名。
- 共用排名是規則式技術評分，不代表上漲機率，也不是即時報價。
- K 線圖及個股歷史指標仍由各裝置本機保存的日 K 繪製；若某裝置未同步個股歷史，會提示資料不足。
