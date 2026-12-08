# 舊資料庫映射與擴充表

> 給 `domain-model` skill：沿用舊資料庫時才讀。不綁技術棧；.NET 寫法見同目錄 `dotnet-efcore.md`。專案有自己的做法時以專案為準。

## 欄位映射

- **舊系統欄位名保留在資料庫端，屬性名採專案語言慣例**，用映射標註連起來（屬性 `OrderId` ↔ 欄位 `ORDER_NO`）。
- 外鍵 ID 一樣映射 legacy 欄位名。
- 舊系統原生資料表的實體另放一個目錄（如 `Domain/Entities/dbo/`），保留 legacy 命名。

## 擴充表（Ext／Satellite）策略

**舊系統主表不可新增欄位**（避免影響舊程式或跨系統相依）時，新欄位放對應擴充表（如 `OrderExt`），與主表 1:1 主鍵相對。

若新欄位需同時被主表 DTO 接收（API binding）：

1. Ext 表建立實體與其映射設定。
2. 主表 DTO 加屬性但**不加欄位映射標註**（讓 SQL 產生器自動略過），由 Handler 決定寫入哪張表。
3. Handler 注入 `I{Entity}ExtRepository`；**禁止**在 Handler 直接注入 DbContext 操作 Ext 表。
4. 評估副作用：欄位切換會觸發其他實體建立、重算 → 建專屬 Handler＋獨立 endpoint，不塞進 Create／Update 主流程。
5. 物件映射保護：對 Ext 欄位設忽略，防止系統端同步誤覆寫。
6. 測試：Handler 路由分支（欄位有值／為空）、映射設定合法性、迴歸（Ext 欄位已有值時呼叫主表更新不爆 SQL）。

## 檢查

- [ ] legacy 欄位都有映射
- [ ] 動到舊主表欄位前，確認是否該改用擴充表
