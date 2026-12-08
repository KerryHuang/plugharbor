# 預設分層與指標（專案沒有自訂時）

> 給 `frontend-architecture`。專案有自己的分層或品質指標（既有目錄、AGENTS.md、`.claude/rules/`）時，一律以專案為準。

## 四層與依賴方向

```
Presentation → Application → Domain → Infrastructure
```

- 鐵律：Presentation 層不得直接 import Infrastructure 層（API client、storage、SDK），一律經 Application 層（use case、mutation／query、service）。
- 專案分層命名不同時，先對照既有目錄把四層對上，再檢查。

違規偵測（路徑依專案調整）：

```bash
grep -rn "from '.*infrastructure'" <presentation-root>
grep -rn "from '.*api'" <presentation-root>
```

修正方向：把 presentation 裡直接呼叫 API 的程式，換成 Application 層暴露的 mutation／query／service，元件只拿結果與狀態。框架範例見技術棧附錄。

## 指標

| 面向 | 目標 |
|---|---|
| 元件復用率 | >80% 走既有元件庫 |
| 分層違規 | 零 |
| 型別覆蓋 | 100% strict |
| i18n 覆蓋 | 100% 可翻譯 |
| 主題合規 | 100% 語意化 token |
| 互動延遲 | <100ms |
| 清單 >50 筆 | 啟用虛擬捲動 |
