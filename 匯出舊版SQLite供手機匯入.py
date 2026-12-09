"""將 V1.6.4 stock_dashboard.db 的 price_history 匯出成手機版可匯入 CSV。
用法：py 匯出舊版SQLite供手機匯入.py "C:\\路徑\\stock_dashboard.db"
"""
import argparse
import sqlite3
from pathlib import Path
import csv

p = argparse.ArgumentParser(description="Export V1.6.4 SQLite price history for V1.6.5 Phone PWA")
p.add_argument("database", help="V1.6.4 stock_dashboard.db 路徑")
p.add_argument("--output", default="phone_migration_prices.csv", help="輸出 CSV 檔名")
a = p.parse_args()
db = Path(a.database).expanduser()
if not db.is_file():
    raise SystemExit(f"找不到資料庫：{db}")
con = sqlite3.connect(str(db))
tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
if "price_history" not in tables:
    raise SystemExit("資料庫沒有 price_history 資料表，請確認使用的是 V1.6.4 資料庫。")
has_universe = "market_universe" in tables
name_join = "LEFT JOIN market_universe u ON p.stock_id=u.stock_id" if has_universe else ""
name_col = "COALESCE(u.stock_name,p.stock_id)" if has_universe else "p.stock_id"
query = f"""SELECT p.date,p.stock_id,{name_col} AS stock_name,p.open,p.max,p.min,p.close,
                  p.Trading_Volume,p.Trading_money
           FROM price_history p {name_join}
           ORDER BY p.stock_id,p.date"""
rows = con.execute(query).fetchall()
con.close()
out = Path(a.output).expanduser().resolve()
with out.open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["date","stock_id","stock_name","open","max","min","close","Trading_Volume","Trading_money"])
    w.writerows(rows)
print(f"匯出完成：{out}")
print(f"日K筆數：{len(rows):,}；股票數：{len({r[1] for r in rows}):,}")
print("將 CSV 傳送到手機，在 V1.6.5 → 設定 → 匯入 OHLCV CSV 匯入即可。")
