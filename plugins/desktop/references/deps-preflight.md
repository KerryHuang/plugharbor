# deps preflight：exit code 處置

skill 流程開始時跑 `ensure-deps.py <skill>`，照 exit code 處置。`auto` 類缺件腳本已自動裝好（Python 套件裝進 plugin venv，不碰系統 Python）。

preflight 單獨一次 Bash 呼叫：不用 `;`、`&&` 串其他指令，也不和其他工具同一輪平行呼叫；讀到 exit code 並照表處置後才做下一步。

| 碼 | 意思 | agent 該做的事 |
|---|---|---|
| 0 | 全部就緒（含剛自動裝好的） | 繼續 |
| 10 | 有 `ask` 類缺件 | 照輸出的安裝指令用 AskUserQuestion 問；同意就跑，不同意就走 `fallback`，沒有 fallback 就停 |
| 11 | 有 `manual` 類缺件 | 把步驟轉述給本人，等本人處理完再跑一次 |
| 12 | 只缺 optional 相依 | 照 `fallback` 降級，回報裡寫一行 |
| 1 | 自動安裝失敗 | 附錯誤訊息回報，不重試 |
| 2 | 宣告檔格式錯，或找不到 skill | 回報，是 plugin 的 bug |

多種缺件同時存在時，取最嚴重的碼：1／2 ＞ 11 ＞ 10 ＞ 12。

ask 類經同意安裝後，重跑一次 preflight，照新的碼處置。

`install` 值是 http(s) 網址時（輸出標「安裝說明：」），那是給使用者看的安裝說明，不是可執行指令：附給使用者，請本人照著裝。

## 待 agent 確認

`mcp`、`plugin` 兩類腳本查不到，輸出列在「待 agent 確認」，不影響 exit code。照該項 `check` 寫的方法確認（例如用 ToolSearch）；缺了照 10 處置，optional 的照 12 處置。

## 延後宣告檔 `<用途>-deps.json`

流程走到某個分支才需要的相依（例如偵測到影音檔才要轉錄套件），放 `skills/<skill>/<用途>-deps.json`，由該 skill 自己的腳本或步驟在需要時讀取處置；`ensure-deps.py <skill>` 不讀它。格式同 `deps.json`，不支援 `include`；檔名要在 SKILL.md、references/ 或 scripts/ 被引用。CI 對它做同樣的格式與漏宣告檢查；它的項目只算給引用該檔名的腳本，其他腳本用到仍要寫在 `deps.json`。

## 無人值守（`AGENT_DISPATCH_UNATTENDED=1`）

- 碰到 10 不問，改走 `fallback`；沒有 fallback 就停下來，把缺件寫進結果檔。
- 碰到 11：optional 的走 fallback，其餘照樣停下來寫進結果檔。
- 碰到 12：照 `fallback` 走；fallback 若要問人，改為停下來寫進結果檔。

## 禁止事項

- preflight 不是 0 時，不准自己找替代工具或替代做法。例：沒有 pandoc 就改用 python-docx 或 LibreOffice 硬轉。只能照碼處置。
- 替代路只能是 `deps.json` 寫好的 `fallback`，而且只在使用者拒絕安裝或無人值守時才走（optional 缺件照 12 降級）；回報寫明「因缺 X 改走 Y」。
- 沒問就不裝系統級工具、要 sudo 的東西、驅動或大檔；不把套件裝進系統 Python。
- 執行到一半才撞到沒宣告的缺件：停下來問人，事後補進 `deps.json`。
