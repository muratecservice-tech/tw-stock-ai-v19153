#!/usr/bin/env python3
"""Download one TWSE historical shard from FinMind in GitHub Actions.

Automatic mode picks the first batch missing from data/history/manifest.json.
A FinMind HTTP 402 quota response is treated as a normal wait state: the job
ends successfully without publishing a partial shard; the hourly schedule retries.
"""
import os
import json
import time
import gzip
import tempfile
from pathlib import Path
from datetime import date, timedelta, datetime, timezone
import requests

API = "https://api.finmindtrade.com/api/v4/data"
LATEST = Path("data/latest.json")
HISTORY = Path("data/history")
BATCH_SIZE = 350
BATCH_COUNT = 4
START_DATE = (date.today() - timedelta(days=1100)).isoformat()
END_DATE = date.today().isoformat()


def set_output(name, value):
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as f:
            f.write(f"{name}={value}\n")


def load_manifest():
    p = HISTORY / "manifest.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            print("::warning::manifest.json unreadable; will rebuild manifest after successful batch")
    return {"version": "1.6.7", "start_date": START_DATE, "end_date": END_DATE,
            "batch_size": BATCH_SIZE, "total_stocks": 0, "parts": []}


def main():
    token = os.environ.get("FINMIND_TOKEN", "").strip()
    if not token:
        raise SystemExit("Missing FINMIND_TOKEN. Add it in Repository Settings > Secrets and variables > Actions.")
    if not LATEST.exists():
        raise SystemExit("data/latest.json is missing. Run Daily TWSE close snapshot first.")

    pack = json.loads(LATEST.read_text(encoding="utf-8"))
    universe = pack.get("universe") or []
    stocks = [x for x in universe if x.get("market_type") == "twse" and str(x.get("stock_id", "")).isdigit()]
    stocks.sort(key=lambda x: str(x["stock_id"]))
    if not stocks:
        raise SystemExit("TWSE stock universe is empty. Run Daily TWSE close snapshot first.")

    HISTORY.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest()
    requested = os.environ.get("BATCH_INDEX", "auto").strip().lower()
    completed = {int(p["batch"]) for p in manifest.get("parts", []) if str(p.get("batch", "")).isdigit()}
    if requested in ("", "auto"):
        missing = [i for i in range((len(stocks) + BATCH_SIZE - 1) // BATCH_SIZE) if i not in completed]
        if not missing:
            print("::notice::All historical batches are already complete. No work needed.")
            set_output("result", "complete")
            return
        batch = missing[0]
    else:
        try:
            batch = int(requested)
        except ValueError:
            raise SystemExit("BATCH_INDEX must be auto, 0, 1, 2, or 3")
        if batch not in range(BATCH_COUNT):
            raise SystemExit("BATCH_INDEX must be auto, 0, 1, 2, or 3")

    start = batch * BATCH_SIZE
    selected = stocks[start:start + BATCH_SIZE]
    if not selected:
        print(f"::notice::No stocks in batch {batch}; universe has {len(stocks)} rows.")
        set_output("result", "complete")
        return

    final_path = HISTORY / f"part-{batch:03d}.jsonl.gz"
    fd, tmp_name = tempfile.mkstemp(prefix=f"part-{batch:03d}-", suffix=".tmp", dir=HISTORY)
    os.close(fd)
    tmp_path = Path(tmp_name)
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token}", "User-Agent": "TaiwanStockAI/1.6.7"})
    total_rows = 0
    errors = []
    quota_hit = False

    try:
        with tmp_path.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
            for idx, stock in enumerate(selected, 1):
                sid = str(stock["stock_id"])
                params = {"dataset": "TaiwanStockPrice", "data_id": sid,
                          "start_date": START_DATE, "end_date": END_DATE}
                last_error = None
                for attempt in range(3):
                    try:
                        response = session.get(API, params=params, timeout=45)
                        try:
                            payload = response.json()
                        except ValueError:
                            payload = {}
                        if response.status_code == 402 or str(payload.get("status")) == "402":
                            quota_hit = True
                            last_error = "FinMind quota exceeded (HTTP/status 402)"
                            break
                        if response.status_code == 429:
                            last_error = "FinMind rate limited (429)"
                            if attempt < 2:
                                time.sleep(20 * (attempt + 1))
                                continue
                            break
                        if response.status_code != 200 or str(payload.get("status")) != "200":
                            last_error = f"{sid}: FinMind HTTP {response.status_code}: {payload.get('msg', response.text[:200])}"
                            if response.status_code >= 500 and attempt < 2:
                                time.sleep(10 * (attempt + 1))
                                continue
                            break
                        data = payload.get("data") or []
                        for row in data:
                            try:
                                d = str(row.get("date", ""))[:10]
                                o, h, l, c = (float(row.get(k) or 0) for k in ("open", "max", "min", "close"))
                                if not d or min(o, h, l, c) <= 0:
                                    continue
                                item = {"stock_id": sid, "stock_name": stock.get("stock_name", sid), "date": d,
                                        "open": o, "max": h, "min": l, "close": c,
                                        "Trading_Volume": int(float(row.get("Trading_Volume") or 0)),
                                        "Trading_money": float(row.get("Trading_money") or 0)}
                                gz.write((json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
                                total_rows += 1
                            except (TypeError, ValueError):
                                continue
                        last_error = None
                        break
                    except requests.RequestException as exc:
                        last_error = f"{sid}: network error: {exc}"
                        if attempt < 2:
                            time.sleep(5 * (attempt + 1))
                if quota_hit:
                    break
                if last_error:
                    errors.append({"stock_id": sid, "error": last_error[:300]})
                if idx % 25 == 0 or idx == len(selected):
                    print(f"Batch {batch}: {idx}/{len(selected)} stocks, {total_rows} rows")
                time.sleep(0.35)

        if quota_hit:
            print("::warning::FinMind quota exceeded (402). No partial file was published. The hourly scheduled workflow will retry this batch automatically.")
            set_output("result", "quota_wait")
            return
        if errors:
            for err in errors[:30]:
                print(f"FAILED {err['stock_id']}: {err['error']}")
            raise SystemExit(f"Batch {batch} has {len(errors)} failed stocks; no partial shard was published.")

        tmp_path.replace(final_path)
        part = {"batch": batch, "file": final_path.name, "stocks": len(selected), "rows": total_rows,
                "updated_at": datetime.now(timezone.utc).isoformat()}
        manifest["parts"] = [p for p in manifest.get("parts", []) if int(p.get("batch", -1)) != batch] + [part]
        manifest["parts"].sort(key=lambda p: int(p["batch"]))
        manifest.update({"version": "1.6.7", "start_date": START_DATE, "end_date": END_DATE,
                         "batch_size": BATCH_SIZE, "total_stocks": len(stocks),
                         "updated_at": datetime.now(timezone.utc).isoformat()})
        (HISTORY / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Published history shard {batch}: {len(selected)} stocks, {total_rows} bars, {final_path.stat().st_size} compressed bytes")
        set_output("result", "published")
        set_output("batch", batch)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass


if __name__ == "__main__":
    main()
