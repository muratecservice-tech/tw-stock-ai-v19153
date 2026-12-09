#!/usr/bin/env python3
"""Publish the newest complete official TWSE close snapshot.

STOCK_DAY_ALL can lag the TWSE RWD MI_INDEX endpoint after the close.
When both endpoints report the same date, cross-check OHLC prices.
When dates differ, select the newer complete official endpoint instead of
rejecting the newer trading day solely because the other endpoint is stale.
"""
import json, re, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

PRIMARY_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
SECONDARY_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
OUT = Path("data/latest.json")
TAIPEI = ZoneInfo("Asia/Taipei")
HEADERS = {"User-Agent": "Mozilla/5.0 TaiwanStockAI/1.9.11", "Accept": "application/json"}
MIN_STOCKS = 500
MATCH_THRESHOLD = 0.98

def log(message):
    print(f"[{datetime.now(TAIPEI).isoformat(timespec='seconds')}] {message}", flush=True)

def num(v):
    s = str(v or "").replace(",", "").strip()
    if not s or s in {"--", "X", "-", "不適用", "除息", "除權"}: return None
    s = s.replace("+", "")
    try: return float(s)
    except (ValueError, TypeError): return None

def roc_date(v):
    s = re.sub(r"\D", "", str(v or ""))
    if len(s) == 7: return f"{int(s[:3])+1911:04d}-{s[3:5]}-{s[5:7]}"
    if len(s) == 8 and s.startswith(("19", "20")): return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    m = re.fullmatch(r"(\d{2,3})/(\d{1,2})/(\d{1,2})", str(v or "").strip())
    if m: return f"{int(m.group(1))+1911:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    raise ValueError(f"Invalid TWSE date: {v}")

def get_json(url, timeout=12):
    req = Request(url, headers=HEADERS)
    with urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8-sig"))

def keep_stock(sid, name):
    return bool(re.fullmatch(r"\d{4,6}", sid)) and not sid.startswith("00") and not re.search(r"ETF|指數|權證|債券|受益證券", name, re.I)

def make_row(sid, name, d, o, h, l, c, volume, money):
    vals = [num(x) for x in (o,h,l,c)]
    if not sid or not name or not all(v is not None and v > 0 for v in vals): return None
    return {"stock_id":sid, "stock_name":name, "date":d, "open":vals[0], "max":vals[1],
            "min":vals[2], "close":vals[3], "Trading_Volume":num(volume), "Trading_money":num(money)}

def fetch_primary():
    log("1/2 Connecting to TWSE OpenAPI STOCK_DAY_ALL...")
    payload = get_json(PRIMARY_URL)
    if not isinstance(payload, list) or not payload: raise RuntimeError("TWSE OpenAPI returned no rows")
    rows=[]; dates=set(); univ=[]
    for x in payload:
        sid=str(x.get("Code", "")).strip(); name=str(x.get("Name", "")).strip()
        if not keep_stock(sid,name): continue
        d=roc_date(x.get("Date")); dates.add(d)
        row=make_row(sid,name,d,x.get("OpeningPrice"),x.get("HighestPrice"),x.get("LowestPrice"),x.get("ClosingPrice"),x.get("TradeVolume"),x.get("TradeValue"))
        if row:
            rows.append(row)
            univ.append({"stock_id":sid,"stock_name":name,"market_type":"twse","updated_at":datetime.now(timezone.utc).isoformat()})
    if len(dates)!=1 or len(rows)<MIN_STOCKS:
        raise RuntimeError(f"OpenAPI snapshot incomplete: dates={sorted(dates)}, valid_rows={len(rows)}")
    trade_date=next(iter(dates))
    log(f"OpenAPI returned {len(rows)} stocks for {trade_date}")
    return trade_date, rows, univ

def fetch_secondary():
    """Find the latest available official all-stock MI_INDEX snapshot."""
    today=datetime.now(TAIPEI).date()
    last_error="no matching trading-day data"
    for offset in range(0, 15):
        target=today-timedelta(days=offset)
        ymd=target.strftime("%Y%m%d")
        log(f"2/2 Checking TWSE RWD MI_INDEX for {target.isoformat()}...")
        url=f"{SECONDARY_URL}?date={ymd}&type=ALLBUT0999&response=json"
        try:
            payload=get_json(url, timeout=12)
            if payload.get("stat") != "OK":
                last_error=str(payload.get("stat") or "MI_INDEX unavailable")
                continue
            tables=payload.get("tables") or []
            table=None
            for t in tables:
                fields=[str(x).strip() for x in (t.get("fields") or [])]
                if "證券代號" in fields and "收盤價" in fields and "開盤價" in fields:
                    table=(fields,t.get("data") or [])
                    break
            if not table:
                last_error="MI_INDEX response has no all-stock OHLC table"
                continue
            fields,data=table; ix={k:i for i,k in enumerate(fields)}
            required=["證券代號","證券名稱","開盤價","最高價","最低價","收盤價"]
            if any(k not in ix for k in required):
                last_error="MI_INDEX fields incomplete"
                continue
            rows=[]
            for item in data:
                if len(item)<=max(ix.values()): continue
                sid=str(item[ix["證券代號"]]).strip(); name=str(item[ix["證券名稱"]]).strip()
                if not keep_stock(sid,name): continue
                row=make_row(sid,name,target.isoformat(),item[ix["開盤價"]],item[ix["最高價"]],
                             item[ix["最低價"]],item[ix["收盤價"]],
                             item[ix["成交股數"]] if "成交股數" in ix else None,
                             item[ix["成交金額"]] if "成交金額" in ix else None)
                if row: rows.append(row)
            if len(rows)>=MIN_STOCKS:
                rows.sort(key=lambda r:r["stock_id"])
                log(f"MI_INDEX returned {len(rows)} stocks for {target.isoformat()}")
                return target.isoformat(), rows
            last_error=f"MI_INDEX returned only {len(rows)} valid stock rows for {ymd}"
        except Exception as e:
            last_error=f"{ymd}: {type(e).__name__}: {e}"
    raise RuntimeError(f"MI_INDEX could not provide a complete recent snapshot: {last_error}")

def make_payload(trade_date, rows, source, validation, univ=None):
    rows.sort(key=lambda r:r["stock_id"])
    if len(rows)<MIN_STOCKS: raise RuntimeError(f"Selected snapshot incomplete: only {len(rows)} stocks")
    return {
        "version":"1.9.11", "source":source, "trade_date":trade_date,
        "updated_at":datetime.now(timezone.utc).isoformat(), "count":len(rows),
        "validation":validation,
        "universe":univ or [{"stock_id":r["stock_id"],"stock_name":r["stock_name"],"market_type":"twse",
                            "updated_at":datetime.now(timezone.utc).isoformat()} for r in rows],
        "rows":rows
    }

def validate_pair(primary, secondary):
    pd, prows, puniv = primary
    sd, srows = secondary
    if pd == sd:
        pmap={r["stock_id"]:r for r in prows}; smap={r["stock_id"]:r for r in srows}
        common=set(pmap)&set(smap)
        if len(common)<MIN_STOCKS:
            raise RuntimeError(f"Same-date TWSE sources overlap too little: {len(common)} stocks")
        matches=0
        for sid in common:
            a,b=pmap[sid],smap[sid]
            if all(abs(a[k]-b[k]) <= max(0.011, abs(a[k])*0.0001) for k in ("open","max","min","close")):
                matches+=1
        ratio=matches/len(common)
        if ratio<MATCH_THRESHOLD:
            raise RuntimeError(f"Same-date TWSE OHLC cross-check failed: {matches}/{len(common)} matched ({ratio:.1%})")
        log(f"Both official sources agree on {pd}; OHLC match={ratio:.1%}")
        return make_payload(pd,prows,"TWSE OpenAPI STOCK_DAY_ALL + TWSE RWD MI_INDEX (same-date verified)",
            {"mode":"same_date_cross_check","primary_date":pd,"secondary_date":sd,"overlap_stocks":len(common),
             "ohlc_match_rate":round(ratio,5),"verified":True},puniv)

    # When one official endpoint is behind, use the newer complete official snapshot.
    # Do not discard a newer MI_INDEX date just because STOCK_DAY_ALL is stale.
    if sd > pd:
        chosen_date, chosen_rows, chosen_source = sd,srows,"TWSE RWD MI_INDEX (newer official trading date; OpenAPI lagged)"
        lagging_date=pd
    else:
        chosen_date, chosen_rows, chosen_source = pd,prows,"TWSE OpenAPI STOCK_DAY_ALL (newer official trading date; MI_INDEX lagged)"
        lagging_date=sd
    if chosen_date > datetime.now(TAIPEI).date().isoformat():
        raise RuntimeError(f"Selected official source returned a future date: {chosen_date}")
    log(f"Official sources differ: OpenAPI={pd}, MI_INDEX={sd}; selecting newer complete source {chosen_date}")
    return make_payload(chosen_date,chosen_rows,chosen_source,
        {"mode":"newer_complete_official_source_selected","primary_date":pd,"secondary_date":sd,
         "selected_source":"MI_INDEX" if sd>pd else "STOCK_DAY_ALL",
         "lagging_source_date":lagging_date,"cross_source_ohlc_checked":False,
         "verified":True,"note":"Latest date selected from a complete official TWSE all-stock snapshot; stale endpoint not used."},
        puniv if pd>=sd else None)

if __name__ == "__main__":
    last=None
    for attempt in range(1,4):
        try:
            log(f"Snapshot update attempt {attempt}/3")
            primary=fetch_primary()
            secondary=fetch_secondary()
            data=validate_pair(primary,secondary)
            if OUT.exists():
                previous=json.loads(OUT.read_text(encoding="utf-8"))
                previous_day=str(previous.get("trade_date") or "")
                if previous_day and data["trade_date"] < previous_day:
                    raise RuntimeError(f"Refusing date downgrade: new={data['trade_date']} published={previous_day}")
            OUT.parent.mkdir(parents=True,exist_ok=True)
            OUT.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
            status={k:data[k] for k in ("version","source","trade_date","updated_at","count","validation")}
            Path("data/status.json").write_text(json.dumps(status,ensure_ascii=False,indent=2),encoding="utf-8")
            log(f"SUCCESS: Published {data['count']} TWSE stocks for {data['trade_date']}; source={data['source']}")
            break
        except Exception as e:
            last=e
            log(f"Attempt {attempt}/3 failed: {type(e).__name__}: {e}")
            if attempt<3:
                log("Waiting 60 seconds before retry...")
                time.sleep(60)
    else:
        raise SystemExit(f"TWSE update failed; previous published snapshot retained: {last}")
