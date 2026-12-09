#!/usr/bin/env python3
"""Build one canonical TWSE TOP10 JSON from published history shards + latest TWSE snapshot."""
import gzip, json, math
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone

ROOT=Path(__file__).parent
HISTORY=ROOT/'data/history'
LATEST=ROOT/'data/latest.json'
OUT=ROOT/'data/ranking.json'
LIQ=30_000_000

def avg(a): return sum(a)/len(a) if a else 0.0
def sma(a,p): return [None if i+1<p else avg(a[i-p+1:i+1]) for i in range(len(a))]
def ema(a,p):
    out=[None]*len(a); k=2/(p+1); prev=None
    for i,v in enumerate(a):
        if v is None or not math.isfinite(v): continue
        prev=v if prev is None else v*k+prev*(1-k); out[i]=prev
    return out

def analyze(rows):
    rows=sorted(rows,key=lambda x:x['date'])
    if len(rows)<65: return None
    c=[x['close'] for x in rows]; h=[x['high'] for x in rows]; l=[x['low'] for x in rows]
    v=[x.get('volume') or 0 for x in rows]; money=[x.get('money') or 0 for x in rows]
    ma5=sma(c,5); ma20=sma(c,20); ma60=sma(c,60); vm5=sma(v,5); vm20=sma(v,20); mm20=sma(money,20)
    e12=ema(c,12); e26=ema(c,26); mac=[None if a is None or b is None else a-b for a,b in zip(e12,e26)]; sig=ema(mac,9)
    hist=[None if a is None or b is None else a-b for a,b in zip(mac,sig)]
    K=[]; D=[]; kp=dp=50.0
    for i in range(len(rows)):
        lo=min(l[max(0,i-8):i+1]); hi=max(h[max(0,i-8):i+1]); rsv=50 if hi==lo else (c[i]-lo)/(hi-lo)*100
        kp=2/3*kp+1/3*rsv; dp=2/3*dp+1/3*kp; K.append(kp); D.append(dp)
    rsi=[]; tr=[]; atr=[]; gains=[]; losses=[]
    for i in range(len(rows)):
        delta=c[i]-c[i-1] if i else 0; gains.append(max(0,delta)); losses.append(max(0,-delta))
        ag=avg(gains[max(0,i-13):i+1]); al=avg(losses[max(0,i-13):i+1]); rsi.append(100 if al==0 else 100-100/(1+ag/al))
        tr.append(max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) if i else h[i]-l[i]); atr.append(avg(tr[max(0,i-13):i+1]))
    i=len(rows)-1; p=i-1; close=c[i]; vr=v[i]/vm20[i] if vm20[i] else 0; atr_pct=atr[i]/close*100 if close else 0
    s=0
    s+=8 if close>ma5[i] else 0; s+=8 if ma5[i]>ma20[i] else 0; s+=4 if ma20[i]>ma60[i] else 0
    s+=8 if K[i]>D[i] else 0; s+=7 if i>0 and K[i-1]<=D[i-1] and K[i]>D[i] else 0
    s+=7 if 50<=rsi[i]<=70 else 3 if 45<=rsi[i]<50 else 0
    s+=8 if mac[i] is not None and sig[i] is not None and mac[i]>sig[i] else 0
    s+=4 if hist[i] is not None and hist[p] is not None and hist[i]>hist[p] else 0
    s+=3 if mac[i] is not None and mac[i]>0 else 0
    s+=10 if 1.2<=vr<=3 else 5 if vr>1 else 0; s+=5 if vm20[i] and v[i]>vm20[i] else 0
    ret5=(close/c[i-5]-1)*100 if i>=5 else 0; ret20=(close/c[i-20]-1)*100 if i>=20 else 0; ret60=(close/c[i-60]-1)*100 if i>=60 else 0
    s+=5 if ret5>0 else 0; s+=5 if ret20>0 else 0; money20=mm20[i] or 0
    s+=10 if money20>=50_000_000 else 7 if money20>=20_000_000 else 4 if money20>=5_000_000 else 0
    s+=5 if atr_pct<=4 else 3 if atr_pct<=7 else 1 if atr_pct<=10 else 0
    score=math.floor(min(97,s)/97*100+0.5)
    # Swing score mirrors the browser rule engine.
    ma60s=((ma60[i]/ma60[i-5])-1)*100 if i>=5 and ma60[i-5] else 0
    golden=any(K[j-1]<=D[j-1] and K[j]>D[j] for j in range(max(1,i-4),i+1))
    w=0; w+=10 if close>ma20[i] else 0; w+=10 if ma20[i]>ma60[i] else 0; w+=5 if ma60s>0 else 0
    w+=8 if mac[i] is not None and sig[i] is not None and mac[i]>sig[i] else 0; w+=4 if hist[i] is not None and hist[p] is not None and hist[i]>hist[p] else 0
    w+=4 if mac[i] is not None and mac[i]>0 else 0; w+=4 if 50<=rsi[i]<=68 else 2 if 45<=rsi[i]<50 else 0
    w+=5 if K[i]>D[i] else 0; w+=5 if golden else 0; w+=8 if ret20>0 else 0; w+=7 if ret60>0 else 0
    w+=5 if vm5[i] is not None and vm20[i] is not None and vm5[i]>vm20[i] else 0; w+=5 if vr>1 else 0
    w+=10 if money20>=50_000_000 else 7 if money20>=20_000_000 else 4 if money20>=5_000_000 else 0
    w+=10 if atr_pct<=4 else 7 if atr_pct<=6 else 4 if atr_pct<=8 else 0
    swing=min(100,math.floor(w+0.5))
    prior=rows[max(0,i-20):i]
    prior_high=max((x['high'] for x in prior),default=float('nan'))
    breakout=math.isfinite(prior_high) and close>prior_high and vr>=1.5
    break_watch=math.isfinite(prior_high) and close>prior_high and not breakout
    flags=[]
    if ret5>=15: flags.append('5日漲幅≥15%')
    if rsi[i]>=75: flags.append('RSI≥75')
    if atr_pct>=7: flags.append('ATR波動率≥7%')
    hot='高' if len(flags)>=2 else '注意' if flags else '一般'
    timing=0; timing+=20 if close>ma20[i] else 0; timing+=10 if ma5[i]>ma20[i] else 0; timing+=10 if K[i]>D[i] else 0
    timing+=10 if mac[i] is not None and sig[i] is not None and mac[i]>sig[i] else 0
    timing+=10 if 45<=rsi[i]<=68 else 5 if 40<=rsi[i]<45 else 0; timing+=10 if .8<=vr<=2.5 else 0
    timing+=15 if breakout else 6 if break_watch else 0; timing+=10 if atr_pct<=5 else 5 if atr_pct<=7 else 0
    timing=max(0,min(100,timing-(30 if hot=='高' else 15 if hot=='注意' else 0)))
    support=min(x['low'] for x in rows[max(0,i-19):i+1]); resistance=prior_high
    entry='追高風險' if hot=='高' else '突破確認' if breakout else '適合觀察' if timing>=65 else '等待回檔' if close>ma20[i] and timing>=45 else '趨勢待確認'
    # Independent category scores; existing short_score/swing_score formulas remain untouched.
    breakout_score = 0
    breakout_score += 30 if close > prior_high else 0
    breakout_score += 20 if vr >= 1.5 else 12 if vr >= 1.2 else 0
    breakout_score += 15 if close > ma20[i] and ma20[i] > ma60[i] else 8 if close > ma20[i] else 0
    breakout_score += 10 if mac[i] is not None and sig[i] is not None and mac[i] > sig[i] else 0
    breakout_score += 10 if 50 <= rsi[i] <= 75 else 5 if 45 <= rsi[i] < 50 else 0
    breakout_score += 10 if money20 >= 50_000_000 else 7 if money20 >= 30_000_000 else 0
    breakout_score = min(100, breakout_score)
    strength_score = 0
    strength_score += 20 if close > ma5[i] > ma20[i] > ma60[i] else 14 if close > ma20[i] > ma60[i] else 0
    strength_score += 15 if ret20 > 0 else 0
    strength_score += 15 if ret60 > 0 else 0
    strength_score += 15 if ret20 >= 8 else 8 if ret20 >= 3 else 0
    strength_score += 10 if rsi[i] >= 55 and rsi[i] <= 75 else 5 if rsi[i] >= 50 else 0
    strength_score += 10 if mac[i] is not None and sig[i] is not None and mac[i] > sig[i] else 0
    strength_score += 5 if vr >= 1 else 0
    strength_score += 10 if money20 >= 50_000_000 else 7 if money20 >= 30_000_000 else 0
    strength_score = min(100, strength_score)
    return {'stock_id':rows[-1]['stock_id'],'stock_name':rows[-1].get('stock_name') or rows[-1]['stock_id'],'date':rows[-1]['date'],'close':close,'change_pct':(close/c[p]-1)*100 if c[p] else 0,
      'short_score':score,'swing_score':swing,'RSI':rsi[i],'K':K[i],'D':D[i],'MACD':mac[i] or 0,'ATR14':atr[i],'ATR_pct':atr_pct,'volume_ratio':vr,'money20':money20,'ret5':ret5,'ret20':ret20,'ret60':ret60,
      'low_liquidity':money20<LIQ,'hot':hot,'hot_flags':flags,'breakout':'放量突破20日高點' if breakout else '突破觀察（量能不足）' if break_watch else '尚未突破20日高點','support20':support,'resistance20':resistance,'prior20_high':prior_high,
      'entry_timing_score':timing,'entry_timing_status':entry,'breakout_score':breakout_score,'strength_score':strength_score,'MA5':ma5[i],'MA20':ma20[i],'MA60':ma60[i],'history_bars':len(rows)}

def main():
    if not LATEST.exists(): raise SystemExit('data/latest.json missing')
    # Ranking and every category are generated from this one validated latest snapshot.
    latest=json.loads(LATEST.read_text(encoding='utf-8'))
    latest_date=str(latest.get('trade_date') or '')[:10]
    latest_rows=latest.get('rows',[])
    snapshot_dates={str(r.get('date') or '')[:10] for r in latest_rows if r.get('date')}
    if not latest_date or not latest_rows or snapshot_dates != {latest_date}:
        raise SystemExit(f'Invalid latest snapshot date: trade_date={latest_date}, row_dates={sorted(snapshot_dates)}')
    if int(latest.get('count') or 0) not in (0,len(latest_rows)):
        raise SystemExit(f"Latest snapshot count mismatch: declared={latest.get('count')}, rows={len(latest_rows)}")
    manifest_path=HISTORY/'manifest.json'
    if not manifest_path.exists():
        manifest={'total_stocks':0,'parts':[]}
    else: manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    parts=sorted(manifest.get('parts',[]),key=lambda x:int(x['batch']))
    if not parts or [int(p['batch']) for p in parts] != list(range(len(parts))):
        payload={'version':'1.9.11','status':'building','source':'GitHub Actions: TWSE latest snapshot + completed history shards','trade_date':latest.get('trade_date'),'updated_at':datetime.now(timezone.utc).isoformat(),'analyzed_count':0,'eligible_count':0,'history_stocks':0,'history_rows':0,'history_batches':len(parts),'history_coverage':0,'top10':[]}
        OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
        print('Canonical ranking waiting for contiguous historical batches'); return
    by=defaultdict(dict)
    for part in parts:
        path=HISTORY/part['file']
        if not path.exists(): raise SystemExit(f"missing {path}")
        with gzip.open(path,'rt',encoding='utf-8') as f:
            for line in f:
                try:
                    r=json.loads(line); sid=str(r.get('stock_id','')); date=str(r.get('date',''))[:10]
                    vals=[float(r.get(k) or 0) for k in ('open','max','min','close')]
                    if not sid or not date or date>latest_date or min(vals)<=0: continue
                    by[sid][date]={'stock_id':sid,'stock_name':r.get('stock_name') or sid,'date':date,'open':vals[0],'high':vals[1],'low':vals[2],'close':vals[3],'volume':float(r.get('Trading_Volume') or 0),'money':float(r.get('Trading_money') or 0)}
                except (ValueError,TypeError,KeyError): continue
    for r in latest.get('rows',[]):
        sid=str(r.get('stock_id','')); date=str(r.get('date',''))[:10]
        if not sid or not date: continue
        by[sid][date]={'stock_id':sid,'stock_name':r.get('stock_name') or sid,'date':date,'open':float(r.get('open') or 0),'high':float(r.get('max') or r.get('high') or 0),'low':float(r.get('min') or r.get('low') or 0),'close':float(r.get('close') or 0),'volume':float(r.get('Trading_Volume') or r.get('volume') or 0),'money':float(r.get('Trading_money') or r.get('money') or 0)}
    scores=[]
    for sid,vals in by.items():
        m=analyze(list(vals.values()))
        if m and m['date']==latest_date and not m['low_liquidity']: scores.append(m)
    scores.sort(key=lambda x:(-x['short_score'],-x['money20'],x['stock_id']))
    breakout_candidates=[x for x in scores if x['close']>x['prior20_high'] and x['volume_ratio']>=1.2]
    breakout_candidates.sort(key=lambda x:(-x['breakout_score'],-x['volume_ratio'],-x['money20'],x['stock_id']))
    strong_candidates=[x for x in scores if x['close']>x['MA20']>x['MA60'] and x['ret20']>0 and x['ret60']>0]
    strong_candidates.sort(key=lambda x:(-x['strength_score'],-x['ret20'],-x['money20'],x['stock_id']))
    coverage=(sum(int(p.get('stocks',0)) for p in parts)/max(1,int(manifest.get('total_stocks') or 0))) if manifest.get('total_stocks') else 1.0
    rank_status='ready' if coverage>=0.95 else 'building'
    payload={'version':'1.9.11','status':rank_status,'source':'GitHub Actions: TWSE latest snapshot + completed history shards','trade_date':latest.get('trade_date'),'updated_at':datetime.now(timezone.utc).isoformat(),'analyzed_count':len(by),'eligible_count':len(scores),'history_stocks':len(by),'history_rows':sum(len(v) for v in by.values()),'history_batches':len(parts),'history_coverage':round(coverage,4),'top10':scores[:10] if rank_status=='ready' else [],'breakout_top10':breakout_candidates[:10] if rank_status=='ready' else [],'strong_top10':strong_candidates[:10] if rank_status=='ready' else [],'ranking_modes':{'short':'原有短線評分排序（公式不變）','breakout':'突破20日高點且成交量比至少1.2倍，依突破分數排序','strong':'收盤高於MA20且MA20高於MA60，20日及60日報酬為正，依強勢分數排序'}}
    OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    print(f"Canonical ranking status={rank_status}, coverage={coverage:.1%}, eligible={len(scores)} from {len(by)} stocks")
if __name__=='__main__': main()
