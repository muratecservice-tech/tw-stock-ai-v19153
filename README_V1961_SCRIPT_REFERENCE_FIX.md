# V1.9.6.1 Hotfix — app.js version reference

修正 V1.9.6 更新包中 `index.html` 仍引用 `app.js?v=1940` 的問題。
現在 `index.html` 與 Service Worker 預載清單均引用 `app.js?v=1960`。
這可避免頁面繼續執行 V1.9.4 的舊版 JavaScript。

部署時請將 ZIP 內資料夾內容覆蓋到 GitHub Repository 根目錄。
保留 `data/`、`.github/`、`icons/` 及既有資料。
部署完成後關閉舊分頁，再以原網址重新開啟。
