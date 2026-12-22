# 流程細節

在指定的專案目錄操作，先盤點，不要求安裝另一個 CLI。

## 盤點

`"$(command -v python || command -v python3)" detect.py <root>`。欄位：

| 欄位 | 用途 |
|---|---|
| `is_empty`、`has_git`、`git_toplevel` | 新目錄判斷；`has_git` 在任何 work tree 內（含既有 repo 的子目錄）都是 true，`git_toplevel` 是該 work tree 頂層路徑（不在 repo 內為 null） |
| `git_mode` | `init`（不在任何 repo 內，或本身是空的 repo 頂層；子目錄絕不是 `init`）、`shared`（git 已追蹤 `AGENTS.md`／`CLAUDE.md`／`.claude`／`.agents`）、`local`（其餘既有 repo） |
| `signals`、`suggested_plugins` | 技術線索（dotnet、vue、react、sql、avalonia、python、node）與機械建議的 plugin |
| `existing` | `agents_md`（present／none）、`claude_md`（none／at-agents／custom）、`claude_skills`、`agents_skills`、`pi_settings` |

使用者說要共用或不要共用時，以使用者說的為準，覆寫 `git_mode`。
`git_toplevel` 不是 null 且不等於 `<root>`（`<root>` 是別人 repo 的子目錄）：不 `git init`，告知使用者「在 <toplevel> 的 repo 內」後，把該 repo 當 git 脈絡繼續；`git_mode` 只看 `<root>` 底下追蹤的 AI 設定。`mirror.py --exclude` 會自動把路徑錨定到頂層（如 `/<子目錄>/.agents/skills/x`）。

## 需求清單與 plugin 對照

需求 = 使用者那句話 + `signals`。拿需求比對下表；`suggested_plugins` 只是起點，不等於全裝。對不上需求的不裝。

| plugin | 對應需求 |
|---|---|
| lifecycle | 需要規格、實作、發版或 QA 流程 |
| backend | 後端：分層、CQRS、資料存取、API、背景作業、單元測試（有 .NET 附錄） |
| frontend | 前端：架構分層、元件、i18n、除錯（有 Vue 3 附錄） |
| database | schema、migration、ORM 同步、資料表文件 |
| desktop | 桌面 App：MVVM、建置發佈（有 Avalonia 附錄） |
| ui-ux | 設計新畫面、風格系統、版面與互動規範 |
| blog | 部落格寫作流程 |

## 只安裝選定套件

使用已指定的 Plugharbor 安裝來源執行 `bash setup/install-project.sh "<專案根>" <名稱>`，只把獨立副本放到專案外。用相同參數加 `--check` 驗證。對輸出的 `ph.py` 依序呼叫 `list`、`show <入口>`。沿用宿主原有權限，只有明確選用原生整合時才變更登錄。直接取得成品時用 `python3 -B <套件>/ph.py verify`，不需要安裝器或來源 repo。

## 移除

以 `python3 -B <套件>/ph.py remove` 移除單包。使用者改過的檔案要保留並報差異。曾經另裝原生整合者先撤銷該範圍的登錄，並重新確認舊防護仍有效。無法判定所有權就不刪，別替使用者改 Git 排除清單。
