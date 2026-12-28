# Windows shell 坑

- **非互動指令預設在背景跑**，不開新視窗、不搶焦點。僅明確要求或需互動時顯示。沿用現有 shell，另啟程序用 PowerShell `Start-Process -WindowStyle Hidden`、Python `creationflags=subprocess.CREATE_NO_WINDOW` 或 Node `windowsHide: true`。子程序逐層套用，保留輸出及 exit code。仍跳窗先暫停重試，查父子程序。
- **Python 重導向用 UTF-8**。stdout 預設 cp950，落檔亂碼先查輸出端。開頭加 `sys.stdout.reconfigure(encoding="utf-8")` 或執行時設 `PYTHONUTF8=1`。
- **PowerShell 5.1** 的 .ps1 含非 ASCII 存 UTF-8 with BOM，否則以 cp950 解碼。交付前在 5.1 用 `[System.Management.Automation.Language.Parser]::ParseFile` 驗語法。pwsh 7 無此限制。
- **`!` 前綴指令一次只給一行**，附驗證，等結果再繼續。多行只剝第一個 `!`，其餘會反轉 bash exit code，讓 `&&` 後段跳過。
- **不用 `cd <目錄> && …`**，避免 cwd 漂移、權限反覆詢問。指令帶絕對路徑，必要時用 `(cd … && cmd)`。派 subagent 時明寫「搜尋用 Grep／Glob 工具＋絕對路徑」，它看不到本條。
- **設定檔**（含 hook、MCP `headersHelper`）用 `C:/Program Files/Git/bin/bash.exe`，裸 `bash` 可能誤用 WSL，找不到 Windows PATH 與檔案。
- **保留 CRLF**。Git Bash 的 `sed -i` 會轉 LF，改用 `sed -b -i`，用 `tr -cd '\r' < 檔 | wc -c` 比對前後 CR 數，`grep -c $'\r$'` 會先吃掉 CR。
