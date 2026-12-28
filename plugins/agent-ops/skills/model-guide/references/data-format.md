# models.json 格式

`guide.mjs inventory` 產生 `schema`、`date`、`inventory`，其餘由 agent 填。`guide.mjs check` 會擋下不合格的資料，錯誤以 `<模型 ID 或 等級/CLI>.<欄位>：` 開頭。

## inventory

腳本產生，只改一處：`claude` 的別名（`opus` 等）把 `canonical` 改成 Claude Code 官方文件寫的實際型號 ID，報告才對得上「本機可用」。

## models（每個模型一筆）

| 欄位 | 內容 |
|---|---|
| `vendor`、`name`、`id` | `id` 用官方 ID、不帶日期尾綴，要等於 `inventory` 裡的 `canonical` |
| `level` | `detail`（Anthropic、OpenAI、Google）或 `overview`（其他廠商） |
| `status` | `active`、`preview`、`deprecated`；官方標 legacy 的填 `active`，在 `positioning` 註明 |
| `released`、`checkedAt` | `yyyy-mm-dd` |
| `context`、`maxOutput` | token 數，數字 |
| `efforts` | 思考等級陣列；不支援填 `[]` |
| `priceIn`、`priceOut` | USD／百萬 token 的標準牌價，數字；分級計價取最低一級，在 `positioning` 註明 |
| `positioning` | 官方定位，一句話 |
| `goodFor`、`avoidFor` | 適合與不適合的情境；`goodFor` 至少一項 |
| `benchmarks` | `{ name, score, by, source }`，`by` 寫誰測的（廠商自報也要寫） |
| `sources` | `{ spec, price }`，https 網址 |
| `missing` | `{ 欄位: 原因 }`；規格或價格填 `null` 時必填。用到第三方資料也在這裡寫「第三方來源：…」 |

`overview` 只要求價格、`goodFor` 與來源，其他規格可以是 `null`。

## recommendations（各種工作建議用哪個模型）

`{ task, model, effort, alternative, why }`，`model` 與 `alternative` 都要是 `models` 裡有的 ID。

## evaluations（派工表每個候選一筆，不可漏）

`{ tier, cli, from: { model, effort }, to, why, risk, verified: null }`

- `to` 是 `null` 代表維持；要換就填 `{ model, effort }`，只能用該 CLI 本機清單裡的 ID。
- 只換同一家的型號與等級。想調整各家順序，寫進 `routingNotes`。
- pi 不可換 provider；agy 的 ID 要以等級結尾；同級的 `claude` 與 `claude-api` 要一起換成同一型號。
- `verified` 由 `guide.mjs` 填，不要手寫；`apply` 不採信它，會當場再實測一次。

## routingNotes

字串陣列：順序調整的想法、需要使用者處理的事（例如某個 CLI 要先升級）。
