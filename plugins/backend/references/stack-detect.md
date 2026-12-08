# 技術棧偵測（backend）

先讀同目錄 `appendix-rules.md`（專案指定的附錄優先、回報格式、沒有附錄的退路）。新附錄位置：`references/stacks/<stack>.md`。

## 偵測表

| 偵測到 | 附錄 |
|---|---|
| `*.csproj`／`*.sln`（.NET） | `references/stacks/dotnet-mediatr-dapper-hangfire.md`（共用）＋下表本 skill 的附錄 |
| `go.mod`、`pyproject.toml`、node 後端的 `package.json`、`pom.xml` 等 | 目前沒有附錄，走退路 |

附錄開頭寫了適用條件；專案沒用到的框架，那幾段不套用，照既有程式。

## 各 skill 的偵測線索與附錄

路徑相對於本 plugin 根目錄。

| Skill | 另外看 | .NET 專屬附錄 |
|---|---|---|
| `layered-architecture` | 解決方案／模組目錄結構 | 只用共用附錄（專案結構、各層範本、DI 註冊位置） |
| `cqrs` | 是否引用 MediatR、既有 Handler／UseCase 目錄 | `skills/cqrs/references/dotnet-mediatr.md` |
| `data-access` | EF Core／Dapper、SQLAlchemy、Prisma／TypeORM、DB 連線字串、migration 目錄 | `skills/data-access/references/dotnet-efcore-dapper.md` |
| `domain-model` | EF Core／ORM schema、migration 目錄、既有 Entity 目錄 | `skills/domain-model/references/dotnet-efcore.md` |
| `api-endpoint` | ASP.NET Core、FastAPI／Django、Express／Nest、Spring、既有 Controller／router 目錄 | `skills/api-endpoint/references/dotnet-aspnetcore-controller.md` |
| `background-job` | Hangfire／Quartz、Celery／APScheduler、BullMQ／node-cron、Spring Scheduler、既有 Job 目錄 | `skills/background-job/references/dotnet-hangfire.md` |
| `unit-testing` | xUnit／NUnit、pytest、jest／vitest、JUnit、既有測試目錄 | `skills/unit-testing/references/dotnet-xunit-moq.md`、`skills/unit-testing/references/dotnet-templates.md` |
