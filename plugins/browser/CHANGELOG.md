# Changelog

格式：每次改動 `skills/`、`agents/`、`references/`、`templates/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。


## [0.11.1] - 2026-12-28

起因：2026-12-28 用 Codex 0.180.0 實測，`codex exec -s workspace-write` 開新分頁被核准政策擋下，與文件寫的「不需 approval」不符。
- fix：`browser-setup.md` 改正 Codex 非互動模式的核准說明，補上 `default_tools_approval_mode` 的寫法與使用範圍。

## [0.11.0] - 2026-12-28

起因：使用者 2026-12-28 反映除錯用的 Chrome 視窗會打斷工作，也和自己的 Chrome 分不清。
- feat：chrome-devtools 標準註冊加上 `--headless`（文件、`browser-doctor` 提示、`live-drive` 的 deps 同步）。實測 `emulate` 1680x1000x2 與截圖 3360×2000 不受影響。
- docs：新增「偶爾要看畫面」，用 `claude --mcp-config` 以同名設定臨時改開 Chrome for Testing 視窗。

## [0.10.0] - 2026-12-28

起因：使用者 2026-12-28 安裝 ego-lite，要求 agent 用瀏覽器時不跟人搶、也不互搶；它附的 skill 要求一律優先用它，與現有分工衝突。
- feat：分工表新增 ego-lite，需要使用者既有登入的後台優先用它，沒裝才由主 session 用 Claude in Chrome；補上只看公開網頁的一列。
- docs：新增 ego-lite 一節，寫安裝偵測、Space 共用登入的實測結果，以及 Codex、agy 的已知限制。

## [0.9.3] - 2026-12-21

- 起因為健檢發現雙 project 會重複送出，無斷言的操作會假通過，登入密碼出現在 MCP 回應。限次回放只執行有逐字預期的案例，按實際結果回報。登入改用本機秘密代號，統一唯讀判斷與輸出路徑。

## [0.9.2] - 2026-12-16

- fix：起因是帳密落檔檢查與重跑讀到不同值。共用登入設定解析，處理 CRLF、成對引號及尾端空白，拒絕缺值和重複鍵。

## [0.9.1] - 2026-12-09

起因：PR #124 總審複審實測，密碼欄 fill 一段、別欄輸入、回密碼欄補完時，分段密碼檢查放行。
- fix：`emit_spec.py` 的分段輸入檢查加上依 locator 分開的累積（fill 重設該欄、Backspace 刪該欄末字），原本不分欄的全域累積保留，兩層任一含密碼就擋；陳述式起點認 `;`、`=> {`、`await`（缺分號也切得開）；陳述式片段括號不平衡（如 `(await page.$(..)).type`、`Promise.all([..])`）、判讀不到 locator 與 `page.keyboard` 的輸入算進每一欄（含之後才出現的欄），每欄存候選字串集合（判讀不到的 fill 也當每一欄的候選），判讀不到的 Backspace 刪與不刪兩種都留，候選超過 64 個就拒絕（fail-closed）。已知限制：同一欄用兩種 locator 寫法、中間夾別欄輸入時可能漏擋（需判斷兩個 locator 是同一欄）。

## [0.9.0] - 2026-12-09

起因：使用者 2026-12-09 要求把 Playwright 納入瀏覽器工具分工（設計見 `docs/superpowers/specs/2026-12-09-browser-tool-selection-design.md`）。
- feat：`browser-doctor` 新增 `--need chrome-devtools|playwright|any`，逐項回報兩個 MCP 的註冊狀態；不帶 `--need` 時輸出與行為不變。
- docs：`references/browser-setup.md` 新增 Playwright MCP 標準註冊（Claude Code、Codex）；README 補 `--need` 用法。
- feat：`live-drive` 新增 `scripts/emit_spec.py`（與 `lifecycle` 的 `qa-verify` 同一份），把 Playwright codegen 收成清掉帳密、網址相對的 spec。
- feat：`live-drive` e2e 改用 Playwright MCP，通過的 target 收成 spec 並重跑一次（含帳密落檔檢查）；沒有 Playwright 退回 chrome-devtools、不產 spec。
- feat：`browser-surveyor` 新增選填派工欄位 `browser`、`allow_submit`；可寫環境經使用者確認後可按流程裡的送出／儲存，刪除、批次、寄信、付款仍不做。
- fix：`allow_submit` 授權逐 target（`targets` 標「（送出）」，沒標的遇送出就停）；`safety.md` 新增 §5 例外 4，寫明可寫環境經授權可送出含過帳、結案、拋轉等不可逆送出，刪除、批次、寄信、付款仍禁止。
- fix（總審修正輪 1）：`emit_spec.py` 與 lifecycle 同步（`--pii` 個資清單檢查 exit 4、`fill` 後補字漏網、檔頭重跑指令、U+2028）；派工新增 `spec_input`、`pii_file` 路徑欄位，live-drive 與 surveyor 共用同一佔位，檔案不在就不產 spec；報告列「重跑會建立／修改的資料」；重跑取帳密補 `tr -d '\r'`、落檔檢查同鍵多行判 ERROR；`playwright` 時 viewport 不適用；`safety.md` §5 補「例外 4 除外」。
- fix（總審修正輪 2）：`emit_spec.py` 同 lifecycle 同步（分段輸入累積器、個資命中歸屬、exit 3 舊檔個資檢查）；surveyor 個資清單一律追加、不存在才建；移除 live-drive 已無人用的 `<shot_dir>` 佔位定義。
- docs：`references/browser-tooling.md` 的分工表改為情境分工（正本）並加 Playwright 隔離；`browser-setup.md` 兩處措辭修正。

## [0.8.0] - 2026-12-09

起因：plugin 邊界重整階段三（spec 2026-12-08-plugin-boundary-design）；邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- **BREAKING**：plugin `browser-docs` 改名 `browser`，skill／agent 叫用前綴 `browser-docs:` 改為 `browser:`。升級要跑一次 `setup/install.sh`（卸舊裝新）；`skillOverrides`、`enabledPlugins` 的舊鍵要自己改，見 `setup/README.md`「從舊名升級」。本檔以下的舊版條目是改名前的紀錄。

## [0.7.0] - 2026-12-09

起因：skill 相依檢查第 4 批（spec 2026-12-04-skill-deps-preflight-design）
- feat：`live-drive` 接上相依檢查（`npx`、chrome-devtools MCP）。
- fix：相依檢查句型的腳本路徑加引號，plugin 路徑含空白時不再斷掉（實測原寫法回 exit 2）。
- docs：`references/deps-preflight.md` 新增延後宣告檔 `<用途>-deps.json` 的規則。

## [0.6.0] - 2026-12-08

起因：plugin 邊界重整階段二（spec 2026-12-08-plugin-boundary-design）
- feat：`live-drive`／`browser-surveyor` 的可寫環境標記可由專案指定、視窗尺寸可由派工指定，預設不變。
- refactor：`live-drive/references/safety.md` 成為唯讀與按鍵規則的單一來源，寫明引用方可有的差異。
- fix：角色例外改成 §5 的編號條目（誰、什麼環境、可以做什麼、仍禁止什麼）；正式站與判不準的環境一律唯讀。

## [0.5.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- BREAKING：`pdf-converter` skill 與 `doc-fidelity-reviewer` agent 搬到獨立的 doc-convert plugin（叫用名改為 `doc-convert:pdf-converter`）。
- docs：README 的 pdf-converter 相依與清單列移到 doc-convert；`plugin.json` description 拿掉 PDF 轉檔；`references/harness-terms.md` 的 `disabled-skills.py` 改指 governance。

## [0.4.1] - 2026-12-08

起因：Windows 繁中環境下 cmd.exe 以 cp950 輸出，Python 3.15 的 UTF-8 mode 解成亂碼，看不出安裝為何失敗（2026-12-08 實測）。
- fix：`scripts/ensure-deps.py` 安裝或檢查失敗的訊息在 Windows 是亂碼：子程序輸出改讀 bytes 後逐行解碼，先試 UTF-8、不是才用 OEM code page（`errors="replace"`），安裝行為不變。

## [0.4.0] - 2026-12-04

起因：缺 pandoc 時 agent 自行繞路（2026-12-04），盤點出的第 2 批相依。
- feat(annotate-screenshot)：接上相依 preflight（`deps.json`、`scripts/ensure-deps.py`、`scripts/deps_bootstrap.py`、`references/deps-preflight.md`），缺 Pillow 時自動裝進 plugin venv；`scripts/annotate.py` 呼叫端沒有 Pillow 時改用該 venv 重跑。
- docs(pdf-converter)：「執行環境」的依賴清單、驗證與安裝指令補 `numpy`。
- fix：`scripts/ensure-deps.py` 的 cli check 以 `python3`／`python` 開頭時改用目前的直譯器（第 2 批總審）。

## [0.3.7] - 2026-12-03

起因：Windows 11（Git Bash、沒開開發人員模式）照 CI 跑完整測試有多支失敗。根因：Windows 的 which 找不到沒有副檔名的 soffice 假檔。
- test(pdf-converter)：Windows 改建 `soffice.bat`。產品行為不變。

## [0.3.6] - 2026-11-18

- fix(references): `browser-setup.md` 的 Claude Code／Codex 標準註冊加上 `--redact-network-headers`，新增一節說明遮罩範圍（白名單，回應內文不遮）和要查 header 時的暫時做法。`browser-doctor.py` 缺這個旗標時在 OK 後面加 `WARN`，不判 FAIL；STD 提示同步更新、補測試。起因：2026-11-04 公司 workspace 跑 qa-sweep 時，`get_network_request` 把真的 `Authorization: Bearer` 原樣印進 agent 輸出；2026-11-18 用 chrome-devtools-mcp 1.13.0 實測，加這個旗標後 request／response headers 改由白名單遮罩，回應內文不遮。

## [0.3.5] - 2026-11-15

- fix(references): `references/harness-terms.md` 的 pi 提問工具改為 `ask_user_question`（參數同 `AskUserQuestion`），沒有該工具或 `pi -p` 回 `no_ui` 時改純文字一次一題；lifecycle 副本同步。`pdf-converter` 的輸出位置改為「該功能規格所在目錄」，拿掉 FRD／SAD 與模組目錄的說法（lifecycle 3.0.0 已移除四份文件）。起因：2026-11-15 lifecycle 3.0.0 在 Formwright 用 pi 試用，模型照 harness-terms 找 `ask_user` 找不到；已安裝的 `rpiv-ask-user-question` 擴充註冊的是 `ask_user_question`，參數與 `AskUserQuestion` 同格式，舊寫法的 `title`／`allowMultiple` 對照也不存在。
- fix(skills): 三個 skill 開頭指向 harness-terms 的相對路徑註明從實體路徑算（symlink 先 `realpath`、複製模式讀 `.plugharbor-root`）；harness-terms 註明 plugin 根那列所有 harness 都適用、補 agy，並補 `Monitor`、`/rename` 對照；網頁工具那列不再叫 Pi 走不存在的 `mcp` gateway。lifecycle 副本同步。起因：同次 pi 試用經 `.agents/skills/` symlink 載入，讀 harness-terms 的相對路徑得到 ENOENT。

## [0.3.4] - 2026-11-10

- fix(references): `references/harness-terms.md` 的「Skill frontmatter」表補 `triggers:` 一列（Pi 上不使用）。lifecycle 與 browser-docs 兩份副本同步。起因：lifecycle 2.0.1 給 skill 加了 `triggers`，lifecycle 的 test_harness_neutral 測試要求非標準 frontmatter 欄位都要有說明，CI 因此失敗。

## [0.3.3] - 2026-11-03

- docs: harness-terms 的 `${CLAUDE_PLUGIN_ROOT}` 補 Codex／agy 專案層 symlink 載入時的 plugin 根判定（realpath 往上兩層；複製模式讀 `.plugharbor-root`）。

## [0.3.2] - 2026-11-02

- fix: `plugins/browser-docs/skills/pdf-converter/scripts/verify_roundtrip.py` 新增 `ConversionFailed`，只在 LibreOffice 轉檔失敗或逾時時以退出碼 2 結束；原本 `except RuntimeError` 過寬，fitz 的損毀 PDF 錯誤會被誤報成「轉檔失敗」。`plugins/browser-docs/skills/pdf-converter/SKILL.md` 錯誤表補上退出碼 2 的處理，並補測試。
- fix: 座標換算改為「影像寬 ÷ `innerWidth`」，不再寫死 DPR 2 乘 2（viewport 或 DPR 不同時紅框會畫錯位置）：`plugins/browser-docs/skills/annotate-screenshot/SKILL.md`、`plugins/browser-docs/references/annotate-spec.md`、`plugins/browser-docs/references/browser-tooling.md`、`plugins/browser-docs/scripts/annotate.py`。
- fix: `plugins/browser-docs/references/harness-terms.md` 補 `${CLAUDE_SKILL_DIR}`、`Skill`、`WebFetch`／`WebSearch` 三列對照（與 `plugins/delivery-flow/references/harness-terms.md` 保持一致）。
- fix: `plugins/browser-docs/agents/browser-surveyor.md` 與 `plugins/browser-docs/skills/live-drive/references/safety.md` 的 `press_key` 清空輸入框例外改為只適用可寫環境（唯讀環境不 `fill`，也就不需要清空）。
- fix: `plugins/browser-docs/README.md` 與 `plugins/browser-docs/skills/live-drive/references/browser-bootstrapping.md` 寫出登入設定檔確切鍵名 `live-drive-url`、`live-drive-username`、`live-drive-password`。
- fix: `plugins/browser-docs/package.json` 移除 `version`（版本只在 `plugins/browser-docs/.claude-plugin/plugin.json` 同步），並新增 `plugins/browser-docs/scripts/test_manifest.py` 防止再次漂移。

## [0.3.1] - 2026-11-02

- fix: Word 已註冊但 pywin32 缺少或啟動失敗時，改用 LibreOffice；兩者都不可用時訊息含 pywin32 與安裝指引。
- fix: LibreOffice 轉檔逾時或失敗以一行訊息結束（退出碼 2），不再丟 traceback。
- docs: `pdf-converter` 產出位置措辭改為「由其他 skill 流程呼叫」。

## [0.3.0] - 2026-11-02

- feat: 新增 `pdf-converter` skill（PDF 轉 Word／Excel、回轉三軸驗證、範本模式）與 `doc-fidelity-reviewer` agent。
- feat: 回轉驗證加 LibreOffice 後備：新增 `skills/pdf-converter/scripts/converter_select.py`（`select_converter(env)`，Windows 有 Word 用 Word COM，否則 `soffice --headless --convert-to pdf`）；兩者皆無時 `skills/pdf-converter/scripts/verify_roundtrip.py` 印安裝指引、退出碼 3。
- feat: `skills/pdf-converter/scripts/verify_roundtrip.py` 的 `word` 子命令 新增 `--allow-degraded`，找不到轉換器時改為只驗文字軸（原本的自動降級改為明確選用）。
- test: 新增 `skills/pdf-converter/scripts/test_converter_select.py`（以模擬 env 驗證，CI 不需 Word／soffice）。

## [0.2.0] - 2026-11-02

- feat: 新增 `annotate-screenshot` skill：截圖加框、編號、圖例、遮罩，或以真實片段合成調整後示意圖；輸出 `-annotated.png` 並保留 clean 原圖，可由其他 skill 或 agent 以 Skill 工具叫用。
- feat: 新增 `scripts/annotate.py`（含 `mask` op）、`scripts/anonymize-page.js`（截圖前換假資料）與 `scripts/test_annotate.py`。
- docs: 新增 `references/annotate-spec.md`、`references/anonymize-before-capture.md`。

## [0.1.2] - 2026-11-02

- fix: 唯讀環境禁止清單補上 `press_key`（`browser-surveyor` 與 `live-drive` 的 `safety.md`），唯一例外是為 `fill` 清空輸入框，不得按 Enter 等會送出的鍵；`browser-tooling.md` 同步註明。

## [0.1.1] - 2026-11-02

- fix: `browser-surveyor` 的 tools 補上 `get_network_request`、`get_console_message`、`press_key`（investigate 模式與 `fill` 清空流程需要）；`live-drive` description 去掉 debug-port 說法；修正「四模式」「三條規則」等文字不符。

## [0.1.0] - 2026-11-02

- feat: 新 plugin。`live-drive` skill（investigate／e2e／explore 三模式，主 session 不開瀏覽器，全派 agent）、`browser-surveyor` agent（survey／capture／investigate／measure，含純 icon 按鈕的找法）。
- feat: `scripts/browser-doctor.py`（檢查 chrome-devtools MCP 註冊與版本，清殘留 profile，退出碼 0 為就緒）與 `test_browser_doctor.py`、`find-chrome.sh`。
- docs: `references/` 附 `browser-setup.md`（MCP 標準註冊）、`browser-tooling.md`（隔離模型與工具速查）、`harness-terms.md`（Claude Code 與 Pi 用語對照）。
- 後續版本會加入截圖標註、脫敏與 PDF 轉檔。
