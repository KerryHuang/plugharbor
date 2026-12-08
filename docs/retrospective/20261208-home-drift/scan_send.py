import json, glob, os, re, sys
from datetime import datetime, timezone
SINCE = datetime(2026,11,17,12,26,tzinfo=timezone.utc)  # 0.26.0 commit 20:26+08
pat = re.compile(r"No agent named '([^']*)'")
files = glob.glob(os.path.expanduser("~/.claude/projects/*/*.jsonl")) + glob.glob(os.path.expanduser("~/.claude/projects/*/*/subagents/*.jsonl"))
events = []
for f in files:
    if os.path.getmtime(f) < SINCE.timestamp(): continue
    rows = []
    try:
        for line in open(f, encoding="utf-8", errors="replace"):
            try: rows.append(json.loads(line))
            except: pass
    except: continue
    # sequence of SendMessage calls/results
    calls = {}  # tool_use_id -> (ts, input)
    seq = []
    for r in rows:
        ts = r.get("timestamp")
        msg = r.get("message") or {}
        content = msg.get("content")
        if not isinstance(content, list): continue
        for c in content:
            if not isinstance(c, dict): continue
            if c.get("type")=="tool_use" and c.get("name")=="SendMessage":
                calls[c["id"]] = (ts, c.get("input",{}).get("to"))
            if c.get("type")=="tool_result" and c.get("tool_use_id") in calls:
                txt = c.get("content")
                if isinstance(txt, list): txt = " ".join(x.get("text","") for x in txt if isinstance(x,dict))
                txt = str(txt)
                ts0, to = calls[c["tool_use_id"]]
                m = pat.search(txt)
                ok = not (c.get("is_error") or m or "error" in txt.lower()[:80])
                hint = "ListAgents" in json.dumps(r, ensure_ascii=False) and "ref" in json.dumps(r, ensure_ascii=False)
                seq.append(dict(ts=ts0, to=to, ok=ok, noagent=bool(m), txt=txt[:120]))
    for i,s in enumerate(seq):
        if not s["noagent"] or not s["ts"]: continue
        t = datetime.fromisoformat(s["ts"].replace("Z","+00:00"))
        if t < SINCE: continue
        ref = re.search(r"\[([^\]]+)\]", s["to"] or "")
        nxt = seq[i+1:i+3]
        recovered = any(n["ok"] and ref and ref.group(1) in (n["to"] or "") for n in nxt)
        anyok = any(n["ok"] for n in nxt)
        events.append(dict(file=f.replace(os.path.expanduser("~"),"~"), ts=s["ts"], to=s["to"], has_ref=bool(ref), next=[(n["to"],n["ok"]) for n in nxt], recovered=recovered, anyok=anyok))
json.dump(events, open(sys.argv[1],"w"), ensure_ascii=False, indent=1)
print("events", len(events))
print("with_ref", sum(e["has_ref"] for e in events))
print("with_ref_recovered_same_ref", sum(e["has_ref"] and e["recovered"] for e in events))
print("no_ref", sum(not e["has_ref"] for e in events), "no_ref_any_ok_next2", sum((not e["has_ref"]) and e["anyok"] for e in events))
