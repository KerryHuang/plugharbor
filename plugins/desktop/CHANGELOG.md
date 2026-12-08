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

## [1.1.1] - 2026-12-08

起因：Windows 繁中環境下 cmd.exe 以 cp950 輸出，Python 3.15 的 UTF-8 mode 解成亂碼，看不出安裝為何失敗（2026-12-08 實測）。
- fix：`scripts/ensure-deps.py` 安裝或檢查失敗的訊息在 Windows 是亂碼：子程序輸出改讀 bytes 後逐行解碼，先試 UTF-8、不是才用 OEM code page（`errors="replace"`），安裝行為不變。

## [1.1.0] - 2026-12-04

起因：缺 pandoc 時 agent 自行繞路（2026-12-04），盤點出的第 2 批相依。
- feat(build-publish)：接上相依 preflight（dotnet；`deps.json`、`scripts/ensure-deps.py`、`scripts/deps_bootstrap.py`、`references/deps-preflight.md`）。皆為選配、經同意才安裝；非 .NET 專案照常繼續。
- fix：`scripts/ensure-deps.py` 的 cli check 以 `python3`／`python` 開頭時改用目前的直譯器（第 2 批總審）。

## [1.0.1] - 2026-11-10

- docs: 1 個 skill 的 frontmatter 加 `triggers` 欄位（單行 JSON 陣列，不進 skill 清單、description 不變）。這個 plugin 被明確停用時，toolkit 的 `disabled-skills.py` 會拿它比對使用者訊息，提示這個 skill 存在。起因同 toolkit 0.18.0：別的專案跑 /doctor 關掉少用的 plugin 後，之後要用時找不到。

## [1.0.0] - 2026-11-03

- feat: 新 plugin，自 desktop-avalonia 0.1.0 改寫：`avalonia-mvvm` → `mvvm`（通用原則）、`desktop-build-publish` → `build-publish`（通用流程）；Avalonia／CommunityToolkit.Mvvm／`dotnet publish` 寫法完整搬入附錄 `references/stacks/avalonia.md`，並補「常見坑」。
- feat: 偵測 `*.csproj` 引用 `Avalonia` 載入附錄；WPF、WinUI、Electron、Tauri 暫無附錄，走既有程式寫法的退路。
- refactor: `cross-platform` 移至 workspace plugin，不再屬於 desktop。
- feat: 加 `package.json`（`pi.skills`）。
