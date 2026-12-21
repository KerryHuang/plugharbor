# 環境與版本比對

## 可驗收的環境

環境清單、網址與可寫性只來自專案設定 `.plugharbor/lifecycle.yml` 的 `qa.environments`（格式見 `${CLAUDE_PLUGIN_ROOT}/references/config.md`）：

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/config.py get qa.environments   # 缺：退出碼 2；只有舊檔 delivery-flow.yml：退出碼 3（停下請使用者改名）
```

- `qa-fixture` 判 `環境.允許寫入`：派工 URL 的 origin（scheme＋host＋port）對到清單上某一項的 `url` origin，取該項 `writable`；對不到 → `false`。`writable` 不是布林值也視為 `false` 並在回傳報告。依據寫進 `環境.依據`（如 `config qa.environments[dev].writable=true`）。不看網址長相、不看 DB 資料量。
- **不可自行推定授權**：清單標 `writable: false` 的環境要寫入，必須由使用者明示授權並寫進派工；沒帶就維持 `false`。
- `含個資` 與可寫性是兩個獨立旗標：可寫的環境也可能載著真實客戶資料。有唯讀 DB 查詢工具才能查證；沒有工具一律判 `true`（保守遮罩）並省略 `環境.查證`（`依據` 仍必填，`查證` 不寫敘事），回報「未查證（無 DB 工具）」。沒有工具**不改變** `允許寫入`：可寫性只看 `writable`，`true` 時前置資料照常走畫面建立。
- 帳密不在設定檔，見下節。

## 取帳密

使用者在本機設定 `.plugharbor/qa.local.md`（須 gitignore、限本人讀寫），每個環境一組 `<環境名>-username: 值` 和 `<環境名>-password: 值`，冒號後一個空格，每鍵一行。Agent 不讀檔、不要求貼出原值。只有檢查及產檔腳本在本機讀取。

需要自動登入時，使用者在專案專用的 Playwright MCP 參數加 `"--secrets", "<私有檔絕對路徑>"` 後重啟。只放該站測試帳密。MCP 0.0.88 的 dotenv 解析器支援上述格式，單一環境且值無 dotenv 特殊字元可沿用 qa.local.md。否則另用同鍵同值的專用 dotenv，依格式引用特殊字元。停用錄製與 trace。只在可信的同源登入頁以 `browser_type` 傳鍵名，每欄核對 codegen 的 `process.env['對應鍵名']`，無法確認不送出。無安全通道、登入失敗或 chrome-devtools 需要登入，回報「無法進入畫面：<環境名> 無安全登入」，不換帳號、不猜。

## 版本比對（前端）

前端若在首頁放版本 meta（例如 `<meta name=app-version content="1.2.3-<build sha>">`），尾段 build sha 可判斷交付 commit 是否已部署。交付 commit 取自 Dev 票完工留言。`<fe>` ＝前端 repo 的本機路徑。

```bash
sha=$(curl -s -m 10 https://<your-app>/ | grep -oiE 'app-version content=[^ >]*' | sed 's/.*-//')
git -C <fe> merge-base --is-ancestor <交付commit> "$sha"; echo $?   # 0＝已部署；1＝未含；128＝本機無此 sha，先 pull 再判
```

meta 讀不到（空字串）→ 判不出，照 `lifecycle:qa-verify` Step 0 第 4 點問使用者。專案有部署狀態工具就優先用它。

## 版本比對（後端：某 commit 進了哪個版本）

`<be>` ＝後端 repo 的本機路徑。

```bash
git -C <be> for-each-ref --contains <sha> refs/tags --sort=creatordate --format='%(refname:short)' | head -1
# 印出最早含此 commit 的 tag（可能是 beta）；空＝還沒進任何 tag；exit 129「no such commit」＝本機沒有這個 sha
```

- 用 `for-each-ref`，**不要用 `git tag --contains`**：有些專案的權限設定把 `git tag *` 整個擋掉（防止建 tag），連唯讀查詢一起被拒。
- 得到 tag 後與環境實際部署版本比；腳本不能呼叫 MCP，有部署狀態工具時這一步由主 session 做。
- 本機沒有該 sha 時回報「判不出：本機無此 commit」，由使用者決定要不要 fetch，**不自行 `git fetch`**。
