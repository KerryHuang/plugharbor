#!/usr/bin/env python
"""browser-doctor：瀏覽器 agent 起手檢查。
  python browser-doctor.py [--host claude|codex|both] [--need chrome-devtools|playwright|any]
不帶 --need：只看 chrome-devtools，stdout 單行 OK / FAIL <原因>。
帶 --need：chrome-devtools、playwright 各一行 <工具> OK|FAIL|MISSING <原因>，最後一行依 --need 印 OK / FAIL <原因>。
exit 0 / 1。順便清殘留暫存 profile 與孤兒 MCP server。
"""
import argparse, json, os, pathlib, re, shutil, subprocess, sys, tempfile
sys.stdout.reconfigure(encoding="utf-8")

STD_CLAUDE = '"command": "npx", "args": ["-y", "chrome-devtools-mcp@latest", "--isolated", "--headless", "--redact-network-headers", "--viewport", "1680x1000"]（Windows: "command": "cmd", "args": ["/c", "npx", ...]）'
STD_CODEX = 'codex mcp add chrome-devtools -- npx -y chrome-devtools-mcp@latest --isolated --headless --redact-network-headers --viewport 1680x1000（Git Bash 前加 MSYS_NO_PATHCONV=1）'
STD_PW_CLAUDE = '"command": "npx", "args": ["-y", "@playwright/mcp@latest", "--isolated", "--headless", "--viewport-size", "1680x1000", "--output-dir", "/tmp/playwright-mcp"]（Windows: "command": "cmd", "args": ["/c", "npx", ...]，--output-dir 填展開後的 %TEMP%\\playwright-mcp 絕對路徑）'
STD_PW_CODEX = 'codex mcp add playwright -- npx -y @playwright/mcp@latest --isolated --headless --viewport-size 1680x1000 --output-dir <絕對暫存路徑>（Git Bash 前加 MSYS_NO_PATHCONV=1）'
TOOLS = ("chrome-devtools", "playwright")

def _check(args, std):
    if args == "MISSING":
        return f"chrome-devtools 未註冊。標準：{std}"
    if not any(a.startswith("chrome-devtools-mcp") for a in args):
        return f"chrome-devtools 註冊不是 chrome-devtools-mcp。標準：{std}"
    if "--isolated" not in args:
        return f"chrome-devtools 註冊缺 --isolated（現為 {' '.join(args)}）。標準：{std}"
    return None

def redact_warning(args):
    """缺遮罩旗標只警告、不判 FAIL：Authorization 等 header 會原樣進 agent 輸出。"""
    if not isinstance(args, list) or "--redact-network-headers" in args:
        return None
    return "chrome-devtools 註冊缺 --redact-network-headers（Authorization 等 header 會原樣進 agent 輸出），建議補上"

def check_claude_args(args): return _check(args, STD_CLAUDE)
def check_codex_args(args): return _check(args, STD_CODEX)

def check_playwright_args(args, std=STD_PW_CLAUDE):
    if args == "MISSING":
        return f"playwright 未註冊。標準：{std}"
    if not any(a.startswith("@playwright/mcp") for a in args):
        return f"playwright 註冊不是 @playwright/mcp。標準：{std}"
    if "--isolated" not in args:
        return f"playwright 註冊缺 --isolated（現為 {' '.join(args)}）。標準：{std}"
    if "--codegen=none" in args or ("--codegen", "none") in zip(args, args[1:]):
        return f"playwright 註冊帶 --codegen none（產 spec 需要 codegen），請拿掉。標準：{std}"
    return None

def output_dir_warning(args):
    """缺 --output-dir 只警告、不判 FAIL：快照會寫進工作目錄的 .playwright-mcp/。"""
    if not isinstance(args, list) or any(a == "--output-dir" or a.startswith("--output-dir=") for a in args):
        return None
    return "playwright 註冊缺 --output-dir（快照會寫進工作目錄的 .playwright-mcp/），建議補上絕對暫存路徑"

def summarize(status, need):
    lines = [" ".join(x for x in (t, *status[t]) if x) for t in TOOLS]
    wanted = TOOLS if need == "any" else (need,)
    if any(status[t][0] == "OK" for t in wanted):
        return lines + ["OK"], 0
    reason = "chrome-devtools 與 playwright 都不可用" if need == "any" else f"需要的 {need} 不可用"
    return lines + [f"FAIL {reason}（原因見上）"], 1

def version_ok(v, floor=(1, 8, 0)):
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", v or "")
    return bool(m) and tuple(int(x) for x in m.groups()) >= floor

def stale_profiles(tmp_dir, live_dirs):
    live = {os.path.normcase(str(pathlib.Path(d).resolve())) for d in live_dirs}
    return sorted(p for p in pathlib.Path(tmp_dir).glob("puppeteer_dev_chrome_profile-*")
                  if p.is_dir() and os.path.normcase(str(p.resolve())) not in live)

def orphan_server_pids(ps_lines):
    out = []
    for line in ps_lines:
        parts = line.strip().split(None, 2)
        if len(parts) < 3: continue
        pid, ppid, cmd = parts
        if ppid == "1" and "chrome-devtools-mcp" in cmd and "npm exec" not in cmd:
            out.append(int(pid))
    return out

# ---- 以下是有副作用的部分，測試不碰 ----
def _claude_args(name="chrome-devtools"):
    p = pathlib.Path.home() / ".claude.json"
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d.get("mcpServers", {}).get(name, {}).get("args") or "MISSING"
    except Exception:
        return "MISSING"

def _codex_args(name="chrome-devtools"):
    p = pathlib.Path.home() / ".codex" / "config.toml"
    if not p.exists():
        return None
    try:
        txt = p.read_text(encoding="utf-8")
    except Exception:
        return "MISSING"
    m = re.search(rf"\[mcp_servers\.{re.escape(name)}\](.*?)(?=\n\[|\Z)", txt, re.S)
    if not m: return "MISSING"
    a = re.search(r"args\s*=\s*\[(.*?)\]", m.group(1), re.S)
    return re.findall(r'"([^"]*)"', a.group(1)) if a else "MISSING"

def _pkg_version():
    try:
        r = subprocess.run(["npx", "-y", "chrome-devtools-mcp@latest", "--version"], capture_output=True, text=True, errors="replace", timeout=120, shell=(os.name == "nt"))
        return (r.stdout.strip().splitlines() or [""])[-1]
    except Exception:
        return ""

def parse_user_data_dirs(text):
    pairs = re.findall(r'--user-data-dir=(?:"([^"]+)"|(\S+))', text)
    dirs = [a or b for a, b in pairs]
    return [d for d in dirs if "puppeteer_dev_chrome_profile-" in d]

def _live_profile_dirs():
    if os.name == "nt":
        cmd = ["powershell", "-NoProfile", "-Command",
               "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | % { $_.CommandLine }"]
    else:
        cmd = ["ps", "-eo", "command"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=30).stdout
    except Exception:
        return set()
    return {os.path.normcase(str(pathlib.Path(d).resolve())) for d in parse_user_data_dirs(out)}

def _ps_lines():
    if os.name == "nt": return []   # Windows 沒有 PPID=1 孤兒語意
    try:
        return subprocess.run(["ps", "-eo", "pid,ppid,command"], capture_output=True, text=True, errors="replace", timeout=30).stdout.splitlines()[1:]
    except Exception:
        return []

def _registration(host, name, check_claude, check_codex):
    """回傳 (問題清單, 有沒有任一邊註冊, claude args, codex args)。"""
    problems = []
    claude_a = _claude_args(name) if host in ("claude", "both") else None
    codex_a = _codex_args(name) if host in ("codex", "both") else None
    if host == "both" and claude_a is None and codex_a is None:
        problems.append("找不到 ~/.claude.json 與 ~/.codex/config.toml，至少要註冊一邊")
    else:
        if host in ("claude", "both"):
            if claude_a is None:
                if host == "claude":
                    problems.append(f"找不到 ~/.claude.json 的 mcpServers.{name}")
            else:
                problems.append(check_claude(claude_a))
        if host in ("codex", "both"):
            if codex_a is None:
                if host == "codex":
                    problems.append(f"找不到 ~/.codex/config.toml 的 [mcp_servers.{name}]")
            else:
                problems.append(check_codex(codex_a))
    registered = any(a not in (None, "MISSING") for a in (claude_a, codex_a))
    return [p for p in problems if p], registered, claude_a, codex_a

def _version_problem():
    v = _pkg_version()
    return None if version_ok(v) else f"chrome-devtools-mcp 版本 {v or '未知'} < 1.8.0（pageId 必填自 1.8.0 起）"

def _status(problems, registered):
    if not problems:
        return ("OK", "")
    return ("FAIL" if registered else "MISSING", "；".join(problems))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--host", choices=["claude", "codex", "both"], default="both")
    ap.add_argument("--need", choices=[*TOOLS, "any"])
    opts = ap.parse_args(); host, need = opts.host, opts.need
    problems, registered, claude_a, codex_a = _registration(host, "chrome-devtools", check_claude_args, check_codex_args)
    # 不帶 --need 維持舊行為：一律查版本
    if need is None or (need != "playwright" and registered):
        problems += [p for p in [_version_problem()] if p]
    warns = [redact_warning(claude_a), redact_warning(codex_a)]
    if need:
        pw_problems, pw_registered, pw_claude, pw_codex = _registration(
            host, "playwright", check_playwright_args, lambda a: check_playwright_args(a, STD_PW_CODEX))
        status = {"chrome-devtools": _status(problems, registered), "playwright": _status(pw_problems, pw_registered)}
        warns += [output_dir_warning(pw_claude), output_dir_warning(pw_codex)]
    warnings = list(dict.fromkeys(w for w in warns if w))
    # 清理（不影響 OK/FAIL）
    removed = 0
    for d in stale_profiles(tempfile.gettempdir(), _live_profile_dirs()):
        shutil.rmtree(d, ignore_errors=True); removed += 1
    killed = 0
    for pid in orphan_server_pids(_ps_lines()):
        try: os.kill(pid, 9); killed += 1
        except Exception: pass
    note = f"（清除殘留 profile {removed}、孤兒 server {killed}）"
    warn = "".join(f"；WARN {w}" for w in warnings)
    if need:
        lines, code = summarize(status, need)
        lines[-1] += f" {note}{warn}"
        print("\n".join(lines)); sys.exit(code)
    if problems:
        print("FAIL " + "；".join(problems) + note); sys.exit(1)
    print("OK " + note + warn); sys.exit(0)

if __name__ == "__main__":
    main()
