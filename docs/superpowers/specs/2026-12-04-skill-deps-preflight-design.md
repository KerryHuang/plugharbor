# skill 相依檢查與自動安裝（deps preflight）設計
> 實作前檢查：✅ 2026-12-04（內容 38f1e1f3）

- 日期：2026-12-04
- 狀態：已核准（2026-12-04）

## 意圖與起因

使用者 2026-12-04 指示：plugharbor 的 skill 用到工具或套件前，都要先檢查有沒有裝，沒裝就裝。

**事故（使用者 2026-12-04 回報）**：今天沒裝 pandoc，agent 沒有安裝，也沒有問人，自己改用其他方式解決。產出的檔案不是 skill 設計的那條路做出來的，使用者事後才知道。這說明問題不只是「沒檢查」，還有「缺件時 agent 自行繞路」。（本機 session 紀錄沒找到這段，可能發生在別台機器或別的 CLI，以使用者描述為準。）

盤點另外找到的缺陷：

- 39 個 skill 有外部相依，共 103 筆「skill × 相依」。各等級分布：
  - A（檢查並自動裝）：13 筆
  - B（檢查後給指令或退路）：73 筆
  - C（沒檢查，執行時直接失敗）：13 筆
  - D（只有文件寫要裝）：4 筆
- 實際缺陷，舉例：
  - `browser-docs:pdf-converter` 的 `verify_roundtrip.py:28` import numpy，但 SKILL.md 的安裝清單漏列了它。
  - `ui-ux:ui-ux-pro-max` 叫用的 `scripts/search.py` 在 repo 裡根本不存在。
  - `lifecycle:release` 用 gh／glab、`workspace:quality-check` 與 backend、database、desktop 用 dotnet，都完全沒檢查。
- 沒有跨 plugin 的共用機制：delivery 的 `ensure-tools.sh`、transcribe 的 `doctor`、4 份 `config.py` 的 PyYAML 提示各做各的。macOS／Linux 也沒有套件清單，只有 Windows 有 `setup/windows/install-packages.ps1`。

## 已定案（使用者裁決）

1. **安裝分級**：
   - 輕量的自動裝：venv 內的 Python 套件、npx 即時拉的工具、裝在工作目錄的 npm 套件。
   - 系統級的先問：brew／winget／apt、sudo、驅動、大檔（如 whisper 模型）。
   - 只有本人能做的，列步驟請本人處理：登入、API key、macOS 系統權限。
2. **做法**：宣告檔＋共用 preflight 腳本＋CI 守衛（另兩案見下方「做法比較」）。
3. `toolkit:transcribe` 與 `discovery:meeting-minutes` 原本的「缺件問過才裝」改照第 1 點分級：輕量的不再問，系統級的照舊要問。

## 目標

- 有外部相依的 skill，第一步都跑同一支 preflight。輕量的缺件自動補上；其他缺件用固定格式交給 agent 去問人，或請本人處理。
- 相依都要宣告，漏宣告由 CI 擋下。新 skill 漏列，例如 numpy 那種，進不了 main。
- 在 macOS、Windows、Linux 都能用；Claude Code、Codex、pi、agy 用同一套。

## 非目標

- 新機器一次裝齊全部工具（例如由所有 `deps.json` 產生 Brewfile）。宣告檔已經為這件事打好底，另案處理。
- 驗證登入、憑證是否有效。只列步驟，不檢查 token。
- 改 `setup/install.sh` 或 Windows 的套件清單。

## 反目標（做到了也算失敗）

- 缺件時 agent 自行改用替代工具或替代做法繞過（pandoc 事故）。替代路只能是 `deps.json` 寫好的 `fallback`，而且只在使用者拒絕安裝或無人值守時才走，回報要寫明「因缺 X 改走 Y」。
- 沒問就裝系統級工具、要 sudo 的東西、驅動或大檔。
- 把套件裝進系統 Python。違反 user 層規則 `python.md`（在 setup 的 home 目錄），而且 Homebrew Python 會被 PEP 668 擋下。
- 為了共用而讓 plugin 互相依賴。每個 plugin 仍然要能單獨安裝。
- skill description 變長。常駐 context 不能變胖。

## 做法比較

| 做法 | 取捨 | 結論 |
|---|---|---|
| 規範＋各 SKILL.md 自補「相依」一節 | 最快，但靠 agent 自律，正是 C／D 缺陷的成因 | 不採用 |
| **宣告檔＋共用 preflight＋CI 守衛** | 要寫腳本、14 份複本、守衛與 39 份宣告；漏列會被 CI 擋 | **採用** |
| 只補 17 筆 C／D | 改動最小，但沒有統一分級，新 skill 會再漏 | 不採用 |

## 設計

### 1. 宣告檔 `deps.json`

- 位置有兩層：
  - `plugins/<p>/skills/<s>/deps.json`：skill 自己的相依。
  - `plugins/<p>/deps.json`：plugin 層共用腳本的相依，例如 `config.py` 用的 PyYAML、`mux.py` 用的 herdr。skill 用到共用腳本時，在自己的宣告檔用 `"include": ["plugin"]` 併入。（我的決定：避免 11 份 PyYAML 宣告重複。）
- 每筆相依的欄位：

  ```json
  {
    "name": "numpy",
    "kind": "python | node | cli | mcp | plugin | credential | model",
    "tier": "auto | ask | manual",
    "optional": false,
    "check": "import numpy",
    "install": { "darwin": "...", "win32": "...", "linux": "..." },
    "fallback": "沒裝時改走哪條路（optional 時必填）"
  }
  ```

- `tier` 的判定：
  - `auto`：`python` 與 `node` 兩類，前提是裝得進工作目錄或 venv。
  - `ask`：`cli` 與 `model` 兩類，也包含任何要 brew、winget、apt、sudo 或全域安裝的項目。
  - `manual`：`credential` 與系統權限。
  - `mcp` 與 `plugin` 腳本查不到，由 agent 照 `check` 寫的方法確認（例如用 ToolSearch）。這兩類缺了一律當 `ask`。

### 2. 共用腳本 `ensure-deps.py`

- 只用標準庫，相容 Python 3.9（本機系統 Python 是 3.9）。canonical 放在 `plugins/toolkit/scripts/ensure-deps.py`，其他 13 個 plugin 各複製一份，登記進 `scripts/ci/shared-copies.json`，沿用既有的副本同步檢查。
- 用法：`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py <skill> [--check] [--json]`
  - `--check`：只檢查，不安裝。
  - 沒加 `--check` 時，`auto` 類缺件直接安裝，裝完再檢查一次。
- **Python 套件裝在哪**：每個 plugin 共用一個 venv，位置是 `${XDG_DATA_HOME:-~/.local/share}/plugharbor/venv/<plugin>`；Windows 是 `%LOCALAPPDATA%\plugharbor\venv\<plugin>`。有 uv 就用 uv 建 venv、裝套件，沒有就用 `python3 -m venv` 加 pip。腳本最後印出該 venv 的 python 路徑，skill 之後一律用這支 python 跑腳本。（我的決定：不污染系統 Python，也繞過 PEP 668。pdf-converter 現行已經在用 venv，這是把同一種做法統一起來。）
- **現有呼叫怎麼接上 venv**（我的決定）：系統 Python 已經有該套件就算就緒，不強迫改走 venv；`check` 先在系統 Python 跑。缺的時候，才把套件裝進 plugin venv。
  - 有第三方 import 的腳本，開頭加一段小 bootstrap：import 失敗且 plugin venv 存在時，用 venv 的 python `os.execv` 重新執行自己。
  - 所以 SKILL.md 與 shell 腳本裡的 `python3 …/x.py` 呼叫都不用改，`test_skill_contracts.py` 這類寫死字串的測試也不受影響。
  - bootstrap 也是共用片段，掛進 shared-copies。
  - pdf-converter 舊的 `~/.venvs/pdf-converter` 由實作者決定怎麼搬。
- **Node 套件**：用 npx 即時拉的不必裝。要 import 的套件裝進 skill 指定的工作目錄，沿用 demo-video 的做法。
- exit code（呼叫端照碼處置）：

  | 碼 | 意思 | agent 該做的事 |
  |---|---|---|
  | 0 | 全部就緒（含剛自動裝好的） | 繼續 |
  | 10 | 有 `ask` 類缺件 | 照輸出的安裝指令用 AskUserQuestion 問；同意就跑，不同意就走 `fallback`，沒有 fallback 就停 |
  | 11 | 有 `manual` 類缺件 | 把步驟轉述給本人，等本人處理完再跑一次 |
  | 12 | 只缺 optional 相依 | 照 `fallback` 降級，回報裡寫一行 |
  | 1 | 自動安裝失敗 | 附錯誤訊息回報，不重試 |
  | 2 | 宣告檔格式錯，或找不到 skill | 回報，是 plugin 的 bug |

  多種缺件同時存在時，取最嚴重的碼：1／2 ＞ 11 ＞ 10 ＞ 12。輸出一律逐項列出狀態；加 `--json` 改輸出機器可讀格式。
- `mcp`、`plugin` 兩類腳本查不到（我的決定）：輸出列在「待 agent 確認」一區，不影響 exit code。agent 照 `check` 確認，缺了就照 10 處置；optional 的照 12 處置。
- 無人值守時（`AGENT_DISPATCH_UNATTENDED=1`）：
  - 碰到 10 不問，改走 `fallback`；沒有 fallback 就停下來，把缺件寫進結果檔。
  - 碰到 11：optional 的走 fallback，其餘照樣停下來寫進結果檔（我的決定：登入與權限沒人能代辦）。

### 3. SKILL.md 的寫法

有 `deps.json` 的 skill，在流程第一步加一行固定句型：

> 先跑 `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py <skill>`，單獨一次呼叫：不串接其他指令、不與其他工具並行，看到 exit code 照 `${CLAUDE_PLUGIN_ROOT}/references/deps-preflight.md` 處置後才繼續。

處置表放進 `references/deps-preflight.md`，同樣各 plugin 一份，掛進 shared-copies。description 不改。

`deps-preflight.md` 要明寫禁止事項：preflight 不是 0 時，不准自己找替代工具，例如沒有 pandoc 就改用 python-docx 或 LibreOffice 硬轉。只能照碼處置。執行到一半才撞到沒宣告的缺件時，也要停下來問人，事後補進 `deps.json`。

### 4. CI 守衛（加在 `scripts/ci/validate.py`）

1. 有 `deps.json` 的 skill，SKILL.md 必須含上面那行固定句型；反過來，有那行句型就必須有 `deps.json`。
2. `deps.json` 結構驗證：必填欄位齊全、`tier` 和 `kind` 是合法值、`optional: true` 必須有 `fallback`、`include` 指向的 plugin 層宣告檔確實存在。
3. **漏宣告偵測**：
   - Python：掃 skill 自己的 `scripts/`，以及 plugin 層被它呼叫的 `scripts/` 裡的 `.py`，用 `ast` 取出頂層與函式內的 import，扣掉標準庫和相對 import，剩下的都必須有宣告。標準庫清單：CI 是 3.12，可以用 `sys.stdlib_module_names`；本機 3.9 改用一份內建清單當退路。
   - Node：`.mjs`／`.js` 裡非 `node:`、非相對路徑的 import／require 都必須有宣告。
   - CLI：只抓明確的呼叫形式，包括 `shutil.which("x")`、`command -v x`、`subprocess` 第一個參數是字面字串的 `["x", ...]`，再扣掉基本環境白名單（python3、node、git、bash、sh、curl）。
   - 命中但沒宣告時報錯，錯誤訊息附修法：「在 `<skill>/deps.json` 加上 `<name>`（kind、tier 見 references/deps-preflight.md）」。
4. 守衛本身要有測試，加進既有的 `scripts/ci/test_validate.py`（CI 已在跑）：一份漏宣告的範例必須被擋下，一份完整宣告的範例必須通過。

### 5. 遷移（分批，每批一個 PR，各自 bump）

逐筆盤點清單見附件 `2026-12-04-skill-deps-inventory.md`。實作計畫只把第 1 批寫細，第 2 到 4 批留大綱，等第 1 批的機制落地後再各寫各的計畫（我的決定）。

1. **機制**：`ensure-deps.py`、`deps-preflight.md`、守衛與測試，再拿 PyYAML（4 份 `config.py`、10 個 skill）當第一批宣告。守衛先只對有 `deps.json` 的 skill 生效。
   - 10 個 skill（以 SKILL.md 或其 references 呼叫 `scripts/config.py` 為準）：discovery `meeting-minutes`；lifecycle `implement`、`spec`、`spec-check`、`qa-verify`；tickets `ticket-create`、`ticket-ops`、`ticket-reply`、`ticket-report`、`triage`。
   - toolkit `retrospective` 的選配 PyYAML 不走 `config.py`，留到第 2 批。
   - delivery `operation-manual` 也呼叫 `config.py`，但它另用 annotate、build-manual-pdf 等腳本，一接上守衛就得宣告 PyMuPDF、Pillow、pandoc 等十幾項，和 `ensure-tools.sh` 重疊，所以移到第 3 批一起收編（實作者決定，2026-12-04）。delivery 的 `config.py` 是 4 份副本之一，第 1 批照樣加 bootstrap。
   - tickets `ticket-ops` 的 `reconcile.py` 以 `subprocess.run(["gh", ...])` 呼叫 gh，守衛會抓到，第 1 批就宣告 gh（tier ask、optional，fallback 寫明只有 github 後端需要；使用者 2026-12-04 裁決，避免 Linear／Jira 專案被要求裝用不到的工具）。
   - 共用檔（`ensure-deps.py`、bootstrap、`deps-preflight.md`）第 1 批只複製到用得到的 plugin；其他 plugin 在接上第一份 `deps.json` 的那一批再複製（實作者決定，避免沒用到的 plugin 也要 bump）。
2. **補 C／D 缺陷**，涵蓋 17 筆：
   - pdf-converter 補 numpy。
   - gh、glab 用於 release、ticket-ops、cleanup-audit。
   - dotnet 與 dotnet-ef／efcpt 用於 backend、database、desktop、quality-check。
   - annotate 的 Pillow。
   - `make-docx-reference.py` 的 pandoc。
   - whisper 模型標成 `ask`。
   - Windows 的 soundcard 路徑目前沒開放，不處理。
   - ui-ux-pro-max 那支不存在的 `search.py`，這批只回報給使用者裁決，不自行補寫或刪除。
   - 第 2 批定案（2026-12-04，寫計畫時）：
     - 接上 preflight 的 skill：browser-docs `annotate-screenshot`（Pillow，auto）；lifecycle `release`（gh、glab）、`cleanup-audit`（gh）；backend `unit-testing`（dotnet）；database `migration`（dotnet、dotnet-ef）、`orm-sync`（efcpt）；desktop `build-publish`（dotnet）；workspace `quality-check`（dotnet）。
     - gh、glab、dotnet、dotnet-ef、efcpt 一律 tier ask、optional，fallback 寫明只有對應的 remote 或 .NET 專案才需要；需要時互動問安裝、無人值守停下寫進結果檔（比照使用者對 ticket-ops gh 的裁決）。例外：cleanup-audit 的 gh 在無人值守時沿用 SKILL.md 既有退路（跳過比對、報告頭註明「未比對既有票」），不停下，維持現行行為（實作者決定）。
     - dotnet、dotnet-ef、efcpt 的安裝不寫死版本：依專案的 TargetFramework／EF Core 主版號選，對照 `plugins/database/references/orm/ef-core.md`；efcpt 的 `--version` 會以 exit 1 結束，`dotnet tool list -g` 只看登記、不保證 PATH 找得到，check 改用 `shutil.which('efcpt')`（實作者決定）。
     - skill 層宣告只在 plugin 層有 `deps.json` 時才寫 `include`。
     - pdf-converter 的 numpy 只補進它現有的檢查與安裝清單；它一接上守衛就要宣告 9 項、和自己的 venv 重疊，整體改走 `ensure-deps.py` 留到第 3 批（實作者決定）。
     - whisper 模型與 `make-docx-reference.py` 的 pandoc 移到第 3 批，和 transcribe `doctor`、operation-manual `ensure-tools.sh` 一起收編（實作者決定）。
     - ui-ux-pro-max：使用者裁決刪掉 SKILL.md 的 CLI 工作流程一節、`references/cli-workflow.md`，以及 plugin README 的對應說明。
     - 探測時看到的守衛誤報（Windows 專屬標準庫 winreg、msvcrt；平台 CLI 如 ps、taskkill、cygpath）列入第 4 批前的待辦。
3. **收編既有機制**：delivery 兩支 `ensure-tools.sh`、transcribe／advisor 的 `doctor`、pdf-converter 的 import 驗證、graphify 的安裝，全部改走 `ensure-deps.py`。同時改 transcribe 與 meeting-minutes 的「問過才裝」條文。
   - 第 3 批定案（2026-12-09，實作與審查時）：
     - 接上 preflight 的 skill：delivery `operation-manual`、`demo-video`；transcribe `transcribe`；doc-convert `pdf-converter`；graphify `graphify`。discovery `meeting-minutes` 的錄音流程改照分級。
     - 舊機制：兩支 `ensure-tools.sh`、`transcribe.py doctor` 刪除；`advisor.py doctor` 保留聲音與裝置實測，安裝類項目改問 `ensure-deps.py --check --json`；demo-video 的 playwright-core 留在 `prepare-workdir.sh`（裝在影片工作目錄，不進 `deps.json`，避免改到專案的 `package.json`）（實作者決定）。
     - 同一支腳本要用的 Python 套件放同一筆宣告：plugin venv 看不到系統套件，拆開會出現「系統有一半、venv 有另一半」（實作者決定）。
     - 直譯器：SKILL.md 先實跑挑出可用的 `python3`／`python`，相依檢查與後續腳本沿用同一支；pdf-converter 用 `pick_python.py` 驗整組套件後才挑，不因 venv 存在就改用（審查第 1 輪）。
     - transcribe 的轉錄套件（mlx-whisper／faster-whisper）照 venv 套件 auto 安裝；whisper 模型 `kind: model`、`tier: ask`。graphify 的影音相依另放 `skills/graphify/video-deps.json`（套件 auto、模型 ask，皆選配；模型 check 用上游 `download_model(local_files_only=True)` 解析名稱），由 `video_preflight.py` 在偵測到影音檔時才處置，裝不起來就跳過影音、只處理文字；PyAV 鎖 `<17`（faster-whisper 1.2.1 與 PyAV 19 不相容）（審查第 2 輪，實作者決定放法）。
     - 守衛：加 CLI 別名（chrome、soffice）、平台內建指令（ps、tasklist、taskkill、say、system_profiler）、3.9 退路的 msvcrt／winreg、`soundcard` 逐檔例外；`ffprobe` 不設別名、獨立宣告（審查第 1、2 輪）。
     - graphify 在 python3 低於 3.10 的機器自動安裝失敗，SKILL.md 寫明手動處置；不改 canonical 去挑新版 Python。
     - 指令裡的直譯器與腳本路徑一律加引號；守衛固定句型 `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py <skill>` 沒加引號，留待第 4 批評估。
4. **守衛全面開啟**：所有 skill 都要接受漏宣告偵測。沒有外部相依的 30 個 skill 不需要 `deps.json`；偵測沒命中就算通過。
   - 第 4 批定案（2026-12-09，實作時）：
     - 補宣告：browser-docs `live-drive`（npx、chrome-devtools MCP）；toolkit `agent-dispatch` 與 workspace `unattended`（herdr、herdr-app、hc，ask＋optional，不在該終端裡屬正常、不詢問安裝）；`unattended` 另有選配 gh（`area_queue.py`）。
     - 誤報改守衛：白名單加 osascript、cygpath；notify-send 只逐檔豁免兩份 `self-rotate.sh`。寫進 `sys.path` 的路徑指到同 plugin 某 skill 的 `scripts/` 時，那裡的非測試模組算本地模組，被匯入的腳本一併掃描，外部相依由匯入端 skill 宣告（審查第 1 輪）。
     - 延後宣告檔：`skills/<skill>/<用途>-deps.json`，同樣做格式與漏宣告檢查、不支援 `include`、檔名要被引用；項目只算給引用該檔名的腳本（審查第 1 輪）。
     - 固定句型的腳本路徑加引號（實測含空白的路徑原寫法回 exit 2）：`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py" <skill>`。

驗收：每批跑 `python3 scripts/ci/validate.py` 與 CI 全套測試；`ensure-deps.py` 的 exit code 用暫存 venv 實測 0、10、12、1 各一次；挑一個 skill 用 `claude -p --plugin-dir` 端對端跑一次。

## 留給實作者

- `deps.json` 個別項目的 check 字串與各平台安裝指令。
- 守衛 CLI 偵測的白名單細節，以及內建標準庫清單怎麼產生。
- 各批的版號級距：每批都是 feat，所以 minor。

## 驗收

第 1 批的驗收案例。第 2～4 批各自的計畫再補。

### AC-01 validate.py 與 CI 全套通過 [cli]
#### 步驟
1. 在 repo 根目錄跑 `python3 scripts/ci/validate.py`
2. push 分支後看 GitHub Actions 的 validate workflow
#### 預期
- validate.py exit 0
- CI 的 validate workflow 全部步驟綠燈

### AC-02 全部就緒時 exit 0 [cli]
#### 步驟
1. 在已裝 PyYAML 的 Python 環境跑 `python3 plugins/lifecycle/scripts/ensure-deps.py spec --check`
#### 預期
- exit code 是 0
- 輸出逐項列出 PyYAML 為就緒

### AC-03 auto 類缺件自動裝進 plugin venv [cli]
#### 步驟
1. 設 `XDG_DATA_HOME` 指向暫存目錄，用沒有 PyYAML 的暫存 venv 的 python 跑 `ensure-deps.py spec`
2. 再用同一支 python 跑 `plugins/lifecycle/scripts/config.py get spec.dir`
#### 預期
- 第 1 步 exit 0，PyYAML 裝在暫存目錄下的 `plugharbor/venv/lifecycle`，系統 Python 沒被安裝任何套件
- 第 2 步經 bootstrap re-exec 到 plugin venv，印出 `docs/superpowers/specs`

### AC-04 ask 類缺件回 10 [cli]
#### 步驟
1. 用一份含不存在 CLI（tier ask）的測試宣告檔跑 `ensure-deps.py`
#### 預期
- exit code 是 10
- 輸出含該項的安裝指令

### AC-05 只缺 optional 回 12 [cli]
#### 步驟
1. 用一份只含 optional 且缺件項目（附 fallback）的測試宣告檔跑 `ensure-deps.py`
#### 預期
- exit code 是 12
- 輸出含該項的 fallback

### AC-06 自動安裝失敗回 1 [cli]
#### 步驟
1. 用一份含不存在的 Python 套件（tier auto）的測試宣告檔跑 `ensure-deps.py`
#### 預期
- exit code 是 1
- 輸出含安裝失敗的錯誤訊息

### AC-07 漏宣告被守衛擋下 [cli]
#### 步驟
1. 跑 `python3 scripts/ci/test_validate.py`，其中一份範例 skill 的腳本 import 了未宣告的第三方套件，另一份宣告完整
#### 預期
- 漏宣告的範例被判錯，錯誤訊息含「在 `<skill>/deps.json` 加上 `<name>`」
- 宣告完整的範例通過

### AC-08 端對端：skill 第一步跑 preflight [cli]
#### 步驟
1. 用 `claude -p --plugin-dir plugins/lifecycle` 叫用一個接上 preflight 的 skill（例如 spec-check）
#### 預期
- transcript 裡第一個工具呼叫是 `ensure-deps.py`，exit 0 後才繼續原流程

### AC-09 版號與 CHANGELOG 同步 [cli]
#### 步驟
1. 檢查本批改到的每個 plugin 的 `plugin.json`、`marketplace.json`、根 README、CHANGELOG
#### 預期
- 各 plugin 版號都是 minor bump，三處一致
- CHANGELOG 最上方新條目含「起因」


### B2-01 第 2 批：validate.py 與 CI 全套通過 [cli]
#### 步驟
1. 在 repo 根目錄跑 `python3 scripts/ci/validate.py`
2. 看第 2 批 PR 的 validate workflow
#### 預期
- validate.py exit 0
- CI 的 validate workflow 全部步驟綠燈

### B2-02 第 2 批：annotate 缺 Pillow 時自動裝進 browser-docs venv [cli]
#### 步驟
1. 設 `XDG_DATA_HOME` 指向暫存目錄，用沒有 Pillow 的暫存 venv 的 python 跑 `plugins/browser-docs/scripts/ensure-deps.py annotate-screenshot`
2. 再用同一支 python 跑 `plugins/browser-docs/scripts/annotate.py` 處理一份最小 spec.json
#### 預期
- 第 1 步 exit 0，Pillow 裝在暫存目錄下的 `plugharbor/venv/browser-docs`
- 第 2 步經 bootstrap re-exec 到 plugin venv，產出 `-annotated.png`，呼叫端 python 仍沒有 Pillow

### B2-03 第 2 批：沒有 dotnet 時 .NET 類 skill 回 12 並附退路 [cli]
#### 步驟
1. 以只含 `/usr/bin:/bin` 的 PATH 跑 `ensure-deps.py build-publish`、`unit-testing`、`migration`、`orm-sync`、`quality-check`
#### 預期
- 五個都是 exit 12
- 輸出含「.NET 專案才需要」的 fallback

### B2-04 第 2 批：沒有 gh、glab 時 release 與 cleanup-audit 回 12 並附退路 [cli]
#### 步驟
1. 以只含 `/usr/bin:/bin` 的 PATH 跑 `plugins/lifecycle/scripts/ensure-deps.py release` 與 `cleanup-audit`
#### 預期
- 兩個都是 exit 12
- release 的輸出含 gh 與 glab 各自的 fallback

### B2-05 第 2 批：pdf-converter 的檢查與安裝清單含 numpy [cli]
#### 步驟
1. 讀 `plugins/browser-docs/skills/pdf-converter/SKILL.md` 的「執行環境」一節
#### 預期
- 開跑前驗證的 import 指令含 `numpy`
- `uv pip install` 與 `pip install --user` 的套件清單都含 `numpy`

### B2-06 第 2 批：ui-ux-pro-max 不再引用不存在的 CLI [cli]
#### 步驟
1. 跑 `git grep -n "search.py\|cli-workflow" -- plugins/ui-ux ':!plugins/ui-ux/CHANGELOG.md'`
#### 預期
- exit 1、沒有輸出（CHANGELOG 的歷史條目不算）
- `plugins/ui-ux/skills/ui-ux-pro-max/references/cli-workflow.md` 不存在

### B2-07 第 2 批：端對端，preflight 單獨先跑 [cli]
#### 步驟
1. 用 `claude -p --plugin-dir plugins/desktop` 叫用 `/desktop:build-publish`
#### 預期
- 第一個 tool_use 是單獨的 `ensure-deps.py build-publish`，結果回來後才有下一個工具呼叫

### B2-08 第 2 批：版號與 CHANGELOG 同步 [cli]
#### 步驟
1. 檢查本批改到的每個 plugin 的 `plugin.json`、`marketplace.json`、根 README、CHANGELOG
#### 預期
- 接上 preflight 的 plugin 是 minor bump，只改文件或腳本的是 patch，三處一致
- CHANGELOG 最上方新條目含「起因」
