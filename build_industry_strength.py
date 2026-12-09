#!/usr/bin/env python3
"""Build full-market TWSE industry strength and auxiliary industry-adjusted rankings.
Does not modify the canonical stock scoring formula or ranking.json.
"""
import gzip,json,re,csv,io,os
from pathlib import Path
from collections import defaultdict
from datetime import datetime,timezone
ROOT=Path(__file__).parent
HISTORY=ROOT/'data/history'; MANIFEST=HISTORY/'manifest.json'; LATEST=ROOT/'data/latest.json'
RANK=ROOT/'data/ranking.json'; OUT=ROOT/'data/industry_strength.json'
BONUS_CAP=5.0

def fetch_official_industry_map():
    from urllib.request import Request,urlopen
    urls=["https://dts.twse.com.tw/opendata/t187ap03_L.csv",
          "http://dts.twse.com.tw/opendata/t187ap03_L.csv"]
    for url in urls:
        try:
            req=Request(url,headers={"User-Agent":"Mozilla/5.0"})
            with urlopen(req,timeout=20) as r: raw=r.read()
            text=None
            for enc in ("utf-8-sig","big5","cp950"):
                try: text=raw.decode(enc); break
                except UnicodeDecodeError: pass
            if not text: continue
            rows=list(csv.DictReader(io.StringIO(text)))
            result={}
            for row in rows:
                sid=str(row.get("公司代號") or row.get("公司代碼") or "").strip()
                ind=str(row.get("產業別") or row.get("產業類別") or row.get("產業類別名稱") or "").strip()
                if sid and ind: result[sid]=ind
            if len(result)>500:
                print(f"Official industry classifications loaded: {len(result)}")
                return result
        except Exception as e:
            print(f"Official classification source unavailable: {url}: {e}")
    print("WARNING: official industry CSV unavailable; keyword fallback used")
    return {}

def industry(sid,name,official_map=None):
    official=(official_map or {}).get(str(sid))
    if official: return official
    s=f"{sid} {name}"
    rules=[
      ("半導體","半導體|晶圓|IC設計|封測|記憶體|晶圓代工|2330|2303|2454|3034|3711|2408|2344|6770|3661|3443|5269|6488|6510|6531|"),
      ("電子零組件／PCB","PCB|印刷電路|載板|銅箔|CCL|連接器|被動元件|台光電|台燿|聯茂|2383|6274|6213|6672|2327|3037|8046|"),
      ("電腦／AI伺服器","伺服器|電腦|散熱|機殼|廣達|緯創|英業達|鴻海|奇鋐|雙鴻|2382|3231|2356|2317|3017|3324|"),
      ("光電／面板","面板|光電|顯示器|友達|群創|2409|3481|"),
      ("通信網路","通信|網通|光通訊|交換器|智邦|2345|5388|"),
      ("金融保險","金融|銀行|金控|證券|保險|2881|2882|2886|2891|2892|"),
      ("航運／運輸","航運|貨櫃|航空|長榮|陽明|萬海|2603|2609|2615|2618|"),
      ("鋼鐵／金屬","鋼鐵|金屬|中鋼|大成鋼|2002|2027|"),
      ("化學／材料","化學|材料|塑膠|台塑|南亞|台化|1301|1303|1326|"),
      ("生技醫療","生技|醫療|藥品|保健|"),
      ("水泥建材","水泥|建材|台泥|亞泥|1101|1102|"),
      ("食品","食品|飲料|統一|卜蜂|1216|1215|"),
      ("觀光餐旅","觀光|飯店|餐旅|雄獅|鳳凰|2707|2731|"),
      ("營建資產","營建|建設|資產|營造|長虹|興富發|"),
      ("汽車零組件","汽車|車用|零組件|和大|東陽|1319|"),
      ("電機機械／自動化","電機|機械|自動化|工具機|重電|東元|中興電|華城|1503|1513|1519|"),
      ("紡織纖維","紡織|纖維|成衣|儒鴻|聚陽|1476|"),
      ("油電燃氣","油電|燃氣|台塑化|台汽電|6505|8926|"),
      ("貿易百貨","百貨|零售|貿易|統一超|寶雅|2912|5903|"),
    ]
    for label,pat in rules:
        if re.search(pat.rstrip('|'),s,re.I): return label
    return "未分類"

def avg(a): return sum(a)/len(a) if a else 0.0
def main():
    official_map={} if os.getenv('V1915_SKIP_CLASSIFICATION_FETCH')=='1' else fetch_official_industry_map()
    manifest=json.loads(MANIFEST.read_text(encoding='utf8'))
    latest=json.loads(LATEST.read_text(encoding='utf8'))
    rank=json.loads(RANK.read_text(encoding='utf8'))
    date=latest.get('trade_date')
    by=defaultdict(dict); names={}
    for part in manifest.get('parts',[]):
        p=HISTORY/part['file']
        if not p.exists(): raise RuntimeError(f"Missing history shard: {p}")
        with gzip.open(p,'rt',encoding='utf8') as f:
            for line in f:
                try:
                    r=json.loads(line); sid=str(r.get('stock_id',''))
                    if not (len(sid)==4 and sid.isdigit() and sid[0] not in '0'): continue
                    d=str(r.get('date',''))[:10]
                    if not d or d>date: continue
                    close=float(r.get('close') or 0); money=float(r.get('Trading_money') or 0)
                    if close<=0: continue
                    names[sid]=str(r.get('stock_name') or sid)
                    by[sid][d]=(close,money)
                except (ValueError,TypeError): continue
    for r in latest.get('rows',[]):
        sid=str(r.get('stock_id',''))
        if len(sid)==4 and sid.isdigit() and sid[0]!='0':
            d=str(r.get('date',''))[:10]
            if d==date:
                try:
                    by[sid][d]=(float(r.get('close') or 0),float(r.get('Trading_money') or r.get('money') or 0))
                    names[sid]=str(r.get('stock_name') or sid)
                except (ValueError,TypeError): pass
    stock=[]; group=defaultdict(list)
    for sid,series in by.items():
        vals=sorted(series.items())
        if not vals or vals[-1][0]!=date or len(vals)<61: continue
        closes=[x[1][0] for x in vals]; money=[x[1][1] for x in vals]
        c=closes[-1]; ret5=(c/closes[-6]-1)*100 if closes[-6] else 0
        ret20=(c/closes[-21]-1)*100 if closes[-21] else 0
        avg5=avg(money[-5:]); avg20=avg(money[-20:]); prev20=avg(money[-40:-20])
        money_growth=(avg5/prev20-1)*100 if prev20>0 else 0
        ma20=avg(closes[-20:]); ma60=avg(closes[-60:])
        item={'stock_id':sid,'stock_name':names.get(sid,sid),'industry':industry(sid,names.get(sid,sid),official_map),
              'ret5':ret5,'ret20':ret20,'money5':avg5,'money20':avg20,'money_growth':money_growth,
              'trend':1 if c>ma20>ma60 else (0.5 if c>ma20 else 0)}
        stock.append(item); group[item['industry']].append(item)
    market_ret=avg([x['ret20'] for x in stock])
    short_ids={x['stock_id'] for x in rank.get('top10',[])}
    swing_ids={x['stock_id'] for x in rank.get('strong_top10',[])}
    prev={}
    if OUT.exists():
        try: prev=json.loads(OUT.read_text(encoding='utf8'))
        except Exception: prev={}
    prev_groups={x['industry']:x for x in prev.get('industries',[])}
    industries=[]
    for name,items in group.items():
        breadth=sum(1 for x in items if x['ret5']>0)/len(items)*100
        rel=avg([x['ret20'] for x in items])-market_ret
        growth=avg([x['money_growth'] for x in items])
        top_count=sum(1 for x in items if x['stock_id'] in short_ids)
        trend=avg([x['trend'] for x in items])*100
        old=prev_groups.get(name,{})
        streak=(int(old.get('streak',0)) if prev.get('trade_date')==date else int(old.get('streak',0))+1) if old and old.get('strength',0)>=50 else 1
        breadth_score=max(0,min(100,breadth))
        rel_score=max(0,min(100,50+rel*5))
        money_score=max(0,min(100,50+growth*0.5))
        top_score=max(0,min(100,top_count/3*100))
        streak_score=max(0,min(100,streak/5*100))
        trend_score=max(0,min(100,trend))
        strength=round(breadth_score*.20+rel_score*.20+money_score*.20+top_score*.15+streak_score*.15+trend_score*.10,1)
        industries.append({'industry':name,'stock_count':len(items),'up_breadth':round(breadth,1),
          'relative_strength':round(rel,2),'turnover_growth':round(growth,1),'short_top10_count':top_count,
          'streak':streak,'trend_pct':round(trend,1),'strength':strength,
          'status':'強勢' if strength>=80 else '升溫' if strength>=65 else '中性' if strength>=50 else '轉弱' if strength>=35 else '弱勢'})
    industries.sort(key=lambda x:(-x['strength'],-x['stock_count']))
    scoremap={x['industry']:x['strength'] for x in industries}
    def adjusted(items,basekey):
        out=[]
        for r in items:
            ind=industry(str(r['stock_id']),str(r.get('stock_name') or r['stock_id']),official_map)
            s=scoremap.get(ind,50)
            bonus=max(-BONUS_CAP,min(BONUS_CAP,(s-50)/50*BONUS_CAP))
            out.append({**r,'industry':ind,'industry_strength':s,'industry_bonus':round(bonus,2),'adjusted_score':round(float(r.get(basekey) or 0)+bonus,2)})
        return sorted(out,key=lambda x:(-x['adjusted_score'],-float(x.get('money20') or 0)))[:10]
    payload={'version':'1.9.14','status':'ready' if stock else 'building','trade_date':date,
      'updated_at':datetime.now(timezone.utc).isoformat(),'universe':'TWSE listed common stocks with 61+ daily bars',
      'stocks_analyzed':len(stock),'unclassified_stocks':sum(1 for x in stock if x['industry']=='未分類'),'official_classified_stocks':sum(1 for x in stock if str(x['stock_id']) in official_map),'official_classification_coverage_pct':round(sum(1 for x in stock if str(x['stock_id']) in official_map)/max(1,len(stock))*100,1),'classification_source':'Official SFB/TWSE issuer industry CSV where available; keyword fallback for missing codes',
      'formula':{'breadth':20,'relative_strength':20,'turnover_growth':20,'top10_concentration':15,'consecutive_strength':15,'moving_average_trend':10},
      'bonus_cap':BONUS_CAP,'industries':industries,
      'adjusted_short_top10':adjusted(rank.get('top10',[]),'short_score'),
      'adjusted_swing_top10':adjusted(rank.get('strong_top10',[]),'swing_score'),
      'note':'Industry groups are provisional name/ticker keyword mappings; unclassified stocks remain visible. Industry score is a separate auxiliary model and does not alter canonical stock scores.'}
    OUT.write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    print(f"Industry strength built for {len(stock)} TWSE stocks, {len(industries)} groups; unclassified={payload['unclassified_stocks']}")
if __name__=='__main__': main()
