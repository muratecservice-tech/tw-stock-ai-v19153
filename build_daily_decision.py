#!/usr/bin/env python3
"""
build_daily_decision.py
整合 daily_stock_analysis 決策儀表盤邏輯至 tw-stock-ai-v19153
- 讀取現有 data/ranking.json、data/latest.json、data/market_assessment.json
- 套用規則：排除 ETN/DR、標記漲停、追高過熱扣分警示
- 產出 data/daily_signals.json 供前端「決策儀表盤」分頁使用
- 若有設定 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 或 DISCORD_WEBHOOK_URL，自動推播每日摘要
"""
import json
import os
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

DATA_DIR = Path("data")
CORE_WATCHLIST = [
    ("2330", "台積電"),
    ("2383", "台光電"),
    ("3017", "奇鋐"),
    ("2308", "台達電"),
    ("4979", "華星光"),
    ("5475", "德宏"),
    ("2344", "華邦電"),
    ("2337", "旺宏"),
    ("8299", "群聯"),
    ("00881", "國泰台灣5G+"),
]

def load_json(path: Path, default):
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default
    return default

def is_excluded(code: str, name: str) -> bool:
    u_name = (name or "").upper()
    if "ETN" in u_name or u_name.endswith("-DR") or "DR" in u_name and len(code) == 6:
        return True
    if code.startswith("020"):  # ETN code prefix
        return True
    return False

def build_card(item: dict, is_watchlist: bool = False) -> dict:
    code = str(item.get("stock_id") or item.get("code") or "").strip()
    name = str(item.get("stock_name") or item.get("name") or code).strip()
    close = float(item.get("close") or 0)
    chg = float(item.get("change_pct") or 0)
    short_score = float(item.get("short_score") or 50)
    swing_score = float(item.get("swing_score") or 50)
    bias20 = float(item.get("bias20") or 0)
    rsi = float(item.get("RSI") or 50)
    ma20 = float(item.get("MA20") or close)
    support = float(item.get("support20") or round(close * 0.95, 2))
    resistance = float(item.get("resistance20") or round(close * 1.08, 2))
    atr = float(item.get("ATR14") or round(close * 0.03, 2))
    hot_flags = item.get("hot_flags") or []
    breakout = item.get("breakout") or ""

    # 計算綜合決策評分 (含追高扣分)
    base_score = round(short_score * 0.55 + swing_score * 0.45)
    penalty = 0
    warnings = list(hot_flags)
    is_limit_up = chg >= 9.5
    if is_limit_up:
        penalty += 15
        warnings.append("當日漲停不追價")
    if bias20 >= 12:
        penalty += 10
        warnings.append(f"乖離過大({bias20:.1f}%)")
    elif bias20 >= 8:
        penalty += 5

    final_score = max(10, min(99, base_score - penalty))

    # 燈號與操作建議
    if is_limit_up or final_score < 45:
        signal = "觀望" if not is_limit_up else "不追高"
        light = "red" if final_score < 40 else "yellow"
    elif final_score >= 70 and bias20 < 10:
        signal = "買入"
        light = "green"
    elif final_score >= 55:
        signal = "偏多觀察"
        light = "green" if bias20 < 8 else "yellow"
    else:
        signal = "觀望"
        light = "yellow"

    # 盤勢狀態
    if bias20 >= 12 or rsi >= 75:
        regime = "高檔過熱"
    elif close > ma20 and chg >= 0:
        regime = "多頭排列"
    elif close >= ma20 * 0.97:
        regime = "震盪"
    else:
        regime = "弱勢整理"

    buy_low = round(max(support, ma20 * 0.99), 2) if close > 0 else 0
    buy_high = round(close * 1.01, 2) if close > 0 else 0
    stop_loss = round(max(0.01, min(support * 0.98, close - 1.5 * atr)), 2) if close > 0 else 0
    target = round(max(resistance, close + 2.0 * atr), 2) if close > 0 else 0

    summary_parts = []
    if breakout:
        summary_parts.append(breakout)
    if warnings:
        summary_parts.append("注意：" + "、".join(warnings))
    if not summary_parts:
        summary_parts.append(f"收盤 {close:.2f}，20日線 {ma20:.2f}，RSI {rsi:.1f}，建議以區間紀律操作。")

    return {
        "code": code,
        "name": name,
        "close": round(close, 2),
        "change_pct": round(chg, 2),
        "score": final_score,
        "short_score": round(short_score),
        "swing_score": round(swing_score),
        "signal": signal,
        "light": light,
        "regime": regime,
        "is_watchlist": is_watchlist,
        "is_limit_up": is_limit_up,
        "bias20": round(bias20, 2),
        "rsi": round(rsi, 1),
        "buy_zone": f"{buy_low} ~ {buy_high}",
        "stop_loss": stop_loss,
        "target_price": target,
        "warnings": warnings,
        "summary": "；".join(summary_parts),
    }

def push_notifications(payload: dict):
    date_str = payload.get("trade_date", "")
    lines = [f"📊 每日股票分析｜決策儀表盤 ({date_str})"]
    for s in payload.get("signals", [])[:8]:
        icon = "🟢" if s["light"] == "green" else ("🟡" if s["light"] == "yellow" else "🔴")
        lines.append(f"{icon} {s['code']} {s['name']}｜{s['signal']}｜評分 {s['score']}｜{s['regime']} ({s['change_pct']:+.2f}%)")
    msg = "\n".join(lines)

    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if tg_token and tg_chat:
        try:
            url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
            data = json.dumps({"chat_id": tg_chat, "text": msg}).encode("utf-8")
            req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=15)
            print("Telegram push sent.")
        except Exception as e:
            print(f"Telegram push failed: {e}")

    dc_url = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
    if dc_url:
        try:
            data = json.dumps({"content": msg}).encode("utf-8")
            req = urllib.request.Request(dc_url, data=data, headers={"Content-Type": "application/json", "User-Agent": "TW-Stock-AI"})
            urllib.request.urlopen(req, timeout=15)
            print("Discord push sent.")
        except Exception as e:
            print(f"Discord push failed: {e}")

def main():
    ranking = load_json(DATA_DIR / "ranking.json", {})
    latest = load_json(DATA_DIR / "latest.json", {})
    status = load_json(DATA_DIR / "status.json", {})
    assessment = load_json(DATA_DIR / "market_assessment.json", {})

    trade_date = ranking.get("trade_date") or status.get("trade_date") or datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")

    # 建立 latest 索引
    latest_map = {}
    stocks_src = latest.get("stocks") if isinstance(latest, dict) else latest
    if isinstance(stocks_src, list):
        for s in stocks_src:
            cid = str(s.get("stock_id") or s.get("code") or "").strip()
            if cid:
                latest_map[cid] = s
    elif isinstance(stocks_src, dict):
        latest_map = stocks_src

    # 建立 ranking 索引
    rank_map = {}
    for key in ("top10", "breakout_top10", "strong_top10", "precision_top10"):
        for s in ranking.get(key) or []:
            cid = str(s.get("stock_id") or "").strip()
            if cid and cid not in rank_map:
                rank_map[cid] = s

    signals = []
    seen = set()

    # 1. 核心自選股
    for code, default_name in CORE_WATCHLIST:
        if code in seen:
            continue
        seen.add(code)
        if code in rank_map:
            signals.append(build_card(rank_map[code], is_watchlist=True))
        elif code in latest_map:
            raw = dict(latest_map[code])
            raw.setdefault("stock_id", code)
            raw.setdefault("stock_name", default_name)
            signals.append(build_card(raw, is_watchlist=True))

    # 2. 全市場 TOP 10 (排除 ETN/DR)
    for s in ranking.get("top10") or []:
        cid = str(s.get("stock_id") or "").strip()
        cname = str(s.get("stock_name") or "")
        if not cid or cid in seen or is_excluded(cid, cname):
            continue
        seen.add(cid)
        signals.append(build_card(s, is_watchlist=False))

    payload = {
        "version": "DSA-Integrated-1.0",
        "trade_date": trade_date,
        "updated_at": datetime.now(timezone(timedelta(hours=8))).isoformat(),
        "market_regime": assessment.get("market_regime") or "震盪",
        "count": len(signals),
        "signals": signals,
    }

    out_path = DATA_DIR / "daily_signals.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generated {out_path} with {len(signals)} decision cards (trade_date={trade_date})")
    push_notifications(payload)

if __name__ == "__main__":
    main()
