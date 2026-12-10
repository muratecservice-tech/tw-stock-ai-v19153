#!/usr/bin/env python3
"""Fetch official TWSE T86 (三大法人買賣超日報) and maintain a 5-day rolling chip summary.
V1.9.17 (ECC Institutional Chip Filter):
- Uses free official TWSE T86 JSON endpoint (no API key required).
- Dynamically maps column indices by header names to survive TWSE schema shifts.
- Gracefully degrades (exits 0) if T86 is not yet published for latest_date.
"""
import json, time
from pathlib import Path
from datetime import datetime, timezone
from urllib.request import Request, urlopen

ROOT = Path(__file__).parent
LATEST = ROOT / 'data/latest.json'
OUT = ROOT / 'data/institutional.json'
MAX_HISTORY_DAYS = 5


def parse_int(val):
    if val is None:
        return 0
    s = str(val).replace(',', '').replace(' ', '').strip()
    if not s or s in ('--', '-', '---', 'N/A'):
        return 0
    try:
        return int(float(s))
    except ValueError:
        return 0


def parse_t86_payload(payload):
    """Parse TWSE T86 JSON response into {stock_id: {foreign_net, trust_net, dealer_net, total_net}} (in shares)."""
    if not isinstance(payload, dict) or str(payload.get('stat', '')).upper() != 'OK':
        return {}
    fields = payload.get('fields') or []
    rows = payload.get('data') or []
    if not fields or not rows:
        return {}

    def find_idx(*keywords, exclude=()):
        for idx, name in enumerate(fields):
            text = str(name)
            if all(k in text for k in keywords) and not any(ex in text for ex in exclude):
                return idx
        return None

    idx_id = find_idx('證券代號')
    idx_f1 = find_idx('外陸資買賣超股數')
    idx_f2 = find_idx('外資自營商買賣超股數')
    idx_trust = find_idx('投信買賣超股數')
    idx_dealer = find_idx('自營商買賣超股數', exclude=('自行買賣', '避險'))
    idx_total = find_idx('三大法人買賣超股數')

    if idx_id is None or idx_total is None:
        return {}

    result = {}
    for row in rows:
        if not isinstance(row, list) or len(row) <= idx_id:
            continue
        sid = str(row[idx_id]).strip()
        if not (len(sid) == 4 and sid.isdigit() and not sid.startswith('0')):
            continue
        f1 = parse_int(row[idx_f1]) if idx_f1 is not None and idx_f1 < len(row) else 0
        f2 = parse_int(row[idx_f2]) if idx_f2 is not None and idx_f2 < len(row) else 0
        foreign_net = f1 + f2
        trust_net = parse_int(row[idx_trust]) if idx_trust is not None and idx_trust < len(row) else 0
        dealer_net = parse_int(row[idx_dealer]) if idx_dealer is not None and idx_dealer < len(row) else 0
        total_net = parse_int(row[idx_total]) if idx_total is not None and idx_total < len(row) else (foreign_net + trust_net + dealer_net)
        result[sid] = {
            'foreign_net': foreign_net,
            'trust_net': trust_net,
            'dealer_net': dealer_net,
            'total_net': total_net,
        }
    return result


def compute_rolling_summary(history_by_date, target_date):
    """Build per-stock summary with 5-day cumulative net & consecutive buy streaks."""
    dates = sorted([d for d in history_by_date.keys() if d <= target_date])[-MAX_HISTORY_DAYS:]
    if not dates or target_date not in history_by_date:
        return {}
    today_map = history_by_date[target_date]
    summary = {}
    for sid, today_row in today_map.items():
        trust_5d = 0
        foreign_5d = 0
        total_5d = 0
        for d in dates:
            r = history_by_date[d].get(sid)
            if r:
                trust_5d += int(r.get('trust_net', 0))
                foreign_5d += int(r.get('foreign_net', 0))
                total_5d += int(r.get('total_net', 0))

        trust_streak = 0
        for d in reversed(dates):
            r = history_by_date[d].get(sid)
            if r and int(r.get('trust_net', 0)) > 0:
                trust_streak += 1
            else:
                break

        foreign_streak = 0
        for d in reversed(dates):
            r = history_by_date[d].get(sid)
            if r and int(r.get('foreign_net', 0)) > 0:
                foreign_streak += 1
            else:
                break

        summary[sid] = {
            'foreign_net': int(today_row.get('foreign_net', 0)),
            'trust_net': int(today_row.get('trust_net', 0)),
            'dealer_net': int(today_row.get('dealer_net', 0)),
            'total_net': int(today_row.get('total_net', 0)),
            'foreign_net_5d': foreign_5d,
            'trust_net_5d': trust_5d,
            'total_net_5d': total_5d,
            'trust_streak': trust_streak,
            'foreign_streak': foreign_streak,
            'days_tracked': len(dates),
        }
    return summary


def fetch_twse_t86(trade_date):
    yyyymmdd = trade_date.replace('-', '')
    urls = [
        f'https://www.twse.com.tw/rwd/zh/fund/T86?date={yyyymmdd}&selectType=ALLBUT0999&response=json',
        f'https://www.twse.com.tw/fund/T86?response=json&date={yyyymmdd}&selectType=ALLBUT0999',
    ]
    last_err = None
    for url in urls:
        try:
            req = Request(url, headers={
                'User-Agent': 'Mozilla/5.0 (compatible; TWStockAI/1.9.17)',
                'Accept': 'application/json',
            })
            with urlopen(req, timeout=20) as resp:
                raw = resp.read().decode('utf-8', errors='replace')
            data = json.loads(raw)
            parsed = parse_t86_payload(data)
            if parsed:
                return parsed
            last_err = f"TWSE T86 stat={data.get('stat', 'empty')}"
        except Exception as e:
            last_err = str(e)
        time.sleep(0.5)
    raise RuntimeError(last_err or 'TWSE T86 unavailable')


def main():
    if not LATEST.exists():
        print('WARNING: data/latest.json missing; skipping institutional update')
        return
    latest = json.loads(LATEST.read_text(encoding='utf-8'))
    trade_date = str(latest.get('trade_date') or '')[:10]
    if not trade_date:
        print('WARNING: latest.json has no trade_date; skipping institutional update')
        return

    existing = {}
    history_by_date = {}
    if OUT.exists():
        try:
            existing = json.loads(OUT.read_text(encoding='utf-8'))
            history_by_date = existing.get('history_by_date') or {}
        except Exception:
            existing = {}
            history_by_date = {}

    try:
        today_map = fetch_twse_t86(trade_date)
    except Exception as e:
        print(f'WARNING: TWSE T86 not yet available for {trade_date}: {e}')
        if not OUT.exists():
            skeleton = {
                'version': '1.9.17',
                'status': 'pending',
                'source': 'TWSE T86 官方三大法人買賣超日報',
                'trade_date': trade_date,
                'updated_at': datetime.now(timezone.utc).isoformat(),
                'count': 0,
                'note': f'等待 TWSE T86 發布（{e}）',
                'history_by_date': {},
                'stocks': {},
            }
            OUT.parent.mkdir(parents=True, exist_ok=True)
            OUT.write_text(json.dumps(skeleton, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        return

    history_by_date[trade_date] = today_map
    # Trim to latest MAX_HISTORY_DAYS trading dates
    kept_dates = sorted(history_by_date.keys())[-MAX_HISTORY_DAYS:]
    history_by_date = {d: history_by_date[d] for d in kept_dates}
    summary = compute_rolling_summary(history_by_date, trade_date)

    payload = {
        'version': '1.9.17',
        'status': 'ready',
        'source': 'TWSE T86 官方三大法人買賣超日報',
        'trade_date': trade_date,
        'updated_at': datetime.now(timezone.utc).isoformat(),
        'count': len(summary),
        'days_tracked': len(kept_dates),
        'history_by_date': history_by_date,
        'stocks': summary,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'TWSE T86 institutional updated: trade_date={trade_date}, stocks={len(summary)}, days={len(kept_dates)}')


if __name__ == '__main__':
    main()
