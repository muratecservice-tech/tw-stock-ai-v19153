#!/usr/bin/env python3
"""Fetch free daily US market snapshots from Yahoo Finance chart endpoint.
This endpoint is unofficial and may throttle or change without notice.
"""
import json, time
from datetime import datetime, timezone, date
from urllib.parse import quote
from urllib.request import Request, urlopen
from pathlib import Path

OUT=Path("data/us_market.json")
INDICES=[
 ("^GSPC","S&P 500"),("^IXIC","NASDAQ 綜合"),("^DJI","道瓊工業"),
 ("^NDX","NASDAQ 100"),("^RUT","Russell 2000"),("^SOX","費城半導體")
]
RISK=[("^VIX","VIX 波動率","指數點"),("^TNX","美國10年債殖利率","%"),("DX-Y.NYB","美元指數","指數點")]
SECTORS=[
 ("SOXX","半導體 ETF"),("SMH","半導體 ETF"),("XLK","科技"),("XLC","通訊服務"),
 ("XLF","金融"),("XLI","工業"),("XLE","能源"),("XLY","非必需消費"),
 ("XLP","必需消費"),("XLV","醫療保健"),("XLU","公用事業"),("IWM","羅素2000小型股")
]
def fetch(symbol):
    url=f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol,safe='')}?range=3mo&interval=1d&events=history"
    req=Request(url,headers={"User-Agent":"Mozilla/5.0 (compatible; StockDashboard/1.9.12)","Accept":"application/json"})
    last=None
    for attempt in range(3):
        try:
            with urlopen(req,timeout=18) as r: data=json.loads(r.read().decode("utf-8"))
            result=data["chart"]["result"][0]
            q=result["indicators"]["quote"][0]
            closes=[float(x) if x is not None else None for x in q.get("close",[])]
            pairs=[(ts,c) for ts,c in zip(result["timestamp"],closes) if c is not None]
            if not pairs: raise ValueError("no close data")
            values=[x[1] for x in pairs]
            last=values[-1]
            def ret(n):
                return (last/values[-(n+1)]-1)*100 if len(values)>n and values[-(n+1)] else None
            date=datetime.fromtimestamp(pairs[-1][0],timezone.utc).strftime("%Y-%m-%d")
            return {"symbol":symbol,"last":round(last,4),"pct_1d":round(ret(1),4) if ret(1) is not None else None,
                    "pct_5d":round(ret(5),4) if ret(5) is not None else None,
                    "pct_20d":round(ret(20),4) if ret(20) is not None else None,"date":date}
        except Exception as e:
            last=e; time.sleep(2*(attempt+1))
    raise RuntimeError(f"{symbol}: {last}")
def main():
    items={}
    for symbol,name in INDICES+[(x[0],x[1]) for x in RISK]+SECTORS:
        try: items[symbol]=fetch(symbol); print("OK",symbol,items[symbol]["date"])
        except Exception as e: print("WARN",e)
    indices=[dict(items[s],name=n) for s,n in INDICES if s in items]
    risk=[dict(items[s],name=n,unit=u) for s,n,u in RISK if s in items]
    sp=items.get("^GSPC",{}).get("pct_20d")
    sectors=[]
    for s,n in SECTORS:
        if s not in items: continue
        x=dict(items[s],name=n)
        x["relative_sp500"]=round(x["pct_20d"]-sp,4) if sp is not None and x.get("pct_20d") is not None else None
        sectors.append(x)
    if not indices and not risk and not sectors:
        raise RuntimeError("All Yahoo Finance requests failed; keep previous snapshot")
    # The dashboard's headline date follows the most common date among major
    # US equity indices, not a newer timestamp from DXY or another non-equity
    # instrument. Each ticker keeps its own date in items/section records.
    index_dates=[items[s]["date"] for s,_ in INDICES if s in items and items[s].get("date")]
    if index_dates:
        counts={d:index_dates.count(d) for d in set(index_dates)}
        primary_trade_date=sorted(counts, key=lambda d:(counts[d],d))[-1]
    else:
        primary_trade_date=None
    # Never replace a newer published US close with a delayed/older Yahoo response.
    previous=None
    if OUT.exists():
        try: previous=json.loads(OUT.read_text(encoding="utf-8"))
        except Exception: previous=None
    previous_date=(previous or {}).get("trade_date")
    if previous_date and primary_trade_date and primary_trade_date < previous_date:
        print(f"WARNING: fetched US date {primary_trade_date} is older than published {previous_date}; keep previous snapshot")
        return
    core_dates=[items[s]["date"] for s,_ in INDICES[:4] if s in items and items[s].get("date")]
    core_consensus=max(set(core_dates),key=core_dates.count) if core_dates else primary_trade_date
    core_agreement=sum(d==core_consensus for d in core_dates)
    now=datetime.now(timezone.utc)
    age_days=(now.date()-date.fromisoformat(primary_trade_date)).days if primary_trade_date else None
    freshness_label="最新可用收盤" if age_days is not None and age_days<=1 else "可能延遲" if age_days is not None and age_days<=4 else "資料過舊"
    payload={"status":"partial" if len(items)<len(INDICES)+len(RISK)+len(SECTORS) or core_agreement<3 else "ready",
             "source":"Yahoo Finance chart endpoint (unofficial/free)","trade_date":primary_trade_date,
             "trade_date_basis":"Most common date among major US equity indices",
             "updated_at":now.isoformat(timespec="seconds"),
             "freshness":{"age_calendar_days":age_days,"label":freshness_label,
                          "core_index_date_agreement":f"{core_agreement}/{len(core_dates)}",
                          "core_index_dates_consistent":core_agreement>=3},
             "indices":indices,"risk":risk,"sectors":sectors,"items":items}
    OUT.parent.mkdir(parents=True,exist_ok=True)
    tmp=OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(OUT)
    print("Published",OUT,"date",payload["trade_date"],"items",len(items))
if __name__=="__main__": main()
