# 預設慣例（專案沒有自訂標準時）

> 給 `schema-conventions` 與 `schema-docs`。專案有自己的 Alter 腳本放法或 view 註解格式（既有檔案、AGENTS.md、`.claude/rules/`）時，一律以專案為準，本檔不套用。

## Alter 腳本

位於 `Table/Alter/`，命名 `{來源資料表}_{YYYYMMDD}.sql`，只用於修改非本專案 desired-state 管控的表；本專案自建的表直接改 desired-state 檔並透過 migration 發佈。

## View 欄位行末註解

格式：`-- 中文說明 (原始欄位) [關聯表] {選項值}`。這是 `schema-docs` 的解析來源，格式要穩定。

解析規則：

- 說明：`-- 訂單編號 (ORD_NO)` → 說明 `訂單編號`，並確認原始欄位 `ORD_NO`。
- 關聯標記：`-- 客戶編號 (CUST_NO) [CUST]` → 關聯 `CUST.CUST_NO`。
- 外鍵關聯格式：`-- 業務人員編號 [EMP].[EMP_NO]` → 關聯 `EMP.EMP_NO`。
- 大括號內的選項值：`-- 訂單狀態代碼 (STATUS_FLG) {未結=O,結案=Y,暫停=P,作廢=C}`，說明須包含完整選項內容。
- 方括號內的業務描述：`-- 文件編號 [外部系統訂單編號]`，說明須包含完整描述。
