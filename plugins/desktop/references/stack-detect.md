# 技術棧偵測（desktop）

先讀同目錄 `appendix-rules.md`（專案指定的附錄優先、回報格式、沒有附錄的退路）。新附錄位置：`references/stacks/<stack>.md`。

先看專案的 `*.csproj`、`package.json`（electron-builder／tauri）、`Cargo.toml`／`tauri.conf.json`。

| 偵測到 | 附錄（相對於本 plugin 根目錄） |
|---|---|
| `*.csproj` 引用 `Avalonia` | `references/stacks/avalonia.md` |
| `UseWPF`、WinUI、Electron、Tauri | 目前沒有附錄，走退路 |

`build-publish` 的退路樣板另看專案既有的建置腳本與 CI 設定。
