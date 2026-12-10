#!/usr/bin/env python3
"""V2.1 staged TWSE+TPEx market, revenue and quarterly-fundamental backfill via FinMind."""
import os,json,gzip,time,tempfile
from pathlib import Path
from datetime import date,timedelta,datetime,timezone
import requests
ROOT=Path(__file__).parent
API="https://api.finmindtrade.com/api/v4/data"
DATA=ROOT/"data"; OUT=DATA/"v21"; PRICE=OUT/"price"; FUND=OUT/"fundamentals"
UNIVERSE=OUT/"universe.json"; PM=PRICE/"manifest.json"; FM=FUND/"manifest.json"
BATCH_SIZE=int(os.getenv("V21_BATCH_SIZE","100"))
START=(date.today()-timedelta(days=1100)).isoformat()
REV_START=(date.today()-timedelta(days=1100)).isoformat()
FIN_START=(date.today()-timedelta(days=1825)).isoformat()
def api(session,dataset,sid=None,start=None,end=None):
    params={"dataset":dataset}
    if sid: params["data_id"]=sid
    if start: params["start_date"]=start
    if end: params["end_date"]=end
    for attempt in range(4):
        r=session.get(API,params=params,timeout=60)
        try: p=r.json()
        except Exception: p={}
        if r.status_code==402 or str(p.get("status"))=="402":
            raise RuntimeError("QUOTA: FinMind API 額度不足（402），本批次不發布不完整資料")
        if r.status_code==429 or r.status_code>=500:
            if attempt<3: time.sleep(15*(attempt+1)); continue
        if r.status_code!=200 or str(p.get("status"))!="200":
            raise RuntimeError(f"{dataset}/{sid}: HTTP {r.status_code} {p.get('msg') or r.text[:180]}")
        return p.get("data") or []
    raise RuntimeError(f"{dataset}/{sid}: 重試後仍失敗")
def read_json(path,default):
    try:return json.loads(path.read_text(encoding="utf-8"))
    except Exception:return default
def atomic_gzip(path,rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,suffix=".tmp");os.close(fd)
    try:
        with open(tmp,"wb") as raw:
            with gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as gz:
                for x in rows:gz.write((json.dumps(x,ensure_ascii=False,separators=(",",":"))+"\n").encode())
        Path(tmp).replace(path)
    finally:Path(tmp).unlink(missing_ok=True)
def main():
    token=os.getenv("FINMIND_TOKEN","").strip()
    if not token:raise SystemExit("請在 GitHub Actions Secrets 設定 FINMIND_TOKEN")
    session=requests.Session();session.headers.update({"Authorization":f"Bearer {token}","User-Agent":"TaiwanStockAI-V2.1"})
    info=api(session,"TaiwanStockInfo")
    latest={}
    for x in info:
        sid=str(x.get("stock_id","")).strip();typ=str(x.get("type","")).lower()
        category=str(x.get("industry_category") or "").strip()
        if len(sid)==4 and sid.isdigit() and typ in ("twse","tpex") and category not in ("ETF","存託憑證","權證"):
            old=latest.get(sid)
            if old is None or str(x.get("date",""))>str(old.get("date","")):latest[sid]=x
    stocks=[{"stock_id":sid,"stock_name":str(x.get("stock_name") or sid),
             "market":"上市" if x.get("type")=="twse" else "上櫃",
             "market_type":x.get("type"),"industry":str(x.get("industry_category") or "未分類"),
             "info_date":str(x.get("date") or "")}
            for sid,x in sorted(latest.items())]
    if not stocks:raise SystemExit("TaiwanStockInfo 未取得上市／上櫃普通股清單")
    OUT.mkdir(parents=True,exist_ok=True);PRICE.mkdir(parents=True,exist_ok=True);FUND.mkdir(parents=True,exist_ok=True)
    UNIVERSE.write_text(json.dumps({"updated_at":datetime.now(timezone.utc).isoformat(),"count":len(stocks),"markets":{"twse":sum(x["market_type"]=="twse" for x in stocks),"tpex":sum(x["market_type"]=="tpex" for x in stocks)},"stocks":stocks},ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    pm=read_json(PM,{"batch_size":BATCH_SIZE,"total_stocks":len(stocks),"parts":[]})
    fm=read_json(FM,{"batch_size":BATCH_SIZE,"total_stocks":len(stocks),"parts":[]})
    requested=os.getenv("BATCH_INDEX","auto").lower().strip()
    total=(len(stocks)+BATCH_SIZE-1)//BATCH_SIZE
    done={int(x["batch"]) for x in pm.get("parts",[]) if "batch" in x}
    if requested in ("","auto"):
        missing=[i for i in range(total) if i not in done]
        if not missing:
            print("所有上市櫃建庫批次已完成；請執行 V2.1 每日行情刷新，不必重複下載基本面。")
            return
        batch=missing[0]
        mode="backfill"
    else:
        batch=int(requested);mode="refresh" if batch in done else "backfill"
    if batch<0 or batch>=total:raise SystemExit(f"BATCH_INDEX 必須介於 0 至 {total-1}")
    selected=stocks[batch*BATCH_SIZE:(batch+1)*BATCH_SIZE]
    price_rows=[];fund_rows=[];errors=[]
    for n,stock in enumerate(selected,1):
        sid=stock["stock_id"]
        try:
            prices=api(session,"TaiwanStockPrice",sid,START)
            for r in prices:
                try:
                    d=str(r.get("date",""))[:10];o=float(r.get("open") or 0);h=float(r.get("max") or 0);l=float(r.get("min") or 0);c=float(r.get("close") or 0)
                    if not d or min(o,h,l,c)<=0:continue
                    price_rows.append({"stock_id":sid,"stock_name":stock["stock_name"],"market":stock["market"],"market_type":stock["market_type"],"industry":stock["industry"],"date":d,"open":o,"high":h,"low":l,"close":c,"volume":float(r.get("Trading_Volume") or 0),"money":float(r.get("Trading_money") or 0)})
                except (ValueError,TypeError):continue
            time.sleep(.22)
            revenues=api(session,"TaiwanStockMonthRevenue",sid,REV_START)
            for r in revenues:
                fund_rows.append({"kind":"revenue","stock_id":sid,"stock_name":stock["stock_name"],"market":stock["market"],"industry":stock["industry"],**r})
            time.sleep(.22)
            statements=api(session,"TaiwanStockFinancialStatements",sid,FIN_START)
            for r in statements:
                fund_rows.append({"kind":"financial","stock_id":sid,"stock_name":stock["stock_name"],"market":stock["market"],"industry":stock["industry"],**r})
            time.sleep(.22)
        except Exception as e:
            errors.append({"stock_id":sid,"error":str(e)[:240]})
            if "QUOTA:" in str(e):break
        if n%10==0 or n==len(selected):
            print(f"批次 {batch+1}/{total}：{n}/{len(selected)} 檔，行情 {len(price_rows)} 筆，基本面 {len(fund_rows)} 筆")
    if errors:
        print(json.dumps(errors[:30],ensure_ascii=False))
        raise SystemExit(f"本批次有 {len(errors)} 檔失敗；不發布不完整批次，請稍後重跑。")
    price_file=PRICE/f"part-{batch:03d}.jsonl.gz";fund_file=FUND/f"part-{batch:03d}.jsonl.gz"
    atomic_gzip(price_file,price_rows);atomic_gzip(fund_file,fund_rows)
    part={"batch":batch,"stocks":len(selected),"price_rows":len(price_rows),"fundamental_rows":len(fund_rows),"price_file":price_file.name,"fundamental_file":fund_file.name,"updated_at":datetime.now(timezone.utc).isoformat()}
    for manifest,path in ((pm,PM),(fm,FM)):
        manifest["batch_size"]=BATCH_SIZE;manifest["total_stocks"]=len(stocks);manifest["total_batches"]=total
        manifest["parts"]=[x for x in manifest.get("parts",[]) if int(x.get("batch",-1))!=batch]+[part]
        manifest["parts"].sort(key=lambda x:int(x["batch"]));manifest["updated_at"]=datetime.now(timezone.utc).isoformat()
        path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    completed=len(pm["parts"])
    print(f"完成：{len(selected)} 檔；市場清單上市 {sum(x['market_type']=='twse' for x in stocks)}、上櫃 {sum(x['market_type']=='tpex' for x in stocks)}；已完成批次 {completed}/{total}")
if __name__=="__main__":main()
