#!/usr/bin/env python3
"""Build V2.1 Taiwan all-market rankings from completed TWSE/TPEx price and fundamentals shards."""
import gzip,json,os
from pathlib import Path
from collections import defaultdict
from datetime import datetime,timezone
from build_v2_selection import score_stock,avg
ROOT=Path(__file__).parent; BASE=ROOT/"data/v21"
UNIVERSE=BASE/"universe.json"; PM=BASE/"price/manifest.json"; FM=BASE/"fundamentals/manifest.json"
LATEST=BASE/"price_latest.jsonl.gz"; OUT=ROOT/"data/v21_selection.json"
MIN_BARS=65; MIN_MONEY=30_000_000
def load_manifest(p):
    try:return json.loads(p.read_text(encoding="utf8"))
    except Exception:return {"parts":[],"total_stocks":0,"total_batches":0}
def rows_gz(p):
    with gzip.open(p,"rt",encoding="utf8") as f:
        for line in f:
            try:yield json.loads(line)
            except Exception:continue
def main():
    if not UNIVERSE.exists():raise SystemExit("請先執行 V2.1 上市櫃資料建庫")
    u=json.loads(UNIVERSE.read_text(encoding="utf8"));stocks={x["stock_id"]:x for x in u.get("stocks",[])}
    pm=load_manifest(PM);fm=load_manifest(FM)
    by=defaultdict(dict);fund=defaultdict(lambda:{"revenue":[],"financial":[]})
    for part in pm.get("parts",[]):
        p=BASE/"price"/part.get("price_file",f"part-{int(part['batch']):03d}.jsonl.gz")
        if not p.exists():continue
        for x in rows_gz(p):
            sid=str(x.get("stock_id",""));d=str(x.get("date",""))[:10]
            try:
                if sid not in stocks or not d:continue
                by[sid][d]={"date":d,"close":float(x["close"]),"high":float(x["high"]),"low":float(x["low"]),"volume":float(x.get("volume") or 0),"money":float(x.get("money") or 0)}
            except (ValueError,TypeError,KeyError):continue
    if LATEST.exists():
        for x in rows_gz(LATEST):
            sid=str(x.get("stock_id",""));d=str(x.get("date",""))[:10]
            try:
                if sid in stocks and d:
                    by[sid][d]={"date":d,"close":float(x["close"]),"high":float(x["high"]),"low":float(x["low"]),"volume":float(x.get("volume") or 0),"money":float(x.get("money") or 0)}
            except (ValueError,TypeError,KeyError):continue
    for part in fm.get("parts",[]):
        p=BASE/"fundamentals"/part.get("fundamental_file",f"part-{int(part['batch']):03d}.jsonl.gz")
        if not p.exists():continue
        for x in rows_gz(p):
            sid=str(x.get("stock_id",""))
            if sid not in stocks:continue
            if x.get("kind")=="revenue":fund[sid]["revenue"].append(x)
            elif x.get("kind")=="financial":fund[sid]["financial"].append(x)
    dates=[d for series in by.values() for d in series]
    trade_date=max(dates) if dates else ""
    # Require a complete same-date refresh before declaring full-market rankings ready.
    current=[(sid,sorted(series.values(),key=lambda x:x["date"])) for sid,series in by.items()]
    current=[(sid,vals) for sid,vals in current if vals and vals[-1]["date"]==trade_date and len(vals)>=MIN_BARS]
    market_ret20=avg([(v[-1]["close"]/v[-21]["close"]-1)*100 for _,v in current if v[-21]["close"]>0])
    market_ret60=avg([(v[-1]["close"]/v[-61]["close"]-1)*100 for _,v in current if v[-61]["close"]>0])
    inds=defaultdict(list)
    for sid,vals in current:
        ind=stocks[sid].get("industry","未分類")
        inds[ind].append((vals[-1]["close"]/vals[-21]["close"]-1)*100)
    ind_ret={k:avg(v) for k,v in inds.items()}
    scored=[]
    for sid,vals in current:
        s=stocks[sid];m=score_stock(sid,s.get("stock_name",sid),s.get("industry","未分類"),vals,market_ret20,market_ret60,ind_ret.get(s.get("industry","未分類"),market_ret20))
        if not m:continue
        f=fund[sid];rev=sorted(f["revenue"],key=lambda x:(int(x.get("revenue_year") or 0),int(x.get("revenue_month") or 0)))
        rev_latest=rev[-1] if rev else {}
        yoy=None
        if rev_latest:
            try:
                target=(int(rev_latest["revenue_year"])-1,int(rev_latest["revenue_month"]))
                old=next((x for x in reversed(rev[:-1]) if (int(x.get("revenue_year") or 0),int(x.get("revenue_month") or 0))==target),None)
                if old and float(old.get("revenue") or 0)>0:yoy=(float(rev_latest.get("revenue") or 0)/float(old["revenue"])-1)*100
            except (ValueError,TypeError,KeyError):pass
        fs=sorted(f["financial"],key=lambda x:str(x.get("date","")))
        epsrows=[x for x in fs if x.get("type")=="EPS"]
        eps_latest=epsrows[-1] if epsrows else {}
        eps_yoy=None
        if eps_latest:
            prevdate=str(eps_latest.get("date",""))[:4]
            same=next((x for x in reversed(epsrows[:-1]) if str(x.get("date",""))[:4]==str(int(prevdate)-1) and str(x.get("date",""))[4:]==str(eps_latest.get("date",""))[4:]),None)
            try:
                if same and float(same.get("value") or 0)>0:eps_yoy=(float(eps_latest.get("value") or 0)/float(same["value"])-1)*100
            except (ValueError,TypeError):pass
        def latest_type(t):
            a=[x for x in fs if x.get("type")==t]
            return float(a[-1].get("value") or 0) if a else None
        net=latest_type("IncomeAfterTaxes");revenue_q=latest_type("Revenue");op=latest_type("OperatingIncome")
        fscore=0
        if yoy is not None:fscore+=4 if yoy>=20 else 3 if yoy>=10 else 2 if yoy>0 else 0
        if eps_yoy is not None:fscore+=4 if eps_yoy>=20 else 3 if eps_yoy>=10 else 2 if eps_yoy>0 else 0
        elif eps_latest and float(eps_latest.get("value") or 0)>0:fscore+=2
        if net is not None:fscore+=3 if net>0 else 0
        if op is not None and revenue_q and revenue_q>0:fscore+=4 if op/revenue_q>=.15 else 3 if op/revenue_q>=.08 else 2 if op>0 else 0
        fscore=min(15,fscore)
        fund_complete=(yoy is not None and eps_yoy is not None and net is not None and op is not None and revenue_q is not None and revenue_q>0)
        m.update({"market":s.get("market","—"),"market_type":s.get("market_type",""),
          "industry":s.get("industry","未分類"),"fundamental_score":fscore,
          "fundamental_status":"完整" if fund_complete else "資料不完整",
          "revenue_latest":float(rev_latest.get("revenue") or 0) if rev_latest else None,
          "revenue_period":f"{rev_latest.get('revenue_year')}-{int(rev_latest.get('revenue_month') or 0):02d}" if rev_latest else None,
          "revenue_yoy":round(yoy,2) if yoy is not None else None,
          "eps_latest":float(eps_latest.get("value") or 0) if eps_latest else None,
          "eps_period":eps_latest.get("date") if eps_latest else None,
          "eps_yoy":round(eps_yoy,2) if eps_yoy is not None else None,
          "net_income_latest":net,"operating_margin":round(op/revenue_q*100,2) if op is not None and revenue_q and revenue_q>0 else None,
          "fundamental_score":fscore if fund_complete else None,"total_score":round(float(m.get("technical_points") or 0)+fscore,1) if fund_complete else None,
          "fundamental_disclosure_note":"月營收以資料集月份與建立時間作參考；季報以季底日標示，非正式公告日。基本面分數不回填歷史回測。"})
        scored.append(m)
    eligible=[x for x in scored if not x["low_liquidity"] and x["fundamental_score"] is not None]
    def top(key,rows):return sorted(rows,key=lambda x:(-float(x.get(key) or 0),-x["money20"],x["stock_id"]))[:10]
    groups=defaultdict(list)
    for x in eligible:groups[x["industry"]].append(x)
    industry_rows=[]
    for ind,items in groups.items():
        industry_rows.append({"industry":ind,"stock_count":len(items),"market_count":{"上市":sum(x["market"]=="上市" for x in items),"上櫃":sum(x["market"]=="上櫃" for x in items)},"avg_score":round(avg([x["total_score"] for x in items]),1),"avg_rs20":round(avg([x["rs20"] for x in items]),2),"positive_ret20_pct":round(sum(x["ret20"]>0 for x in items)/len(items)*100,1)})
    industry_rows.sort(key=lambda x:(-x["avg_score"],-x["avg_rs20"]))
    total_batches=max(int(pm.get("total_batches") or 0),1);completed=len(pm.get("parts",[]))
    coverage=completed/total_batches
    refreshed_dates=len({v[-1]["date"] for _,v in current})
    # A mixed-date data set is never labelled fully synchronized.
    fund_coverage=sum(x["fundamental_score"] is not None for x in scored)/max(1,len(stocks))
    fund_batches_complete=len(fm.get("parts",[]))>=int(fm.get("total_batches") or 0)>0
    ready=coverage>=.999 and fund_batches_complete and len(current)>=len(stocks)*.70 and fund_coverage>=.80 and len({v[-1]["date"] for _,v in current})==1
    payload={"version":"2.1.0","status":"ready" if ready else "building","trade_date":trade_date,"updated_at":datetime.now(timezone.utc).isoformat(),
      "market_scope":{"universe_count":len(stocks),"twse_count":sum(x["market_type"]=="twse" for x in stocks.values()),"tpex_count":sum(x["market_type"]=="tpex" for x in stocks.values()),"price_coverage":len(current),"fundamental_coverage":sum(x["fundamental_score"] is not None for x in scored),"price_batches_completed":completed,"price_batches_total":total_batches,"price_coverage_pct":round(len(current)/max(1,len(stocks))*100,1),"fundamental_batches_completed":len(fm.get("parts",[])),"fundamental_batches_total":int(fm.get("total_batches") or 0),"synchronized_trade_dates":refreshed_dates},
      "scoring":{"technical_max":85,"fundamental_max":15,"weights":{"trend_quality":20,"relative_strength":15,"breakout_quality":20,"money_momentum":15,"risk_reward":15,"fundamental_quality":15},"fundamental_components":{"monthly_revenue_yoy":4,"quarterly_eps_yoy":4,"positive_net_income":3,"operating_margin":4},"fundamental_backtest":"不納入歷史回測：FinMind 歷史財報季底日不等於實際公告日，月營收 create_time 亦僅為資料庫建立時間近似值。"},
      "all_market":{"overall_top10":top("total_score",eligible) if ready else [],"breakout_top10":top("breakout_score",eligible) if ready else [],"pullback_top10":top("pullback_score",eligible) if ready else [],"growth_top10":top("growth_score",eligible) if ready else []},
      "industries":industry_rows if ready else [],
      "industry_rankings":{ind:{"stock_count":len(items),"breakout_top10":top("breakout_score",items),"pullback_top10":top("pullback_score",items),"growth_top10":top("growth_score",items),"overall_top10":top("total_score",items)} for ind,items in groups.items()} if ready else {},
      "notes":["範圍為 FinMind TaiwanStockInfo 最新市場別為 twse／tpex 的四碼股票；不含興櫃、ETF、權證與 TDR。","基本面資料取最新可用月營收與季報；EPS 是季資料，跨季不可直接加總。","季報 date 為季底日，不是公告日；本版基本面分數僅供當期研究，不回填歷史回測。","月營收 create_time 自 2026-04-21 才有資料，且是進入 FinMind 資料庫日期，不等於 MOPS 正式公告時間。","市場資料需完成所有批次並完成同一交易日刷新後才顯示正式排名。","本模型是研究篩選，不是買賣訊號；請自行評估流動性、事件風險及交易成本。"]}
    OUT.parent.mkdir(parents=True,exist_ok=True);OUT.write_text(json.dumps(payload,ensure_ascii=False,separators=(",",":")),encoding="utf8")
    print(f"V2.1 {payload['status']} date={trade_date} universe={len(stocks)} current={len(current)} price_batches={completed}/{total_batches} fundamental_coverage={payload['market_scope']['fundamental_coverage']}")
if __name__=="__main__":main()
