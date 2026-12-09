#!/usr/bin/env python3
"""V1.9.15 full-market assessment and three-year industry history diagnostics.
Uses existing TWSE daily history; does not modify canonical stock scoring.
"""
import gzip,json,math,statistics,os
from pathlib import Path
from collections import defaultdict
from datetime import datetime,timezone
from build_industry_strength import industry,fetch_official_industry_map
ROOT=Path(__file__).parent
HIST=ROOT/'data/history'; MANIFEST=HIST/'manifest.json'; LATEST=ROOT/'data/latest.json'
RANK=ROOT/'data/ranking.json'; INDUSTRY=ROOT/'data/industry_strength.json'
OUT=ROOT/'data/market_assessment.json'; HIST_OUT=ROOT/'data/industry_history_3y.json'

def mean(v): return sum(v)/len(v) if v else 0.0
def clamp(x,a=0,b=100): return max(a,min(b,x))
def main():
    manifest=json.loads(MANIFEST.read_text(encoding='utf8'))
    latest=json.loads(LATEST.read_text(encoding='utf8'))
    rank=json.loads(RANK.read_text(encoding='utf8'))
    date=str(latest.get('trade_date') or '')[:10]
    official={} if os.getenv('V1915_SKIP_CLASSIFICATION_FETCH')=='1' else fetch_official_industry_map()
    hist=defaultdict(dict); names={}
    for part in manifest.get('parts',[]):
        with gzip.open(HIST/part['file'],'rt',encoding='utf8') as f:
            for line in f:
                try:
                    x=json.loads(line); sid=str(x.get('stock_id',''))
                    if len(sid)!=4 or not sid.isdigit() or sid[0]=='0': continue
                    d=str(x.get('date',''))[:10]
                    c=float(x.get('close') or 0)
                    if not d or c<=0: continue
                    money=float(x.get('Trading_money') or x.get('money') or 0)
                    vol=float(x.get('Trading_Volume') or x.get('volume') or 0)
                    hist[sid][d]=(c,money,vol)
                    names[sid]=str(x.get('stock_name') or sid)
                except Exception: continue
    # Overlay the latest official snapshot.
    for x in latest.get('rows',[]):
        sid=str(x.get('stock_id',''))
        if len(sid)==4 and sid.isdigit() and sid[0]!='0':
            hist[sid][date]=(float(x.get('close') or 0),float(x.get('Trading_money') or 0),float(x.get('Trading_Volume') or 0))
            names[sid]=str(x.get('stock_name') or sid)
    latest_metrics=[]; group_daily=defaultdict(lambda:defaultdict(list))
    for sid,series in hist.items():
        vals=sorted(series.items())
        if not vals or vals[-1][0]!=date or len(vals)<61: continue
        ds=[z[0] for z in vals]; closes=[z[1][0] for z in vals]; money=[z[1][1] for z in vals]
        c=closes[-1]; r1=(c/closes[-2]-1)*100 if len(closes)>1 and closes[-2] else 0
        r5=(c/closes[-6]-1)*100 if len(closes)>=6 and closes[-6] else 0
        r20=(c/closes[-21]-1)*100 if len(closes)>=21 and closes[-21] else 0
        ma20=mean(closes[-20:]); ma60=mean(closes[-60:])
        mg=(mean(money[-5:])/mean(money[-25:-5])-1)*100 if mean(money[-25:-5])>0 else 0
        ind=industry(sid,names.get(sid,sid),official)
        latest_metrics.append({'stock_id':sid,'name':names.get(sid,sid),'industry':ind,'r1':r1,'r5':r5,'r20':r20,
                               'above20':c>ma20,'above60':c>ma60,'money_growth':mg})
        # Historical equal-weight industry return series; constituent set is fixed by observed records.
        prev=None
        for (d,(close,m,v)) in vals:
            if prev and prev[0] in series and prev[1]>0:
                ret=(close/prev[1]-1)
                group_daily[ind][d].append(ret)
            prev=(d,close)
    adv=sum(x['r1']>0 for x in latest_metrics); dec=sum(x['r1']<0 for x in latest_metrics); flat=len(latest_metrics)-adv-dec
    breadth=adv/max(1,len(latest_metrics))*100
    above20=mean([100 if x['above20'] else 0 for x in latest_metrics])
    above60=mean([100 if x['above60'] else 0 for x in latest_metrics])
    med20=statistics.median([x['r20'] for x in latest_metrics]) if latest_metrics else 0
    turnover=mean([x['money_growth'] for x in latest_metrics])
    # Transparent descriptive regime score, separate from stock selection scores.
    breadth_s=clamp(breadth); ma20_s=clamp(above20); ma60_s=clamp(above60)
    ret_s=clamp(50+med20*2); turnover_s=clamp(50+turnover*.5)
    regime=round(breadth_s*.25+ma20_s*.25+ma60_s*.20+ret_s*.20+turnover_s*.10,1)
    label='偏多' if regime>=65 else '中性' if regime>=45 else '偏空'
    official_coverage=sum(1 for x in latest_metrics if x['stock_id'] in official)
    quality={'official_classified_stocks':official_coverage,'official_classification_coverage_pct':round(official_coverage/max(1,len(latest_metrics))*100,1),'latest_rows':len(latest.get('rows',[])),'common_stocks_latest':len(latest_metrics),
             'history_common_stocks':len(hist),'history_start':manifest.get('start_date'),
             'history_end':manifest.get('end_date'),'history_bars_eligible':sum(len(v)>=61 for v in hist.values()),
             'ranking_date':rank.get('trade_date'),'industry_model_date':None,
             'latest_date_consistent':rank.get('trade_date')==date,
             'history_manifest_parts':len(manifest.get('parts',[]))}
    if INDUSTRY.exists():
        try:
            im=json.loads(INDUSTRY.read_text(encoding='utf8')); quality['industry_model_date']=im.get('trade_date')
            quality['industry_classification_source']=im.get('classification_source','keyword fallback')
            quality['unclassified_stocks']=im.get('unclassified_stocks')
        except Exception: pass
    assessment={'version':'1.9.15','status':'ready' if latest_metrics else 'partial','trade_date':date,
      'updated_at':datetime.now(timezone.utc).isoformat(),'market_regime':{'score':regime,'label':label,
      'components':{'advance_breadth':round(breadth,1),'above_ma20':round(above20,1),'above_ma60':round(above60,1),
                    'median_return_20d':round(med20,2),'average_turnover_growth':round(turnover,1)},
      'advancers':adv,'decliners':dec,'unchanged':flat,'analyzed_stocks':len(latest_metrics)},
      'data_quality':quality,
      'note':'Descriptive full-market assessment; not a forecast or buy/sell signal. Universe and classification may have survivorship/mapping limitations.'}
    OUT.write_text(json.dumps(assessment,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    # Aggregate daily equally-weighted industry index, then compute 3y return, max drawdown, positive-month ratio.
    results=[]
    for ind,bydate in group_daily.items():
        dates=sorted(bydate); idx=100.0; peak=100.0; mdd=0.0; monthly={}; first=dates[0] if dates else None
        for d in dates:
            daily=mean(bydate[d]); idx*=1+daily; peak=max(peak,idx); mdd=min(mdd,(idx/peak-1)*100)
            ym=d[:7]; monthly.setdefault(ym,[]).append(daily)
        if len(dates)<120: continue
        total=(idx/100-1)*100
        years=max(0.1,(datetime.fromisoformat(dates[-1])-datetime.fromisoformat(dates[0])).days/365.25)
        cagr=((idx/100)**(1/years)-1)*100 if idx>0 else -100
        month_returns=[math.prod(1+x for x in vals)-1 for vals in monthly.values()]
        results.append({'industry':ind,'history_start':first,'history_end':dates[-1],'trading_days':len(dates),
          'total_return_pct':round(total,2),'annualized_return_pct':round(cagr,2),'max_drawdown_pct':round(mdd,2),
          'positive_month_ratio':round(sum(x>0 for x in month_returns)/max(1,len(month_returns))*100,1),
          'months':len(month_returns),'constituent_daily_observations':sum(len(v) for v in bydate.values())})
    results.sort(key=lambda x:x['annualized_return_pct'],reverse=True)
    hist_payload={'version':'1.9.15','status':'ready' if results else 'partial','trade_date':date,
      'history_start':manifest.get('start_date'),'history_end':manifest.get('end_date'),
      'method':'Equal-weighted daily constituent returns by current official industry mapping; no dividends, survivorship and classification biases may apply.',
      'industries':results}
    HIST_OUT.write_text(json.dumps(hist_payload,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    print(f"Market assessment: {len(latest_metrics)} listed stocks, regime={label} ({regime})")
    print(f"3-year industry history: {len(results)} groups; range {hist_payload['history_start']} to {hist_payload['history_end']}")
if __name__=='__main__': main()
