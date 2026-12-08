import json,glob,os,re
for f in sorted(glob.glob(os.path.expanduser("~/.claude/projects/-Users-kerry-Work-projects-plugharbor/*.jsonl"))):
    pulled=False; edited_home=False; hit=None
    for line in open(f,encoding="utf-8",errors="replace"):
        if hit: break
        try: r=json.loads(line)
        except: continue
        s=json.dumps(r.get("message",{}),ensure_ascii=False)
        if r.get("type")=="assistant" and re.search(r'"command": "git pull',s): pulled=True
        if r.get("type")=="assistant" and re.search(r'"file_path": "[^"]*setup/home/',s): edited_home=True
        if r.get("type")=="user" and "DIFF:    " in s and ("rules/" in s or "shared/" in s or "CLAUDE.md" in s):
            hit=r.get("timestamp","")[:10]
    if hit: print(hit, os.path.basename(f)[:8], "pull" if pulled else "-", "自改home" if edited_home else "-")
