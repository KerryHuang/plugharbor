---
name: guardrails
description: 受託檢查 AI 直接發出的 Git 指令，或產生限定專案和工作階段的防護設定。
---

只檢查使用者指定的指令。把宿主的 PreToolUse JSON 送給 `python3 -B ${CLAUDE_PLUGIN_ROOT}/git_guard.py --host claude --project <絕對路徑>`。Codex 或 agy 改用對應的 host。加 `--preview` 只會列出要整合的設定，沒有註冊。未確認載入與信任前不得宣稱已啟用。只有 session 要攔截時，以 `--session <宿主識別碼>` 取代專案。兩個範圍共用一條設定。

只涵蓋受測 shell 形式的整批 staging、破壞性 Git 操作。人工終端、別名、包裝腳本、遠端工具及宿主未送出的事件沒有保證。若需要人工核准，先停在指令執行前。不得承諾可取代使用者原有政策。
