#!/usr/bin/env python3
"""跨專案收件：查登記檔授權、找目標專案活著的 session，決定併入還是開新 worker。只查不派。

用法：
  xdispatch.py level --target <目錄>                 → 目標專案的授權層級（worker 自查用）
  xdispatch.py check --target <目錄> --scope <詞>... → 併入對象，或 spawn 指令
    --exclude <send_to|pane>：該對象已送審不能併，排除後重查（護欄照跑）
stdout 是 JSON。check 的 action：
  merge  有同範圍的 session（matches 列出位址）      exit 0
  occupied 同範圍的航班還在、但找不到可投遞的 session  exit 10
  spawn  沒有可併的，照 command 開                    exit 0
  inline 不在 herdr／Herdr.app，同 session 接著做     exit 0
  limit／depth／untrusted  護欄擋下（reason）          exit 10
登記檔缺漏、格式錯、查詢失敗：{"error":…}，exit 1（查不到不當成沒有）。
"""
import argparse, json, os, re, shlex, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import mux  # noqa: E402

LEVELS = ("完整", "分支", "唯讀")
DEFAULT_LEVEL = "分支"
PREFIX = "x-"  # 跨專案 worker 的 pane 名稱前綴；並行上限靠它計數
DEPTH_VAR = "AGENT_DISPATCH_XDEPTH"


class XError(Exception):
    pass


def claude_dir(env):
    return Path(env.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def real(path):
    return os.path.normcase(os.path.realpath(os.path.expanduser(str(path))))


def parse_registry(text):
    """回 {"root","limit","projects":{realpath:{level,redispatch,note}}}。"""
    root = re.search(r"^根目錄[：:]\s*(\S+)\s*$", text, re.M)
    limit = re.search(r"^並行上限[：:]\s*(\d+)\s*$", text, re.M)
    if not root or not limit:
        raise XError("登記檔缺「根目錄：」或「並行上限：」行")
    projects = {}
    for line in text.splitlines():
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if not line.strip().startswith("|") or not re.match(r"(~|/|[A-Za-z]:)", cells[0]):
            continue
        if len(cells) < 3 or cells[1] not in LEVELS or cells[2] not in ("是", "否"):
            raise XError(f"登記檔這一列看不懂（層級 {'／'.join(LEVELS)}，可再派工 是／否）：{line.strip()}")
        key = real(cells[0])
        if key in projects:
            raise XError(f"登記檔重複列出：{cells[0]}")
        projects[key] = {"level": cells[1], "redispatch": cells[2] == "是",
                         "note": cells[3] if len(cells) > 3 else ""}
    return {"root": real(root[1]), "limit": int(limit[1]), "projects": projects}


def load_registry(path):
    try:
        return parse_registry(Path(path).read_text(encoding="utf-8"))
    except OSError:
        raise XError(f"讀不到登記檔 {path}：沒有授權依據，照一般派工規則")


def project_of(directory):
    """目錄所屬專案的主 checkout（linked worktree 歸回主 repo）；非 git 回目錄本身。"""
    d = real(directory)
    try:
        r = subprocess.run(["git", "-C", d, "rev-parse", "--git-common-dir", "--show-toplevel"],
                           capture_output=True, text=True, encoding="utf-8")
    except OSError:
        return d
    lines = r.stdout.splitlines()
    if r.returncode != 0 or len(lines) < 2:
        return d
    common = Path(d, lines[0])
    return real(common.resolve().parent if common.name == ".git" else lines[1])


def authorization(registry, project):
    entry = registry["projects"].get(project)
    if entry:
        return {**entry, "listed": True}
    if not project.startswith(registry["root"] + os.sep):
        raise XError(f"{project} 不在登記檔的根目錄底下，沒有授權")
    return {"level": DEFAULT_LEVEL, "redispatch": False, "note": "", "listed": False}


def depth_block(registry, own_project, env):
    """鏈深：沒被派過（0）可以派；被派的 worker 只有登記檔允許時能再派一次。"""
    raw = env.get(DEPTH_VAR, "0") or "0"
    if not raw.isdigit():
        raise XError(f"{DEPTH_VAR} 不是整數：{raw}")
    depth = int(raw)
    allowed = registry["projects"].get(own_project, {}).get("redispatch", False)
    if depth >= (2 if allowed else 1):
        return f"鏈深上限：本 session 是跨專案派出的 worker（深度 {depth}），不能再跨專案派工；寫進結果檔交回派工方"
    return None


def pid_alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":  # Windows 的 os.kill(pid, 0) 會結束程序，不能拿來探測
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return code.value == 259
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False
    return True


def claude_sessions(env):
    """本機活著的 Claude Code session（<claude 目錄>/sessions/<pid>.json）；name 就是 SendMessage 位址。"""
    out = []
    for p in sorted((claude_dir(env) / "sessions").glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get("cwd") and d.get("kind") == "interactive" and pid_alive(d.get("pid")):
            out.append(d)
    return out


def list_panes(name, env):
    """一種後端的本機 pane。清單查不到就拋錯，不當成沒有；server 沒在跑才算空的。"""
    if name == "hc":
        if not mux.core_running(env):  # 沒跑時叫 hc 會把 core 啟動起來
            return []
        backend = mux.HcBackend(env)
        code, out, err = backend.hc("ls", "--json")
        data = mux.parse_json(out)
        rows = data.get("terminals") if isinstance(data, dict) else None
        if code != 0 or not isinstance(rows, list):
            raise XError(f"hc ls 失敗：{(err or out).strip()[:200]}")
        result = []
        for t in rows:
            ident = t.get("address") or ""
            if "/" in ident or t.get("state") != "live":  # 帶機器前綴的是別台
                continue
            result.append({"id": ident, "name": t.get("name") or "", "cwd": t.get("cwd") or "",
                           "title": "" if t.get("parent") else t.get("where") or "",  # worker 的 where 是主控的標題
                           "status": t.get("status"), "session": backend.session(ident)})
        return result
    if not shutil.which("herdr", path=env.get("PATH")):
        return []
    code, out, err = mux.HerdrBackend(env).herdr("agent", "list")
    data = mux.parse_json(out)
    rows = mux.find_key(data, "agents")
    if code != 0 and "server_not_running" in out + err:
        return []
    if code != 0 or not isinstance(rows, list):
        raise XError(f"herdr agent list 失敗或格式不認得：{(err or out).strip()[:200]}")
    result = []
    for t in rows:
        sess = t.get("agent_session")
        result.append({"id": t.get("pane_id"), "name": t.get("name") or t.get("label") or "",
                       "cwd": t.get("cwd") or t.get("foreground_cwd") or "", "title": "",
                       "status": t.get("agent_status"),
                       "session": sess.get("value") if isinstance(sess, dict) else None})
    return result


def panes(env):
    """(目前後端, 它的 pane, 另一種後端的 pane)；後者只用來算並行上限。"""
    name = mux.resolve_backend(env)
    if name == "none":
        return name, [], []
    mux.get_backend(env)  # 目前後端的 core 沒跑要報錯
    return name, list_panes(name, env), list_panes("herdr" if name == "hc" else "hc", env)


def flights(project):
    """目標專案塔台上 flying 的航班；沒有 tower 就是空的。"""
    tower = Path(__file__).resolve().parents[2] / "tower" / "scripts" / "tower.py"
    if not tower.exists():
        return []
    r = subprocess.run([sys.executable, str(tower), "radar", "--json"], cwd=project,
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        if not Path(project, ".git").exists():
            return []
        raise XError(f"tower radar 失敗：{r.stderr.strip()[:200]}")
    data = mux.parse_json(r.stdout)
    if not isinstance(data, list):
        raise XError("tower radar 輸出不是清單")
    return [f for f in data if f.get("state") == "flying"]


def mentions(scope, texts):
    """任一範圍詞出現在任一段文字；結尾是數字的詞不吃到更長的號碼（#1 不算 #12）。"""
    blob = "\n".join(t for t in texts if t).casefold()
    return [s for s in scope
            if re.search(re.escape(s.casefold()) + (r"(?!\d)" if s[-1:].isdigit() else ""), blob)]


def candidates(project, sessions, pane_rows, flight_rows, env):
    """目標專案裡活著的對象：Claude session、pane、航班，同一個的併成一筆。"""
    me_session, me_pane = env.get("CLAUDE_CODE_SESSION_ID"), env.get("HC_TERMINAL_ID") or env.get("HERDR_PANE_ID")
    found, by_session = [], {}
    for s in sessions:
        if s.get("sessionId") == me_session or project_of(s["cwd"]) != project:
            continue
        c = {"send_to": s.get("name"), "pane": None, "cwd": s["cwd"], "status": s.get("status"),
             "texts": [s.get("name")]}
        found.append(c)
        by_session[s.get("sessionId")] = c
    for p in pane_rows:
        c = by_session.get(p["session"]) if p["session"] else None
        if c is None:
            if p["id"] == me_pane or not p["cwd"] or project_of(p["cwd"]) != project:
                continue
            c = {"send_to": None, "pane": None, "cwd": p["cwd"], "status": p["status"], "texts": []}
            found.append(c)
            if p["session"]:
                by_session[p["session"]] = c
        c["pane"] = p["id"]
        c["texts"] += [p["name"], p["title"]]
    for f in flight_rows:
        work = f.get("work") or {}
        texts = [f.get("goal"), *(f.get("paths") or []), *(str(v) for v in work.values() if v)]
        owner = f.get("session")
        if owner and owner == me_session:
            continue
        c = by_session.get(owner) if owner else None
        if c is None:  # 找不到航班主人：自己列一筆，不猜同目錄的 session 是它
            c = {"send_to": None, "pane": None, "cwd": real(f.get("worktree") or project), "status": "flying",
                 "texts": []}
            found.append(c)
        c["texts"] += texts
        c["flight"] = f.get("id")
    return found


def cross_workers(pane_rows):
    return [p for p in pane_rows if p["name"].startswith(PREFIX)]


def trusted(cwd, env):
    """cwd 或任一上層通過 Claude Code 信任對話框。"""
    base = env.get("CLAUDE_CONFIG_DIR")
    path = Path(base, ".claude.json") if base else Path.home() / ".claude.json"
    try:
        projects = json.loads(path.read_text(encoding="utf-8")).get("projects", {})
    except (OSError, ValueError):
        return False
    ok = {real(k) for k, v in projects.items() if v.get("hasTrustDialogAccepted")}
    p = Path(real(cwd))
    return any(str(d) in ok for d in (p, *p.parents))


def spawn_name(project, scope):
    slug = re.sub(r"[^a-z0-9_]+", "-", f"{Path(project).name}-{scope[0]}".lower()).strip("-")
    return (PREFIX + slug)[:32].rstrip("-")


def decide(registry, own, target, scope, env, sessions, pane_info, flight_rows, exclude=()):
    """判斷本體（資料都由參數傳入，方便測試）。"""
    if own == target:
        raise XError("目標就是目前專案，不是跨專案派工")
    auth = authorization(registry, target)
    result = {"project": target, "level": auth["level"], "listed": auth["listed"], "note": auth["note"]}
    blocked = depth_block(registry, own, env)
    if blocked:
        return {"action": "depth", "reason": blocked, **result}
    backend, pane_rows, other_rows = pane_info
    found = candidates(target, sessions, pane_rows, flight_rows, env)
    for c in found:
        c["matched"] = mentions(scope, c.pop("texts"))
    found = [c for c in found if not {c["send_to"], c["pane"], c.get("flight")} & (set(exclude) - {None})]
    matches = [c for c in found if c["matched"] and (c["send_to"] or c["pane"])]
    orphans = [c for c in found if c["matched"] and not (c["send_to"] or c["pane"])]
    result["others"] = [c for c in found if not c["matched"]]
    if matches:
        return {"action": "merge", "matches": matches, **result,
                "reason": "有同範圍的工作：還沒送審就併進去（有 send_to 用 SendMessage，只有 pane 用 mux.py send）；"
                          "訊息開頭寫「跨專案併入：這件不可再跨專案派工，需要就交回」；"
                          "已送審就帶 --exclude 重查，不要自己另開"}
    if orphans:
        return {"action": "occupied", "flights": orphans, **result,
                "reason": "同範圍的航班還在但找不到它的 session：查 tower radar 確認；確定沒人做了就 --exclude <航班 id> 重查"}
    if backend == "none":
        return {"action": "inline", "reason": "不在 herdr 或 Herdr.app 內：同 session 接著做並說明", **result}
    running = cross_workers([*pane_rows, *other_rows])
    if len(running) >= registry["limit"]:
        return {"action": "limit", **result,
                "reason": f"跨專案 worker 已有 {len(running)} 個（上限 {registry['limit']}）："
                          + "、".join(f"{p['id']} {p['name']}" for p in running)
                          + "；做完的先 mux.py close，否則排隊"}
    if not trusted(target, env):
        return {"action": "untrusted", **result,
                "reason": f"👉 請使用者先在 {target} 開一次 Claude Code 通過信任對話框，worker 才不會卡住"}
    depth = int(env.get(DEPTH_VAR) or 0) + 1
    mux_py = Path(__file__).with_name("mux.py")
    command = (f"{shlex.quote(sys.executable)} {shlex.quote(str(mux_py))} spawn --name {spawn_name(target, scope)} --kind claude "
               f"--cwd {shlex.quote(target)} --env AGENT_DISPATCH_RESULT=<結果檔> "
               f"--env AGENT_DISPATCH_INTERACTIVE=1 --env {DEPTH_VAR}={depth} -- --model <m> --effort <e>")
    return {"action": "spawn", "command": command, **result}


def main(argv=None, env=None):
    env = dict(os.environ) if env is None else env
    p = argparse.ArgumentParser(prog="xdispatch.py", description=__doc__.split("\n")[0])
    p.add_argument("cmd", choices=("level", "check"))
    p.add_argument("--target", required=True)
    p.add_argument("--scope", action="append", default=[], help="票號、area、功能名或關鍵詞，可重複")
    p.add_argument("--exclude", action="append", default=[], help="已送審的 send_to／pane／航班 id，可重複")
    p.add_argument("--registry")
    a = p.parse_args(argv)
    scope = [s.strip() for s in a.scope if s.strip()]
    if a.cmd == "check" and not scope:
        p.error("check 要帶 --scope")
    try:
        registry = load_registry(a.registry or claude_dir(env) / "shared" / "dispatch-registry.md")
        if not os.path.isdir(os.path.expanduser(a.target)):
            raise XError(f"目標目錄不存在：{a.target}")
        target = project_of(a.target)
        if a.cmd == "level":
            result = {"project": target, **authorization(registry, target)}
        else:
            result = decide(registry, project_of(os.getcwd()), target, scope, env,
                            claude_sessions(env), panes(env), flights(target), a.exclude)
    except (XError, mux.MuxError) as e:
        message = getattr(e, "hint", "") or str(e)
        print(json.dumps({"error": message}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 10 if result.get("action") in ("depth", "limit", "untrusted", "occupied") else 0


if __name__ == "__main__":
    sys.exit(main())
