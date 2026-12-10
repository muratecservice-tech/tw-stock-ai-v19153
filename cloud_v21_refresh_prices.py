#!/usr/bin/env python3
"""Daily full-universe V2.1 price refresh; preserves last complete snapshot on failure."""
import os,json,gzip,time,tempfile
from pathlib import Path
from datetime import date,timedelta,datetime,timezone
import requests
ROOT=Path(__file__).parent; BASE=ROOT/"data/v21"; UNIVERSE=BASE/"universe.json"
OUT=BASE/"price_latest.jsonl.gz"; STATUS=BASE/"refresh_status.json"
API="https://api.finmindtrade.com/api/v4/data"
def main():
    token=os.getenv("FINMIND_TOKEN","").strip()
    if not token:raise SystemExit("缺少 FINMIND_TOKEN")
    if not UNIVERSE.exists():raise SystemExit("請先完成 V2.1 上市櫃資料建庫")
    stocks=json.loads(UNIVERSE.read_text(encoding="utf8")).get("stocks",[])
    s=requests.Session();s.headers.update({"Authorization":f"Bearer {token}","User-Agent":"TaiwanStockAI-V2.1"})
    start=(date.today()-timedelta(days=14)).isoformat(); rows=[]; errors=[]
    chunk=int(os.getenv("V21_REFRESH_CHUNK","500"));pause=int(os.getenv("V21_REFRESH_PAUSE_SECONDS","3600"))
    for i,stock in enumerate(stocks,1):
        sid=stock["stock_id"];params={"dataset":"TaiwanStockPrice","data_id":sid,"start_date":start}
        try:
            r=s.get(API,params=params,timeout=45)
            try:p=r.json()
            except Exception:p={}
            if r.status_code==402 or str(p.get("status"))=="402":raise RuntimeError("FinMind 額度不足（402）")
            if r.status_code!=200 or str(p.get("status"))!="200":raise RuntimeError(f"HTTP {r.status_code}: {p.get('msg') or r.text[:120]}")
            for x in p.get("data") or []:
                try:
                    d=str(x.get("date",""))[:10];o=float(x.get("open") or 0);h=float(x.get("max") or 0);l=float(x.get("min") or 0);c=float(x.get("close") or 0)
                    if not d or min(o,h,l,c)<=0:continue
                    rows.append({"stock_id":sid,"stock_name":stock["stock_name"],"market":stock["market"],"market_type":stock["market_type"],"industry":stock["industry"],"date":d,"open":o,"high":h,"low":l,"close":c,"volume":float(x.get("Trading_Volume") or 0),"money":float(x.get("Trading_money") or 0)})
                except (ValueError,TypeError):continue
        except Exception as e:
            errors.append({"stock_id":sid,"error":str(e)[:200]})
            if "額度不足" in str(e):break
        if i%50==0 or i==len(stocks):print(f"每日行情更新：{i}/{len(stocks)} 檔，取得 {len(rows)} 筆")
        if i%chunk==0 and i<len(stocks):
            print(f"已完成 {i} 次請求，依 API 配額限制暫停 {pause} 秒")
            time.sleep(pause)
        else:time.sleep(.25)
    if errors:
        print(json.dumps(errors[:30],ensure_ascii=False))
        raise SystemExit(f"行情更新未完整：{len(errors)} 檔失敗，保留上一份完整快照。")
    if not rows:raise SystemExit("沒有取得有效行情，保留上一份完整快照。")
    fd,tmp=tempfile.mkstemp(dir=BASE,suffix=".tmp");os.close(fd)
    try:
        with open(tmp,"wb") as raw:
            with gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as gz:
                for x in rows:gz.write((json.dumps(x,ensure_ascii=False,separators=(",",":"))+"\n").encode())
        Path(tmp).replace(OUT)
    finally:Path(tmp).unlink(missing_ok=True)
    dates=sorted({x["date"] for x in rows})
    status={"status":"complete","updated_at":datetime.now(timezone.utc).isoformat(),"stocks":len(stocks),"rows":len(rows),"latest_trade_date":dates[-1],"date_count":len(dates)}
    STATUS.write_text(json.dumps(status,ensure_ascii=False,indent=2),encoding="utf8")
    print(f"V2.1 行情完整刷新完成：{len(stocks)} 檔，資料日 {dates[-1]}")
if __name__=="__main__":main()
