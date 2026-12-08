---
name: i18n
description: 前端 i18n 違規偵測與翻譯 key 組織——系統性掃出硬寫字串、依 feature 而非元件組織 key、處理 template literal 的部分硬寫。附 Vue 3 附錄。Use when refactoring pages, creating new features, or fixing i18n violations；觸發：「i18n 違規」「這頁還有硬寫中文」「翻譯 key 怎麼組織」「補 i18n」「國際化」。
---

# i18n

掃出 i18n 違規，並以可維護的方式組織翻譯 key。

## 0. 偵測技術棧與附錄

照 `${CLAUDE_PLUGIN_ROOT}/references/stack-detect.md` 偵測並載入附錄（專案 AGENTS.md／`.claude/rules/` 指定的附錄優先），回報第一行寫「附錄：<檔名>」。

前提：translate 函式、locale 切換、語系選擇元件通常由 i18n framework 或專案共享元件庫提供；元件端統一取用，不各自 new instance。

## 違規偵測

適用：重構頁面或開發新功能時。例外：純開發用 debug 文字（非 user-facing）。

1. 掃 template 裡的硬寫字串（中文、英文、日文）
2. 檢查所有 user-facing 情境：
   - 表格 header 與 caption
   - 表單 label 與 placeholder
   - 錯誤／成功訊息
   - tooltip 與 help text
   - 空狀態訊息
   - template literal（例如 "材質: {{ value }}"）

即使只有部分硬寫（前綴、後綴）也算違規。

## key 組織

依 feature 領域組織，而非依元件，相關元件才能共用 key：

```
[domain].[feature].[area].*
├── pageTitle
├── tabs.*
├── sections.*
│   ├── columns.*
│   ├── filters.*
│   └── empty.*
├── actions.*
└── messages.*
    ├── success.*
    └── errors.*
```

## template literal

前綴也要走 i18n：把「材質:」硬寫在 template 裡是錯的，正確寫法是用翻譯函式取得標籤後再接動態值。各框架的語法見附錄。

## 成效指標

- 100% user-facing 文字可翻譯
- key 依 feature 結構（非依元件）
- template literal 零硬寫前綴／後綴
