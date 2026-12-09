---
name: live-drive
description: "透過瀏覽器 MCP 操作執行中的系統：重現問題、跑 e2e、探索現況；正式環境禁止異動操作。觸發：「重現這個 bug」「用實機操作」「跑一次 e2e」。"
argument-hint: "<investigate|e2e|explore> [目標/URL]"
---

# Live-Drive — 實機驅動(瀏覽器操作運行中系統)

> 非 Claude Code（如 Pi）執行時，先讀 `../../references/harness-terms.md`（相對本檔實體路徑：symlink 先 `realpath`，同目錄有 `.plugharbor-root` 就以其內容為 plugin 根；Claude Code 為 `${CLAUDE_PLUGIN_ROOT}/references/harness-terms.md`，照字面執行可略過），把 Claude 專屬工具與路徑換成對應項。

透過瀏覽器 MCP（`--isolated`；e2e 用 Playwright、其餘用 chrome-devtools，分工見 `${CLAUDE_PLUGIN_ROOT}/references/browser-tooling.md`）連到一個正在跑的 web 系統,登入、導頁、操作、截圖、看 console/network,依**模式**產出對應成品。

> 分工:需要**實機驅動/蒐證**時用本 skill;純讀文件或讀程式碼的分析不需要開瀏覽器。本 skill 只負責蒐證與產出報告,後續的開票、寫需求、寫測試由使用者決定,結尾只**建議交棒**。

## 輸入參數

```
$ARGUMENTS → <mode> [目標/URL]
```

| 參數 | 必填 | 說明 |
|------|------|------|
| `mode` | 否 | `investigate` / `e2e` / `explore`;未給時先 `AskUserQuestion` 問模式——依任務脈絡把最合適的模式放第一位標「(推薦)」,一行理由寫進 description |
| `目標/URL` | 否 | 目標系統 URL、票號、模組或流程名;URL 未給時先讀**登入設定檔**的 `live-drive-url`,仍無才詢問使用者 |

互動詢問用 `AskUserQuestion`,建議選項置首並標「(推薦)」;路徑/憑證等自由文字輸入除外。

## Task 0: 前置(每次必做)

0. **相依檢查**：先跑 `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py" live-drive`，單獨一次呼叫：不串接其他指令、不與其他工具並行，看到 exit code 照 `${CLAUDE_PLUGIN_ROOT}/references/deps-preflight.md` 處置後才繼續。
1. **定位登入設定檔**(**派工前必做**):依序試——① workspace `CLAUDE.md` 明文指定的路徑
   (如「先讀 `.claude/live-drive.local.md`」) → ② repo 根的 `CLAUDE.local.md`。
   **兩者都要實際 `ls` 驗存在**,不要憑慣例假設檔名。
2. **確認模式與目標**:模式缺 → `AskUserQuestion`(附推薦,見輸入參數表);目標/URL 缺 →
   讀 Task 0 第 1 項定位到的設定檔,仍無以文字詢問(自由文字輸入)。
3. 若 TodoWrite 可用,建任務清單:1. 安全判定 2. 派工 3. 判讀與交棒。

> **主 session 不載入瀏覽器工具、不開瀏覽器。** 連線、登入、操作、截圖全部由
> `browser:browser-surveyor` 執行——畫面快照與 network 封包對「判讀與交棒」毫無用處,
> 卻會把主 context 擠爆,那正是這支 agent 存在的理由。

## 流程

### 1. 安全判定(派工前必做,**主 session 的責任**)

先跑 `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/browser-doctor.py --host <claude|codex> --need <工具>`（Claude Code 帶 `--host claude`、Codex 帶 `--host codex`；預設 `both` 會因另一邊沒註冊而誤擋）。看最後一行：

| 模式 | `--need` | 最後一行 `FAIL` 時 |
|------|------|------|
| `e2e` | `playwright` | `chrome-devtools` 那行是 `OK` → 走退路（派工 `browser: chrome-devtools`），告知使用者並在報告註明「退路：不產 spec」；否則停 |
| `investigate`／`explore` | `chrome-devtools` | 停 |

停的時候照它印的標準寫法請使用者改註冊後重啟 session。

由 URL 判環境,依 `${CLAUDE_PLUGIN_ROOT}/skills/live-drive/references/safety.md`:

- 專案指定的可寫環境（沒指定時預設 `-test` / `-staging` / `localhost` / `127.0.0.1`）→ 允許完整操作
- 命中 **production / 正式站網域** 或**判不準** → **降唯讀**(只導頁＋截圖)

<law>
**正式環境唯讀**:命中 production 或無法確認環境時,一律降為唯讀,禁止任何變更動作,
除非使用者於該次顯式授權。
**破壞性操作確認**:刪除/批次/不可逆送出,即使在 test/staging 也先 `AskUserQuestion` 確認（e2e 的 `allow_submit` 授權題視同確認，範圍見 Step 2）。
**判定結果必須明寫進派工 prompt**——agent 拿不到本檔的 `<law>`,它會自己再判一次,
但主 session 的判定是第一道閘,不可省略。
</law>

這一步**不派工**:環境該不該動是政策決定,是主 session 的職責。

### 2. 派 `browser-surveyor` 執行

> chrome-devtools 模式同 session 可平行派多個瀏覽器 agent，各給不同 `isolated_context`；Playwright 沒有分頁 id，一律依序派（含其他用 Playwright 的 agent）。

依模式對應 agent 的 `mode`,一次派工跑完連線、登入、操作與蒐證:

| 本 skill 模式 | agent `mode` | 派工重點 |
|------|------|------|
| `investigate` | `investigate` | 給重現步驟;要求逐步記 console/network 原文與前後截圖 |
| `e2e` | `investigate` | **給斷言清單**;要求逐項記「預期 X / 實際 Y」,**判定 pass/fail 留給主 session** |
| `explore` | `survey` | 給要探的流程;要求記邊界、隱含規則、非預期行為 |

```
subagent_type: "browser:browser-surveyor"
prompt: |
  mode: {對照上表}
  url: {目標 URL}
  env_class: {Step 1 的判定結果}
  readonly: {true/false —— Step 1 判定,判不準一律 true}
  credentials: {Task 0 定位到的登入設定檔絕對路徑}
  targets:
    - {逐項:怎麼到達、要看什麼}
  out_file: {workspace 根}/.tmp/live-drive/{session}/evidence.yml
  shot_dir: {workspace 根}/.tmp/live-drive/{session}/shots
  focus: {本次關心什麼}
  spec_input: {workspace 根}/.tmp/live-drive/{session}/spec-input.json   # 只有 e2e 用
  pii_file: {workspace 根}/.tmp/live-drive/{session}/pii-values.local.txt   # 只有 e2e 用
  viewport: {專案指定的尺寸；沒指定填 1680x1000x2；`browser: playwright` 時不適用，由 MCP 註冊決定}
  isolated_context: live-drive-{session}   # 見下
  browser: {playwright|chrome-devtools}   # 只有 e2e 給 playwright（Step 1 決定），其餘 chrome-devtools
  allow_submit: {true/false}              # 只有 e2e 可能 true，見下
```

**e2e 的 `{session}`** 用流程名的 ASCII slug：它也是產出 spec 的檔名。

**`allow_submit`** 預設 `false`。只有 e2e、Step 1 判定環境可寫、且主 session 先用 `AskUserQuestion` 列出會送出／儲存資料的 targets（含過帳、結案、拋轉這類不可逆送出；註明重跑 spec 會再寫一次）並經同意，才給 `true`。沒有要送出的 target 就不問。刪除、批次、寄信、付款不在授權範圍。

**授權逐 target**：`targets` 裡經同意要送出的項目開頭標「（送出）」，與 `AskUserQuestion` 列的一致；沒標的 target surveyor 遇送出就停。派工前先 `rm -f <spec_input> <pii_file>`，避免讀到上一輪的舊檔。

**`isolated_context` 是預設帶的,不是選用。** 以下是 chrome-devtools 的情形（Playwright 見 browser-tooling.md「Playwright MCP 隔離」，`viewport` 由註冊決定）：同 session 派多個 agent 時它們共用同一個 Chrome,
`new_page` 帶 `isolatedContext: "<名字>"` 才各有自己的 cookie jar(同帳號也互不踢)。
⚠ 代價是**不沿用既有登入,要自己登一次**;它不擋分頁互見,每次呼叫帶自己的 `pageId` 那條照舊,
開頁後第一件事 `emulate`（尺寸見派工的 `viewport`，預設 `1680x1000x2`）。細節見 `${CLAUDE_PLUGIN_ROOT}/references/browser-tooling.md`。

**截圖落地**:`chrome-devtools` 截圖只能寫 workspace roots 內 → 一律先落
`.tmp/live-drive/<session>/`,交付 repo 可能在 workspace 外,由主 session 於 Step 3 複製。

> 連不上先照 Step 1 的指令再跑一次 doctor，照它印的標準寫法改註冊後重啟 session。
> 細節見 `${CLAUDE_PLUGIN_ROOT}/skills/live-drive/references/browser-bootstrapping.md`。

### 3. 判讀、產出與交棒

讀 agent 產出的 `evidence.yml`(**不要 Read 截圖進 context**,除非要放進交付物),
依 `${CLAUDE_PLUGIN_ROOT}/skills/live-drive/references/modes.md` 對應模式的產出模板收斂:

| 模式 | 主 session 做什麼 | 產出 | 交棒 |
|------|------|------|------|
| `investigate` | 從證據推根因 | bug 重現報告 | → 貼進票務系統或回覆票(使用者決定) |
| `e2e` | **逐項判 pass/fail** → `--pass` 只收通過的 target 跑 `emit_spec` → 跑一次 spec → 報告（見下） | 執行報告＋spec | → spec 已寫進專案（或 `.tmp`），是否 commit 由使用者決定 |
| `explore` | 歸納邊界與隱含規則 | 現況行為分析 md | → 交給使用者作為需求探索或現況文件的輸入 |

#### e2e：產 spec

`browser: chrome-devtools`（退路）→ 不做本節，報告寫「退路：不產 spec」。下文 `<ws>`＝workspace 根的絕對路徑、`<設定檔>`＝Task 0 定位到的登入設定檔、`<shot_dir>`＝派工的 `shot_dir`、`<spec_input>`＝派工的 `spec_input`、`<pii_file>`＝派工的 `pii_file`、`<live-drive-url>`＝本次派工的目標網址（參數給的 URL，沒給才是設定檔的 `live-drive-url`）。

**0. 檔案要在**：`<spec_input>` 不存在 → 不產 spec，報告寫「surveyor 未產 spec-input.json」，不在別處搜尋。

**1. 帳密落檔檢查**（surveyor 回報後、任何步驟讀 `<spec_input>` 或跑 `emit_spec` 前；值只經 shell 內建與管線傳遞，不回顯、不進指令引數）：

```bash
(ok=1; for K in username password; do
  V="$(sed -n "s/^live-drive-$K: *//p" <設定檔> | tr -d '\r' | sed "s/[[:space:]]*$//; s/^[\"']//; s/[\"']$//")"
  if [ -z "$V" ]; then echo "MISSING $K"; ok=0; continue; fi
  if [ "$(printf '%s\n' "$V" | wc -l)" -gt 1 ]; then echo "ERROR $K（設定檔有多行同鍵）"; ok=0; continue; fi
  if [ "$K" = username ]; then printf '%s\n' "'$V'" "\"$V\"" "\`$V\`"
  else printf '%s\n' "$V"; printf '%s\n' "$V" | sed -e 's/\\/\\\\/g' -e "s/'/\\\\'/g"
  fi | sed -e 'p' -e 's/\\/\\\\/g' -e 's/"/\\"/g' | grep -qF -f - <spec_input>
  case $? in 0) echo "LEAK $K"; ok=0;; 1) echo "CLEAN $K";; *) echo "ERROR $K"; ok=0;; esac
done; [ "$ok" = 1 ])
```

exit 0（兩行都是 `CLEAN`）才往下。帳號只比對帶引號的字面值，密碼比對原文與 JS 跳脫寫法，兩者都再加 JSON 跳脫版。`MISSING`（取不到值）或 `ERROR`（讀不到檔）＝沒檢查到，停下補齊再跑。`LEAK` → 停：只把命中的寫法換成 `process.env.LIVE_DRIVE_USERNAME`／`_PASSWORD`（用腳本、值經環境變數帶入，不 Read 該檔以免回顯；或重派 surveyor），重跑本檢查。

**2. 收 spec**（沒有任何通過的 target → 跳過）：

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/live-drive/scripts/emit_spec.py <spec_input> --pii <pii_file> --pass <通過的 id，逗號分隔> --project <ws> --base-url <live-drive-url> --fallback-dir <ws>/.tmp/live-drive/<session>/spec --secrets <設定檔> --prefix live-drive
```

- exit 1（沒有可用的 codegen、偵測到帳密或主機名稱等）→ 跳過，報告寫明腳本印的原因；不手改輸入硬產。
- exit 4（產出含個資清單的值）→ 停，不產 spec；報告「產出的 spec」節列命中位置（target id、清單行號，不列值）。
- exit 3（同名檔內容不同）→ `AskUserQuestion` 附腳本印的 diff 問是否覆寫；同意才加 `--force` 重跑。
- 印 `NO_PLAYWRIGHT`（spec 落在 `.tmp`）→ 不跑測試，報告問要不要初始化 Playwright；不自行 `npm init playwright`。

**3. 跑一次 spec**：先讀 `<config>`（`<ws>/playwright.config.{ts,js,mjs,cjs}`）的 `baseURL`（不算註解；含 `projects` 內的）：完全沒有，或每一處都讀 `process.env.BASE_URL` → 可重跑；否則（寫死、讀別的變數、判不出）→ **不重跑**，報告寫「專案 config 自訂 baseURL，未重跑」。可重跑時（`<spec>` 取 `WROTE` 那行；帳密只經命令替換帶入，不回顯）：

```bash
LIVE_DRIVE_USERNAME="$(sed -n 's/^live-drive-username: *//p' <設定檔> | tr -d '\r')" LIVE_DRIVE_PASSWORD="$(sed -n 's/^live-drive-password: *//p' <設定檔> | tr -d '\r')" BASE_URL=<live-drive-url> npm --prefix <ws> exec -- playwright test --config <config> <spec> --reporter=line --trace off --output <ws>/.tmp/live-drive/<session>/pw-results
```

**4. 報告**：寫 spec 的相對路徑、通過／失敗數、失敗的 target，跳過時寫原因；不貼含輸入值的 call log。紅燈不改 spec。收進 spec 的「（送出）」target 列為「重跑會建立／修改的資料」清單（id、標題），註明「本輪重跑已執行一次、需要時請自行清理」，不另提問。個資只靠 `--pii` 清單檢查，註明「清單只涵蓋 agent 認出的個資」。spec 不自行 commit。

**收尾條件**(全部成立才算完成):證據檔存在且 `_meta.targets_failed` 已處理、
產出檔已寫到指定路徑、`.tmp/live-drive/<session>/` 的暫存已依需要複製或清理、
交棒對象已明確告知使用者；e2e 另須 spec 已產出並重跑，或報告寫明為何跳過。

**瀏覽器收尾**:agent 只關自己的分頁;主 session 若為本次手動起過任何 Chrome,在回報完成的同一輪關掉並驗證(無 `puppeteer_dev_chrome_profile` 殘留行程)。

## Red Flags

**禁止捷徑**:主 session 自己開瀏覽器(一律派 `browser-surveyor`)、改派 `general-purpose` 頂替(它繼承主 session 的模型,瀏覽器操作量大,成本遠高於專用 agent)、單次派工塞超過 8 個 targets(agent 有 150 次工具呼叫的 context 預算,超過會停下要你拆批)、把 agent 回傳的截圖與
network 原文 Read 進主 context(隔離失效)、**跳過 Step 1 安全判定直接派工**(agent 會降唯讀,
該操作的畫面拍不到,且主 session 放棄了自己的把關責任)、在 production 做變更動作、
把截圖直接寫到 workspace 外(工具會拒絕,必先落 `.tmp/` 再複製)、把帳密寫進產出文件、Playwright 模式並行派兩個 surveyor(沒有分頁 id,會互踩)。

## References

- `${CLAUDE_PLUGIN_ROOT}/agents/browser-surveyor.md` — 實機勘察 agent(Step 2 派它;環境安全在其定義內獨立再判一次)
- [browser-bootstrapping.md](references/browser-bootstrapping.md) — MCP 連線、連線排錯、登入、截圖落地
- [modes.md](references/modes.md) — 三模式觀察重點與產出模板
- [safety.md](references/safety.md) — 環境判定與唯讀降級
