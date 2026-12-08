# Changelog

格式：每次改動 `skills/`、`agents/`、`references/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [1.3.0] - 2026-12-09

起因：skill 相依檢查第 4 批（spec 2026-12-04-skill-deps-preflight-design）
- fix：相依檢查句型的腳本路徑加引號，plugin 路徑含空白時不再斷掉（實測原寫法回 exit 2）。
- docs：`references/deps-preflight.md` 新增延後宣告檔 `<用途>-deps.json` 的規則。

## [1.2.0] - 2026-12-08

起因：plugin 邊界重整階段二（spec 2026-12-08-plugin-boundary-design）
- feat：接收 `architect`、`developer`、`reviewer`、`tester` 四個 agent（自 `lifecycle`），含 pi 角色。
- refactor：各 skill 的技術棧偵測表與「沒有對應附錄」的退路抽成 `references/stack-detect.md`＋`references/appendix-rules.md`，SKILL.md 只留一行指向。
- feat：專案的 `AGENTS.md` 或 `.claude/rules/` 指定的附錄路徑優先於內建偵測。
- refactor：.NET 附錄改名為看得出框架的檔名（如 `dotnet-mediatr-dapper-hangfire.md`）並寫明適用條件。
- refactor：舊資料庫映射與擴充表移到 `domain-model/references/legacy-ext-table.md`；cqrs 的領域服務與檔案結構、data-access 的軟刪除只留在 .NET 附錄；`domain-model` 補 DB-first 改走 `database:orm-sync`。
- feat：接收 .NET 品質工作流與覆蓋率門檻（`references/quality-dotnet.md`，自 `workspace:quality-check`）。

## [1.1.1] - 2026-12-08

起因：Windows 繁中環境下 cmd.exe 以 cp950 輸出，Python 3.15 的 UTF-8 mode 解成亂碼，看不出安裝為何失敗（2026-12-08 實測）。
- fix：`scripts/ensure-deps.py` 安裝或檢查失敗的訊息在 Windows 是亂碼：子程序輸出改讀 bytes 後逐行解碼，先試 UTF-8、不是才用 OEM code page（`errors="replace"`），安裝行為不變。

## [1.1.0] - 2026-12-04

起因：缺 pandoc 時 agent 自行繞路（2026-12-04），盤點出的第 2 批相依。
- feat(unit-testing)：接上相依 preflight（dotnet；`deps.json`、`scripts/ensure-deps.py`、`scripts/deps_bootstrap.py`、`references/deps-preflight.md`）。皆為選配、經同意才安裝；非 .NET 專案照常繼續。
- fix：`scripts/ensure-deps.py` 的 cli check 以 `python3`／`python` 開頭時改用目前的直譯器（第 2 批總審）。

## [1.0.4] - 2026-11-23

起因：docs/retrospective/20261123-implement-bypass/report.md（R3）——`workspace 的 debugging` 移除。
- docs：`unit-testing` SKILL 與 README 的 TDD 循環引用改指 `superpowers:test-driven-development`，保留沒裝時的退路。

## [1.0.3] - 2026-11-10

- docs: 7 個 skill 的 frontmatter 加 `triggers` 欄位（單行 JSON 陣列，不進 skill 清單、description 不變）。這個 plugin 被明確停用時，toolkit 的 `disabled-skills.py` 會拿它比對使用者訊息，提示這個 skill 存在。起因同 toolkit 0.18.0：別的專案跑 /doctor 關掉少用的 plugin 後，之後要用時找不到。

## [1.0.2] - 2026-11-04

- fix: 派工與退路改指向 `lifecycle`（sa-flow／delivery-flow／dev-flow 已合併為 lifecycle）。

## [1.0.1] - 2026-11-03

- fix: 派 `dev-flow` agent（或 general-purpose 退路）時，把 §0 載入的附錄絕對路徑寫進派工 prompt；`unit-testing` 補沒裝 dev-flow 時的退路。

## [1.0.0] - 2026-11-03

- feat: 新 plugin，自 backend-dotnet 改寫成「通用方法＋技術棧附錄」。skill 對照：`clean-architecture`→`layered-architecture`、`cqrs-handler`→`cqrs`、`repository-pattern`＋`dapper-query`→`data-access`、`domain-entity`→`domain-model`、`webapi-controller`→`api-endpoint`、`hangfire-job`→`background-job`、`unit-testing`→`unit-testing`。
- feat: .NET 寫法（MediatR、EF Core、Dapper、ASP.NET Core、Hangfire、xUnit／Moq 與範例程式）搬進附錄 `references/stacks/dotnet.md` 與各 skill 自己 references 目錄裡的 dotnet.md；每份附錄含「常見坑」。沒有對應附錄的技術棧走「照專案既有程式」退路。
- feat: `tdd-cycle` 的通用 Red-Green-Refactor 併入 `workspace 的 debugging`；.NET 專屬指令併入 .NET 附錄。
- refactor: 五個技術版 agent（architect、developer、reviewer、tester、debugger）改為不綁技術的通用版，移到 `dev-flow` 的 `agents/`。
- feat: 加 `package.json`（`pi.skills`），pi 也載入得到。
