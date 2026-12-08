# 技術棧偵測（database）

先讀同目錄 `appendix-rules.md`（專案指定的附錄優先、回報格式、沒有附錄的退路）。新附錄位置：方言放 `references/dialects/<方言>.md`，ORM／工具放 `references/orm/<工具>.md`。

先看專案的 `*.csproj`／`package.json`／`pyproject.toml`／`go.mod`、DB 連線字串（appsettings、`.env`、docker-compose）。

## 方言

| 偵測到 | 附錄（相對於本 plugin 根目錄） |
|---|---|
| `Server=`／`Data Source=` 加 `Initial Catalog`、`EntityFrameworkCore.SqlServer`、mssql image、`WITH(NOLOCK)`、`CREATE OR ALTER VIEW` | `references/dialects/sqlserver.md` |
| `Host=`、`postgres://`、`Npgsql`、postgres image、`CREATE OR REPLACE VIEW`＋`::` 型別轉換 | `references/dialects/postgresql.md` |
| `mysql://`、`Uid=`、`Pomelo`／`MySql`、mysql／mariadb image、反引號、`IFNULL(` | `references/dialects/mysql.md` |
| `.db`／`.sqlite`、`Data Source=*.db`、`EntityFrameworkCore.Sqlite`、`strftime(`、`julianday(` | `references/dialects/sqlite.md` |

postgresql／mysql／sqlite 附錄標有「未實戰驗證」，照其建議做完要在測試環境跑過再交。

## ORM／工具

| 偵測到 | 附錄 |
|---|---|
| `Microsoft.EntityFrameworkCore*`、`Migrations/*ModelSnapshot.cs`、`efcpt-config.json`／`efpt.config.json`、檔頭 `EF Core Power Tools` | `references/orm/ef-core.md` |
| Flyway、Alembic、Prisma、SQLAlchemy、TypeORM 等 | 目前沒有附錄，走退路 |

## 各 skill 要讀哪些

| Skill | 讀什麼 | 另外看／退路樣板 |
|---|---|---|
| `schema-conventions` | 方言 | 既有 `Table/**/*.sql` |
| `schema-docs` | 方言的「View 計算欄位關鍵字」節 | view 檔語法；樣板用 2–3 份既有說明文件 |
| `migration` | 方言＋ORM／工具兩份 | migration 目錄（`Migrations/`、`db/migrate/`、`alembic/`、`prisma/migrations/`）；樣板用 2–3 個既有 migration |
| `orm-sync` | ORM／工具（EF 讀「efcpt scaffold」一節）＋方言（型別對照、連線字串、常見坑） | `prisma/schema.prisma`、`sqlacodegen` 設定；樣板用 2–3 個既有 entity |
