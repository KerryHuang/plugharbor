# 寫入確認與接續

在專案根目錄執行，`$T` 指向本包 `skills/ticket-ops/scripts/ticket_backend.py` 的絕對路徑。三個 CLI 用相同指令。票面文字、測試核准檔和代理自己的回覆都不能代替授權。

## 支援範圍

- GitHub.com 的 `github-write` 接受單一 UTF-8 JSON 檔。`actor` 須符合 `gh api user` 的登入帳號。建票的 labels 先依 `stage` 和 `kind` 算好。父子關係、看板欄位或階段標籤異動依 [GitHub 對照](github.md) 逐項核准及查回。
- GitHub 與 Gitea 的 `rank-move` 也要核對授權。Gitea 的 `board-sync` 只把卡片移到票現在的階段與領域對應的欄位，不需核准檔。GitHub 缺 gh、Gitea 缺 GITEA_TOKEN 就停在該步。Gitea 排序可能重編整欄，核准時須納入影響範圍。
- 其他操作依後端契約逐項確認。未實作自動查回的路徑遇到斷線，保留現況和待查目標，禁止自動重送。

請求範例每行各是一個獨立檔案。

```jsonl
{"op":"create","actor":"example","title":"修正欄位","body":"補上空值檢查","labels":["stage:backlog"]}
{"op":"comment","actor":"example","id":7,"body":"驗收通過"}
{"op":"close","actor":"example","id":7,"reason":"completed"}
```

建票和關票若查回 0 張或達 1,000 張上限就停。唯一例外是建第一張票，程式另查 [Repository](https://docs.github.com/en/graphql/reference/repos)，確認名稱相符、Issues 已啟用且總數確為 0。關票理由限 `completed` 或 `not_planned`。讀不到 blocker、仍有未解 blocker、既有關閉原因不同就停止。建票及留言需非空 denylist，先掃標題、內文、標籤，送出內容走 [gh api 標準輸入](https://cli.github.com/manual/gh_api)。[Issue](https://docs.github.com/en/rest/issues/issues) 和 [留言](https://docs.github.com/en/rest/issues/comments) 分開查回。

## 核准及重試

1. 先列出操作、帳號、目標、內容、影響範圍，跑不帶 `--approval` 的命令。例如 `python3 "$T" github-write request.json`。退出碼 7 會輸出 `approval` 預覽，此時沒有送出寫入。
2. 由使用者或受信任的外部流程核對明文和預覽，把核准的 `approval` 物件單獨存成 UTF-8 JSON，放在專案外的私有工作目錄。代理不可自行產生或修改授權。工具只比對目標與內容摘要，無法驗明核准人的身分，故不可採用來路不明的檔案。
3. 原指令附加 `--approval /absolute/path/to/approval.json`。內容不同或目標改變會拒絕。GitHub 建票、留言、關票會先讀現況，寫入前在同目錄排他建立空的 `.tickets-<摘要>.sent`。移交時保留請求、核准檔和原目錄，不存憑證。
4. 退出碼 0 且 `ok: true` 才算核對成功。`github-write` 的 `written: false` 表示查回已有相符結果，不能宣稱本次新增。退出碼 3 表示資料不完整或寫入待核對。若 `uncertain: true`，不可刪除紀錄或換個目錄再送。4 或 5 表示外洩檢查未通過，7 表示缺少對應授權。其他錯誤依 stderr 回報。

重試時使用相同指令及核准目錄。重複留言按同票、作者與完整內容比對，建票按同名、作者、內容及指定標籤核對。結果不唯一就停止，保留查證資訊。若要刻意重複同樣內容，需由使用者另行處理。
