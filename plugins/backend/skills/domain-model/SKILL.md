---
name: domain-model
description: 領域實體（Entity）定義：欄位與資料表映射、legacy 欄位名映射、驗證規則、型別對照、主表不可動時的擴充表策略。附 .NET（EF Core）附錄。Use when 建立新資料庫 Entity、定義 Domain Model、映射舊資料庫欄位、擴充表、entity mapping、data annotation、ef core entity。
triggers: ["建立 Entity", "映射舊資料庫欄位", "domain model", "擴充表策略"]
---

# 領域實體（Entity）

## 0. 偵測技術棧與附錄

照 `${CLAUDE_PLUGIN_ROOT}/references/stack-detect.md` 偵測並載入附錄（專案 AGENTS.md／`.claude/rules/` 指定的附錄優先），回報第一行寫「附錄：<檔名>」。

## 1. 做法

1. 明確標記主鍵；無主鍵的唯讀來源（View、舊表）標成「無鍵、只查詢」，不拿來更新。
2. 屬性名採專案語言慣例；和欄位名不一致時用映射標註明確連起來。
3. 顯示名稱（給 UI／文件）與驗證規則（必填、最小／最大長度、編碼）寫在實體或驗證層；錯誤訊息走集中資源（localization），不散落字串。
4. 每個屬性有說明註解。
5. 範例領域用中性的 `Order`（訂單）示範，實作時換成實際實體名。

DB-first（Entity 由 scaffold 工具產生）時改走 `database:orm-sync`（可選；沒裝就回到產生工具重新產生，不手改產生檔）。

沿用舊資料庫（欄位舊命名、主表不可新增欄位）時，另讀 `references/legacy-ext-table.md`（欄位映射與擴充表策略）。

## 2. 型別對照原則

| 資料特性 | 做法 |
|---------|------|
| 字串 | 明確長度；非 Unicode 欄位（varchar）要標示，避免隱性轉換拖慢索引 |
| 金額／數量 | 定點小數並明寫精度（如 18,2），不用浮點 |
| 日期時間 | 可為空與否要和欄位一致；明寫資料庫型別 |
| 布林 | 對應 bit／boolean；刪除標記用布林旗標 |
| 版本戳（rowversion／timestamp） | 位元組陣列，作樂觀鎖 |

## 3. 關聯欄位

- 外鍵 ID：和資料表欄位明確對應。
- 從其他表帶入的顯示名稱（非本表欄位）：註解標明來源表與欄位，且不當作可寫入欄位。

## 4. 目錄結構（示意）

```
Domain/Entities/
├── {ModuleA}/   # 模組實體
└── {ModuleB}/
```

## 5. 檢查清單

- [ ] 主鍵或「無鍵只讀」已標明
- [ ] 欄位映射明確，屬性名符合專案慣例
- [ ] 型別精度與長度明寫
- [ ] 驗證訊息走集中資源
- [ ] 沿用舊資料庫時，已照 `references/legacy-ext-table.md` 檢查
