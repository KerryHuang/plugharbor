#!/usr/bin/env python3
"""Herdr.app（hc 後端）的 worker 版面：worker 切在主 session 旁，主 pane 永遠最大。

用法：
  app_layout.py place --main <主 pane> --terminal <hc 位址>
    → {"pane":str,"visible":true[,"tab":str]}；失敗 {"error":"layout_failed","hint":…} exit 1。
  app_layout.py own-tab --terminal <hc 位址> --label <名稱>
    → {"pane":str,"visible":true,"tab":str}；失敗同上。主 session 不在 Herdr（例如在 Orca）時用：worker 自己一個新 tab，焦點還給原本的 pane。
  app_layout.py relayout --main <主 pane> [--gone <hc 位址>] [--no-widen]
    → {"swapped":bool,"widened":bool,"panes":n}；失敗同上。spawn、close 之後呼叫，修正「主 pane 不在左邊或不是最大」。
  app 的格子在 hc kill 後自動消失但不重排：剩下的格子會吃掉空位（實例：關掉 t123 後 t128 占右半整個高度，主 pane 只剩 1/4）。
  app_layout.py name --main <主 pane> [--pane <worker pane> --label <worker 名稱>]
    → {"main":"★ …","worker":"↳ … › …"|null}：主 pane 標「★ <主名稱>」、worker 標「↳ <主名稱> › <worker 名稱>」。
  主名稱 = 主 pane 所在 tab 的名稱（沒有就用主終端位址）。app 讀不到 pane 標題，所以不判斷「已經是 ★」，
  每次都改成同一個值（冪等）；worker 只在 spawn 時（--pane）命名，relayout 不碰（ls 的 name 被截成 32 字，會蓋掉全名）。
  relayout 與 name 都核對 tab 名稱：pane.swap 之後 app 會把 tab 名稱換成別格的名稱，名稱變了就 tab.rename 改回來。

relayout 規則（使用者 2026-12-21）：主 pane 固定在左邊或左上；兩格各半（不 resize）；三格以上主 pane 要是最大的一格。
app 不給 pane 尺寸，所以採固定步驟、不量測：`ls` 依畫面位置列，第一格就是最左上；主 pane 不是第一格就 `pane.swap --target <第一格>`；
三格以上再 `pane.resize --direction right --px 320` 把主 pane 拉寬。拉寬不冪等，所以只在 close 後做（spawn 走 place 的版型，本來就主 pane 最大；用 --no-widen）。
--gone：kill 剛送出時格子可能還在 ls 裡，等它消失（最多 3 秒）再排。

版型（Ruling F，spike 筆記第 6 項：app 沒有指定比例的指令，只能對半切）：
  照 PLAN 對半切，主 pane 最小留整個畫面的 1/4、且始終 ≥ 任一 worker：
  1 個左右各半；2 個主 pane 1/2、右側上下；3 個 2×2；4～6 個把 W1、W2、W3 依序往右對半切成 1/8。
  舊版只切最新那格（螺旋），第 6 個只剩右半邊的 1/32。
  worker 中途關掉會讓剩下的格子與序號對不上，之後的新 worker 不保證平均（app 不給 pane 尺寸，無從校正）。第 7 個起 `terminal.keep --terminal <t>` 不帶 place
  （官方說明：不帶 place 即開新 tab，tab 內只有 worker），不重排。
  worker 數 = 主 pane 所在 tab 內主 pane 以外的終端數；序號照 hc 位址的流水號排（app 的 ls 依畫面位置列，不是建立順序）。
  MAX_WORKERS 與 herdr_layout.py 相同（TUI 版為 6）；該檔 import 會執行 stream 設定，故複製常數。

放置做法是 spike 的 D：呼叫端先 `hc run --bg` 得到 hc 位址，這裡 `pane.focus` 到被切的 pane，
再 `terminal.keep --terminal <tN> --place right|down`（位置相對「目前 focus 的 pane」）。
focus 之後用 `status` 核對 focus 確實到了該 pane，沒到就回 layout_failed、不 keep（issue #75：主 pane 在使用者沒在看的 space 時 keep 會切進別處）。
放完把 focus 還給主 pane（新 pane 會搶 focus，會打斷使用者在主 session 的輸入），盡力而為：還原失敗不影響回報。
ls→focus→keep→還原 focus 是臨界區，用 flock（Windows 用 msvcrt.locking）序列化（並行派工時 focus 是全域狀態，不鎖會切到錯的 pane）。
鎖檔：${XDG_STATE_HOME:-~/.local/state}/plugharbor/app-layout.lock。
"""
import argparse, json, os, subprocess, sys, time
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

MAX_WORKERS = 6  # 同 herdr_layout.py
# 第 n+1 個 worker 切哪格（None＝主 pane，數字＝第幾個 worker，0 起算）、往哪切
PLAN = [(None, "right"), (0, "down"), (None, "down"), (0, "right"), (1, "right"), (2, "right")]
WIDEN_PX = 320  # 三格以上 close 後把主 pane 往右拉寬的固定步距（實測修好 t123 事故的值）
KEEP_RETRIES = 10  # 實機：spawn 後立刻 keep 會回 no running terminal


# hc exec 用的是遠端 core 的 PATH，常缺 ~/.local/bin（Herdr.app 的 CLI 裝在那裡）；mux.py 有同一份
REMOTE_APP_HOME = ["sh", "-c", 'exec "$HOME/.local/bin/herdr-app" "$@"', "herdr-app"]


class LayoutError(Exception):
    pass


def app(*args):
    # HERDR_APP_ON=<機器>：視窗開在 hc 已連線的另一台（mux.py remote_main 找到的），經 hc exec 操作那邊的 herdr-app
    on = os.environ.get("HERDR_APP_ON")
    prefix = ["hc", "exec", "--on", on, "--"] if on else []
    try:
        r = subprocess.run([*prefix, "herdr-app", *args], capture_output=True, text=True, encoding="utf-8")
        if on and r.returncode != 0 and "cannot start herdr-app" in r.stderr + r.stdout:
            r = subprocess.run([*prefix, *REMOTE_APP_HOME, *args], capture_output=True, text=True, encoding="utf-8")
    except FileNotFoundError:
        raise LayoutError("找不到 herdr-app")
    if r.returncode != 0:
        raise LayoutError(f"herdr-app {' '.join(args)} 失敗（exit {r.returncode}）：{(r.stderr or r.stdout).strip()[:200]}")
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        raise LayoutError(f"herdr-app {' '.join(args)} 非 JSON 輸出：{r.stdout.strip()[:200]}")


def keep(*args):
    """terminal.keep；hc run 剛回傳時 app 可能還沒看到該終端（no running terminal），短暫重試。"""
    for _ in range(KEEP_RETRIES - 1):
        try:
            return app("do", "terminal.keep", *args)
        except LayoutError as e:
            if "no running terminal" not in str(e):
                raise
            time.sleep(0.3)
    return app("do", "terminal.keep", *args)


def find_key(data, key):
    stack = [data]
    while stack:
        cur = stack.pop(0)
        if isinstance(cur, dict):
            if key in cur:
                return cur[key]
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return None


def terminals_of_tab(ls, main_pane):
    """回傳主 pane 所在 tab 的終端清單（依 ls 順序）；找不到主 pane 回 None。"""
    stack = [ls]
    while stack:
        cur = stack.pop(0)
        if isinstance(cur, dict):
            terms = cur.get("terminals")
            if isinstance(terms, list) and any(isinstance(t, dict) and t.get("pane") == main_pane for t in terms):
                return terms
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return None


@contextmanager
def locked():
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    path = Path(base) / "plugharbor" / "app-layout.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        if fcntl:
            fcntl.flock(f, fcntl.LOCK_EX)
        else:
            f.seek(0)  # msvcrt 鎖「目前位置起 1 byte」：各程序都從 0 鎖才互斥
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            if fcntl:
                fcntl.flock(f, fcntl.LOCK_UN)
            else:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def created_order(address):
    """hc 位址（t10g、msi/t2v）末段是 36 進位流水號，越大越晚建立；認不得的排最後。
    app 的 ls 依畫面位置列 terminal，不是建立順序，所以要自己排。"""
    try:
        return int(str(address).rsplit("/", 1)[-1].lstrip("t"), 36)
    except ValueError:
        return float("inf")


def restore_focus(main):
    try:
        app("do", "pane.focus", "--pane", main)
    except LayoutError:
        pass  # 盡力而為：worker 已放好，不能因此回報失敗


def focus_pane(pane):
    """pane.focus 後用 status 核對 focus 真的到了：keep 的位置相對「目前 focus 的 pane」，
    focus 沒到（如主 pane 在使用者沒在看的 space）就 keep 會切進使用者正在看的別處（issue #75）。"""
    app("do", "pane.focus", "--pane", pane)
    now = find_key(app("status"), "focused_pane")
    if now != pane:
        raise LayoutError(f"pane.focus 後 focus 在 {now}、不是 {pane}（它可能在使用者沒在看的 space），為免放進別處而中止")


def place(main, terminal):
    with locked():
        terms = terminals_of_tab(app("ls"), main)
        if terms is None:
            raise LayoutError(f"ls 找不到主 pane {main}")
        workers = sorted((t for t in terms if t.get("pane") != main and t.get("terminal") != terminal),
                         key=lambda t: created_order(t.get("terminal")))
        n = len(workers)
        try:
            if n >= MAX_WORKERS:
                # 不帶 --place：開新 tab，tab 內只有這個 worker
                kept = keep("--terminal", terminal)
            else:
                idx, direction = PLAN[n]
                target = main if idx is None else workers[idx].get("pane")
                focus_pane(target)
                kept = keep("--terminal", terminal, "--place", direction)
        finally:
            restore_focus(main)
    result = {"pane": find_key(kept, "pane"), "visible": True}
    if n >= MAX_WORKERS:
        result["tab"] = find_key(kept, "tab")
    return result


def own_tab(terminal, label):
    """沒有主 pane 可依附：不帶 place 的 keep 會開新 tab 並搶走焦點，開完把焦點還給使用者原本的 pane。
    keep 是非同步的（回 pending:true）：tab 還沒建好就還原，焦點會被晚到的 tab 搶走，tab.rename 也會回 no tab
    （2026-12-28 實測）。所以先等焦點真的到新 pane（至多約 3 秒）。"""
    with locked():
        before = find_key(app("status"), "focused_pane")
        try:
            kept = keep("--terminal", terminal)
            pane, tab = find_key(kept, "pane"), find_key(kept, "tab")
            for _ in range(KEEP_RETRIES):
                if find_key(app("status"), "focused_pane") == pane:
                    break
                time.sleep(0.3)
            else:  # 焦點沒過去：可能使用者自己切走了，也可能 tab 還沒建好；後者不能回報成看得見
                if terminals_of_tab(app("ls"), pane) is None:
                    raise LayoutError(f"新 tab 逾時未建好：{terminal}")
            try:
                app("do", "tab.rename", "--id", tab, "--name", label)
            except LayoutError:
                pass  # 命名盡力而為：worker 已放好
        finally:
            if before:
                restore_focus(before)
    return {"pane": pane, "visible": True, "tab": tab}


def tab_of_pane(ls, main_pane):
    """主 pane 所在的 tab（含 id、name、terminals）；找不到回 None。"""
    stack = [ls]
    while stack:
        cur = stack.pop(0)
        if isinstance(cur, dict):
            terms = cur.get("terminals")
            if isinstance(terms, list) and any(isinstance(t, dict) and t.get("pane") == main_pane for t in terms):
                return cur
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return None


def main_name(tab, main):
    name = (tab.get("name") or "").strip()
    if name:
        return name
    return next((t.get("terminal") for t in tab.get("terminals", []) if t.get("pane") == main), main)


def restore_tab_name(main, tab_id, name):
    """pane.swap 之後 tab 名稱會變成別格的名稱：核對，變了就改回來。"""
    now = tab_of_pane(app("ls"), main)
    if now and now.get("id") == tab_id and (now.get("name") or "") != name:
        app("do", "tab.rename", "--id", tab_id, "--name", name)
        return True
    return False


def name_panes(main, pane=None, label=None):
    tab = tab_of_pane(app("ls"), main)
    if tab is None:
        raise LayoutError(f"ls 找不到主 pane {main}")
    base = main_name(tab, main)
    title = f"★ {base}"
    app("do", "pane.rename", "--pane", main, "--name", title)
    worker = None
    if pane and label:
        worker = f"↳ {base} › {label}"
        app("do", "pane.rename", "--pane", pane, "--name", worker)
    restore_tab_name(main, tab.get("id"), tab.get("name") or "")
    return {"main": title, "worker": worker}


def relayout(main, gone=None, widen=True):
    """把主 pane 換到最左上；三格以上且 widen 時拉寬。回 {"swapped","widened","panes"}。"""
    deadline = time.time() + 3
    with locked():
        while True:
            tab = tab_of_pane(app("ls"), main)
            if tab is None:
                raise LayoutError(f"ls 找不到主 pane {main}")
            terms = tab["terminals"]
            if not gone or not any(t.get("terminal") == gone for t in terms) or time.time() >= deadline:
                break
            time.sleep(0.3)
        panes = [t.get("pane") for t in terms if t.get("terminal") != gone]
        swapped = widened = False
        if len(panes) >= 2:
            if panes[0] != main:
                app("do", "pane.swap", "--pane", main, "--target", panes[0])
                swapped = True
            if widen and len(panes) >= 3:
                app("do", "pane.resize", "--pane", main, "--direction", "right", "--px", str(WIDEN_PX))
                widened = True
        tab_name = tab.get("name") or ""
        app("do", "pane.rename", "--pane", main, "--name", f"★ {main_name(tab, main)}")
        restore_tab_name(main, tab.get("id"), tab_name)
    return {"swapped": swapped, "widened": widened, "panes": len(panes)}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("relayout")
    r.add_argument("--main", required=True)
    r.add_argument("--gone")
    r.add_argument("--no-widen", action="store_true")
    n = sub.add_parser("name")
    n.add_argument("--main", required=True)
    n.add_argument("--pane")
    n.add_argument("--label")
    p = sub.add_parser("place")
    p.add_argument("--main", required=True)
    p.add_argument("--terminal", required=True)
    o = sub.add_parser("own-tab")
    o.add_argument("--terminal", required=True)
    o.add_argument("--label", required=True)
    a = ap.parse_args()
    try:
        if a.cmd == "relayout":
            result = relayout(a.main, a.gone, not a.no_widen)
        elif a.cmd == "name":
            result = name_panes(a.main, a.pane, a.label)
        elif a.cmd == "own-tab":
            result = own_tab(a.terminal, a.label)
        else:
            result = place(a.main, a.terminal)
    except LayoutError as e:
        print(json.dumps({"error": "layout_failed", "hint": str(e)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
