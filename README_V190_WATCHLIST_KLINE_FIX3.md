# V1.9.0 K線個人追蹤修正版 3

本版依照使用者操作影片修正：點選「我的追蹤股票」的 K線按鈕後，K線工作台必須選中該股票代號，不得沿用 TOP10 預設選股。

## 修改內容
- 使用 capture-phase click delegation 接管 `[data-watch-chart]` 按鈕，避免清單重新渲染後事件綁定失效。
- 點擊時重新讀取 IndexedDB 個人追蹤清單，確保代號來自最新資料。
- K線選單合併 TOP10 與所有個人追蹤股票；同一股票同時在 TOP10 與追蹤清單時，標示「我的追蹤」。
- 導航與繪圖兩個動畫影格都強制套用指定代號，避免舊的 TOP10 選項覆蓋。
- app.js 加上版本 query，Service Worker cache 名稱升版為 fix3，降低舊快取繼續執行的風險。

## 更新
覆蓋 GitHub repository 根目錄的 `app.js`、`index.html`、`sw.js`。保留 data、.github、icons、雲端工作流程與既有 IndexedDB。更新後重新整理兩次，確認頁面載入新的 app.js?v=1903。

## 驗證限制
已執行 JavaScript 語法檢查與 ZIP 完整性檢查；尚未連線至使用者的 GitHub Pages/瀏覽器環境實測。
