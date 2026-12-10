#!/usr/bin/env python3
"""AI Stock Dashboard V2.0: market-wide and per-industry strategy rankings.
Uses available OHLCV history only. Fundamental score is explicitly unavailable until
point-in-time financial data is added; technical scores are normalized over available 85 pts.
"""
import gzip,json,math,os
from pathlib import Path
from collections import defaultdict
from datetime import datetime,timezone
from build_industry_strength import industry,fetch_official_industry_map
ROOT=Path(__file__).parent
HIST=ROOT/'data/history'; MANIFEST=HIST/'manifest.json'; LATEST=ROOT/'data/latest.json'
OUT=ROOT/'data/v2_ranking.json'
MIN_BARS=65; MIN_MONEY=30_000_000
def avg(a): return sum(a)/len(a) if a else 0.0
def clamp(x,a=0,b=100): return max(a,min(b,x))
def score_stock(sid,name,ind,rows,market_ret20,market_ret60,industry_ret20):
    rows=sorted(rows,key=lambda x:x['date'])
    if len(rows)<MIN_BARS:return None
    c=[x['close'] for x in rows]; h=[x['high'] for x in rows]; l=[x['low'] for x in rows]
    v=[x['volume'] for x in rows]; money=[x['money'] for x in rows]
    i=len(rows)-1; close=c[i]
    if close<=0:return None
    ma5=avg(c[-5:]);ma20=avg(c[-20:]);ma60=avg(c[-60:])
    ret5=(close/c[-6]-1)*100;ret20=(close/c[-21]-1)*100;ret60=(close/c[-61]-1)*100
    rs20=ret20-market_ret20; rs60=ret60-market_ret60
    ind_rs20=ret20-industry_ret20
    vol20=avg(v[-20:]); money20=avg(money[-20:]); money5=avg(money[-5:])
    vr=v[-1]/vol20 if vol20>0 else 0
    tr=[]
    for j in range(max(1,len(rows)-14),len(rows)):
        tr.append(max(h[j]-l[j],abs(h[j]-c[j-1]),abs(l[j]-c[j-1])))
    atr=avg(tr); atr_pct=atr/close*100
    prior_high=max(h[-21:-1]); prior_low=min(l[-20:])
    clv=(close-l[-1])/(h[-1]-l[-1]) if h[-1]>l[-1] else .5
    # RSI with Wilder smoothing over last 14 changes.
    deltas=[c[j]-c[j-1] for j in range(max(1,len(c)-14),len(c))]
    gains=[max(0,x) for x in deltas];losses=[max(0,-x) for x in deltas]
    ag=avg(gains);al=avg(losses)
    rsi=50 if ag==0 and al==0 else 100 if al==0 else 100-100/(1+ag/al)
    trend=0
    trend+=8 if close>ma20 else 0
    trend+=6 if ma5>ma20 else 0
    trend+=6 if ma20>ma60 else 0
    trend+=4 if len(c)>=65 and ma20>avg(c[-40:-20]) else 0
    rs=clamp(50+rs20*2,0,100)*.10 + clamp(50+rs60*1.2,0,100)*.05
    rs_score=rs
    breakout=0
    breakout+=6 if close>prior_high else 0
    breakout+=4 if vr>=1.5 else 2 if vr>=1.2 else 0
    breakout+=4 if clv>=.75 else 2 if clv>=.60 else 0
    breakout+=3 if close>ma20>ma60 else 1 if close>ma20 else 0
    breakout+=3 if rs20>0 else 0
    money_score=clamp((money20/MIN_MONEY)*10,0,10)+clamp((money5/max(1,money20)-1)*10+5,0,5)
    risk_score=10 if 1.5<=atr_pct<=5 else 7 if atr_pct<1.5 or atr_pct<=7 else 3 if atr_pct<=10 else 0
    # Risk/reward proxy using prior resistance and ATR stop; never label as executable advice.
    stop=max(prior_low,close-2*atr)
    target=max(prior_high,close+2*atr)
    risk_pct=(close-stop)/close*100 if close>stop else 0
    reward_pct=(target-close)/close*100 if target>close else 0
    rr=reward_pct/max(.01,risk_pct)
    rr_score=15 if rr>=2 else 11 if rr>=1.5 else 6 if rr>=1 else 0
    # Growth pillar intentionally unavailable: current project snapshot has no fundamentals.
    trend_weighted=trend/24*20
    risk_reward_weighted=(risk_score/10*7)+(rr_score/15*8)
    technical_points=trend_weighted+rs_score+breakout+money_score+risk_reward_weighted
    max_points=20+15+20+15+15 # 85, fundamental 15 unavailable
    total=round(clamp(technical_points/max_points*100),1)
    # Separate strategy scores, based on explicit conditions.
    breakout_score=round(clamp((breakout/20*35)+(rs_score/15*20)+(trend/24*15)+(money_score/15*15)+(rr_score/15*15)),1)
    pullback_quality=(close>ma20 and ma20>ma60 and close<=ma20+1.5*atr and close>=ma20-.8*atr)
    pullback_score=round(clamp((20 if ma20>ma60 else 0)+(15 if close>ma60 else 0)+(15 if pullback_quality else 0)+(15 if vr<1.1 else 5)+(15 if 45<=rsi<=62 else 5)+(10 if rs20>0 else 0)+(10 if rr>=1.5 else 0)),1)
    growth_score=round(clamp((20 if ret20>0 and ret60>0 else 0)+(15 if rs20>0 and rs60>0 else 0)+(15 if close>ma20>ma60 else 0)+(15 if money5>money20 else 5)+(15 if 50<=rsi<=72 else 5)+(10 if ind_rs20>0 else 0)+(10 if atr_pct<=7 else 0)),1)
    hot_flags=[]
    if ret5>=15:hot_flags.append('5日漲幅≥15%')
    if rsi>=75:hot_flags.append('RSI≥75')
    if atr_pct>=7:hot_flags.append('ATR波動率≥7%')
    return {'stock_id':sid,'stock_name':name,'industry':ind,'date':rows[-1]['date'],'close':round(close,2),
      'ret5':round(ret5,2),'ret20':round(ret20,2),'ret60':round(ret60,2),'rs20':round(rs20,2),'rs60':round(rs60,2),
      'industry_rs20':round(ind_rs20,2),'trend_score':round(trend_weighted,1),'breakout_score':breakout_score,
      'pullback_score':pullback_score,'growth_score':growth_score,'total_score':total,'technical_points':round(technical_points,1),
      'technical_max_points':max_points,'fundamental_score':None,'fundamental_status':'NOT_AVAILABLE',
      'volume_ratio':round(vr,2),'money20':round(money20),'money5':round(money5),'RSI':round(rsi,1),
      'ATR_pct':round(atr_pct,2),'CLV':round(clv,2),'risk_reward':round(rr,2),'stop_reference':round(stop,2),
      'target_reference':round(target,2),'overheat_flags':hot_flags,'low_liquidity':money20<MIN_MONEY,
      'history_bars':len(rows)}
def main():
    if not LATEST.exists() or not MANIFEST.exists():raise SystemExit('latest.json or history manifest missing')
    latest=json.loads(LATEST.read_text(encoding='utf8'));date=str(latest.get('trade_date') or '')[:10]
    if not date:raise SystemExit('latest trade date missing')
    official={} if os.getenv('V1915_SKIP_CLASSIFICATION_FETCH')=='1' else fetch_official_industry_map()
    manifest=json.loads(MANIFEST.read_text(encoding='utf8'))
    by=defaultdict(dict);names={}
    for part in manifest.get('parts',[]):
        p=HIST/part['file']
        if not p.exists():raise SystemExit(f'missing history shard: {p}')
        with gzip.open(p,'rt',encoding='utf8') as f:
            for line in f:
                try:
                    x=json.loads(line);sid=str(x.get('stock_id',''));d=str(x.get('date',''))[:10]
                    if len(sid)!=4 or not sid.isdigit() or sid.startswith('0') or not d or d>date:continue
                    close=float(x.get('close') or 0);high=float(x.get('max') or x.get('high') or 0);low=float(x.get('min') or x.get('low') or 0)
                    if min(close,high,low)<=0:continue
                    by[sid][d]={'date':d,'close':close,'high':high,'low':low,'volume':float(x.get('Trading_Volume') or x.get('volume') or 0),'money':float(x.get('Trading_money') or x.get('money') or 0)}
                    names[sid]=str(x.get('stock_name') or sid)
                except (ValueError,TypeError):continue
    for x in latest.get('rows',[]):
        sid=str(x.get('stock_id',''));d=str(x.get('date',''))[:10]
        if len(sid)==4 and sid.isdigit() and not sid.startswith('0') and d==date:
            by[sid][d]={'date':d,'close':float(x.get('close') or 0),'high':float(x.get('max') or x.get('high') or 0),'low':float(x.get('min') or x.get('low') or 0),'volume':float(x.get('Trading_Volume') or 0),'money':float(x.get('Trading_money') or 0)}
            names[sid]=str(x.get('stock_name') or sid)
    raw=[]
    for sid,series in by.items():
        vals=sorted(series.values(),key=lambda x:x['date'])
        if not vals or vals[-1]['date']!=date:continue
        ind=industry(sid,names.get(sid,sid),official)
        raw.append((sid,names.get(sid,sid),ind,vals))
    # Market and industry relative baselines use eligible stocks with sufficient history.
    eligible=[x for x in raw if len(x[3])>=MIN_BARS]
    ret20s=[(x[3][-1]['close']/x[3][-21]['close']-1)*100 for x in eligible if x[3][-21]['close']>0]
    ret60s=[(x[3][-1]['close']/x[3][-61]['close']-1)*100 for x in eligible if x[3][-61]['close']>0]
    market_ret20=avg(ret20s); market_ret60=avg(ret60s)
    industry_ret={}
    for _,_,ind,vals in eligible:
        industry_ret.setdefault(ind,[]).append((vals[-1]['close']/vals[-21]['close']-1)*100)
    industry_ret={k:avg(v) for k,v in industry_ret.items()}
    scored=[]
    for sid,name,ind,vals in raw:
        m=score_stock(sid,name,ind,vals,market_ret20,market_ret60,industry_ret.get(ind,market_ret20))
        if m:scored.append(m)
    # Exclude illiquid stocks from candidate rankings, but retain them in diagnostics.
    candidates=[x for x in scored if not x['low_liquidity']]
    def top(key,rows,n=10):return sorted(rows,key=lambda x:(-x[key],-x['money20'],x['stock_id']))[:n]
    industries=defaultdict(list)
    for x in candidates:industries[x['industry']].append(x)
    industry_rows=[]
    for ind,items in industries.items():
        industry_rows.append({'industry':ind,'stock_count':len(items),
          'avg_rs20':round(avg([x['rs20'] for x in items]),2),
          'positive_ret20_pct':round(sum(x['ret20']>0 for x in items)/len(items)*100,1),
          'avg_money_growth_pct':round(avg([(x['money5']/x['money20']-1)*100 if x['money20'] else 0 for x in items]),1),
          'avg_total_score':round(avg([x['total_score'] for x in items]),1)})
    industry_rows.sort(key=lambda x:(-x['avg_rs20'],-x['positive_ret20_pct'],-x['avg_total_score']))
    payload={'version':'2.0.0','status':'ready' if candidates else 'partial','trade_date':date,
      'updated_at':datetime.now(timezone.utc).isoformat(),'universe':'TWSE listed common stocks currently present in official latest snapshot; OTC inclusion pending verified OTC feed',
      'market_scope':{'twse_count':len(latest.get('rows',[])),'otc_included':False,'note':'上櫃尚未接入官方日行情與完整歷史資料，不納入本次排名。'},
      'classification':{'source':'official issuer industry CSV with keyword fallback','official_coverage_pct':round(sum(x['stock_id'] in official for x in candidates)/max(1,len(candidates))*100,1),'unclassified_count':sum(x['industry']=='未分類' for x in candidates)},
      'scoring':{'weights':{'trend_quality':20,'relative_strength':15,'breakout_quality':20,'money_momentum':15,'fundamental_quality':15,'risk_reward':15},'fundamental_quality_status':'NOT_AVAILABLE','score_method':'Technical score normalized across available 85 points; fundamental 15 points excluded and explicitly marked unavailable.'},
      'eligibility':{'minimum_history_bars':MIN_BARS,'minimum_average_turnover_20d_ntd':MIN_MONEY,'ranking_limit_per_industry_strategy':10},
      'market_baseline_return20':round(market_ret20,2),'market_baseline_return60':round(market_ret60,2),'analyzed_count':len(scored),'eligible_count':len(candidates),
      'all_market':{'overall_top10':top('total_score',candidates),'breakout_top10':top('breakout_score',[x for x in candidates if x['ret20']>0 and x['volume_ratio']>=1.2]),'pullback_top10':top('pullback_score',[x for x in candidates if x['pullback_score']>=50]),'growth_top10':top('growth_score',[x for x in candidates if x['growth_score']>=50])},
      'industries':industry_rows,
      'industry_rankings':{ind:{'stock_count':len(items),'breakout_top10':top('breakout_score',items),'pullback_top10':top('pullback_score',[x for x in items if x['pullback_score']>=50]),'growth_top10':top('growth_score',[x for x in items if x['growth_score']>=50])} for ind,items in sorted(industries.items())},
      'notes':['V2.0 is a research shortlist, not a buy/sell recommendation.','Fundamental score is unavailable because current project snapshot does not include point-in-time revenue/financial statements.','OTC stocks are not included until official OTC daily snapshot and historical coverage are integrated.','Industry ranking is based on current official mapping where available; fallback classifications are provisional.','Backtest, point-in-time constituent history, transaction costs and slippage require separate validation.']}
    payload['all_market']['breakout_top10']=top('breakout_score',[x for x in candidates if x['ret20']>0 and x['volume_ratio']>=1.2])
    OUT.parent.mkdir(parents=True,exist_ok=True);OUT.write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    print(f"V2 ranking {payload['status']}: {len(candidates)} eligible, {len(industries)} industries, date={date}")
if __name__=='__main__':main()
