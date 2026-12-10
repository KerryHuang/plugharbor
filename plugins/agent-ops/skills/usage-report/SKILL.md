---
name: usage-report
description: 統計本機 agent CLI（claude、codex、agy、pi）用量：1d／7d／30d 的 HTML 圖表報表＋文字解讀，看訂閱額度花在哪。Use when「用量統計」「額度花在哪」「這週用了多少 token」，或輸入 /usage-report。
argument-hint: "[1d|7d|30d]"
---

# Agent CLI 用量報表

一支腳本讀完四家的本機紀錄、產出報表；你負責執行它，再根據結果寫解讀。不要自己去翻紀錄檔加總，那樣的數字不能和下次比較。

## 執行

腳本和本 SKILL.md 放在同一個目錄的 `scripts/` 下。在非 Claude 入口，`${CLAUDE_SKILL_DIR}` 指的就是本 SKILL.md 所在的目錄，請自己換成實際路徑。

```bash
node "${CLAUDE_SKILL_DIR}/scripts/usage.mjs" --range <1d|7d|30d>
```

- 區間取使用者給的；沒給就用 `7d`。其他值腳本會以 exit 2 拒絕。
- 腳本把 `report.html` 和 `usage.json` 寫進系統暫存目錄下的 `usage-report-<日期>/`，然後用瀏覽器打開 HTML。stdout 第一行是報表路徑，最後一行是 `usage.json` 路徑。
- Exit code：0 至少一家有資料；1 四家都沒資料或解析失敗；2 參數錯誤。

## 解讀

讀 `usage.json`，在對話寫 3～5 點，每點一行：

1. 本期最大宗：哪一家、佔 token 總量多少（只在 `tokenShare` 裡的家之間比）。
2. 與前期比較：各家 `changePct`。`prevIncomplete` 為 true 寫「前期資料不完整」（紀錄已被清除，如 Claude Code 預設只留 30 天）；否則 `null` 代表前期為 0，寫「前期無使用」。這兩種都不寫百分比。agy 的整段對話算在最後修改那天，增減只當參考。
3. 異常日：`series` 裡明顯高於其他天的那一天，以及當天的前幾名專案。
4. 對派工的意涵：例如某家佔比過高、可以把哪類工作移到另一家（參考 agent-dispatch 的路由）。
5. 資料限制：`status` 是 `missing` 或 `error` 的家要明說原因；`skippedLines` 大於 0 時提一句。

單位不同的家（agy 用 steps）不跟 token 的家比大小。claude、pi 的 token 不含 cache 讀取（另列在 `breakdown.cacheRead`），codex 是含 cache 的總數，比較時提一句口徑差異。各家的單位和限制見 `references/sources.md`。

最後附上報表路徑。報表只存在本機，不要上傳或貼到任何外部服務。
