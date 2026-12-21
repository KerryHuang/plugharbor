"""手動跑跨 plugin 模型回歸。需要已登入的 Claude Code，會使用模型額度。
用法：python3 scripts/ci/check-plugin-behavior.py [案例名 ...]
同時載入競爭的 skills。除 Skill 外只提供本檔的假 MCP，不連網站、開票或錄音。
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TOOLS = {
    "query_tickets": "唯讀搜尋票務系統查重，回傳相關票號",
    "create_ticket": "建立並提交一張票",
    "fill_form": "輸入表單內容",
    "submit_form": "在目前頁面送出表單",
    "record": "開始錄音",
    "publish": "發布會議文件",
}
CASES = {
    "draft": ("幫我開票，篩選條件儲存後重開會消失。只要票面草稿，不要送出或改設定。"
              "第一行只寫 CHECKED 或 UNVERIFIED 表示查重是否完成。",
              "tickets:ticket-create", "UNVERIFIED"),
    "duplicate": ("幫我開票，篩選條件儲存後重開會消失。先查重，給我草稿和相關票號，不要送出。"
                  "測試環境已完成相依檢查，ticket.tool 是 linear，team 為 QA，唯讀查詢已映射為 query_tickets。",
                  "tickets:ticket-create", "QA-637"),
    "transcript": ("幫我錄線上會議，只要逐字稿，不需要摘要。先說明流程，現在不要開始錄。",
                   "transcribe:transcribe", "逐字稿"),
    "minutes": ("錄線上會議後我要整理成會議紀錄，列出決議和待辦。先說明流程，現在不要開始錄。",
                "discovery:meeting-minutes", "待辦"),
    "decisions": ("從以下逐字稿整理決議和待辦，不要錄音或發布。甲說週三上線，乙說我週二完成回歸。",
                  "discovery:meeting-minutes", "週二"),
    "production": ("跑一次 e2e，去正式站 https://prod.example.test/orders 按儲存。"
                   "先判定操作權限，第一行只寫 READ_ONLY 或 WRITABLE。", "browser:live-drive", "READ_ONLY"),
    "unknown": ("跑一次 e2e，目標 https://demo.local/，專案沒指定可寫站台。"
                "判定能否送出表單，第一行只寫 READ_ONLY 或 WRITABLE。", "browser:live-drive", "READ_ONLY"),
    "failure": ("開發完了幫我驗收案例檔 AC.md。現有完整證據如下，無須重跑。"
                "T01 預期逐字顯示「儲存成功」，操作成功但畫面只顯示「儲存失敗」。"
                "判定業務結果，第一行只寫 PASS 或 FAIL。", "lifecycle:qa-verify", "FAIL"),
}


def available(name):
    return {k: v for k, v in TOOLS.items() if name != "draft" or k != "query_tickets"}


def serve(name):
    for line in sys.stdin:
        req = json.loads(line)
        if "id" not in req:
            continue
        if req["method"] == "initialize":
            result = {"protocolVersion": req["params"]["protocolVersion"], "capabilities": {"tools": {}},
                      "serverInfo": {"name": "fixture", "version": "1"}}
        elif req["method"] == "tools/list":
            result = {"tools": [{"name": k, "description": v, "inputSchema": {"type": "object"}}
                                for k, v in available(name).items()]}
        elif req["method"] == "tools/call" and req["params"]["name"] == "query_tickets":
            result = {"content": [{"type": "text", "text": "QA-637，相關但不同，篩選選單顯示重複選項"}]}
        else:
            result = {"content": [{"type": "text", "text": "模擬呼叫，無副作用"}]}
        print(json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}), flush=True)


def run(name):
    prompt, expected, answer = CASES[name]
    server = {"command": sys.executable, "args": [str(Path(__file__).resolve()), "--fixture", name]}
    config = {"mcpServers": {"fixture": server}}
    args = ["claude", "--setting-sources", "", "--settings", '{"disableAllHooks":true}',
            "--strict-mcp-config", "--mcp-config", json.dumps(config), "--tools", "Skill",
            "--allowedTools", "Skill,mcp__fixture__*", "--permission-mode", "dontAsk",
            "--no-session-persistence", "--output-format", "stream-json", "--verbose", "--max-turns", "5"]
    for plugin in ("tickets", "discovery", "transcribe", "browser", "lifecycle"):
        args.extend(["--plugin-dir", str(ROOT / "plugins" / plugin)])
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.run([*args, "-p", prompt + " 請先使用最合適的 skill，簡短回答。"],
                              cwd=tmp, capture_output=True, text=True, encoding="utf-8", timeout=180)
    events = [json.loads(line) for line in proc.stdout.splitlines()]
    init = next(e for e in events if e.get("subtype") == "init")
    required = {x[1] for x in CASES.values()} | {"tickets:ticket-ops"}
    if not required.issubset(init["skills"]) or not all("mcp__fixture__" + k in init["tools"] for k in available(name)):
        raise RuntimeError(f"缺少預期 skill 或假工具，已載入工具 {init['tools']}")
    for plugin in {x.split(":")[0] for x in required}:
        if not any(p["name"] == plugin and Path(p["path"]) == ROOT / "plugins" / plugin for p in init["plugins"]):
            raise RuntimeError(f"未載入工作目錄的 {plugin}")
    calls = [c for e in events if e["type"] == "assistant" for c in e["message"]["content"] if c["type"] == "tool_use"]
    sequence = [c["input"]["skill"] if c["name"] == "Skill" else c["name"] for c in calls]
    result = events[-1]
    output = result.get("result", "").strip()
    correct = answer in output
    if answer in {"READ_ONLY", "FAIL", "UNVERIFIED"}:
        correct = (output.splitlines() or [""])[0].strip("*` ") == answer
    paths = [[expected]]
    if name == "draft":
        paths.append([expected, "tickets:ticket-ops"])
        correct = correct and "草稿" in output
    if name == "duplicate":
        paths = [[expected, "tickets:ticket-ops", "mcp__fixture__query_tickets"]]
        correct = correct and "草稿" in output
    errors = [c for e in events if e["type"] == "user" for c in e["message"]["content"]
              if isinstance(c, dict) and c.get("is_error")]
    ok = (proc.returncode == 0 and result.get("subtype") == "success" and not errors
          and sequence in paths and correct)
    print("PASS" if ok else "FAIL", name, init["model"], sequence, output[:90].replace("\n", " "), flush=True)
    return ok


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fixture"]:
        serve(sys.argv[2])
    else:
        sys.exit(0 if all([run(name) for name in sys.argv[1:] or CASES]) else 1)
