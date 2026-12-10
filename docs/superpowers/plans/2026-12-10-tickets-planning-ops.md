# tickets 跨平台專案規劃操作 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** tickets 契約補上段、領域、排序、取下一段，實作 GitHub backend，叫用端在有 `ticket.planning` 時改走票務系統。

**Architecture:** 判斷邏輯放新模組 `planning.py`（純函式，假資料測試）；GitHub 的讀寫放 `github_planning.py`。`ticket_backend.py` 加子命令：`kind`、`area` 只回「要做什麼」的 JSON（比照 `stage`，由 agent 照 `github.md` 打 `gh`），`next`、`rank-move`、`planning-read` 自己打 `gh`（比照 `reconcile.py`），因為分頁、截斷判定、寫後讀回不能交給 agent 逐步做。

**Tech Stack:** Python 3 標準庫（unittest）、PyYAML（沿用 `config.py`）、`gh` 2.98 與 GitHub GraphQL。

**Spec:** `docs/superpowers/specs/2026-12-10-tickets-planning-ops-design.md`

## Global Constraints

- 只實作 GitHub。`ticket.tool` 是 `linear`／`gitea`／`jira` 時，新子命令退出碼 2、stderr 寫「<tool> 尚未實作規劃操作」。
- 沒有 `ticket.planning`：新子命令以 `ConfigMissing` 退出碼 2；既有行為（含 `reconcile.py` 的 md 模式、tower、commit 檢查）不得改變。
- 退出碼：0 正常、1 `gh` 失敗或寫後讀回不符（`--board-only` 為「有差異」）、2 設定或參數錯、3 查詢不完整、6 缺 PyYAML。
- `LIMIT = 1000`；任何讀取的筆數 ≥ `LIMIT` 一律不完整（3）。
- 缺能力時退回替代做法並回 `degraded`（字串，寫明退了什麼）；不得靜默跳過。
- 文件繁體中文；SKILL.md 300 行內；skill description 與 `setup/home` 規則改了不得變長。
- 公開 repo：範例只用 `example-org/example-repo`。每個 plugin 單獨安裝可用，跨 plugin 叫用寫明退路。
- 測試指令一律 `python3 <測試檔>`；每個 commit 前 `python3 scripts/ci/validate.py` 通過。
- 在分支 `feat/tickets-planning-ops`、worktree `../plugharbor-tickets-planning` 上做，開 PR 後 squash 合併；版號與 CHANGELOG 在 Task 7 一次做（squash 後仍符合「同一個 commit」）。

## 本計畫新定的事（核可時請一併看）

設計沒寫到、由本計畫決定：

1. **段怎麼連設計**：段票內文要有一行 `設計：<repo 相對路徑>`。自動駕駛用它判斷「有設計」或「佔位段」，取代 roadmap 段表的連結欄。
2. **`item` 沒有專屬 label**：沒掛 `segment`／`chore`／`idea` label 的票就是 `item`；只有 `item`＋`idea` 並存時才加 `kinds.item`（預設 `item`）label。
3. **沒上看板的段**：`next` 排在有順位的段之後、`rank` 為 null、依票號，並在 `notes` 說明。
4. **「0 筆」的範圍**：repo 查回 0 張票、整個 repo 沒有任何段票（多半是 label 設錯）、或有開著的段但看板讀回 0 張本 repo 的票，`next` 都回 3。
5. **`--board-only` 的排除**：沿用 md 模式的排除（`[測試]`、`--exclude-label`、掛 `triage` 或沒有 `stage:*` 的 open 票），排除張數印在報告裡。

## Review Focus

1. 父票或 blocker 在別的 repo，票號與本 repo 撞號：不得把別 repo 的子票算進段（Task 3 測試）。
2. blocker 清單被截斷（`totalCount` 大於 `nodes`）或 node 沒有 `state`：回 3，不得當成沒被擋（Task 3 測試）。
3. `rank-move` 的 `after` 不是段、不在看板、或等於自己：退出碼 2，不送 mutation（Task 4 測試）。
4. `lifecycle.yml` 裡 `planning` 被註解掉、掛在別的鍵底下、或值是空的：tower 視為沒設（Task 6 測試）。
5. 看板上有草稿、PR、別 repo 的 item：排序與段清單只看本 repo 的 Issue，但 `rank-move` 的 `afterId` 用 `after` 那張票自己的 item id（Task 4 測試）。

---

## 檔案結構

| 檔案（`plugins/tickets/skills/ticket-ops/` 下） | 責任 |
|---|---|
| `scripts/planning.py`（新） | kind／area 轉換、段與下一段的判定、看板差異；不做任何 I/O |
| `scripts/github_planning.py`（新） | 讀 issues、分頁讀看板、移動位置、讀回驗證 |
| `scripts/ticket_backend.py` | 加子命令分派 |
| `scripts/reconcile.py` | 加 `--board-only` |
| `scripts/test_planning.py`、`test_github_planning.py`（新） | 假資料測試 |
| `references/contract.md`、`references/github.md`、`SKILL.md` | 契約、指令、能力差異 |

---

### Task 1: GitHub 排序 spike（閘門）

**Files:**
- Create: `docs/superpowers/specs/2026-12-10-tickets-planning-ops-spike.md`

**Interfaces:**
- Produces: 結論「POSITION 一致」或「不一致」，決定 Task 4 的做法。

- [ ] **Step 1: 建拋棄式私有 repo 與 Project**

```bash
gh repo create <owner>/planning-spike --private
gh project create --owner <owner> --title planning-spike --format json
```

建 4 張 issue 並 `gh project item-add`；Project 留一個**不設排序**的 board 檢視與一個 table 檢視。

- [ ] **Step 2: 網頁拖拉後讀回**

在 board 檢視同一欄內拖拉兩次、table 檢視拖拉一次（claude-in-chrome；沒有瀏覽器就用 👉 請使用者拖），每次拖完跑：

```bash
gh api graphql -f query='query($o:String!,$n:Int!){repositoryOwner(login:$o){... on ProjectV2Owner{projectV2(number:$n){items(first:100,orderBy:{field:POSITION,direction:ASC}){nodes{id content{... on Issue{number}}}}}}}}' -f o=<owner> -F n=<number>
```

再用 `updateProjectV2ItemPosition` 移動一次（帶 `afterId` 一次、不帶一次），重整網頁看順序。

- [ ] **Step 3: 記錄結論**

spike 檔寫每次操作的網頁順序與 API 順序（表格）和一行結論。

**判定：** 全部一致才往下做 Task 4 原案。任一次不一致 → 停下回報使用者；同意後 Task 4 改為 `rank: {mode: field, field: <欄位名>}`：`rank` 讀 Project 數字欄位、`rank-move` 寫該欄位（從 10000 起、間隔 10000、插入取中點、沒有空隙就整批重編），Task 2 的設定檢查接受 `field`。

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/specs/2026-12-10-tickets-planning-ops-spike.md
git commit -m "docs(spec): GitHub Projects 排序 spike 結果"
```

拋棄式 repo 與 Project 留到 Task 7 實測完；刪除前問使用者。

---

### Task 2: 設定、kind、area

**Files:**
- Create: `scripts/planning.py`、`scripts/test_planning.py`
- Modify: `scripts/ticket_backend.py`（`main` 與檔頭用法）
- Modify: `plugins/{lifecycle,tickets,discovery,delivery}/references/config.md`（四份同內容）

**Interfaces:**
- Produces:

```python
@dataclass(frozen=True)
class Planning:
    kinds: dict[str, str]      # {"item","segment","idea","chore"} → label；缺的用鍵名
    areas: tuple[str, ...]
    area_mode: str | None      # "field"｜"label"｜"area-path"；沒設 area 時 None
    area_field: str | None
    rank_mode: str | None      # "native"｜"marker"

def load_planning(cfg: dict) -> Planning            # 缺 ticket.planning → ConfigMissing
def kind_labels(p: Planning, kinds: list[str]) -> list[str]
def kinds_of(p: Planning, labels: set[str]) -> list[str]
def area_plan(cfg: dict, p: Planning, value: str) -> dict
def area_of(p: Planning, labels: set[str], field_value: str | None) -> str | None
```

- 子命令：`ticket_backend.py kind <k>[,<k>]` → `{"labels_add":[...]}`；`ticket_backend.py area <值>` → field 模式 `{"mode":"field","owner","number","field","option"}`，label 模式 `{"mode":"label","labels_add","labels_remove"}`，退回時多 `"degraded"`。

- [ ] **Step 1: 寫失敗測試** — `test_planning.py`

```python
PLANNING = {"kinds": {"segment": "segment", "idea": "idea", "chore": "chore"},
            "areas": ["核心平台", "會計"], "area": {"mode": "field", "field": "領域"},
            "rank": {"mode": "native"}}
CFG = {"ticket": {"tool": "github", "repo": "example-org/example-repo",
                  "project": {"owner": "example-org", "number": 3}, "planning": PLANNING}}

def test_kind_labels(self):
    p = pl.load_planning(CFG)
    self.assertEqual(pl.kind_labels(p, ["item"]), [])
    self.assertEqual(pl.kind_labels(p, ["segment"]), ["segment"])
    self.assertEqual(pl.kind_labels(p, ["item", "idea"]), ["item", "idea"])
    with self.assertRaises(ValueError): pl.kind_labels(p, ["segment", "chore"])
    with self.assertRaises(ValueError): pl.kind_labels(p, ["epic"])

def test_kinds_of(self):
    p = pl.load_planning(CFG)
    self.assertEqual(pl.kinds_of(p, {"stage:todo"}), ["item"])
    self.assertEqual(pl.kinds_of(p, {"idea"}), ["idea"])
    self.assertEqual(pl.kinds_of(p, {"idea", "item"}), ["item", "idea"])

def test_area_plan_field(self):
    self.assertEqual(pl.area_plan(CFG, pl.load_planning(CFG), "會計"),
        {"mode": "field", "owner": "example-org", "number": 3, "field": "領域", "option": "會計"})

def test_area_plan_without_project_degrades_to_label(self):
    cfg = {"ticket": {k: v for k, v in CFG["ticket"].items() if k != "project"}}
    r = pl.area_plan(cfg, pl.load_planning(cfg), "會計")
    self.assertEqual(r["labels_add"], ["area:會計"])
    self.assertEqual(r["labels_remove"], ["area:核心平台"])
    self.assertIn("ticket.project", r["degraded"])

def test_area_unknown_value_lists_valid(self):
    with self.assertRaisesRegex(ValueError, "核心平台.*會計"):
        pl.area_plan(CFG, pl.load_planning(CFG), "行銷")

def test_missing_planning_raises(self):
    with self.assertRaises(ConfigMissing): pl.load_planning({"ticket": {"tool": "github"}})
```

另加：`area-path` 模式在 GitHub raise `ValueError`；`ticket.tool: gitea` 跑子命令退出碼 2 含「尚未實作」；沒有 `planning` 的設定檔跑 `ticket_backend.py kind segment` 退出碼 2（照 `test_ticket_backend.py` 的 subprocess 寫法，加 `@needs_yaml`）。

- [ ] **Step 2: 跑測試確認失敗** — `python3 plugins/tickets/skills/ticket-ops/scripts/test_planning.py`；Expected: `ModuleNotFoundError: planning`
- [ ] **Step 3: 實作 `planning.py` 與兩個子命令**
- [ ] **Step 4: 跑 `test_planning.py` 與 `test_ticket_backend.py`**；Expected: `OK`
- [ ] **Step 5: `config.md` 鍵表加一列 `ticket.planning`**（子鍵 `kinds`、`areas`、`area.mode/field`、`rank.mode`；無預設、選填；擁有者 tickets；讀者 `tickets:ticket-ops`、`agent-ops:unattended`、`agent-ops:tower`、`workspace:commit`），GitHub 範例加上設計「設定」節的 `planning` 區塊；四份副本同步後跑 `validate.py`
- [ ] **Step 6: Commit** — `feat(tickets): ticket.planning 設定與 kind／area 轉換`

---

### Task 3: 讀取與 `next`

**Files:**
- Modify: `scripts/planning.py`、`scripts/test_planning.py`、`scripts/ticket_backend.py`
- Create: `scripts/github_planning.py`、`scripts/test_github_planning.py`

**Interfaces:**
- Consumes: `load_planning`、`kinds_of`、`area_of`
- Produces:

```python
# github_planning.py
LIMIT = 1000
class Incomplete(Exception): ...
class GhError(Exception): ...
def gh_json(args: list[str]) -> object                       # 失敗 raise GhError
def fetch_issues(repo: str, run=gh_json) -> list[dict]       # --state all；number,title,state,stateReason,labels,parent,blockedBy,url
def fetch_board(proj: dict, repo: str, area_field: str | None, run=gh_json) -> dict
    # {"project_id": str, "items": [{"item_id","number"|None,"status"|None,"area"|None}]}（POSITION 順序）
    # number 只有本 repo 的 Issue 才填；GraphQL 每頁 100，totalCount >= LIMIT 或翻頁數不符 → Incomplete

# planning.py
def next_segments(p, repo: str, issues: list[dict], board: dict, n: int = 3) -> dict
    # {"segments":[{"id","title","rank","children":[{"id","title","stage"}],"blockers":[{"id","open"}]}],
    #  "complete": bool, "notes": [str]}
```

`rank` 是段在看板順序裡的 1 起算序號（只數段）。`stage` 用 `reconcile.gh_stage`。blocker 的 `id` 在別的 repo 時寫成 `owner/repo#n`。

- 子命令：`ticket_backend.py next [--n 3]`（印上述 JSON；`complete=false` 退出碼 3）；`ticket_backend.py planning-read [--id n]`（每張票 `{"id","kind","area","rank","blockedBy"}`，供 `query`／`get` 併入）。

- [ ] **Step 1: 寫失敗測試**

```python
def issue(n, labels=(), state="OPEN", parent=None, blockers=(), repo=REPO):
    return {"number": n, "title": f"票 {n}", "state": state, "stateReason": None,
            "url": f"https://github.com/{repo}/issues/{n}",
            "labels": [{"name": x} for x in labels], "parent": parent,
            "blockedBy": {"totalCount": len(blockers), "nodes": list(blockers)}}

def ref(n, state="OPEN", repo=REPO):
    return {"number": n, "state": state, "url": f"https://github.com/{repo}/issues/{n}"}

def board(*numbers):
    return {"project_id": "P", "items": [{"item_id": f"I{n}", "number": n, "status": None, "area": None}
                                          for n in numbers]}

def test_next_orders_by_board_and_skips_blocked_and_closed(self):
    issues = [issue(1, ["segment"]), issue(2, ["segment"], blockers=[ref(9)]),
              issue(3, ["segment"], blockers=[ref(8, "CLOSED")]), issue(4, ["segment"], state="CLOSED"),
              issue(5, ["segment"]), issue(6, ["stage:todo"], parent=ref(3))]
    r = pl.next_segments(P, REPO, issues, board(3, 2, 4, 1), n=3)
    self.assertEqual([s["id"] for s in r["segments"]], [3, 1, 5])
    self.assertEqual([s["rank"] for s in r["segments"]], [1, 4, None])
    self.assertEqual(r["segments"][0]["children"], [{"id": 6, "title": "票 6", "stage": "todo"}])
    self.assertEqual(r["segments"][0]["blockers"], [{"id": 8, "open": False}])
    self.assertTrue(r["complete"])

def test_foreign_parent_is_not_a_child(self):
    issues = [issue(1, ["segment"]), issue(2, parent=ref(1, repo="example-org/other"))]
    self.assertEqual(pl.next_segments(P, REPO, issues, board(1))["segments"][0]["children"], [])

def test_incomplete_cases(self):
    cut = issue(1, ["segment"], blockers=[ref(2, "CLOSED")]); cut["blockedBy"]["totalCount"] = 2
    nostate = issue(1, ["segment"], blockers=[{"number": 2, "url": ref(2)["url"]}])
    for issues, b in [([], board()), ([issue(1)], board(1)), ([issue(1, ["segment"])], board()),
                      ([cut], board(1)), ([nostate], board(1)), ([issue(i, ["segment"]) for i in range(1000)], board(1))]:
        self.assertFalse(pl.next_segments(P, REPO, issues, b)["complete"])
```

`test_github_planning.py`：假的 `run` 回兩頁 → 順序串接；`totalCount` 1000 → `Incomplete`；翻完的筆數少於 `totalCount` → `Incomplete`；草稿、PR、別 repo 的 item `number` 為 None。子命令測試用 `--issues-json`／`--board-json` 餵檔，驗不完整時退出碼 3、`gh` 失敗（`GhError`）退出碼 3 且 `complete:false`。`planning-read --id 6` 回 `{"id":6,"kind":["item"],"area":"會計","rank":null,"blockedBy":[]}`（看板假資料的 `area` 為會計）；段票的 `rank` 為其序號。

- [ ] **Step 2: 確認失敗** — 兩個測試檔；Expected: `AttributeError`／`ModuleNotFoundError`
- [ ] **Step 3: 實作**。沒有 `ticket.project` 時 `next` 照票號排、`notes` 寫「降級：沒設 ticket.project，順序是票號不是排序」。
- [ ] **Step 4: 測試通過**
- [ ] **Step 5: Commit** — `feat(tickets): next 與規劃欄位讀取（GitHub）`

---

### Task 4: `rank-move`

**Files:**
- Modify: `scripts/github_planning.py`、`scripts/test_github_planning.py`、`scripts/ticket_backend.py`

**Interfaces:**
- Consumes: `fetch_issues`、`fetch_board`、`kinds_of`
- Produces: `rank_move(p, proj: dict | None, repo: str, issue_id: int, after_id: int | None, run=gh_json) -> dict`，回 `{"ok": True, "added": bool}`
- 子命令：`ticket_backend.py rank-move <id> [--after <id>]`（沒給 `--after` ＝移到最前）

- [ ] **Step 1: 寫失敗測試**（假 `run` 記錄呼叫、依序回資料）

斷言：
- `after_id=None` 的 mutation 不帶 `afterId`；有值時帶 `after` 那張票的 item id，即使中間夾草稿或別 repo 的 item
- 票不在看板：先 `item-add`，回 `added: True`
- `issue_id` 不是段、`after_id` 不是段、`after_id` 不在看板、`after_id == issue_id`：`ValueError`，沒有任何 mutation 呼叫
- 沒有 `ticket.project`：`ConfigMissing`；`rank.mode` 為 `marker`：`ValueError`
- 讀回順序不符：`GhError`
- `fetch_board` 丟 `Incomplete`：往上拋（子命令退出碼 3）

- [ ] **Step 2: 確認失敗**
- [ ] **Step 3: 實作**。讀回判準：沒給 after 時目標是第一個 item；有給時目標緊接在 `after` 的 item 之後。
- [ ] **Step 4: 測試通過**
- [ ] **Step 5: Commit** — `feat(tickets): rank-move（GitHub Projects item position）`

---

### Task 5: `reconcile --board-only` 與契約文件

**Files:**
- Modify: `scripts/planning.py`、`scripts/reconcile.py`、`scripts/test_reconcile.py`
- Modify: `references/contract.md`、`references/github.md`、`SKILL.md`、`plugins/tickets/README.md`

**Interfaces:**
- Consumes: `fetch_issues`、`github_planning.fetch_board`
- Produces: `board_diffs(p, repo, issues, board: dict | None, options: dict | None, exclude_label="test") -> {"diffs":[{"kind","ref","detail"}], "excluded": dict, "diff_total": int}`；`kind` 為 `board`、`segment_closed`、`missing_on_board`、`area`、`kind`

- [ ] **Step 1: 寫失敗測試**：各 `kind` 一個正例；全部一致 0 差異；`[測試]`／`triage`／沒有 `stage:*` 的 open 票只計入 `excluded`；`board=None` 時不報 `board`、`missing_on_board`。`main` 層：`--board-only` 時不讀 `--feature`（指到不存在的路徑仍可跑）、issues 為 `[]` 退出碼 3、筆數 1000 退出碼 3、有差異 1、無差異 0；沒有 `ticket.planning` 退出碼 2。既有測試不改、全過。
- [ ] **Step 2: 確認失敗** — `python3 plugins/tickets/skills/ticket-ops/scripts/test_reconcile.py`
- [ ] **Step 3: 實作**。`--board-only` 走獨立分支，看板用分頁版 `fetch_board`，不用舊的 `item-list`。
- [ ] **Step 4: 測試通過**
- [ ] **Step 5: 文件**
  - `contract.md`：「七個操作」改成不寫數字；操作表照設計「契約新增與修改」加改；加「規劃能力」表（GitHub／GitLab／Gitea／Azure DevOps，照設計「四平台對應」，查不到的格子保留 ⚠️，非 GitHub 欄標「未實作」）
  - `github.md`：新節「規劃操作」，寫每個操作的指令（`kind`／`area` 的 JSON 怎麼套用、`next`、`rank-move`、`planning-read` 併入 `query`／`get`）、指定一個不設排序的檢視給人拖拉
  - `SKILL.md`：內文加新操作與 `--board-only`；description 改成「票務工具層：對 Linear／GitHub／Gitea 操作票與排段，依 ticket.tool 設定載入做法。其他 skill 需要操作票時叫用，不單獨觸發。觸發：「開票」「改票狀態」「在票上留言」「ticket-ops」。」
  - `README.md` 的 `ticket-ops` 列同步
  - 設計檔第 3 行狀態改「已核可（2026-12-10）」
- [ ] **Step 6: Commit** — `feat(tickets): reconcile --board-only 與規劃操作契約`

---

### Task 6: 叫用端

**Files:**
- Modify: `plugins/agent-ops/skills/tower/scripts/tower.py`、`test_tower.py`、`tower/SKILL.md`
- Modify: `plugins/agent-ops/skills/unattended/references/autopilot.md`、`unattended/SKILL.md`
- Modify: `plugins/{lifecycle,tickets}/references/feature-checklist.md`
- Modify: `plugins/lifecycle/skills/implement/references/after.md`
- Modify: `plugins/workspace/skills/commit/references/pre-commit-checks.md`
- Modify: `setup/home` 下的 `rules/superpowers.md`

**Interfaces:**
- Produces: `tower.has_ticket_planning(worktree) -> bool`（agent-ops 沒有 `config.py` 也不依賴 PyYAML，用標準庫按縮排判讀 `.plugharbor/lifecycle.yml`）

- [ ] **Step 1: 寫失敗測試**（`test_tower.py`）

```python
CASES = [
    ("ticket:\n  tool: github\n  planning:\n    areas: [a]\n", True),
    ("ticket:\n  planning: {rank: {mode: native}}\n", True),
    ("ticket: {tool: github, planning: {areas: [a]}}\n", True),
    ("ticket:\n  tool: github\n  # planning:\n  #   areas: [a]\n", False),
    ("ticket:\n  tool: github\n  planning:\n", False),
    ("ticket:\n  tool: github\nother:\n  planning: {x: 1}\n", False),
    ("ticket:\n  project:\n    planning: x\n", False),
]
```

另加：沒有設定檔回 False；有 `planning` 時 `takeoff` 與 `land-check` 不出 feature.md 警告（沿用 `test_warns_stale_in_progress_feature`、`test_feature_not_checked_warning` 的場景加設定檔）。原兩個測試不改，即為「沒設 planning 行為不變」的回歸。

- [ ] **Step 2: 確認失敗** — `python3 plugins/agent-ops/skills/tower/scripts/test_tower.py`
- [ ] **Step 3: 實作**：`feature_warnings` 與 `_feature_unchecked` 開頭，`has_ticket_planning` 為真就回 `[]`
- [ ] **Step 4: 測試通過**
- [ ] **Step 5: 改文件**。判斷有沒有設定一律寫「`.plugharbor/lifecycle.yml` 有 `ticket.planning`」。
  - `autopilot.md` 開頭加一節「用票務系統排段（有 `ticket.planning`）」，逐項對應：開場檢查改為 `next` 退出碼 0（沒裝 tickets 或退出碼 2／3 就不開，說明原因）；每段開工前跑 `next --n 20`，取第一個帳本沒記「略過」的段，其後的當平行線候選；段票內文 `設計：<路徑>` 指到存在且有內容的 spec 才算有設計，否則佔位段；改方向用 `rank-move`、不 commit；段收尾把子票與段票 `set_stage done`、跑 `reconcile.py --board-only`、不改 md；帳本記「票務排段」不記 roadmap 路徑；執行中退出碼 3 不得當成「沒有下一段」，停下回報
  - `unattended/SKILL.md` 第 14 行與 `tower/SKILL.md` 第 33、79 行各加一句條件
  - `feature-checklist.md`（兩份同內容）開頭：有 `ticket.planning` 的專案本檔整份不適用，進度以票為準
  - `after.md` 第 20 行、`pre-commit-checks.md` 第 12 行：有 `ticket.planning` 時改成「更新票的階段」，不動 feature.md
  - `setup/home` 下的 `rules/superpowers.md` 最後一條整行換成（比原句短）：`- 討論與規劃結果：專案有 ticket.planning 記進票務系統；否則列進 docs/feature.md（[x] 完成、[ ] 加 🚧／📋／💡、[-] 不做附理由；格式見 lifecycle 的 references/feature-checklist.md）。`
- [ ] **Step 6: `validate.py` 與 `node --test`、`setup/tests/*.sh` 通過**
- [ ] **Step 7: Commit** — `feat(agent-ops,workspace,lifecycle): 有 ticket.planning 時進度改走票務系統`

---

### Task 7: 實測、版號、上線

**Files:**
- Modify: 各 plugin 的 `CHANGELOG.md`、`plugin.json`、`.claude-plugin/marketplace.json`、`README.md`
- Modify: `docs/feature.md`

- [ ] **Step 1: GitHub 實測**（Task 1 的拋棄式 repo，寫 `.plugharbor/lifecycle.yml`）：建 3 段各掛 1 子票（含 kind、area）、一條 blocked-by、`rank-move` 三次（含移到最前、未上看板的段）、`next`、`reconcile.py --board-only`；比對網頁順序，結果追加到 spike 檔
- [ ] **Step 2: 回歸**：在沒有 `planning` 的專案跑 `tower.py takeoff --feature`／`land-check` 與 `workspace:commit` 檢查，輸出和改前一致
- [ ] **Step 3: 本地 e2e**：`claude -p --plugin-dir plugins/tickets` 叫用 `ticket-ops next`；`--plugin-dir plugins/agent-ops` 問自動駕駛在有 `planning` 的專案怎麼取段。通過才做版號
- [ ] **Step 4: 版號**（`release-plugin` skill）：tickets 1.10.0、agent-ops 0.54.0；lifecycle、workspace、discovery、delivery 各升 patch（以當時 main 上的版號為準）。CHANGELOG 寫「起因：formwright 的 feature.md／roadmap.md／票三邊同步成本太高（使用者 2026-12-10）」
- [ ] **Step 5: `docs/feature.md`** 本節前兩項打勾，`python3 plugins/lifecycle/scripts/feature_checklist.py docs/feature.md --write`。plugharbor 自己沒設 `ticket.planning`，仍是雙軌：照 feature-checklist「同步票」建本節的票並寫回 ` #n`
- [ ] **Step 6: 開 PR、CI 通過後 squash 合併**
- [ ] **Step 7: 重裝本機規則**：`bash setup/install.sh --check` 看差異只有預期的項目，再 `bash setup/install.sh`
- [ ] **Step 8: 收尾**：問使用者是否刪拋棄式 repo 與 Project；SendMessage 通知 formwright 的 session 可以開始遷移
