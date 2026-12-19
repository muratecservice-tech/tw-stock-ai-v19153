import glob
import json
import os
from datetime import datetime, timedelta, timezone
import requests
import yfinance as yf

TW_TZ = timezone(timedelta(hours=8))
NOW_TW = datetime.now(TW_TZ)

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; TWStockMonitorV2/2.0)"}

# 預設追蹤個股與熱門 ETF（會自動合併現有 TOP 10 榜單中的 4 碼股票代號）
DEFAULT_STOCKS = [
    "2330", "2308", "2454", "2382", "2317",
    "2344", "3711", "2603", "2881", "3023",
    "3703", "2548", "5388", "2504", "1229",
    "9939", "3209", "2393", "4571", "4916", "7765",
]
DEFAULT_ETFS = ["0050", "00881", "0056", "00878", "00919", "00631L"]

SKIP_SCAN_JSONS = {"market_v2.json", "news_alerts.json", "news_state.json"}


def safe_float(val, default=0.0):
    if val is None:
        return default
    s = str(val).replace(",", "").replace("+", "").strip()
    if s in ("", "-", "--", "N/A", "null"):
        return default
    try:
        return float(s)
    except ValueError:
        return default


def safe_int(val, default=0):
    return int(round(safe_float(val, float(default))))


def safe_get_json(url, params=None, timeout=15):
    try:
        res = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
        res.raise_for_status()
        return res.json()
    except Exception as e:
        print(f"[WARN] Fetch failed for {url}: {e}")
        return None


def candidate_dates(max_days_back=6):
    """產生由今日往回推的候選日期字串 (YYYYMMDD)，跳過六日以加速尋找最新交易日"""
    dates = []
    d = NOW_TW
    checked = 0
    while len(dates) < max_days_back and checked < 14:
        if d.weekday() < 5:  # 週一至週五
            dates.append(d.strftime("%Y%m%d"))
        d -= timedelta(days=1)
        checked += 1
    return dates


def collect_existing_ranking_codes():
    """自動掃描 data/ 下現有排行 JSON，將榜單股票納入預抓清單"""
    extra_codes = set()
    name_map = {}
    for path in glob.glob("data/*.json"):
        if os.path.basename(path) in SKIP_SCAN_JSONS:
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            candidates = []
            if isinstance(raw, list):
                candidates = raw
            elif isinstance(raw, dict):
                for val in raw.values():
                    if isinstance(val, list):
                        candidates.extend(val)
            for item in candidates:
                if isinstance(item, dict):
                    code = str(item.get("code") or item.get("symbol") or item.get("stock_id") or "").strip()
                    name = str(item.get("name") or item.get("stock_name") or "").strip()
                    if code.isdigit() and 4 <= len(code) <= 6:
                        extra_codes.add(code)
                        if name:
                            name_map[code] = name
        except Exception:
            continue
    return extra_codes, name_map


def fetch_indices_and_night_session():
    """① 加權指數、櫃買指數與台指期夜盤"""
    indices = {
        "taiex": {"key": "taiex", "name": "加權指數", "price": 0, "change": 0, "pct": 0, "session": "集中市場", "available": False},
        "tpex": {"key": "tpex", "name": "櫃買指數", "price": 0, "change": 0, "pct": 0, "session": "櫃買中心", "available": False},
        "tx_night": {"key": "tx_night", "name": "台指期夜盤", "price": 0, "change": 0, "pct": 0, "session": "盤後夜盤", "available": False},
    }

    for key, ticker in [("taiex", "^TWII"), ("tpex", "^TWOII")]:
        try:
            hist = yf.Ticker(ticker).history(period="7d")
            if len(hist) >= 2:
                close = float(hist["Close"].iloc[-1])
                prev = float(hist["Close"].iloc[-2])
                chg = close - prev
                indices[key]["price"] = round(close, 2)
                indices[key]["change"] = round(chg, 2)
                indices[key]["pct"] = round((chg / prev) * 100, 2) if prev else 0.0
                indices[key]["available"] = True
        except Exception as e:
            print(f"[WARN] Index {ticker} error: {e}")

    taifex_data = safe_get_json("https://openapi.taifex.com.tw/v1/DailyMarketReportFut")
    if isinstance(taifex_data, list):
        tx_rows = [
            r for r in taifex_data
            if str(r.get("Contract", "")).strip() == "TX"
            and str(r.get("TradingSession", "")).strip() == "AfterHours"
        ]
        if tx_rows:
            front_month = tx_rows[0]
            last_p = safe_float(front_month.get("Last") or front_month.get("Close"), 0.0)
            chg_val = safe_float(front_month.get("Change"), 0.0)
            if last_p > 0:
                base_p = last_p - chg_val
                indices["tx_night"]["price"] = round(last_p, 2)
                indices["tx_night"]["change"] = round(chg_val, 2)
                indices["tx_night"]["pct"] = round((chg_val / base_p) * 100, 2) if base_p > 0 else 0.0
                indices["tx_night"]["available"] = True

    return indices


def fetch_margin_and_institutional():
    """② 融資維持率（依 MA20 乖離估算）與三大法人買賣超，自動回溯最新有效交易日"""
    result = {
        "data_date": "",
        "margin_balance_billion": 0.0,
        "margin_change_billion": 0.0,
        "margin_maintenance_ratio": None,
        "margin_maintenance_is_estimated": True,
        "institutional_net_billion": {"foreign": 0.0, "trust": 0.0, "dealer": 0.0, "total": 0.0},
    }

    trade_dates = candidate_dates(max_days_back=6)

    # 三大法人買賣金額統計 (BFI82U)
    for d_str in trade_dates:
        bfi = safe_get_json(f"https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json&dayDate={d_str}")
        if bfi and bfi.get("stat") == "OK" and bfi.get("data"):
            foreign = 0.0
            trust = 0.0
            dealer = 0.0
            for row in bfi.get("data", []):
                if len(row) < 4:
                    continue
                name = str(row[0])
                diff = safe_float(row[3]) / 1e8  # 元 -> 億元
                if "自營商" in name:
                    dealer += diff
                elif "投信" in name:
                    trust += diff
                elif "外資及陸資" in name:
                    foreign += diff
            result["institutional_net_billion"] = {
                "foreign": round(foreign, 2),
                "trust": round(trust, 2),
                "dealer": round(dealer, 2),
                "total": round(foreign + trust + dealer, 2),
            }
            result["data_date"] = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:]}"
            break

    # 信用交易統計 (MI_MARGN)
    for d_str in trade_dates:
        margn = safe_get_json(
            f"https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?response=json&date={d_str}&selectType=MS"
        )
        if margn and margn.get("stat") == "OK":
            tables = margn.get("tables", [])
            if tables and len(tables[0].get("data", [])) >= 3:
                amt_row = tables[0]["data"][2]
                if len(amt_row) >= 6:
                    prev_bal = safe_float(amt_row[4]) / 1e5  # 仟元 -> 億元
                    curr_bal = safe_float(amt_row[5]) / 1e5
                    result["margin_balance_billion"] = round(curr_bal, 2)
                    result["margin_change_billion"] = round(curr_bal - prev_bal, 2)
                    if not result["data_date"]:
                        result["data_date"] = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:]}"
                    break

    # 以大盤 20 日均線乖離估算整體融資維持率水位（非交易所官方精確值）
    try:
        hist = yf.Ticker("^TWII").history(period="3mo")
        if len(hist) >= 20:
            ma20 = float(hist["Close"].rolling(20).mean().iloc[-1])
            curr = float(hist["Close"].iloc[-1])
            if ma20 > 0:
                bias = (curr - ma20) / ma20
                est_ratio = 165.0 * (1 + bias * 1.4)
                result["margin_maintenance_ratio"] = round(max(115.0, min(210.0, est_ratio)), 1)
    except Exception as e:
        print(f"[WARN] Margin ratio estimate failed: {e}")

    return result


def compute_market_risk_score(indices, macro_chips):
    """③ 計算大盤風險分數 (0=極度安全, 100=極度恐慌過熱)"""
    score = 50
    taiex_pct = indices["taiex"]["pct"] if indices["taiex"].get("available") else 0.0
    maint_ratio = macro_chips.get("margin_maintenance_ratio")
    inst_total = macro_chips["institutional_net_billion"]["total"]

    if taiex_pct <= -3.0:
        score += 22
    elif taiex_pct <= -1.5:
        score += 12
    elif taiex_pct >= 1.5:
        score -= 8

    if maint_ratio is not None:
        if maint_ratio < 135:
            score += 25
        elif maint_ratio < 145:
            score += 15
        elif maint_ratio > 170:
            score -= 10

    if inst_total < -300:
        score += 12
    elif inst_total > 150:
        score -= 12

    score = max(0, min(100, int(round(score))))
    if score <= 30:
        level, tip = "低風險多頭", "均線與籌碼相對穩健，可順勢追蹤主流突破股"
    elif score <= 55:
        level, tip = "中性震盪", "多空拉鋸，建議優先挑選低乖離起漲標的"
    elif score <= 75:
        level, tip = "警戒偏空", "波動升溫，嚴控持股水位並避開高乖離追高股"
    else:
        level, tip = "高風險恐慌", "市場賣壓偏重，避免槓桿抄底、保留現金緩衝"

    return {"score": score, "level": level, "tip": tip}


def fetch_stock_watchlist_data(symbols, existing_names):
    """④ 抓取個股清單：基本面 (PE/PB/殖利率) + 籌碼 (T86) + 30日技術線型"""
    pe_map = {}
    bwibbu = safe_get_json("https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_d")
    if isinstance(bwibbu, list):
        for r in bwibbu:
            code = str(r.get("Code", "")).strip()
            if not code:
                continue
            pe_map[code] = {
                "name": str(r.get("Name", "")).strip(),
                "pe": str(r.get("PEratio") or "-").strip(),
                "pb": str(r.get("PBratio") or "-").strip(),
                "yield": str(r.get("DividendYield") or "-").strip(),
            }

    chip_map = {}
    for d_str in candidate_dates(max_days_back=6):
        t86 = safe_get_json(
            f"https://www.twse.com.tw/rwd/zh/fund/T86?response=json&date={d_str}&selectType=ALLBUT0999"
        )
        if t86 and t86.get("stat") == "OK" and t86.get("data"):
            for r in t86.get("data", []):
                if len(r) < 19:
                    continue
                code = str(r[0]).strip()
                chip_map[code] = {
                    "foreign": safe_int(r[4]) // 1000,
                    "trust": safe_int(r[10]) // 1000,
                    "dealer": safe_int(r[11]) // 1000,
                    "total": safe_int(r[18]) // 1000,
                }
            break

    stocks = {}
    for code in sorted(set(symbols)):
        try:
            hist = yf.Ticker(f"{code}.TW").history(period="3mo")
            if hist.empty:
                hist = yf.Ticker(f"{code}.TWO").history(period="3mo")
            if hist.empty:
                continue

            closes = [round(float(x), 2) for x in hist["Close"].tail(30)]
            dates = [d.strftime("%m-%d") for d in hist.index[-30:]]
            curr = closes[-1]
            prev = closes[-2] if len(closes) >= 2 else curr
            ma_window = hist["Close"].tail(20)
            ma20 = round(float(ma_window.mean()), 2) if len(ma_window) > 0 else curr
            bias20 = round(((curr - ma20) / ma20) * 100, 2) if ma20 else 0.0

            fund_info = pe_map.get(code, {"name": "", "pe": "-", "pb": "-", "yield": "-"})
            stock_name = existing_names.get(code) or fund_info.get("name") or code

            stocks[code] = {
                "code": code,
                "name": stock_name,
                "price": curr,
                "change": round(curr - prev, 2),
                "pct": round(((curr - prev) / prev) * 100, 2) if prev else 0.0,
                "fundamentals": {
                    "pe": fund_info["pe"],
                    "pb": fund_info["pb"],
                    "yield": fund_info["yield"],
                },
                "chips": chip_map.get(code, {"foreign": 0, "trust": 0, "dealer": 0, "total": 0}),
                "technicals": {
                    "ma20": ma20,
                    "bias20": bias20,
                    "dates": dates,
                    "closes": closes,
                },
            }
        except Exception as e:
            print(f"[WARN] Stock {code} failed: {e}")

    return stocks


def fetch_etf_metrics(etf_codes):
    """⑤ ETF 市價、配息參考與主要成分股結構（淨值需另接投信 PCF 端點，未取得時不捏造折溢價）"""
    etf_profiles = {
        "0050": {
            "name": "元大台灣50",
            "freq": "半年配",
            "last_div": 1.00,
            "est_yield": "約 2%–3%",
            "holdings": [
                {"name": "台積電 (2330)", "weight": 54.8},
                {"name": "鴻海 (2317)", "weight": 5.1},
                {"name": "聯發科 (2454)", "weight": 4.4},
                {"name": "台達電 (2308)", "weight": 2.3},
                {"name": "廣達 (2382)", "weight": 2.0},
            ],
        },
        "00881": {
            "name": "國泰台灣5G+",
            "freq": "半年配",
            "last_div": 1.00,
            "est_yield": "約 6%–7%",
            "holdings": [
                {"name": "台積電 (2330)", "weight": 31.2},
                {"name": "鴻海 (2317)", "weight": 12.5},
                {"name": "聯發科 (2454)", "weight": 10.8},
                {"name": "台達電 (2308)", "weight": 5.9},
                {"name": "聯電 (2303)", "weight": 4.2},
            ],
        },
        "0056": {
            "name": "元大高股息",
            "freq": "季配",
            "last_div": 1.07,
            "est_yield": "約 9%–10%",
            "holdings": [
                {"name": "長榮 (2603)", "weight": 4.8},
                {"name": "聯詠 (3034)", "weight": 4.5},
                {"name": "瑞昱 (2379)", "weight": 4.3},
                {"name": "聯發科 (2454)", "weight": 4.1},
                {"name": "華碩 (2357)", "weight": 3.9},
            ],
        },
        "00878": {
            "name": "國泰永續高股息",
            "freq": "季配",
            "last_div": 0.55,
            "est_yield": "約 8%–9%",
            "holdings": [
                {"name": "聯詠 (3034)", "weight": 5.2},
                {"name": "聯電 (2303)", "weight": 4.9},
                {"name": "可成 (2474)", "weight": 4.6},
                {"name": "世界 (5347)", "weight": 4.3},
                {"name": "光寶科 (2301)", "weight": 4.1},
            ],
        },
        "00919": {
            "name": "群益台灣精選高息",
            "freq": "季配",
            "last_div": 0.72,
            "est_yield": "約 9%–11%",
            "holdings": [
                {"name": "長榮 (2603)", "weight": 9.8},
                {"name": "聯詠 (3034)", "weight": 8.4},
                {"name": "瑞昱 (2379)", "weight": 7.6},
                {"name": "中信金 (2891)", "weight": 7.2},
                {"name": "聯電 (2303)", "weight": 6.9},
            ],
        },
        "00631L": {
            "name": "元大台灣50正2",
            "freq": "不配息",
            "last_div": 0.0,
            "est_yield": "0.0%",
            "holdings": [
                {"name": "台指期貨多單曝險", "weight": 198.5},
                {"name": "短期票券與保證金", "weight": 100.0},
            ],
        },
    }

    etfs = {}
    for code in etf_codes:
        try:
            hist = yf.Ticker(f"{code}.TW").history(period="5d")
            if hist.empty:
                continue
            mkt_price = round(float(hist["Close"].iloc[-1]), 2)
            profile = etf_profiles.get(
                code, {"name": code, "freq": "-", "last_div": 0, "est_yield": "-", "holdings": []}
            )
            etfs[code] = {
                "code": code,
                "name": profile["name"],
                "market_price": mkt_price,
                "nav": None,
                "nav_available": False,
                "premium_pct": None,
                "profile_note": "配息與成分股權重為靜態參考值，請以投信官網公告為準",
                "dividend": {
                    "freq": profile["freq"],
                    "last_amount": profile["last_div"],
                    "est_yield": profile["est_yield"],
                },
                "holdings": profile["holdings"],
            }
        except Exception as e:
            print(f"[WARN] ETF {code} failed: {e}")

    return etfs


def main():
    os.makedirs("data", exist_ok=True)
    extra_codes, existing_names = collect_existing_ranking_codes()
    all_target_stocks = list(set(DEFAULT_STOCKS) | extra_codes)

    indices = fetch_indices_and_night_session()
    macro_chips = fetch_margin_and_institutional()
    risk_gauge = compute_market_risk_score(indices, macro_chips)
    stocks = fetch_stock_watchlist_data(all_target_stocks, existing_names)
    etfs = fetch_etf_metrics(DEFAULT_ETFS)

    payload = {
        "version": "V2.0",
        "updated_at": NOW_TW.strftime("%Y-%m-%d %H:%M CST"),
        "data_date": macro_chips.get("data_date", ""),
        "indices": indices,
        "macro_chips": macro_chips,
        "risk_gauge": risk_gauge,
        "stocks": stocks,
        "etfs": etfs,
    }

    with open("data/market_v2.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"[OK] Generated data/market_v2.json ({len(stocks)} stocks, {len(etfs)} ETFs) at {payload['updated_at']}")


if __name__ == "__main__":
    main()
