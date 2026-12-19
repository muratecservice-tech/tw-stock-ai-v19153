import hashlib
import html
import json
import os
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import requests

TW_TZ = timezone(timedelta(hours=8))
NOW_TW = datetime.now(TW_TZ)

STATE_PATH = "data/news_state.json"
ALERTS_PATH = "data/news_alerts.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; TWStockNewsSentinel/1.0)"
}

# ── 可自行增減的監控名單 ────────────────────────────────────────
WATCH_TARGETS = [
    {"label": "2330 台積電", "query": '台積電 OR "2330"', "match_terms": ["台積電", "2330", "TSMC"]},
    {"label": "2308 台達電", "query": '台達電 OR "2308"', "match_terms": ["台達電", "2308"]},
    {"label": "2454 聯發科", "query": '聯發科 OR "2454"', "match_terms": ["聯發科", "2454"]},
    {"label": "2317 鴻海",   "query": '鴻海 OR "2317"',   "match_terms": ["鴻海", "2317"]},
    {"label": "2382 廣達",   "query": '廣達 OR "2382"',   "match_terms": ["廣達", "2382"]},
    {"label": "3703 欣陸",   "query": '欣陸 OR "3703"',   "match_terms": ["欣陸", "3703"]},
    {"label": "2548 華固",   "query": '華固 OR "2548"',   "match_terms": ["華固", "2548"]},
    {"label": "5388 中磊",   "query": '中磊 OR "5388"',   "match_terms": ["中磊", "5388"]},
    {"label": "2504 國產",   "query": '國產實業 OR "2504"', "match_terms": ["國產", "2504"]},
    {"label": "1229 聯華",   "query": '聯華實業 OR "1229"', "match_terms": ["聯華", "1229"]},
    {
        "label": "總經／出口管制／關稅",
        "query": '(輝達 OR NVIDIA) (出口管制 OR 禁令 OR 關稅) OR (301關稅 OR "301調查") 台灣',
        "match_terms": ["輝達", "NVIDIA", "301", "關稅", "出口管制", "禁令", "制裁"],
    },
]

# 重大事件觸發分類（標題至少命中任一類才會出聲）
EVENT_RULES = {
    "財報/營收": ["財報", "法說", "營收", "EPS", "獲利", "虧損", "財測", "毛利率", "季報", "年報"],
    "關稅/監管": ["關稅", "301", "出口管制", "禁令", "制裁", "反壟斷", "調查", "裁罰", "貿易戰"],
    "重訊/異動": [
        "重訊", "停牌", "暫停交易", "處置", "注意股", "漲停", "跌停",
        "併購", "收購", "增資", "減資", "私募", "停工", "火災", "停電", "斷鏈", "違約",
    ],
    "評級/目標價": ["調降", "調升", "降評", "升評", "目標價", "評等"],
    "股利/資本": ["股利", "配息", "除權", "除息", "庫藏股", "發債", "ADR", "分拆"],
}

NOISE_KEYWORDS = ["怎麼買", "存股推薦", "必買清單", "懶人包", "開戶", "教學", "抽獎", "排行榜"]

MAX_AGE_HOURS = int(os.getenv("MAX_AGE_HOURS", "6"))
MAX_ALERTS_PER_RUN = 6
TITLE_SIMILARITY_THRESHOLD = 0.62
RETENTION_DAYS = 7


def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[WARN] Failed to read {path}: {e}")
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def clean_headline(raw_title: str, source_name: str = "") -> str:
    t = html.unescape(raw_title or "").strip()
    if source_name and t.endswith(f" - {source_name}"):
        t = t[: -(len(source_name) + 3)].strip()
    else:
        t = re.sub(r"\s+-\s+[^-]{1,25}$", "", t).strip()
    return t


def normalize_for_dedup(text: str) -> str:
    return re.sub(r"[\W_]+", "", (text or "").lower())


def title_hash(text: str) -> str:
    return hashlib.sha256(normalize_for_dedup(text).encode("utf-8")).hexdigest()[:16]


def title_similarity(a: str, b: str) -> float:
    na, nb = normalize_for_dedup(a), normalize_for_dedup(b)
    if not na or not nb:
        return 0.0
    if len(na) < 2 or len(nb) < 2:
        return 1.0 if na == nb else 0.0
    sa = {na[i:i + 2] for i in range(len(na) - 1)}
    sb = {nb[i:i + 2] for i in range(len(nb) - 1)}
    union = len(sa | sb)
    return len(sa & sb) / union if union else 0.0


def parse_pub_date(pub_str: str):
    if not pub_str:
        return None
    try:
        dt = parsedate_to_datetime(pub_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(TW_TZ)
    except Exception:
        return None


def fetch_rss_items(query: str):
    """抓不到就直接回傳空清單（安靜停手，不報假警報）"""
    encoded = urllib.parse.quote(f"{query} when:1d")
    url = f"https://news.google.com/rss/search?q={encoded}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    try:
        res = requests.get(url, headers=HEADERS, timeout=15)
        res.raise_for_status()
        root = ET.fromstring(res.content)
    except Exception as e:
        print(f"[WARN] RSS fetch/parse failed for '{query}': {e}")
        return []

    items = []
    for node in root.findall("./channel/item"):
        raw_title = node.findtext("title", "")
        link = node.findtext("link", "").strip()
        pub_str = node.findtext("pubDate", "").strip()
        guid = node.findtext("guid", "").strip()
        source_el = node.find("source")
        source_name = (source_el.text or "").strip() if source_el is not None else ""
        title = clean_headline(raw_title, source_name)
        pub_dt = parse_pub_date(pub_str)
        if not title or not link or not pub_dt:
            continue
        items.append({
            "title": title,
            "source": source_name or "新聞來源",
            "link": link,
            "guid": guid,
            "pub_dt": pub_dt,
        })
    return items


def classify_event(title: str, target: dict):
    t_low = title.lower()
    if not any(term.lower() in t_low for term in target["match_terms"]):
        return []
    if any(noise.lower() in t_low for noise in NOISE_KEYWORDS):
        return []
    matched_tags = []
    for category, kws in EVENT_RULES.items():
        if any(kw.lower() in t_low for kw in kws):
            matched_tags.append(category)
    return matched_tags


def optional_gemini_eval(item: dict):
    """選填：若同時設定 GEMINI_API_KEY 與 GEMINI_MODEL，進行重大性判讀與一句話摘要"""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "").strip()
    if not api_key or not model:
        return True, "", ""

    prompt = (
        "你是台股投資新聞過濾哨兵。請判斷下列新聞標題是否為會影響投資決策的重大事件"
        "（例如財報/法說/營收大幅超預期或不如預期、重大關稅/出口管制、重訊/停工、法人升降評、重大股利變動）。"
        "一般行情綜述或無實質新消息的重複報導請標記 is_major=false。\n"
        f"監控標的：{item['label']}\n"
        f"命中分類：{'、'.join(item['tags'])}\n"
        f"標題：{item['title']}\n"
        f"媒體：{item['source']}\n"
        '請僅輸出 JSON：{"is_major": true/false, "impact": "利多|利空|中性偏警戒|影響不明", "summary": "25字內繁體中文重點"}'
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    try:
        res = requests.post(
            url,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
            },
            timeout=15,
        )
        res.raise_for_status()
        candidates = res.json().get("candidates") or []
        text = candidates[0]["content"]["parts"][0]["text"].strip()
        text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
        parsed = json.loads(text)
        return bool(parsed.get("is_major", True)), str(parsed.get("impact", "")), str(parsed.get("summary", ""))
    except Exception as e:
        print(f"[WARN] Gemini eval skipped (fallback to rule-based): {e}")
        return True, "", ""


def send_telegram(text_html: str) -> bool:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        res = requests.post(
            url,
            json={
                "chat_id": chat_id,
                "text": text_html[:4000],
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=15,
        )
        res.raise_for_status()
        print("[OK] Telegram alert sent.")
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
        print("[OK] Discord alert sent.")
        return True
    except Exception as e:
        print(f"[ERROR] Discord send failed: {e}")
        return False


def format_messages(alerts: list):
    tg_lines = [f"<b>台股新聞哨兵通知</b>（{NOW_TW.strftime('%m/%d %H:%M')} CST）"]
    dc_lines = [f"**台股新聞哨兵通知**（{NOW_TW.strftime('%m/%d %H:%M')} CST）"]

    for a in alerts:
        time_str = a["pub_time"][5:16].replace("T", " ")
        tags_str = " / ".join(a["tags"])
        impact_badge = f"｜{a['impact']}" if a.get("impact") else ""
        safe_title = html.escape(a["title"])
        safe_label = html.escape(a["label"])
        safe_source = html.escape(a["source"])
        safe_link = html.escape(a["link"], quote=True)
        safe_tags = html.escape(tags_str)
        safe_impact = html.escape(impact_badge)

        tg_block = (
            f"\n• <b>[{safe_label}]</b> {safe_tags}{safe_impact}\n"
            f"  <a href=\"{safe_link}\">{safe_title}</a>\n"
            f"  <i>{safe_source} · {time_str}</i>"
        )
        dc_block = (
            f"\n• **[{a['label']}]** {tags_str}{impact_badge}\n"
            f"  {a['title']}（{a['source']} · {time_str}）\n"
            f"  <{a['link']}>"
        )
        if a.get("summary"):
            tg_block += f"\n  重點：{html.escape(a['summary'])}"
            dc_block += f"\n  重點：{a['summary']}"

        tg_lines.append(tg_block)
        dc_lines.append(dc_block)

    return "\n".join(tg_lines), "\n".join(dc_lines)


def prune_state(state: dict):
    cutoff = NOW_TW - timedelta(days=RETENTION_DAYS)
    seen = state.get("seen", {})
    kept_seen = {}
    for k, iso_ts in seen.items():
        try:
            dt = datetime.fromisoformat(iso_ts)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=TW_TZ)
            if dt >= cutoff:
                kept_seen[k] = iso_ts
        except Exception:
            continue

    recent_titles = []
    for entry in state.get("recent_titles", []):
        try:
            dt = datetime.fromisoformat(entry["ts"])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=TW_TZ)
            if dt >= cutoff:
                recent_titles.append(entry)
        except Exception:
            continue

    return {"seen": kept_seen, "recent_titles": recent_titles[-300:]}


def main():
    test_notify = os.getenv("TEST_NOTIFY", "false").lower() == "true"
    dry_run = os.getenv("DRY_RUN", "false").lower() == "true"
    has_tg = bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip() and os.getenv("TELEGRAM_CHAT_ID", "").strip())
    has_dc = bool(os.getenv("DISCORD_WEBHOOK_URL", "").strip())
    has_channel = has_tg or has_dc

    if test_notify:
        ts = NOW_TW.strftime("%Y-%m-%d %H:%M CST")
        msg_tg = f"<b>台股新聞哨兵測試成功</b>\n時間：{ts}\n平日 08:05–23:05 每小時監控中，沒事就安靜。"
        msg_dc = f"**台股新聞哨兵測試成功**\n時間：{ts}\n平日 08:05–23:05 每小時監控中，沒事就安靜。"
        ok_any = False
        if has_tg:
            ok_any = send_telegram(msg_tg) or ok_any
        if has_dc:
            ok_any = send_discord(msg_dc) or ok_any
        if not has_channel:
            print("[WARN] No TELEGRAM_* or DISCORD_WEBHOOK_URL secret configured.")
        elif not ok_any:
            raise SystemExit(1)
        return

    state = prune_state(load_json(STATE_PATH, {"seen": {}, "recent_titles": []}))
    alerts_log = load_json(ALERTS_PATH, {"updated_at": "", "last_checked_at": "", "alerts": []})
    seen_map = state["seen"]
    recent_titles = list(state["recent_titles"])

    age_cutoff = NOW_TW - timedelta(hours=MAX_AGE_HOURS)
    candidates = []
    batch_titles = [e["title"] for e in recent_titles]

    for target in WATCH_TARGETS:
        items = fetch_rss_items(target["query"])
        time.sleep(0.5)
        for item in items:
            if item["pub_dt"] < age_cutoff:
                continue
            tags = classify_event(item["title"], target)
            if not tags:
                continue

            th = title_hash(item["title"])
            gh = hashlib.sha256((item["guid"] or item["link"]).encode("utf-8")).hexdigest()[:16]
            if th in seen_map or gh in seen_map:
                continue
            if any(title_similarity(item["title"], prev) >= TITLE_SIMILARITY_THRESHOLD for prev in batch_titles):
                continue

            candidates.append({
                "id": th,
                "guid_hash": gh,
                "label": target["label"],
                "title": item["title"],
                "source": item["source"],
                "link": item["link"],
                "pub_time": item["pub_dt"].isoformat(),
                "tags": tags,
                "impact": "",
                "summary": "",
            })
            batch_titles.append(item["title"])

    candidates.sort(key=lambda x: x["pub_time"], reverse=True)
    selected = []
    for c in candidates:
        if len(selected) >= MAX_ALERTS_PER_RUN:
            break
        is_major, impact, summary = optional_gemini_eval(c)
        if not is_major:
            print(f"[SKIP] Filtered as non-major by AI: {c['title']}")
            if not dry_run:
                seen_map[c["id"]] = NOW_TW.isoformat()
                seen_map[c["guid_hash"]] = NOW_TW.isoformat()
            continue
        c["impact"] = impact
        c["summary"] = summary
        selected.append(c)

    print(f"[INFO] Checked {len(WATCH_TARGETS)} targets -> {len(selected)} major alert(s).")

    if dry_run:
        for a in selected:
            print(f"[DRY-RUN] [{a['label']}] {a['tags']} | {a['title']} ({a['source']})")
        return

    now_label = NOW_TW.strftime("%Y-%m-%d %H:%M CST")
    alerts_log["last_checked_at"] = now_label

    if selected:
        tg_msg, dc_msg = format_messages(selected)
        sent_ok = False
        if has_tg:
            sent_ok = send_telegram(tg_msg) or sent_ok
        if has_dc:
            sent_ok = send_discord(dc_msg) or sent_ok

        if has_channel and not sent_ok:
            print("[ERROR] All configured notification channels failed; keeping items unmarked for retry.")
            save_json(STATE_PATH, state)
            save_json(ALERTS_PATH, alerts_log)
            return

        if not has_channel:
            print("[WARN] No push channel secrets configured; alerts saved to JSON only.")

        now_iso = NOW_TW.isoformat()
        for a in selected:
            seen_map[a["id"]] = now_iso
            seen_map[a["guid_hash"]] = now_iso
            recent_titles.append({"title": a["title"], "ts": now_iso})

        alerts_log["updated_at"] = now_label
        alerts_log["alerts"] = (
            [{k: v for k, v in a.items() if k != "guid_hash"} for a in selected]
            + alerts_log.get("alerts", [])
        )[:50]

    save_json(ALERTS_PATH, alerts_log)
    state["seen"] = seen_map
    state["recent_titles"] = recent_titles[-300:]
    save_json(STATE_PATH, state)


if __name__ == "__main__":
    main()
