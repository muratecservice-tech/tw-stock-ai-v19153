import glob
import html
import json
import os
import re
import smtplib
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
import requests
import yfinance as yf

TW_TZ = timezone(timedelta(hours=8))
NOW_TW = datetime.now(TW_TZ)

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; TWStockDSA/2.1)"}
OUTPUT_PATH = "data/daily_signals.json"
SKIP_SCAN_JSONS = {"market_v2.json", "news_alerts.json", "news_state.json", "daily_signals.json"}

# 核心決策監控標的（會自動合併 data/ 既有榜單股票，並自動過濾 ETN / DR）
DEFAULT_DSA_STOCKS = [
    "2330", "2308", "2383", "3017", "2454", "2317", "2382",
    "2337", "2344", "8299", "4979", "5475", "00881",
    "3703", "2548", "5388", "2504", "1229",
]

# 自行排除不納入評分的標的代號（可依個人偏好增減）
EXCLUDED_CODES = set(
    c.strip().upper()
    for c in os.getenv("DSA_EXCLUDED_CODES", "").split(",")
    if c.strip()
)

# 預設知名標的中文名備援（若 TWSE OpenAPI 未涵蓋上櫃或 ETF 時使用）
FALLBACK_NAMES = {
    "2330": "台積電", "2308": "台達電", "2383": "台光電", "3017": "奇鋐",
    "2454": "聯發科", "2317": "鴻海", "2382": "廣達", "2337": "旺宏",
    "2344": "華邦電", "8299": "群聯", "4979": "華星光", "5475": "德宏",
    "00881": "國泰台灣5G+", "3703": "欣陸", "2548": "華固",
    "5388": "中磊", "2504": "國產", "1229": "聯華",
}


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


def safe_get_json(url, timeout=15):
    try:
        res = requests.get(url, headers=HEADERS, timeout=timeout)
        res.raise_for_status()
        return res.json()
    except Exception as e:
        print(f"[WARN] Fetch failed for {url}: {e}")
        return None


def candidate_dates(max_days_back=6):
    dates = []
    d = NOW_TW
    checked = 0
    while len(dates) < max_days_back and checked < 14:
        if d.weekday() < 5:
            dates.append(d.strftime("%Y%m%d"))
        d -= timedelta(days=1)
        checked += 1
    return dates


def check_exclusion(code: str, name: str = ""):
    """依規則排除 ETN、DR、權證或自訂黑名單"""
    c = str(code or "").strip().upper()
    n = str(name or "").strip().upper()
    if c in EXCLUDED_CODES:
        return "自訂排除清單"
    if c.startswith("02") and len(c) >= 5:
        return "排除 ETN"
    if c.startswith("91") and len(c) == 4:
        return "排除 DR"
    if "ETN" in n:
        return "排除 ETN"
    if n.endswith("-DR") or n.endswith("DR"):
        return "排除 DR"
    return ""


def collect_ranking_codes():
    extra = set()
    names = dict(FALLBACK_NAMES)
    for path in glob.glob("data/*.json"):
        if os.path.basename(path) in SKIP_SCAN_JSONS:
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            items = []
            if isinstance(raw, list):
                items = raw
            elif isinstance(raw, dict):
                for v in raw.values():
                    if isinstance(v, list):
                        items.extend(v)
            for it in items:
                if isinstance(it, dict):
                    code = str(it.get("code") or it.get("symbol") or it.get("stock_id") or "").strip().upper()
                    name = str(it.get("name") or it.get("stock_name") or "").strip()
                    if re.match(r"^\d{4,6}[A-Z]?$", code):
                        extra.add(code)
                        if name:
                            names[code] = name
        except Exception:
            continue
    return extra, names


def fetch_twse_reference():
    """抓取 TWSE 基本面名稱對照與最新三大法人買賣超（張）"""
    name_map = {}
    pe_map = {}
    bwibbu = safe_get_json("https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_d")
    if isinstance(bwibbu, list):
        for r in bwibbu:
            code = str(r.get("Code", "")).strip().upper()
            if not code:
                continue
            name_map[code] = str(r.get("Name", "")).strip()
            pe_map[code] = {
                "pe": str(r.get("PEratio") or "-").strip(),
                "pb": str(r.get("PBratio") or "-").strip(),
                "yield": str(r.get("DividendYield") or "-").strip(),
            }

    chip_map = {}
    chip_date = ""
    for d_str in candidate_dates(max_days_back=6):
        t86 = safe_get_json(
            f"https://www.twse.com.tw/rwd/zh/fund/T86?response=json&date={d_str}&selectType=ALLBUT0999"
        )
        if t86 and t86.get("stat") == "OK" and t86.get("data"):
            chip_date = f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:]}"
            for r in t86.get("data", []):
                if len(r) < 19:
                    continue
                code = str(r[0]).strip().upper()
                chip_map[code] = {
                    "foreign": safe_int(r[4]) // 1000,
                    "trust": safe_int(r[10]) // 1000,
                    "dealer": safe_int(r[11]) // 1000,
                    "total": safe_int(r[18]) // 1000,
                }
            break

    return name_map, pe_map, chip_map, chip_date


def evaluate_signal(code: str, name: str, closes: list, volumes: list, chips: dict, trade_date: str):
    """
    核心紅黃綠燈評分模型（參考 daily_stock_analysis 嚴禁追高紀律 + 台股量價籌碼）：
    - 綠燈 (>=70)：多頭排列且低乖離、未漲停過熱、量能／籌碼配合
    - 黃燈 (45-69)：趨勢偏多但乖離過大／漲停不追，或均線震盪待回檔
    - 紅燈 (<45)：空頭排列或跌破季月線、賣壓沉重
    """
    close = round(float(closes[-1]), 2)
    prev = round(float(closes[-2]), 2) if len(closes) >= 2 else close
    pct = round(((close - prev) / prev) * 100, 2) if prev > 0 else 0.0

    def ma(arr, n):
        sub = arr[-n:] if len(arr) >= n else arr
        return round(sum(sub) / len(sub), 2) if sub else close

    ma5 = ma(closes, 5)
    ma10 = ma(closes, 10)
    ma20 = ma(closes, 20)
    ma60 = ma(closes, 60)

    bias5 = round(((close - ma5) / ma5) * 100, 2) if ma5 > 0 else 0.0
    bias20 = round(((close - ma20) / ma20) * 100, 2) if ma20 > 0 else 0.0

    vol_today = float(volumes[-1]) if volumes else 0.0
    vol_5 = (sum(volumes[-6:-1]) / len(volumes[-6:-1])) if len(volumes) >= 6 else (sum(volumes) / max(len(volumes), 1))
    vol_ratio = round(vol_today / vol_5, 2) if vol_5 > 0 else 1.0

    score = 50
    reasons = []
    warnings = []

    # 1. 均線結構 (趨勢)
    bull_aligned = (ma5 > ma10 > ma20) and (close >= ma5)
    above_ma20 = close >= ma20
    bear_aligned = (close < ma20) and (ma5 < ma20)

    if bull_aligned:
        score += 22
        reasons.append("MA5>MA10>MA20 多頭排列")
    elif above_ma20:
        score += 10
        reasons.append("股價站穩月線 (MA20)")
    elif bear_aligned:
        score -= 20
        warnings.append("跌破月線且均線偏空")
    else:
        score -= 8
        warnings.append("短線跌破 MA20 轉弱")

    if len(closes) >= 60:
        if close >= ma60:
            score += 6
        else:
            score -= 6
            warnings.append("位於季線 (MA60) 下方")

    # 2. 乖離率防追高紀律（核心）
    if -2.0 <= bias5 <= 3.5 and above_ma20:
        score += 10
        reasons.append(f"5日乖離 {bias5:+.1f}% 屬安全布局區")
    elif bias5 > 6.5 or bias20 > 14.0:
        score -= 20
        warnings.append(f"乖離過高 (BIAS5 {bias5:+.1f}%／BIAS20 {bias20:+.1f}%)，嚴禁追高")
    elif bias5 > 4.5 or bias20 > 9.5:
        score -= 10
        warnings.append(f"短線偏熱 (BIAS5 {bias5:+.1f}%)，建議等回檔")

    # 3. 漲停不追高控管
    is_limit_up = pct >= 9.5
    if is_limit_up:
        score -= 14
        warnings.append("當日漲停鎖死，不建議隔日開盤盲目追高")

    # 4. 量價結構
    if pct > 0 and 1.1 <= vol_ratio <= 2.8:
        score += 6
        reasons.append(f"量能溫和放大 ({vol_ratio:.2f}x)")
    elif pct < -2.0 and vol_ratio >= 1.6:
        score -= 10
        warnings.append(f"帶量下殺 ({vol_ratio:.2f}x)，留意賣壓")

    # 5. 三大法人籌碼
    inst_total = int((chips or {}).get("total", 0))
    if inst_total >= 500:
        score += 10
        reasons.append(f"三大法人買超 +{inst_total:,} 張")
    elif inst_total > 0:
        score += 4
        reasons.append(f"三大法人偏多 (+{inst_total:,} 張)")
    elif inst_total <= -1000:
        score -= 10
        warnings.append(f"三大法人賣超 {inst_total:,} 張")
    elif inst_total < 0:
        score -= 4

    score = max(0, min(100, int(round(score))))

    # 燈號強制保護：若乖離過熱或漲停，不得亮綠燈（最高黃燈）
    if score >= 70 and not is_limit_up and bias5 <= 5.0 and bias20 <= 12.0:
        light = "green"
        light_label = "綠燈・偏多可留意"
        action = "分批布局／沿 MA5–MA10 觀察"
    elif score >= 45:
        light = "yellow"
        light_label = "黃燈・觀望等回檔"
        action = "嚴禁追高，等待回測支撐" if (bias5 > 4.5 or is_limit_up) else "震盪整理，維持觀察"
    else:
        light = "red"
        light_label = "紅燈・警戒避開"
        action = "保守觀望／嚴守停損紀律"

    # 參考狙擊點位（僅作技術紀律參考，非買賣保證）
    ideal_buy = round(min(close, max(ma10, ma5 * 0.99)), 2)
    secondary_buy = round(min(ideal_buy, ma20), 2)
    stop_loss = round(min(secondary_buy * 0.96, close * 0.94), 2)
    target_price = round(max(close * 1.10, max(closes[-20:]) * 1.03), 2)

    rule_parts = reasons[:2] + warnings[:2]
    rule_comment = "；".join(rule_parts) if rule_parts else "均線與量價中性震盪，持續觀察。"

    return {
        "code": code,
        "name": name,
        "trade_date": trade_date,
        "close": close,
        "pct": pct,
        "score": score,
        "light": light,
        "light_label": light_label,
        "action": action,
        "ma5": ma5,
        "ma10": ma10,
        "ma20": ma20,
        "ma60": ma60,
        "bias5": bias5,
        "bias20": bias20,
        "vol_ratio": vol_ratio,
        "chips": chips or {"foreign": 0, "trust": 0, "dealer": 0, "total": 0},
        "levels": {
            "ideal_buy": ideal_buy,
            "secondary_buy": secondary_buy,
            "stop_loss": stop_loss,
            "target_price": target_price,
        },
        "warnings": warnings,
        "reasons": reasons,
        "comment": rule_comment,
        "ai_comment": "",
    }


def optional_gemini_comment(sig: dict) -> str:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "").strip()
    if not api_key or not model:
        return ""

    prompt = (
        "你是嚴守防追高紀律的台股量化決策助理。請依據以下收盤數據，寫出一段 35 字以內的繁體中文操作觀察結論（不喊盤、不保證獲利）：\n"
        f"標的：{sig['code']} {sig['name']}｜收盤 {sig['close']} ({sig['pct']:+.2f}%)｜燈號：{sig['light_label']} ({sig['score']}分)\n"
        f"均線：MA5={sig['ma5']} / MA10={sig['ma10']} / MA20={sig['ma20']}｜BIAS5={sig['bias5']}% / BIAS20={sig['bias20']}%｜量比={sig['vol_ratio']}x\n"
        f"三大法人合計：{sig['chips']['total']}張｜系統警示：{'、'.join(sig['warnings']) or '無'}\n"
        "請直接回傳一句簡潔結論，不要加引號或條列符號。"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    try:
        res = requests.post(
            url,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 120},
            },
            timeout=15,
        )
        res.raise_for_status()
        candidates = res.json().get("candidates") or []
        text = candidates[0]["content"]["parts"][0]["text"].strip()
        return re.sub(r"\s+", " ", text)[:90]
    except Exception as e:
        print(f"[WARN] Gemini comment skipped for {sig['code']}: {e}")
        return ""


def format_push_digest(payload: dict):
    s = payload["summary"]
    tdate = payload.get("trade_date") or NOW_TW.strftime("%Y-%m-%d")
    tg_lines = [
        f"<b>台股每日決策儀表盤</b>（{html.escape(tdate)}）",
        f"🟢 綠燈 {s['green']} 檔 ｜ 🟡 黃燈 {s['yellow']} 檔 ｜ 🔴 紅燈 {s['red']} 檔",
    ]
    dc_lines = [
        f"**台股每日決策儀表盤**（{tdate}）",
        f"🟢 綠燈 {s['green']} 檔 ｜ 🟡 黃燈 {s['yellow']} 檔 ｜ 🔴 紅燈 {s['red']} 檔",
    ]

    top_items = payload.get("signals", [])[:8]
    emoji_map = {"green": "🟢", "yellow": "🟡", "red": "🔴"}
    for it in top_items:
        em = emoji_map.get(it["light"], "⚪")
        lv = it["levels"]
        note = it.get("ai_comment") or it.get("comment") or ""
        tg_lines.append(
            f"\n{em} <b>{html.escape(it['code'])} {html.escape(it['name'])}</b>（{it['score']}分）"
            f" {it['close']} ({it['pct']:+.2f}%)\n"
            f"  買點參考 {lv['ideal_buy']}／支撐 {lv['secondary_buy']}｜停損 {lv['stop_loss']}｜目標 {lv['target_price']}\n"
            f"  <i>{html.escape(note)}</i>"
        )
        dc_lines.append(
            f"\n{em} **{it['code']} {it['name']}**（{it['score']}分） {it['close']} ({it['pct']:+.2f}%)\n"
            f"  買點 {lv['ideal_buy']}／支撐 {lv['secondary_buy']}｜停損 {lv['stop_loss']}｜目標 {lv['target_price']}\n"
            f"  {note}"
        )

    return "\n".join(tg_lines), "\n".join(dc_lines)


def send_telegram(text_html: str) -> bool:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False
    try:
        res = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text_html[:4000], "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=15,
        )
        res.raise_for_status()
        print("[OK] Telegram DSA digest sent.")
        return True
    except Exception as e:
        print(f"[ERROR] Telegram send failed: {e}")
        return False


def send_discord(text_plain: str) -> bool:
    webhook = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook:
        return False
    try:
        res = requests.post(webhook, json={"content": text_plain[:1950]}, timeout=15)
        res.raise_for_status()
        print("[OK] Discord DSA digest sent.")
        return True
    except Exception as e:
        print(f"[ERROR] Discord send failed: {e}")
        return False


def send_email_smtp(subject: str, body_text: str) -> bool:
    host = os.getenv("SMTP_HOST", "").strip()
    user = os.getenv("SMTP_USER", "").strip()
    pwd = os.getenv("SMTP_PASS", "").strip()
    to_addr = os.getenv("ALERT_EMAIL_TO", "").strip()
    port = int(os.getenv("SMTP_PORT", "465") or "465")
    if not (host and user and pwd and to_addr):
        return False
    try:
        msg = MIMEText(body_text, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = user
        msg["To"] = to_addr
        with smtplib.SMTP_SSL(host, port, timeout=20) as server:
            server.login(user, pwd)
            server.sendmail(user, [a.strip() for a in to_addr.split(",") if a.strip()], msg.as_string())
        print("[OK] Email DSA digest sent.")
        return True
    except Exception as e:
        print(f"[ERROR] Email send failed: {e}")
        return False


def main():
    test_notify = os.getenv("TEST_NOTIFY", "false").lower() == "true"
    send_push = os.getenv("SEND_PUSH", "true").lower() == "true"

    if test_notify:
        ts = NOW_TW.strftime("%Y-%m-%d %H:%M CST")
        msg_tg = f"<b>台股決策儀表盤推播測試成功</b>\n時間：{ts}\n盤後紅黃綠燈決策摘要通道已連通。"
        msg_dc = f"**台股決策儀表盤推播測試成功**\n時間：{ts}\n盤後紅黃綠燈決策摘要通道已連通。"
        ok = False
        ok = send_telegram(msg_tg) or ok
        ok = send_discord(msg_dc) or ok
        ok = send_email_smtp("台股決策儀表盤測試通知", msg_dc) or ok
        if not ok:
            print("[WARN] No push channel succeeded or no secrets configured.")
        return

    extra_codes, rank_names = collect_ranking_codes()
    twse_names, _pe_map, chip_map, chip_date = fetch_twse_reference()
    all_codes = sorted(set(DEFAULT_DSA_STOCKS) | extra_codes)

    signals = []
    excluded = []
    latest_trade_date = chip_date

    for code in all_codes:
        name = twse_names.get(code) or rank_names.get(code) or code
        excl_reason = check_exclusion(code, name)
        if excl_reason:
            excluded.append({"code": code, "name": name, "reason": excl_reason})
            continue

        try:
            hist = yf.Ticker(f"{code}.TW").history(period="4mo")
            if hist.empty:
                hist = yf.Ticker(f"{code}.TWO").history(period="4mo")
            if hist.empty or len(hist) < 20:
                continue

            closes = [float(x) for x in hist["Close"].dropna().tolist()]
            volumes = [float(x) for x in hist["Volume"].fillna(0).tolist()]
            if len(closes) < 20:
                continue

            t_date = hist.index[-1].strftime("%Y-%m-%d")
            if t_date > latest_trade_date:
                latest_trade_date = t_date

            sig = evaluate_signal(code, name, closes, volumes, chip_map.get(code), t_date)
            signals.append(sig)
        except Exception as e:
            print(f"[WARN] Evaluate {code} failed: {e}")

    # 排序：綠燈優先、再依分數高到低
    light_order = {"green": 0, "yellow": 1, "red": 2}
    signals.sort(key=lambda x: (light_order.get(x["light"], 9), -x["score"], x["code"]))

    # 選填：僅針對前 10 檔呼叫 Gemini 產生簡短 AI 解讀，控管 API 額度
    for sig in signals[:10]:
        ai_text = optional_gemini_comment(sig)
        if ai_text:
            sig["ai_comment"] = ai_text

    green_cnt = sum(1 for x in signals if x["light"] == "green")
    yellow_cnt = sum(1 for x in signals if x["light"] == "yellow")
    red_cnt = sum(1 for x in signals if x["light"] == "red")

    payload = {
        "version": "DSA-2.1",
        "status": "ready",
        "updated_at": NOW_TW.strftime("%Y-%m-%d %H:%M CST"),
        "trade_date": latest_trade_date or NOW_TW.strftime("%Y-%m-%d"),
        "chip_date": chip_date,
        "summary": {
            "total": len(signals),
            "green": green_cnt,
            "yellow": yellow_cnt,
            "red": red_cnt,
            "excluded": len(excluded),
        },
        "signals": signals,
        "excluded": excluded,
    }

    os.makedirs(os.path.dirname(OUTPUT_PATH) or ".", exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(
        f"[OK] Generated {OUTPUT_PATH}: {len(signals)} signals "
        f"(G:{green_cnt} Y:{yellow_cnt} R:{red_cnt}, excluded:{len(excluded)})"
    )

    if send_push and signals:
        tg_msg, dc_msg = format_push_digest(payload)
        send_telegram(tg_msg)
        send_discord(dc_msg)
        send_email_smtp(f"台股決策儀表盤 ({payload['trade_date']})", dc_msg)


if __name__ == "__main__":
    main()
