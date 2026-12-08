# Changelog

格式：每次改動 `skills/`、`agents/`、`references/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [1.3.0] - 2026-12-09

起因：skill 相依檢查第 4 批（spec 2026-12-04-skill-deps-preflight-design）
- fix：相依檢查句型的腳本路徑加引號，plugin 路徑含空白時不再斷掉（實測原寫法回 exit 2）。
- docs：`references/deps-preflight.md` 新增延後宣告檔 `<用途>-deps.json` 的規則。

## [1.2.0] - 2026-12-08

起因：plugin 邊界重整階段二（spec 2026-12-08-plugin-boundary-design）
- refactor：各 skill 的技術棧偵測表與「沒有對應附錄」的退路抽成 `references/stack-detect.md`＋`references/appendix-rules.md`，SKILL.md 只留一行指向。
- feat：專案的 `AGENTS.md` 或 `.claude/rules/` 指定的附錄路徑優先於內建偵測。
- refactor：Alter 腳本放法與 view 註解格式移到 `references/conventions.md`（專案沒有自訂時載入）。

## [1.1.1] - 2026-12-08

起因：Windows 繁中環境下 cmd.exe 以 cp950 輸出，Python 3.15 的 UTF-8 mode 解成亂碼，看不出安裝為何失敗（2026-12-08 實測）。
- fix：`scripts/ensure-deps.py` 安裝或檢查失敗的訊息在 Windows 是亂碼：子程序輸出改讀 bytes 後逐行解碼，先試 UTF-8、不是才用 OEM code page（`errors="replace"`），安裝行為不變。

## [1.1.0] - 2026-12-04

起因：缺 pandoc 時 agent 自行繞路（2026-12-04），盤點出的第 2 批相依。
- feat(migration、orm-sync)：接上相依 preflight（dotnet、dotnet-ef、efcpt；`deps.json`、`scripts/ensure-deps.py`、`scripts/deps_bootstrap.py`、`references/deps-preflight.md`）。皆為選配、經同意才安裝；非 .NET 專案照常繼續。
- fix：`scripts/ensure-deps.py` 的 cli check 以 `python3`／`python` 開頭時改用目前的直譯器（第 2 批總審）。

## [1.0.2] - 2026-11-10

- docs: 4 個 skill 的 frontmatter 加 `triggers` 欄位（單行 JSON 陣列，不進 skill 清單、description 不變）。這個 plugin 被明確停用時，toolkit 的 `disabled-skills.py` 會拿它比對使用者訊息，提示這個 skill 存在。起因同 toolkit 0.18.0：別的專案跑 /doctor 關掉少用的 plugin 後，之後要用時找不到。

## [1.0.1] - 2026-11-05

- fix: `schema-docs` description 從 438 字壓到約 140 字（拿掉重複的英文觸發詞與方言清單），避免 skill 清單超出預算時被丟成只剩名稱。

## [1.0.0] - 2026-11-03

- feat!: 新 plugin，自 database-sqlserver 1.x 改寫為「通用方法＋方言／ORM 附錄」。`table-conventions`＋`view-conventions` → `schema-conventions`；`ef-migration`＋`migration-troubleshoot` → `migration`；`syncing-db-entities` → `orm-sync`；`generating-table-description` → `schema-docs`。
- feat: 附錄 `references/dialects/{sqlserver,postgresql,mysql,sqlite}.md`（SQL Server 自舊 skill 搬來；其餘三份依官方文件整理，標「未實戰驗證」）、`references/orm/ef-core.md`（migration、efcpt、診斷指令）。
- feat: 加 `package.json`（`pi.skills`），pi 也載入得到。
