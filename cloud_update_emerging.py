#!/usr/bin/env python3
"""Publish the latest official TPEx Emerging Stock (興櫃) close snapshot for personal watchlist.

Emerging stocks are published to data/emerging_latest.json separately from data/latest.json
so they are available for personal watchlist & K-line tracking without affecting TWSE rankings.
"""
import json, re
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

EMERGING_URL = "https://www.tpex.org.tw/openapi/v1/tpex_esb_latest_statistics"
OUT = Path("data/emerging_latest.json")
TAIPEI = ZoneInfo("Asia/Taipei")
HEADERS = {"User-Agent": "Mozilla/5.0 TaiwanStockAI/1.9.15.4", "Accept": "application/json"}


def log(message):
    print(f"[{datetime.now(TAIPEI).isoformat(timespec='seconds')}] {message}", flush=True)


def num(v):
    s = str(v or "").replace(",", "").strip()
    if not s or s in {"--", "X", "-", "不適用", "除息", "除權", "N/A"}:
        return None
    s = s.replace("+", "")
    try:
        return float(s)
    except (ValueError, TypeError):
        return None


def parse_date(v):
    s = re.sub(r"\D", "", str(v or ""))
    if len(s) == 7:
        return f"{int(s[:3]) + 1911:04d}-{s[3:5]}-{s[5:7]}"
    if len(s) == 8 and s.startswith(("19", "20")):
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    m = re.fullmatch(r"(\d{2,3})/(\d{1,2})/(\d{1,2})", str(v or "").strip())
    if m:
        return f"{int(m.group(1)) + 1911:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return datetime.now(TAIPEI).date().isoformat()


def pick(item, *keys):
    for k in keys:
        if k in item and item[k] not in (None, ""):
            return item[k]
    return None


def fetch_emerging():
    log("Connecting to TPEx OpenAPI tpex_esb_latest_statistics...")
    req = Request(EMERGING_URL, headers=HEADERS)
    with urlopen(req, timeout=20) as r:
        payload = json.loads(r.read().decode("utf-8-sig"))
    if not isinstance(payload, list) or not payload:
        raise RuntimeError("TPEx Emerging OpenAPI returned no rows")

    now_iso = datetime.now(timezone.utc).isoformat()
    rows = []
    univ = []
    dates = []

    for x in payload:
        sid = str(pick(x, "SecuritiesCompanyCode", "Code", "股票代號", "證券代號") or "").strip()
        name = str(pick(x, "CompanyName", "Name", "股票名稱", "證券名稱") or "").strip()
        if not re.fullmatch(r"\d{4,6}", sid) or not name:
            continue

        d = parse_date(pick(x, "Date", "資料日期", "交易日期"))
        # Emerging stocks may use Close/LastPrice/AveragePrice; fallback cleanly if Open/High/Low missing
        c = num(pick(x, "Close", "ClosingPrice", "LastPrice", "AveragePrice", "成交價", "收盤價", "均價"))
        if c is None or c <= 0:
            continue
        o = num(pick(x, "Open", "OpeningPrice", "開盤價")) or c
        h = num(pick(x, "High", "HighestPrice", "最高價")) or max(o, c)
        l = num(pick(x, "Low", "LowestPrice", "最低價")) or min(o, c)
        vol = num(pick(x, "TransactionVolume", "TradeVolume", "Volume", "成交股數", "成交量")) or 0.0
        money = num(pick(x, "TransactionAmount", "TradeValue", "Amount", "成交金額")) or 0.0

        dates.append(d)
        rows.append({
            "stock_id": sid,
            "stock_name": name,
            "market_type": "emerging",
            "date": d,
            "open": o,
            "max": h,
            "min": l,
            "close": c,
            "Trading_Volume": vol,
            "Trading_money": money,
        })
        univ.append({
            "stock_id": sid,
            "stock_name": name,
            "market_type": "emerging",
            "updated_at": now_iso,
        })

    if not rows:
        raise RuntimeError("TPEx Emerging OpenAPI parsed 0 valid stock rows")

    trade_date = max(dates)
    rows.sort(key=lambda r: r["stock_id"])
    univ.sort(key=lambda r: r["stock_id"])
    return {
        "version": "1.9.15.4",
        "source": "TPEx OpenAPI tpex_esb_latest_statistics (Watchlist Only)",
        "market_type": "emerging",
        "watchlist_only": True,
        "trade_date": trade_date,
        "updated_at": now_iso,
        "count": len(rows),
        "universe": univ,
        "rows": rows,
    }


if __name__ == "__main__":
    data = fetch_emerging()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"SUCCESS: Published {data['count']} TPEx Emerging stocks for {data['trade_date']}")
