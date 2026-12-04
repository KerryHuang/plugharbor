# skill 相依檢查第 1 批 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建好 deps preflight 機制（`deps.json`＋`ensure-deps.py`＋bootstrap＋validate.py 守衛），並讓 10 個用 `config.py` 的 skill 先接上 PyYAML 宣告。

**Architecture:** toolkit 放 canonical 的 `scripts/ensure-deps.py`、`scripts/deps_bootstrap.py`、`references/deps-preflight.md`，用得到的 plugin 各複製一份並登記 `scripts/ci/shared-copies.json`。缺的 Python 套件裝進 plugin 專屬 venv；有第三方 import 的腳本 import 失敗時經 bootstrap re-exec 到該 venv。validate.py 以 importlib 載入 canonical `ensure-deps.py` 共用 schema 檢查，另做漏宣告偵測。

**Tech Stack:** Python 3.9+ 標準庫（unittest、ast、venv、subprocess、importlib）；uv 可選。

**Spec:** `docs/superpowers/specs/2026-12-04-skill-deps-preflight-design.md`（只做「5. 遷移」第 1 批；驗收見該檔 `## 驗收` AC-01～AC-09）

## Global Constraints

- `ensure-deps.py`、`deps_bootstrap.py` 只用標準庫，相容 Python 3.9（本機系統 Python 3.9.6；CI 3.12）。
- venv 位置：`${XDG_DATA_HOME:-~/.local/share}/plugharbor/venv/<plugin>`；Windows `%LOCALAPPDATA%\plugharbor\venv\<plugin>`。
- `<plugin>` 取自 `<plugin 根>/.claude-plugin/plugin.json` 的 `name`（安裝後目錄名是版號，不能用目錄名）。
- exit code：0 就緒、10 有 ask 缺件、11 有 manual 缺件、12 只缺 optional、1 自動安裝失敗、2 宣告檔錯或找不到 skill；多種並存取最嚴重：1／2 ＞ 11 ＞ 10 ＞ 12。自動安裝失敗不論 optional 與否都是 1（設計 §2）。
- `kind` 合法值：`python node cli mcp plugin credential model`；`tier`：`auto ask manual`；`optional: true` 必須有 `fallback`。
- `tier: auto` 只准 `kind` 為 `python` 或 `node`（設計 §1：系統級一律 ask）；其他 kind 配 auto 是 schema 錯誤。node 類 auto 的 `install` 只能裝進工作目錄：任一平台指令含 `-g`、`--global`、`sudo`、`brew`、`winget`、`apt` 即 schema 錯誤。
- `mcp`、`plugin` 兩類列在「待 agent 確認」，不影響 exit code。
- SKILL.md 固定句型（逐字，`<skill>` 換成 skill 目錄名）：
  `` 先跑 `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py <skill>`，單獨一次呼叫：不串接其他指令、不與其他工具並行，看到 exit code 照 `${CLAUDE_PLUGIN_ROOT}/references/deps-preflight.md` 處置後才繼續。 ``
- skill description 不改；SKILL.md ≤ 300 行。
- 不把套件裝進系統 Python；不為共用讓 plugin 互相依賴。
- 文件不寫 `setup/home/...` 這種字面路徑（validate.py 會誤判成個人路徑），寫「setup 的 home 目錄」。計畫與文件也不寫個人絕對路徑。
- 第 1 批接上的 10 個 skill：discovery `meeting-minutes`；lifecycle `implement`、`spec`、`spec-check`、`qa-verify`；tickets `ticket-create`、`ticket-ops`、`ticket-reply`、`ticket-report`、`triage`。delivery `operation-manual` 不接（第 3 批）。
- 共用檔複製範圍（第 1 批）：`ensure-deps.py`、`deps-preflight.md` → lifecycle、tickets、discovery；`deps_bootstrap.py` → lifecycle、tickets、discovery、delivery（delivery 的 `config.py` 是副本之一，要用它）。
- 版號：toolkit、lifecycle、tickets、discovery、delivery 各 minor bump，**與改到 `skills/`、`references/` 的那個 commit 同一個**（AGENTS.md「版號同步」），CHANGELOG 寫「起因」。

## Review Focus

- **venv python 是 symlink**：macOS／Linux 的 venv `bin/python` 通常 symlink 到建立它的 Python，`resolve()` 相同。判斷「已在 venv 內」要比 `sys.prefix` 與 venv 目錄，不比執行檔。Task 1 用真的 `python -m venv` 建的 venv 測。
- **re-exec 迴圈**：venv 存在但裡面也沒有 yaml → 只 re-exec 一次（`PLUGHARBOR_DEPS_REEXEC=1` 擋第二次），之後照原缺件處理（config.py exit 6）。Task 1、Task 4 測。
- **測試與 import 不觸發 re-exec**：`sys.argv[0]` 不在本 plugin 內、或檔名是 `test_*.py` → 不 re-exec；`test_config.py` 的缺 PyYAML 測試在本機有 plugin venv 時也要維持 exit 6。Task 1、Task 4 測。
- **壞宣告檔**：JSON 語法錯、未知 tier、auto 配 cli、include 指向不存在的 plugin 層宣告、skill 不存在 → CLI exit 2 加一行說明，不噴 traceback。Task 2 以 subprocess 測。
- **Windows 分支**：win32 的 venv 路徑與 `Scripts\python.exe`；re-exec 改 `subprocess.run` 後 `sys.exit(rc)`，子程序非 0 時要原碼傳回。Task 1 測。

---

### Task 1: `deps_bootstrap.py`（venv 路徑與 re-exec）

**Files:**
- Create: `plugins/toolkit/scripts/deps_bootstrap.py`
- Test: `plugins/toolkit/scripts/test_deps_bootstrap.py`（unittest；CI「Plugin 腳本測試」自動跑 `plugins/**/test_*.py`）

**Interfaces:**
- Produces:
  - `plugin_root(start: Path) -> Path`：從 `start` 往上找第一個含 `.claude-plugin/plugin.json` 的目錄；找不到 raise `FileNotFoundError`。
  - `plugin_name(root: Path) -> str`：plugin.json 的 `name`。
  - `venv_dir(plugin: str) -> Path`：照 Global Constraints（讀 `sys.platform`、`XDG_DATA_HOME`、`LOCALAPPDATA`）。
  - `venv_python(plugin: str) -> Path`：`<venv>/bin/python`；win32 為 `<venv>/Scripts/python.exe`。
  - `in_venv(plugin: str) -> bool`：`Path(sys.prefix).resolve() == venv_dir(plugin).resolve()`。
  - `reexec_in_venv(anchor: str) -> None`：`anchor` 傳呼叫端的 `__file__`，用來找 plugin。re-exec 的目標是 `sys.argv[0]`。以下全成立才 re-exec，否則 return：
    1. 環境變數 `PLUGHARBOR_DEPS_REEXEC` 未設；
    2. `sys.argv[0]` 是 `.py` 檔、`resolve()` 後位在 `plugin_root(anchor)` 底下、檔名不以 `test_` 開頭；
    3. `venv_python(plugin)` 存在且 `not in_venv(plugin)`。
    re-exec 前設 `PLUGHARBOR_DEPS_REEXEC=1`；非 win32 `os.execv(vp, [vp, argv0, *sys.argv[1:]])`；win32 `sys.exit(subprocess.run([vp, argv0, *sys.argv[1:]]).returncode)`。

- [ ] **Step 1: 寫失敗測試**

```python
class VenvDir(unittest.TestCase):
    def test_xdg(self):            # XDG_DATA_HOME=/x、platform darwin → Path("/x/plugharbor/venv/lifecycle")
    def test_default_home(self):   # 無 XDG → Path.home()/".local/share/plugharbor/venv/lifecycle"
    def test_win32(self):          # platform win32、LOCALAPPDATA=C:\L → venv_dir 結尾 plugharbor/venv/lifecycle；venv_python 結尾 Scripts/python.exe
class PluginRoot(unittest.TestCase):
    def test_finds_root_and_name(self):  # tmp/p/.claude-plugin/plugin.json {"name":"lifecycle"}；從 tmp/p/skills/x/scripts 找到 tmp/p，name == "lifecycle"
    def test_missing_raises(self):
class Reexec(unittest.TestCase):   # patch os.execv／subprocess.run 斷言呼叫與否
    def test_noop_when_argv0_outside_plugin(self):
    def test_noop_for_test_file(self):          # argv[0] = <plugin>/scripts/test_x.py
    def test_noop_when_guard_set(self):
    def test_noop_without_venv(self):
    def test_noop_when_already_in_venv(self):   # patch sys.prefix = venv_dir
    def test_execs_into_venv(self):             # 造假 venv python、argv=[<plugin>/scripts/config.py,"get","x"] → os.execv(vp, [vp, argv0, "get", "x"])，env 已設 guard
    def test_win32_propagates_rc(self):         # platform win32、subprocess.run 回 returncode 6 → SystemExit(6)
class RealVenv(unittest.TestCase):
    def test_symlinked_venv_python_still_reexecs(self):
        # 真的 python -m venv 建在 XDG_DATA_HOME=<tmp> 底下；以系統 python 跑一支 tmp plugin 內的小腳本
        # （腳本：import deps_bootstrap; deps_bootstrap.reexec_in_venv(__file__); print(sys.prefix)）
        # → stdout 的 prefix 等於 venv 目錄
```

- [ ] **Step 2:** `python3 plugins/toolkit/scripts/test_deps_bootstrap.py` → FAIL（ModuleNotFoundError）。
- [ ] **Step 3:** 依 Interfaces 實作 `deps_bootstrap.py`。
- [ ] **Step 4:** 重跑 → 全 PASS。
- [ ] **Step 5:** 逐檔 `git add`，commit `feat(toolkit): 新增 deps_bootstrap（plugin venv 路徑與 re-exec）`（`scripts/` 不在版號同步範圍，bump 在 Task 4）。

### Task 2: `ensure-deps.py`

**Files:**
- Create: `plugins/toolkit/scripts/ensure-deps.py`
- Test: `plugins/toolkit/scripts/test_ensure_deps.py`

**Interfaces:**
- Consumes: Task 1 的 `plugin_root`、`plugin_name`、`venv_dir`、`venv_python`。以 `importlib.util.spec_from_file_location` 從 `Path(__file__).with_name("deps_bootstrap.py")` 載入（不靠 `sys.path`、不借用 `sys.modules` 裡別處載入的同名模組）。
- Produces:
  - CLI：`python3 ensure-deps.py <skill> [--check] [--json]`；宣告檔在 `<plugin 根>/skills/<skill>/deps.json`，plugin 根＝腳本目錄的上一層。
  - 宣告檔格式：`{"include": ["plugin"]（可省）, "deps": [<item>, ...]}`；`include: ["plugin"]` 併入 `<plugin 根>/deps.json` 的 `deps`（plugin 層只有 `deps` 鍵）。
  - item 欄位：`name`、`kind`、`tier`、`check`（mcp／plugin 為給 agent 的確認說明，其餘為 `import x` 句或可執行指令）、`optional`（預設 false）、`install`（字串，或 `{"darwin","win32","linux"}` 物件）、`fallback`。
  - `schema_errors(decl: dict, plugin_root: Path) -> list[str]`：結構檢查（必填欄位、enum、auto 限 python／node、node auto 不得全域或系統級安裝、optional 須 fallback、include 指向的檔存在），validate.py 共用。
  - `--json`：`{"skill", "exit", "venv_python"（不存在為 null）, "items": [{"name","kind","tier","optional","status","install","fallback","detail"}]}`；`status` ∈ `ok installed missing failed agent-check`。
  - 文字輸出：每項一行 `[status] name（kind/tier）`，缺件附本平台安裝指令或 fallback；venv 存在時最後一行 `venv python: <路徑>`。

行為（測試未定死的部分）：
- python 類 check：先 `sys.executable -c <check>`，再 venv python；任一成功即 ok。
- 其他類 check：`shlex.split` 後 `subprocess.run`，rc 0 為 ok，`FileNotFoundError` 為缺。
- auto 缺件（未加 `--check`）：python 類→ venv 不存在先建（有 `uv`：`uv venv --python <sys.executable> <dir>`；否則 `<sys.executable> -m venv <dir>`），再 `uv pip install --python <vp> <install>` 或 `<vp> -m pip install <install>`；node 類→ 以 shell 執行本平台 `install` 指令。裝完重跑 check，過了為 installed，沒過或安裝指令失敗為 failed → 1。
- `--check` 不安裝：auto 缺件記 missing，非 optional 歸 10。
- optional 缺件（未嘗試安裝的）歸 12。

- [ ] **Step 1: 寫失敗測試**（tmp 造 plugin：複製 `ensure-deps.py`、`deps_bootstrap.py` 到 `tmp/p/scripts/`，寫 `tmp/p/.claude-plugin/plugin.json` `{"name":"demo"}` 與宣告檔；subprocess 執行，env 設 `XDG_DATA_HOME=<tmp>/data`、`LOCALAPPDATA=<tmp>/data`、`PIP_NO_INDEX=1`、`UV_OFFLINE=1`）

```python
def test_all_ready_exit0(self):          # python item check "import json" → rc 0、status ok
def test_ask_missing_exit10(self):       # cli "no-such-cli-xyz"、check "no-such-cli-xyz --version"、tier ask、install 三平台皆 "install-x" → rc 10，stdout 含 "install-x"
def test_manual_missing_exit11(self):    # credential、check 為 [sys.executable, "-c", "import sys; sys.exit(1)"] 的字串形式、tier manual → rc 11
def test_optional_only_exit12(self):     # ask item optional true、fallback "改走 Y" → rc 12，stdout 含 "改走 Y"
def test_auto_install_fail_exit1(self):  # python check "import no_such_pkg_xyz"、tier auto、install "no-such-pkg-xyz" → rc 1，json status failed、detail 非空
def test_optional_install_fail_is_1(self):# 同上但 optional true＋fallback，另加 manual 缺件 → rc 1
def test_priority_manual_over_ask(self): # manual 缺件＋ask 缺件 → 11
def test_check_flag_never_installs(self):# exit1 那份加 --check → rc 10，<tmp>/data/plugharbor/venv/demo 不存在
def test_include_plugin(self):           # skill {"include":["plugin"],"deps":[]}、plugin 層有 ask 缺件 → rc 10
def test_mcp_agent_check(self):          # mcp item → status agent-check、rc 0
def test_cli_exit2_cases(self):          # subTest：宣告檔 "{"、tier "maybe"、cli 配 auto、include 但無 plugin 層 deps.json、skill 不存在 → 皆 rc 2、stderr 非空、不含 "Traceback"
def test_schema_errors(self):            # 直接呼叫：未知 tier、未知 kind、缺 check、optional 無 fallback、auto 配 cli、node auto 的 install 為 "npm install -g x"、include 檔不存在 → 各一條；node auto 的 install 為 "npm install --prefix work x" → 無錯
```

- [ ] **Step 2:** `python3 plugins/toolkit/scripts/test_ensure_deps.py` → FAIL。
- [ ] **Step 3:** 實作 `ensure-deps.py`。
- [ ] **Step 4:** 重跑 → 全 PASS。
- [ ] **Step 5:** commit `feat(toolkit): 新增 ensure-deps.py 相依檢查與自動安裝`。

### Task 3: validate.py 守衛

**Files:**
- Modify: `scripts/ci/validate.py`（新增區段；`main()` 的 plugin 迴圈加 `check_deps(pdir)`）
- Test: `scripts/ci/test_validate.py`（新增 class）

**Interfaces:**
- Consumes: Task 2 的 `schema_errors`。`load_ensure_deps(root: Path)`：以 `spec_from_file_location` 載入 `root/plugins/toolkit/scripts/ensure-deps.py`，每次給唯一 module 名，不放進 `sys.modules`。
- Produces（測試直接呼叫）：
  - `preflight_line(skill: str) -> str`：回傳 Global Constraints 的完整固定句型（以字串串接或 `.replace("<skill>", skill)` 組，**不用** `str.format`，句型含 `${CLAUDE_PLUGIN_ROOT}`）。
  - `stdlib_names() -> set[str]`：有 `sys.stdlib_module_names` 用它，否則用 `_stdlib_fallback()`。
  - `_stdlib_fallback() -> set[str]`：`sys.builtin_module_names`＋`sysconfig.get_paths()["stdlib"]` 底下 `.py` 檔名與套件目錄名（排除 `site-packages`）＋同目錄 `lib-dynload/` 的擴充模組名（去掉 `.cpython-…so`／`.pyd` 後綴）。
  - `py_imports(f: Path) -> set[str]`：`ast` 走全樹（頂層、函式內、try 內都算）取頂層 module 名；相對 import 略過。
  - `cli_calls(f: Path) -> set[str]`：regex 抓 `shutil.which("x")`、`command -v x`、`subprocess.<run|call|check_call|check_output|Popen>(["x"`。
  - `node_imports(f: Path) -> set[str]`：`.mjs`／`.js` 的 `from "x"`、`import "x"`（side-effect）、`import("x")`、`require("x")`；略過 `node:` 與 `.`／`/` 開頭；scoped 取 `@a/b`，其餘取第一段。
  - `skill_dep_errors(pdir: Path, skill_dir: Path) -> list[str]`：
    1. SKILL.md 含 `preflight_line(skill_dir.name)` ⇔ 有 `deps.json`；不一致報錯（SKILL.md 只含指令片段不算有句型）。
    2. 有 `deps.json`：JSON 讀取失敗或 `schema_errors` 非空 → 報錯。
    3. 掃描檔：skill 的 `scripts/**`（略過 `test_*.py`、`*.test.mjs`、`tests/`），加上 SKILL.md 與 `references/**` 出現的 `${CLAUDE_PLUGIN_ROOT}/scripts/<檔>`。
    4. 已宣告：python 類 item 的 check 中 `import X`／`from X` 的 X；cli、node 類 item 的 `name`（含 include 併入的）。
    5. 未宣告即報錯：python ＝ `py_imports` − stdlib − 本地模組（掃描檔所在目錄、skill `scripts/`、plugin `scripts/` 有同名 `.py` 或套件目錄）；cli ＝ `cli_calls` − `{python, python3, node, git, bash, sh, curl}`；node ＝ `node_imports`。訊息：`<skill 相對路徑>: <檔> 用到 <name> 未宣告：在 <skill>/deps.json 加上 <name>（kind、tier 見 references/deps-preflight.md）`。
  - `check_deps(pdir: Path) -> None`：每個 skill 跑第 1 點；有句型或 `deps.json` 的才跑第 2～5 點。錯誤進 `errors`。

- [ ] **Step 1: 寫失敗測試**（沿用 `SharedCopyErrors` 的 tmp 寫檔手法；fixture 把真的 `ensure-deps.py` **與** `deps_bootstrap.py` 都複製到 `<tmp>/plugins/toolkit/scripts/`；`skill_dep_errors` 用 `pdir.parents[1]` 當 root 載入）

```python
class DepsGuard(unittest.TestCase):
    def test_undeclared_import_blocked(self):    # scripts/x.py import yaml、deps.json 空 → 一條錯，含 "deps.json 加上 yaml"
    def test_declared_passes(self):              # check "import yaml" → []
    def test_guarded_import_still_required(self):# try: import yaml / except ImportError → 仍報錯
    def test_local_module_not_flagged(self):     # scripts/a.py `from b import f`、scripts/b.py 存在 → []
    def test_plugin_script_scanned(self):        # SKILL.md 引用 ${CLAUDE_PLUGIN_ROOT}/scripts/config.py（import yaml）；include plugin、plugin 層有 yaml → []；拿掉 plugin 層那筆 → 報錯
    def test_cli_undeclared(self):               # subprocess.run(["gh", "x"]) → 報錯；宣告 cli gh → []
    def test_whitelisted_cli(self):              # command -v python3 → []
    def test_node_imports(self):                 # x.mjs 含 `import "side-pkg";` 與 `import y from "@s/pkg"`、`import fs from "node:fs"` → 報 side-pkg 與 @s/pkg；宣告後 → []
    def test_line_without_decl(self):            # SKILL.md 有完整句型、無 deps.json → 報錯
    def test_decl_without_line(self):            # 有 deps.json、SKILL.md 無句型 → 報錯
    def test_fragment_only_not_enough(self):     # SKILL.md 只有 `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py demo` → 報錯
    def test_bad_schema(self):                   # tier "maybe" → 報錯
    def test_stdlib_fallback(self):              # _stdlib_fallback() 含 "json"、"math"、"os"，不含 "yaml"
```

- [ ] **Step 2:** `python3 scripts/ci/test_validate.py` → 新測試 FAIL、舊測試 PASS。
- [ ] **Step 3:** 實作上述函式並接進 `main()`。
- [ ] **Step 4:** `python3 scripts/ci/test_validate.py` 全 PASS；`python3 scripts/ci/validate.py` exit 0（尚無 skill 接上）。
- [ ] **Step 5:** commit `feat(ci): validate.py 新增相依宣告守衛`。

### Task 4: 接上 10 個 skill＋版號同步

**Files:**
- Create: `plugins/toolkit/references/deps-preflight.md`（canonical）
- Create（副本）：`plugins/{lifecycle,tickets,discovery}/scripts/ensure-deps.py`、`plugins/{lifecycle,tickets,discovery,delivery}/scripts/deps_bootstrap.py`、`plugins/{lifecycle,tickets,discovery}/references/deps-preflight.md`
- Create：`plugins/{lifecycle,tickets,discovery}/deps.json`；10 個 skill 的 `skills/<s>/deps.json`
- Modify：`scripts/ci/shared-copies.json`（三組，toolkit 為第一個）；10 份 SKILL.md；4 份 `scripts/config.py`；4 份 `scripts/test_config.py`；`plugins/lifecycle/skills/qa-verify/scripts/{report,strip_plan,validate}.py`、`preflight.sh`；5 個 plugin 的 `plugin.json`、`CHANGELOG.md`；`.claude-plugin/marketplace.json`；根 `README.md` 版本欄

**Interfaces:**
- Consumes: Task 1 `reexec_in_venv`；Task 2 CLI 與宣告格式；Task 3 守衛。
- 宣告內容：
  - plugin 層 `deps.json`：`{"deps":[{"name":"PyYAML","kind":"python","tier":"auto","optional":false,"check":"import yaml","install":"pyyaml"}]}`
  - skill 層：`{"include":["plugin"],"deps":[]}`；ticket-ops 另加 `{"name":"gh","kind":"cli","tier":"ask","optional":false,"check":"gh --version","install":{"darwin":"brew install gh","win32":"winget install --id GitHub.cli","linux":"https://github.com/cli/cli#installation"}}`
- bootstrap 插入位置（各檔 import 失敗後、原本的缺件處理之前；需要的 `sys`、`Path` import 移到 try 之前或在區塊內 import）：
  - 4 份 `config.py`：`except ImportError:` 內、`yaml = None` 前，`sys.path.insert(0, str(Path(__file__).resolve().parent))`、`from deps_bootstrap import reexec_in_venv`、`reexec_in_venv(__file__)`。ticket-ops 的 `ticket_backend.py`、`reconcile.py` 經由 import `config` 自動涵蓋（`reexec_in_venv` 以 `sys.argv[0]` 為目標），不另改。
  - qa-verify `strip_plan.py`（頂層 `import sys, yaml`）：yaml 改 try／except，except 內 bootstrap 後 `raise`。
  - qa-verify `report.py`（`main()` 內 `import argparse, yaml`）、`validate.py`（`main()` 內 try／except，缺件印提示回 2）：在各自的 except（report.py 先改成 try／except）開頭插 bootstrap，保留原本的錯誤行為。三支的 plugin scripts 路徑為 `Path(__file__).resolve().parents[3] / "scripts"`，需自行 `from pathlib import Path`。
  - qa-verify `preflight.sh`：PyYAML 那一行改成以 `"$PY" "<plugin 根>/scripts/ensure-deps.py" qa-verify --check` 的 exit code 判定，缺件提示改為「跑 ensure-deps.py qa-verify 安裝」。
- 4 份 `test_config.py` 的 `test_missing_pyyaml_exits_6_with_install_hint`：env 加 `PLUGHARBOR_DEPS_REEXEC=1`（本機有 plugin venv 時仍測原行為），另加一案：env 移除繼承的 `PLUGHARBOR_DEPS_REEXEC`、`XDG_DATA_HOME` 與 `LOCALAPPDATA` 都指向同一個空 tmp（兩平台都找不到 venv，re-exec 不可能發生）→ 仍 exit 6。
- `deps-preflight.md` 內容（≤ 60 行）：exit code 處置表（逐字照設計 §2）、優先序、「待 agent 確認」區的處理、無人值守（`AGENT_DISPATCH_UNATTENDED=1`）規則、禁止事項（preflight 非 0 時不准自找替代工具，例：沒 pandoc 不准改 python-docx 或 LibreOffice 硬轉；只有使用者拒絕安裝或無人值守才走 `fallback`，回報寫「因缺 X 改走 Y」）、執行中撞到未宣告缺件要停下問人並補 `deps.json`、ask 類同意安裝後重跑一次 preflight。
- CHANGELOG「起因」：pandoc 事故（缺件時 agent 自行繞路）與盤點的 17 筆 C／D 缺陷，指向設計文件。

- [ ] **Step 1:** 寫 `plugins/toolkit/references/deps-preflight.md`。
- [ ] **Step 2:** 寫宣告檔、加 SKILL.md 句型（放在流程第一步之前或第一步內）、複製副本、登記 shared-copies.json。
- [ ] **Step 3:** 改 canonical `plugins/lifecycle/scripts/config.py` 與 `test_config.py`，複製到其他三份；改 qa-verify 三支腳本與 `preflight.sh`。
- [ ] **Step 4:** `python3 scripts/ci/validate.py` → exit 0；守衛報出未預期的缺宣告就宣告它或回報主控（不放寬守衛）。
- [ ] **Step 5:** 新檔先逐檔 `git add`，再跑 CI 同款測試並落檔：

```bash
L=.tmp/implement/skill-deps-batch1/tests.log; : > $L; status=0; n=0
for t in $(git ls-files 'plugins/**/test_*.py' ':!:plugins/toolkit/hooks/tests/*' ':!:plugins/toolkit/skills/transcribe/tests/*'); do
  n=$((n+1)); echo "== $t" >> $L; python3 "$t" >> $L 2>&1 || { status=1; echo "FAIL $t" >> $L; }
done; echo "count=$n status=$status"
```

  通過條件：`status=0`，`n` 不為 0，且 `grep -c 'test_deps_bootstrap.py\|test_ensure_deps.py' $L` 為 2。
- [ ] **Step 6:** 用 `release-plugin` skill（`.claude/skills/release-plugin`）對 toolkit、lifecycle、tickets、discovery、delivery 各 minor bump 並寫 CHANGELOG；`python3 scripts/ci/validate.py` exit 0。
- [ ] **Step 7:** 逐檔 `git add`、`git status` 確認後，一個 commit：`feat: 10 個 skill 接上 deps preflight（PyYAML、gh）`。

### Task 5: 實機驗證（AC-02～AC-06、AC-08）

**Files:** 只產 `.tmp/implement/skill-deps-batch1/live-*.log`，不改 repo。

- [ ] **Step 1（AC-02）:** `python3 plugins/lifecycle/scripts/ensure-deps.py spec --check` → rc 0、PyYAML ok（系統 Python 沒 yaml 時改用有 yaml 的 python，記錄是哪支）。
- [ ] **Step 2（AC-03）:** `python3 -m venv .tmp/implement/skill-deps-batch1/v`（無 yaml）；`XDG_DATA_HOME=$PWD/.tmp/implement/skill-deps-batch1/data`；`v/bin/python plugins/lifecycle/scripts/ensure-deps.py spec` → rc 0、status installed、`data/plugharbor/venv/lifecycle` 存在；在 repo 根 `v/bin/python plugins/lifecycle/scripts/config.py get spec.dir` → 印 `docs/superpowers/specs`；`v/bin/python -c "import yaml"` 仍失敗。
- [ ] **Step 3（AC-04、05、06）:** `python3 plugins/toolkit/scripts/test_ensure_deps.py -v` 的 exit10／exit12／exit1 三案 PASS，輸出存 log。
- [ ] **Step 4（AC-08）:** `claude -p --plugin-dir plugins/lifecycle --output-format stream-json --verbose "/lifecycle:spec-check docs/superpowers/specs/2026-12-04-skill-deps-preflight-design.md" > .tmp/implement/skill-deps-batch1/live-e2e.jsonl`。判定：載入 skill 的事件（Skill tool_use）之後，第一個 tool_use 是 Bash 且 command 含 `ensure-deps.py spec-check`，其 tool_result exit 0 後才有其他 tool_use。
- [ ] **Step 5:** 刪 `.tmp/implement/skill-deps-batch1/{v,data}`。

### Task 6: CI 證據，然後後段

- [ ] **Step 1（AC-01 CI 部分，先做）:** CI 只在 push main 與 pull_request 觸發。主控用 AskUserQuestion 取得 push 同意後，push 分支並開 draft PR（`gh pr create --draft`），`gh pr checks --watch` 等 validate workflow；失敗就修、重推，全綠才往下。不自動 merge。
- [ ] **Step 2:** 照 repo 內的 `plugins/lifecycle/skills/implement/references/after.md` 做（feature 名 `skill-deps-batch1`；設計文件見本計畫 Spec 欄；`docs/feature.md` 勾 #83）；AC-01 的證據用 Step 1 的 PR checks 結果。after.md 的回填 commit 再 push 一次到同一個 PR。
