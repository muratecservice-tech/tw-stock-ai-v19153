# 台股 AI 智慧投資儀表板 V2.1｜上市櫃整合版

## 本階段目標
V2.1 延續 V1.9.15 穩定版與 V2.0 產業選股模組，新增上市（TWSE）及上櫃（TPEx）整合資料、月營收／季度 EPS 基本面評分，以及繁體中文操作頁面。原有 V1.9.15 `data/ranking.json`、V2.0 `data/v2_ranking.json`、回測、自選追蹤及 Supabase 不會被覆寫。

## 新增內容
- `cloud_v21_expand.py`：讀取 FinMind `TaiwanStockInfo`，以每檔股票最新日期的 `type` 決定目前市場別，納入 `twse` 與 `tpex`，排除 `emerging`。
- `cloud_v21_expand.py`：分批下載 `TaiwanStockPrice`、`TaiwanStockMonthRevenue`、`TaiwanStockFinancialStatements`。
- `cloud_v21_refresh_prices.py`：每日全市場最新行情刷新；依每 500 次請求暫停 1 小時，配合既有 FinMind 每小時配額假設。API 額度或來源異常時保留上一份完整行情快照。
- `build_v21_selection.py`：產生上市櫃綜合排名及各產業策略排名。
- `data/v21_selection.json`：V2.1 前端資料。
- `V2.1 上市櫃選股` 中文頁：全市場前十名、產業強度、產業內綜合／突破／回檔／成長排名。
- `.github/workflows/v21-market-backfill.yml`：手動分批建立歷史資料。
- `.github/workflows/v21-daily-refresh.yml`：每日行情刷新及排名更新。

## 評分架構（100分）
| 評分項目 | 權重 |
|---|---:|
| 趨勢品質 | 20 |
| 相對大盤強度 | 15 |
| 突破品質 | 20 |
| 成交金額／資金動能 | 15 |
| 風險報酬 | 15 |
| 基本面品質 | 15 |

基本面15分拆分：
- 月營收年增率：4分。
- 季度EPS年增率：4分。
- 最近季本期淨利是否為正：3分。
- 最近季營業利益率：4分。

月營收與財報缺漏時，個股會標示「資料待補」，不會以零分假裝已完成基本面評估。正式排名只納入基本面資料可用且符合流動性門檻的股票。

## 基本面資料注意事項
FinMind `TaiwanStockFinancialStatements` 的 EPS 是單季值，歷史季 EPS 可能因股票股利／分割而有追溯調整差異，不能直接跨季加總。季報資料日期是季底日，並非實際公告日。`TaiwanStockMonthRevenue.create_time` 自 2026-04-21 起才有資料，且代表資料進入 FinMind 資料庫日期，不等於公開資訊觀測站正式公告時間。因此：
- 基本面分數僅用於當期研究排名。
- 不將目前取得的基本面資料回填到過去日期的策略回測。
- 若要做無前視偏誤的基本面回測，必須取得並保存正式公告時間／歷史資料版本。

## 建置步驟
### 1. GitHub Secrets
在 Repository → Settings → Secrets and variables → Actions 確認已設定：
- `FINMIND_TOKEN`

Token 僅放在 GitHub Actions Secret，不得寫入程式碼、JSON 或前端。

### 2. 初次上市櫃資料建庫
1. 開啟 GitHub → Actions。
2. 執行 `V2.1 上市櫃資料建庫`。
3. `batch_index` 選 `auto`，每次會處理下一個未完成批次；每批預設100檔、每檔查詢行情、月營收、季報三種資料。
4. 重複執行直到全部批次完成。
5. 確認 `data/v21/price/manifest.json` 與 `data/v21/fundamentals/manifest.json` 的 `parts` 數量等於 `total_batches`。

### 3. 完成同一交易日行情同步
初次建庫批次可能跨不同日期。全部批次完成後，執行 `V2.1 上市櫃每日行情刷新`，它會逐檔刷新最近14日行情，並依配額分段等待。完成後才可確認 V2.1 全市場排名是否達到 `ready`。

### 4. 每日更新
`V2.1 上市櫃每日行情刷新` 預設台灣時間交易日17:00執行。此流程會刷新全市場行情、重新計算排名並發布 `data/v21_selection.json`。若 FinMind 額度不足，工作流程會失敗並保留舊資料，不會發布不完整快照。

## 資料範圍與限制
- 股票池使用 FinMind `TaiwanStockInfo` 最新市場別為 `twse`／`tpex` 的四碼代號。
- 不含興櫃、ETF、權證、TDR。
- 每檔至少65根日K；20日平均成交金額至少新台幣3,000萬元。
- 只有全部建庫批次完成、同一交易日行情同步且基本面覆蓋率達80%，才顯示正式排名。
- 每日全市場刷新約需超過1,000次 API 請求；程式預設每500次暫停1小時，實際執行時間及配額依 FinMind 帳戶方案為準。
- 如果 FinMind 配額低於預期，需降低每次股票數或調整執行頻率；不可移除錯誤檢查來強制發布。
- 本版評分為研究篩選模型，不是自動買賣訊號。

## 驗收清單
- [ ] 上市、上櫃清單數量均大於0。
- [ ] 上市與上櫃股票均有至少65根日K資料。
- [ ] 基本面月營收及季報資料覆蓋率達80%。
- [ ] 所有候選股票的最新行情資料日一致。
- [ ] `data/v21_selection.json` 狀態為 `ready`。
- [ ] 手機與電腦均可載入 V2.1 中文頁。
- [ ] 原 V1.9.15 與 V2.0 功能未受影響。
- [ ] 基本面分數不回填歷史回測。
