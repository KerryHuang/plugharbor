# .NET 品質檢查

> 給品質閘門（如 `workspace:quality-check`，可選）的 .NET 工作流與門檻。適用條件：`*.csproj`／`*.sln`。專案自帶 script 一律優先。

## 工作流程

1. **還原依賴**：`dotnet restore`
2. **建置檢查**：`dotnet build -c Release --no-restore`（Release 組態）
3. **執行測試**：`dotnet test --logger:trx --results-directory TestResults`
4. **程式碼分析**：啟用分析器並將警告視為錯誤 `dotnet build /p:RunAnalyzers=true /p:WarningsAsErrors=true`

缺 `dotnet`：依專案 `TargetFramework` 或 `global.json` 選 SDK 版本，問使用者要不要安裝；無人值守時停下寫進回報。不改用其他工具繞過。

## 常用指令

```bash
# 完整品質檢查
dotnet restore && dotnet build -c Release && dotnet test --logger:trx

# 帶覆蓋率
dotnet test --collect:"XPlat Code Coverage" --results-directory TestResults

# 格式檢查
dotnet format --verify-no-changes

# 套件檢查
dotnet list package --outdated
dotnet list package --vulnerable
```

## 覆蓋率門檻（依層級遞減，數值可依專案調整）

- Domain：90%+
- Application：85%+
- Infrastructure：75%+

## 故障排除

```bash
# 建置失敗：清理並重建
dotnet clean && dotnet restore && dotnet build

# 測試失敗：詳細輸出
dotnet test -v detailed --logger:trx

# 依賴問題：清 NuGet 快取
dotnet nuget locals all --clear && dotnet restore --force
```
