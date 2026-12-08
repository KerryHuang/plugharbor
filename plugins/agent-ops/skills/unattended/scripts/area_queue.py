#!/usr/bin/env python3
"""插單歸併用：依 area:* 標籤列出未完成項目與進行中批次，並對每個還沒進批次的項目給歸併建議。

用法：area_queue.py [--ledger <帳本 plan.md>] [--repo <owner/name>] [--items <佇列 JSON>]
  項目：預設 `gh issue list --state open`（--repo 沒給就用目前目錄的 repo）；不用 GitHub 的專案自己匯出
        同形狀的 JSON：[{"number":1,"title":"…","labels":["area:x"]}]，用 --items 讀。
  批次：帳本裡的 `批次｜<批次名>｜area:<範圍>｜未送審|審查中|已合併｜#1 #2`，同一批次名以最後一行為準。
讀不到、格式錯一律 exit 非 0，不當成「沒有項目」。
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

LIMIT = 500
BATCH_TAG = re.compile(r"(?:^|[\s-])批次\s*[｜|]")  # 看得出是批次紀錄；格式嚴格比對 BATCH_RE
BATCH_RE = re.compile(r"(?:^|[\s-])批次｜([^｜]+)｜(area:[^｜\s]+)｜(未送審|審查中|已合併)｜([^｜]*)$")


def die(msg):
    print(f"area_queue: {msg}", file=sys.stderr)
    sys.exit(2)


def load_items(args):
    if args.items:
        text = Path(args.items).read_text(encoding="utf-8")
    else:
        fake = os.environ.get("AREA_QUEUE_GH")  # 測試用：以 python 腳本代替 gh
        cmd = [*([sys.executable, fake] if fake else ["gh"]), "issue", "list", "--state", "open", "--limit", str(LIMIT), "--json", "number,title,labels"]
        if args.repo:
            cmd += ["--repo", args.repo]
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        if p.returncode:
            die(f"gh 失敗（exit {p.returncode}）：{p.stderr.strip()[:300]}")
        text = p.stdout
    data = json.loads(text)
    if not isinstance(data, list):
        die("項目 JSON 最外層要是陣列")
    items = []
    for it in data:
        if not (isinstance(it, dict) and isinstance(it.get("labels"), list) and {"number", "title"} <= it.keys()):
            die(f"項目要有 number、title、labels（陣列）：{json.dumps(it, ensure_ascii=False)[:200]}")
        labels = [l["name"] if isinstance(l, dict) else l for l in it["labels"]]
        items.append((str(it["number"]), it["title"], [l for l in labels if l.startswith("area:")]))
    if len(items) >= LIMIT and not args.items:
        print(f"⚠️ 項目達上限 {LIMIT}，清單可能不完整")
    return items


def load_batches(path):
    batches = {}
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        if not BATCH_TAG.search(line):
            continue
        m = BATCH_RE.search(line.strip())
        if not m:
            die(f"批次行格式錯：{line.strip()}")
        name, area, state, ids = (x.strip() for x in m.groups())
        batches[name] = (area, state, re.findall(r"#([\w-]+)", ids))
    return batches


def report(items, batches):
    live = {n: b for n, b in batches.items() if b[1] != "已合併"}
    batched = {i for b in live.values() for i in b[2]}
    areas = sorted({a for _, _, ls in items for a in ls} | {b[0] for b in live.values()})
    out = []
    for area in areas:
        out.append(f"## {area}")
        mine = [(n, b) for n, b in live.items() if b[0] == area]
        for n, (_, state, ids) in mine:
            out.append(f"批次 {n}（{state}）：{' '.join('#' + i for i in ids)}")
        unsent = [n for n, b in mine if b[1] == "未送審"]
        if unsent:
            advice = f"併進 {unsent[-1]}"
        elif mine:
            advice = f"排進 {area} 的下一批"
        else:
            advice = "自成一批"
        out += [f"- #{i} {t} → {advice}" for i, t, ls in items if area in ls and i not in batched]
    loose = [f"- #{i} {t}" for i, t, ls in items if not ls and i not in batched]
    if loose:
        out += ["## 沒有 area 標籤（先補標籤）", *loose]
    return "\n".join(out) or "沒有未完成項目，也沒有進行中批次"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger")
    ap.add_argument("--repo")
    ap.add_argument("--items")
    args = ap.parse_args()
    try:
        print(report(load_items(args), load_batches(args.ledger) if args.ledger else {}))
    except (OSError, ValueError, KeyError, TypeError) as e:
        die(f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    main()
