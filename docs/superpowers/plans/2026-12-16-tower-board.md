# 塔台看板 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal：** 在 agent-ops 的 tower skill 加一個本機網頁看板，即時顯示各機器、各專案的終端／航班／工作卡。

**Architecture：** 三支 Python（資料來源、合併、server）＋一頁 HTML。`/api/state` 每次即時讀 Herdr、塔台登記表、工作卡、計畫檔，合併成固定 JSON；網頁每 3 秒輪詢後畫面。遠端機器由背景執行緒每 30 秒經 `hc exec` 取 `board.py --snapshot`，用同一支合併函式與該機的 Herdr 終端合併。

**Tech Stack：** Python 3 標準函式庫（`http.server`、`threading`、`subprocess`、`unittest`）、原生 HTML／CSS／JS，無相依套件。

**Spec：** `docs/superpowers/specs/2026-12-16-tower-board-design.md`；外觀依據 `docs/superpowers/specs/2026-12-16-tower-board-mockup.html`。

## Global Constraints

- 只用 Python 標準函式庫；不加 node、不加 build。
- server 只綁 `127.0.0.1`；只有 `GET /`、`GET /api/state`；不提供任何寫入端點。
- 不改既有 hook、`tower.py`、`team.py`、`teamlib.py` 的行為（只 import）。
- 不新增 skill；全部放 `plugins/agent-ops/skills/tower/`。SKILL.md 維持 300 行以內，description 不動。
- 公開 repo：測試 fixture 與文件不得有個人路徑、真實主機名；遠端用 `work-pc`、`home-pc`。
- 本機輪詢 3 秒、遠端快照 30 秒、計畫檔「12 小時內有改動」、`--snapshot` JSON 帶 `schema: 1`。
- 遠端 board.py 路徑（相對遠端 home）：`.claude/plugins/marketplaces/plugharbor/plugins/agent-ops/skills/tower/scripts/board.py`，指令用 `python`。
- 版號：agent-ops 從開工時 origin/main 的版號升下一個 minor（寫計畫時是 `0.60.2` → `0.61.0`；開工前有人再升就順延）（feat），CHANGELOG 起因寫「使用者 2026-12-16 要離開後回來一眼看全局」。
- 跨平台：路徑一律 `pathlib`，Windows 遠端也要能跑 `--snapshot`。

## Review Focus

- Herdr 指令存在但回非 JSON 或逾時 → 該來源當 `unavailable`、`errors[]` 一條，其餘照常顯示（Task 2 測）。
- 航班檔的 `worktree` 已被刪除 → 該班顯示 lost、不因 `locate` 失敗讓整個 repo 消失（Task 3 測）。
- 計畫檔有勾選框但全勾完 → 進度顯示「已勾 m／共 m」、next 為空，不報錯（Task 2 測）。
- 遠端 `hc exec` 成功但 stdout 混了警告行 → 只解析最後一個 JSON 物件；解析失敗算版本不符（Task 4 測）。
- 同一 worktree 兩個終端、一個航班且 session 都對不上 → 航班不硬配，獨立成列（Task 3 測）。

---

### Task 0：工作區與登記

不在 main checkout 動手（那裡有別的 session 未提交的 agent-ops 改動）。

- [x] **Step 1：** 在主 checkout `git fetch` 後 `git worktree add --detach ../plugharbor-tower-board origin/main`。之後所有指令在 `../plugharbor-tower-board` 執行。
- [x] **Step 2：** 塔台登記：`tower.py takeoff --goal "塔台看板" --feature 塔台看板 --paths plugins/agent-ops docs/feature.md README.md .claude-plugin/marketplace.json docs/superpowers`；預期 exit 0、`overlaps` 為空（非空就停下回報）。

### Task 1：資料來源（board_sources.py）

**Files：**
- Create：`plugins/agent-ops/skills/tower/scripts/board_sources.py`
- Create：`plugins/agent-ops/skills/tower/scripts/test_board.py`
- Modify：`plugins/agent-ops/CHANGELOG.md`（新增 `## [0.61.0] - 2026-12-16`）、三處版號（用 `release-plugin` skill 同步 `plugin.json`、`.claude-plugin/marketplace.json`、根 `README.md`）

**Interfaces：**
- Produces：
  - `Runner = Callable[[list[str]], tuple[int, str, str]]`；`run(argv: list[str], timeout: float = 10) -> tuple[int, str, str]`（找不到指令回 `(127, "", 訊息)`，逾時回 `(124, "", "timeout")`）。
  - `herdr_terminals(run: Runner) -> list[dict] | None`：呼叫 `herdr-app ls`；失敗或非 JSON 回 `None`。每個 dict：`machine`（str|None）、`space`、`tab_title`、`terminal`、`pane`、`status`、`app`、`name`、`subs`（`sub_agents` 原樣）。
  - `terminal_detail(run: Runner, terminal: str, cache: dict) -> dict | None`：`hc get <terminal>` 取 `{"cwd","title","status_ms"}`；`cache` 以 terminal 為鍵，只對沒看過的終端呼叫。
  - `session_map(state_root: Path) -> dict[str, str]`：讀 `<state_root>/plugharbor/hc-sessions/*`，回 `{terminal: session_id}`；`state_root` 預設由 `default_state_root()` 給（`XDG_STATE_HOME` 或 `~/.local/state`）。
  - `plan_progress(worktree: Path, now: float) -> dict | None`：回 `{"done": int, "total": int, "next": str, "plan": str}`。
  - `HERDR_LS = ["herdr-app", "ls"]`、`PLAN_WINDOW_S = 12 * 3600`。

- [x] **Step 1：寫失敗測試**（`test_board.py` 用 `unittest`，結尾 `if __name__ == "__main__": unittest.main()`，CI 以 `python <檔>` 執行）

```python
LS = {"spaces": [
  {"name": "harbor-api", "machine": None, "tabs": [{"name": "[ ! ] Action Required | 設計", "terminals": [
     {"terminal": "t1", "pane": "p1", "status": "idle", "app": "claude-code", "name": None, "sub_agents": []}]}]},
  {"name": "orchard", "machine": "work-pc", "tabs": [{"name": "ETL", "terminals": [
     {"terminal": "work-pc/t9", "pane": "p9", "status": "working", "app": "codex", "name": "orchard--etl", "sub_agents": [{"x": 1}]}]}]}]}

def fake(outputs):  # argv tuple -> (code, out, err)
    return lambda argv: outputs.get(tuple(argv), (1, "", "nope"))

class Sources(unittest.TestCase):
    def test_herdr_terminals_flattens_spaces(self):
        ts = board_sources.herdr_terminals(fake({("herdr-app", "ls"): (0, json.dumps(LS), "")}))
        self.assertEqual([t["terminal"] for t in ts], ["t1", "work-pc/t9"])
        self.assertEqual(ts[0]["machine"], None); self.assertEqual(ts[1]["machine"], "work-pc")
        self.assertEqual(ts[0]["tab_title"], "[ ! ] Action Required | 設計")
        self.assertEqual(len(ts[1]["subs"]), 1)
    def test_herdr_unavailable_on_bad_output(self):
        self.assertIsNone(board_sources.herdr_terminals(fake({("herdr-app", "ls"): (0, "warning: x", "")})))
        self.assertIsNone(board_sources.herdr_terminals(fake({})))
    def test_terminal_detail_cached(self):
        calls = []
        def r(argv): calls.append(argv); return (0, json.dumps({"cwd": "/r", "title": "T", "status_ms": 5}), "")
        cache = {}
        board_sources.terminal_detail(r, "t1", cache); board_sources.terminal_detail(r, "t1", cache)
        self.assertEqual(len(calls), 1)
        self.assertEqual(cache["t1"]["cwd"], "/r")
    def test_session_map(self):  # 暫存目錄建 plugharbor/hc-sessions/t1 內容 "sid-1\n"
        ...  # 斷言 == {"t1": "sid-1"}
    def test_plan_progress_counts_and_next(self):  # 暫存 worktree/docs/superpowers/plans/a.md
        # 內容："- [x] **Step 1：** 甲\n- [ ] **Step 2：** 乙\n  - [ ] 丙\n"
        # 斷言 {"done": 1, "total": 3, "next": "Step 2：乙", "plan": "a.md"}
        ...
    def test_plan_progress_stale_or_missing(self):  # mtime 設為 now-13h → None；沒有 plans 目錄 → None
        ...
    def test_plan_progress_all_done(self):  # 全 [x] → {"done": 2, "total": 2, "next": "", ...}
        ...
```

`...` 處由實作者照註解寫出具體 fixture 與斷言。

- [x] **Step 2：** `python plugins/agent-ops/skills/tower/scripts/test_board.py`，預期 FAIL（`ModuleNotFoundError: board_sources`）。
- [x] **Step 3：** 實作上述 Interfaces。`next` 取第一個未勾行，去掉 `- [ ]`、`**`，前後空白；勾選框 regex `^\s*- \[( |x|X)\]`。
- [x] **Step 4：** 重跑，預期全部 PASS、exit 0。
- [x] **Step 5：** 版號與 CHANGELOG：用 `release-plugin` skill bump agent-ops 到下一個 minor（見 Global Constraints）；CHANGELOG 條目寫「新增：塔台看板（`board.py`）」與起因。
- [x] **Step 6：** `python3 scripts/ci/validate.py` exit 0 後逐檔 `git add`、`git diff --cached --name-only` 複驗，commit：`feat(agent-ops): 塔台看板資料來源（agent-ops 0.61.0）`。

### Task 2：本機快照（collect_local）

**Files：**
- Modify：`plugins/agent-ops/skills/tower/scripts/board_sources.py`
- Modify：`plugins/agent-ops/skills/tower/scripts/test_board.py`

**Interfaces：**
- Consumes：`tower.locate`、`tower.load_flights`、`tower.is_lost`、`tower.compute_overlaps`；`teamlib.state_dir`、`teamlib.load_all`、`teamlib.effective_state`、`teamlib.inbox_count`（`sys.path` 以 `__file__` 推到 `../../team/scripts`；import 失敗 → 卡為空並記錯）。
- Produces：`collect_local(repo_paths: list[str], now: datetime, team_state: Path | None = None, state_root: Path | None = None) -> dict`，即 `--snapshot` 的內容：

```python
{"schema": 1,
 "repos": {"<common tower dir>": {"root": "<主 worktree 路徑>", "name": "<repo 名>",
     "flights": [ {...航班原欄位..., "state": "flying|lost|landed", "collisions": ["檔", ...]} ]}},
 "cards": [ {"id","repo","title","state","holder","inbox","blocked_reason","updated"} ],
 "sessions": {"t1": "sid"},
 "progress": {"<worktree 路徑>": {"done","total","next","plan"}},
 "errors": ["..."]}
```

- [x] **Step 1：寫失敗測試**：在暫存目錄 `git init` 一個 repo，`tower.save_flight` 寫兩班（A：flying、`touched=["src/a.py"]`；B：另一 worktree 路徑不存在、`touched=["src/a.py"]`）；呼叫 `collect_local([repo], now)`。斷言：該 repo 出現在 `repos`；B 的 `state == "lost"`；A 的 `collisions == []`（B 已 lost，不算活航班）；`errors == []`。再加一例：兩班都 flying 且各自 worktree 存在、touched 相同 → 兩班 `collisions == ["src/a.py"]`。
- [x] **Step 2：** 跑測試，預期 FAIL。
- [x] **Step 3：** 實作。repo 以 `tower.locate(path)[2]`（tower 目錄）去重；`locate` 回 None 的路徑略過不報錯。`collisions` 取 `compute_overlaps` 中 `kind == "path"` 的 `detail` 聯集。卡的 `state` 用 `effective_state(card, now)`（不傳 alive，避免每輪呼叫 mux）。`progress` 對每班航班的 `worktree` 與每個傳入路徑跑 `plan_progress`。
- [x] **Step 4：** 測試全 PASS。
- [x] **Step 5：** commit：`feat(agent-ops): 塔台看板本機快照`（CHANGELOG 0.61.0 條目視需要補一句）。

### Task 3：合併與總覽（board_merge.py）

**Files：**
- Create：`plugins/agent-ops/skills/tower/scripts/board_merge.py`
- Modify：`plugins/agent-ops/skills/tower/scripts/test_board.py`

**Interfaces：**
- Consumes：Task 1 的終端 dict（加上 `detail`）、Task 2 的快照 dict。
- Produces：
  - `build_machine(name: str, local: bool, terminals: list[dict], snap: dict | None, fetched_at: str | None, error: str | None) -> dict`，回 `{"name","local","fetched_at","error","projects":[Project]}`。
  - Project：`{"name","root","alert": bool,"worktrees":[{"path","branch","rows":[Row],"collisions":[檔]}],"orphans":[Row]}`。
  - Row：`{"kind":"terminal|flight","role":"main|worker|sub|flight","app":"C|X|A|P|","title","state":"working|waiting|idle|done|lost|landed|blocked","age_s":int|None,"terminal":str|None,"flight":{"id","goal","touched_n"}|None,"card":{"id","inbox","blocked_reason","holder":bool}|None,"progress":dict|None,"subs":[Row]}`。
  - `kpi(machines: list[dict]) -> dict`：鍵 `working, waiting, idle, done, collision, blocked`。
  - `APP_LETTER = {"claude-code": "C", "claude": "C", "codex": "X", "agy": "A", "pi": "P"}`。

規則（spec「合併規則」與「畫面」節）：
- 角色：`name` 空＝`main`；有 `name`＝`worker`；`subs` 每個成為 `role="sub"` 的子列（state 沿用父列 status）。
- state：tab 標題含 `[ ! ]` → `waiting`；否則 Herdr `status`。卡 `blocked` → 該列 `blocked`。
- 終端↔航班：先用 `snap["sessions"][terminal 去掉 "<machine>/" 前綴]` 對航班 `session`；再退回 `detail.cwd == flight.worktree` 且該 worktree 只有一個候選；配不上的航班進 `orphans`（`role="flight"`）。
- 卡↔列：卡 `holder.pane` == 終端 `pane` → 掛該列；否則航班 `card` == 卡 id → 掛該航班列；否則掛到 repo 的第一個 worktree 的 orphans。
- 專案歸屬：終端 `detail.cwd` 所屬 repo（用快照 `repos[*].root` 前綴比對 worktree 路徑）；對不上任何 repo 的終端自成專案，名稱用 Herdr space 名。
- `alert`：該專案有 collision、lost、blocked、waiting 任一。專案排序：alert → 有 working → 其餘。
- `kpi.collision` 算有撞檔的航班數；`done` 含 Herdr done 與 landed。

- [x] **Step 1：寫失敗測試**（至少下列，名稱照寫）：
  - `test_role_and_app_letter`：無 name → main/C；name="x--y"、codex → worker/X；一個 sub_agents → 1 個 sub 子列。
  - `test_waiting_from_tab_title`：tab_title 含 `[ ! ]` → state `waiting`，`kpi()["waiting"] == 1`。
  - `test_session_match_beats_cwd`：同 worktree 兩終端，只有 t2 的 session 對到航班 → 航班掛 t2。
  - `test_ambiguous_cwd_goes_orphan`：同 worktree 兩終端、session 都對不上 → 航班進 orphans。
  - `test_remote_prefix_stripped`：terminal `work-pc/t9`、`sessions={"t9": "s9"}`、航班 session `s9` → 配上。
  - `test_card_by_pane_and_blocked`：卡 holder.pane == 終端 pane、卡 state blocked → 該列 `card.holder is True`、state `blocked`、`kpi()["blocked"] == 1`。
  - `test_no_herdr_flights_only`：`terminals=[]` → 每班航班都在 orphans，專案仍出現。
  - `test_alert_sorting`：有撞檔的專案排第一。
- [x] **Step 2：** 跑測試，預期 FAIL。
- [x] **Step 3：** 實作 `board_merge.py`（純函式，不碰檔案與子程序）。
- [x] **Step 4：** 測試全 PASS。
- [x] **Step 5：** commit：`feat(agent-ops): 塔台看板合併規則與總覽`。

### Task 4：server、快照指令與遠端（board.py）

**Files：**
- Create：`plugins/agent-ops/skills/tower/scripts/board.py`
- Modify：`plugins/agent-ops/skills/tower/scripts/test_board.py`

**Interfaces：**
- Consumes：Task 1～3 全部。
- Produces：
  - CLI：`board.py [--port N] [--no-open]`、`board.py --snapshot [--repos 路徑...]`（印 `collect_local` JSON、exit 0）。
  - `state(run: Runner, now: datetime, cache: dict, remotes: dict) -> dict`：`/api/state` 內容 `{"schema":1,"generated_at","herdr":"ok|unavailable","errors":[...],"machines":[...],"kpi":{...}}`。本機 repo 清單＝本機終端 cwd ∪ 非 done 卡的 repo ∪ `os.getcwd()`。
  - `parse_snapshot(stdout: str) -> dict | None`：取最後一個以 `{` 開頭的行起到結尾解析；`schema != 1` 或失敗回 None。
  - `fetch_remote(run: Runner, machine: str, cwds: list[str]) -> tuple[dict | None, str | None]`：指令 `["hc","exec","--on",machine,"--","python",REMOTE_BOARD,"--snapshot","--repos",*cwds]`；`REMOTE_BOARD = ".claude/plugins/marketplaces/plugharbor/plugins/agent-ops/skills/tower/scripts/board.py"`；非 0 或 parse 失敗回 `(None, f"{machine} 的 agent-ops 版本不符或未裝")`。
  - `RemotePoller`（`threading.Thread`, daemon）：每 30 秒對每台遠端 `fetch_remote`，結果存 `remotes[machine] = {"snap","error","fetched_at"}`；`/api/state` 只讀這份，不等待。
  - HTTP：`ThreadingHTTPServer(("127.0.0.1", port))`；`port=0` 由系統挑；啟動印 `http://127.0.0.1:<port>/`，沒 `--no-open` 就 `webbrowser.open`。其他路徑回 404，非 GET 回 405。

- [x] **Step 1：寫失敗測試**：
  - `test_parse_snapshot_skips_warning_lines`：`"warn: x\n" + json.dumps({"schema":1,...})` → dict；`schema: 2` → None；空字串 → None。
  - `test_fetch_remote_error_message`：fake runner 回 `(1,"","not found")` → `(None, "work-pc 的 agent-ops 版本不符或未裝")`。
  - `test_state_without_herdr`：runner 對 `herdr-app ls` 回 `(127,"","")` → `herdr == "unavailable"`、`machines[0]["local"] is True`、不拋例外。
  - `test_snapshot_cli`：`subprocess.run([sys.executable, board.py, "--snapshot", "--repos", <暫存 repo>])` exit 0 且輸出 `schema == 1`。
  - `test_server_routes`：起 server（port 0、`--no-open` 等效的參數），`GET /api/state` 200 且 JSON；`GET /x` 404；`POST /api/state` 405；`server.server_address[0] == "127.0.0.1"`。
- [x] **Step 2：** 跑測試，預期 FAIL。
- [x] **Step 3：** 實作。
- [x] **Step 4：** 測試全 PASS。
- [x] **Step 5：** commit：`feat(agent-ops): 塔台看板 server 與遠端快照`。

### Task 5：網頁（board.html）

**Files：**
- Create：`plugins/agent-ops/skills/tower/scripts/board.html`
- Modify：`plugins/agent-ops/skills/tower/scripts/board.py`（`GET /` 回此檔，`Content-Type: text/html; charset=utf-8`）

**Interfaces：**
- Consumes：`/api/state` 的 JSON（Task 4）。

外觀照 `docs/superpowers/specs/2026-12-16-tower-board-mockup.html`：沿用其 CSS 變數、三主題（`data-theme` light／dark／auto、`localStorage` 鍵 `tower-theme`）、KPI 六格（運行、等你、閒置、完成、撞檔、卡住）、角色徽章（⌘ main、⚙ worker、↳ sub、✈ flight）、步驟格（`progress.done`／`total`，超過 12 格時改顯示數字條）。差異：資料改由 JS 從 `/api/state` 渲染；拿掉「模擬」按鈕與假資料；`machines.length === 1` 時套 single 版面（不畫機器層、專案多欄鋪滿），否則機器分欄。頂部：LIVE 秒數、Herdr 狀態（`unavailable` 時顯示「未偵測到 Herdr，只顯示航班與工作卡」）、`errors[]` 逐條。連線失敗顯示「已中斷」並每 3 秒重試。點列：`navigator.clipboard.writeText(terminal ? "hc attach " + terminal : worktree)`。所有字串以 `textContent` 或跳脫後插入（標題可能含 `<`）。

- [x] **Step 1：** 寫 `test_html_served`：`GET /` 200、`text/html`、內容含 `id="kpis"` 與 `tower-theme`。跑，預期 FAIL。
- [x] **Step 2：** 實作 board.html 與 `/` 路由；測試 PASS。
- [x] **Step 3：實機驗證**：在 worktree 跑 `python plugins/agent-ops/skills/tower/scripts/board.py --no-open`（背景），用 claude-in-chrome 開印出的網址截圖；對照同時跑的 `herdr-app ls`、`tower.py radar`、`team.py board` 三方輸出，終端數、航班數、卡數一致。切三種主題各截一張。拿掉 PATH 中 `herdr-app` 再起一次，確認降級橫幅。完成後關掉 server 與自己開的分頁。
- [x] **Step 4：** commit：`feat(agent-ops): 塔台看板網頁`。

### Task 6：文件、遠端實測與發佈

**Files：**
- Modify：`plugins/agent-ops/skills/tower/SKILL.md`（子指令速查加 `board.py` 一列；正文加「看板」小節：啟動指令、純看、只綁本機、遠端需該機 agent-ops 同版、沒 Herdr 的降級範圍）
- Modify：`plugins/agent-ops/README.md`（tower 段提一句看板）
- Modify：`docs/feature.md`（塔台看板項目改 `[x]`，段落計數改「完成 2／共 3」）
- Modify：`plugins/agent-ops/CHANGELOG.md`（0.61.0 條目定稿）

- [x] **Step 1：** 改文件；`wc -l plugins/agent-ops/skills/tower/SKILL.md` ≤ 300。
- [x] **Step 2：遠端實測**：push 前遠端還沒有新版，先用 `hc file write --on work-pc` 在遠端暫存目錄重建 `skills/tower/scripts/`（board*.py、tower.py）與 `skills/team/scripts/`（team.py、teamlib.py、orca.py）的相對結構（board_sources 以相對路徑 import team），再 `hc exec --on work-pc -- python <暫存>/skills/tower/scripts/board.py --snapshot`，確認 exit 0、`schema == 1`；用完刪除暫存。遠端主機名以 `herdr-app ls` 的 machine 為準，兩台都測。測不到就在回報標「未驗證」，不擋發佈。
- [x] **Step 3：** `python3 scripts/ci/validate.py` exit 0；`python plugins/agent-ops/skills/tower/scripts/test_tower.py` 與 `test_board.py` 都 exit 0；`python -m pytest plugins/agent-ops/hooks/tests -q` exit 0（確認沒碰壞 hook）。
- [x] **Step 4：** `claude -p --plugin-dir plugins/agent-ops "開塔台看板，回報網址就好"` 實測 agent 會照 SKILL.md 啟動（看到網址即可，之後關掉）。
- [x] **Step 5：** `tower.py land-check` exit 0；commit：`feat(agent-ops): 塔台看板（agent-ops 0.61.0）`；`git push origin HEAD:main`（被拒先 `git pull --rebase origin main`，不 force）；`gh run watch --exit-status` 等 CI 綠燈；`tower.py landed`、`tower.py release`。
