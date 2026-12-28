#!/usr/bin/env bash
# install.sh 驗證。HOME 導到暫存目錄、CLI 全換成 stub，不碰真的 ~/.claude 與真的 CLI。
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
fail() { echo "FAIL: $1"; exit 1; }
INSTALL="$REPO_DIR/setup/install.sh"
STUB="$TMP/stub"; TOOLS="$TMP/tools"
bash "$REPO_DIR/setup/tests/lib/stub-cli.sh" "$STUB" "$TOOLS"
export STUB_LOG="$TMP/cli.log" STUB_STATE="$TMP/state"
mkdir -p "$STUB_STATE"
BASE_PATH="$STUB:$TOOLS:/usr/bin:/bin"
# Windows 原生程式寫出的是 C:/… 路徑，拿 Git Bash 的 /tmp/… 去比會對不上
nat() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s\n' "$1"; fi; }
hashes() { (cd "$1" && find . -type f | LC_ALL=C sort | while IFS= read -r f; do cksum "$f"; done); }
run() {  # $1=HOME，其餘為 install.sh 參數；預設帶 --with-home，HOME_FLAG= 可拿掉
  local h="$1"; shift
  HOME="$h" PATH="${RUN_PATH:-$BASE_PATH}" PLUGHARBOR_PLUGINS="${PLUGINS-guardrails agent-ops session-style governance research}" bash "$INSTALL" --legacy ${HOME_FLAG---with-home} "$@"
}

# ---------- 1) 舊 hook、重複 skill／agent、kerry.sidebar、codex 版號 ----------
H="$TMP/h1"; mkdir -p "$H/.claude/skills/config-doctor" "$H/.claude/agents"
echo "舊版" > "$H/.claude/skills/config-doctor/SKILL.md"
echo "舊版" > "$H/.claude/agents/skill-reviewer.md"
mkdir -p "$H/.claude/skills/my-own"; echo x > "$H/.claude/skills/my-own/SKILL.md"
old_settings() {  # $1=settings.json 路徑：含舊 claude-home hook，也含名字相近但不該動的
  cat > "$1" <<'JSON'
{"model":"my-model","subagentStatusLine":{"type":"command","command":"\"C:/Program Files/Git/bin/bash.exe\" C:/Users/example/.claude/subagent-statusline.sh"},"permissions":{"deny":["Custom(x)"],"ask":["Bash(rm -rf *)","Bash(rm -r -f *)","Bash(my-ask *)"]},
 "hooks":{"PreToolUse":[
   {"matcher":"Bash","hooks":[{"type":"command","command":"sh -c 'exec python3 \"$HOME/.claude/hooks/guard.py\"'"}]},
   {"matcher":"Agent","hooks":[{"type":"command","command":"python3 $HOME/.claude/hooks/agent-model-guard.py"},{"type":"command","command":"my-agent-hook.sh"}]},
   {"matcher":"AskUserQuestion","hooks":[{"type":"command","command":"python3 $HOME/.claude/hooks/ask-question-guard.py"}]},
   {"matcher":"Edit","hooks":[{"type":"command","command":"python3 ~/.claude/hooks/guard.pyx"},{"type":"command","command":"python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/guard.py\""}]}],
  "Notification":[{"hooks":[{"type":"command","command":"bash ~/.claude/hooks/notification.sh notify"}]}],
  "Stop":[{"hooks":[{"type":"command","command":"python3 \"$HOME/.claude/hooks/feedback-reminder.py\""}]},{"hooks":[{"type":"command","command":"python3 $HOME/.claude/hooks/feedback-capture.py"}]},{"hooks":[{"type":"command","command":"python3 $HOME/.claude/hooks/context-size-reminder.py --via wrap.sh"}]},{"hooks":[{"type":"command","command":"/opt/my/stop"}]}]}}
JSON
}
old_settings "$H/.claude/settings.json"
mkdir -p "$H/.codex"; echo '{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"my-codex-stop"}]}]}}' > "$H/.codex/hooks.json"
TOOLKIT_VER="$(sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$REPO_DIR/plugins/agent-ops/.claude-plugin/plugin.json" | head -1)"
cat > "$STUB_STATE/codex-list" <<EOF
Marketplace \`plugharbor\`
$REPO_DIR/.claude-plugin/marketplace.json

PLUGIN               STATUS              VERSION  SOURCE
agent-ops@plugharbor   installed, enabled  $TOOLKIT_VER    $REPO_DIR/plugins/agent-ops
research@plugharbor  installed, enabled  0.0.1    $REPO_DIR/plugins/research
EOF
printf 'Installed plugins:\r\n- agent-ops (enabled, %s)\r\n    Components: 7 skills\r\n' "$TOOLKIT_VER" > "$STUB_STATE/agy-list"
cat > "$STUB_STATE/herdr-list" <<'EOF'
1 plugins installed:
- kerry.sidebar (Sidebar) enabled [local:/old/claude-home/herdr/plugins/sidebar]
  config: /x/kerry.sidebar
EOF
# codex 對快取整個目錄算 hook 信任 hash：重裝前要清掉來源的 .pytest_cache、.DS_Store，不然會被複製過去
JUNK="$REPO_DIR/plugins/research"
trap 'rm -rf "$TMP" "$JUNK/.pytest_cache" "$JUNK/skills/.pytest_cache"; rm -f "$JUNK/.DS_Store"' EXIT
mkdir -p "$JUNK/.pytest_cache/v" "$JUNK/skills/.pytest_cache"; : > "$JUNK/.DS_Store"
: > "$STUB_LOG"
OUT="$(run "$H")" || fail "install exit 非 0：$OUT"
C="$H/.claude"
[ -f "$C/CLAUDE.md" ]                    || fail "CLAUDE.md 未安裝"
[ -f "$C/shared/engineering.md" ]        || fail "shared/ 未安裝"
[ -f "$C/rules/git-safety.md" ]          || fail "rules/ 未安裝"
[ -f "$C/statusline.sh" ]                || fail "statusline.sh 未安裝"
[ -f "$C/skills/subagent-row/.claude-plugin/plugin.json" ] && [ -f "$C/skills/subagent-row/hooks/register.mjs" ] || fail "subagent-row mod 未安裝"
[ -f "$C/hooks/herdr-parent-tag.py" ]    || fail "herdr-parent-tag.py 未安裝"
# 沒有逐項安裝紀錄的舊 hook、ask 與個人設定一律保留，herdr-parent-tag 補上
for old in 'exec python3' context-size-reminder.py agent-model-guard.py ask-question-guard.py notification.sh feedback-reminder.py feedback-capture.py; do
  grep -qF "$old" "$C/settings.json" || fail "無來源紀錄的舊 hook $old 被移除"
done
grep -q 'guard.pyx' "$C/settings.json" || fail "guard.pyx 不是舊 hook，不該移除"
grep -q 'CLAUDE_PROJECT_DIR/.claude/hooks/guard.py' "$C/settings.json" || fail "專案層的 guard.py 不該移除"
grep -q 'my-agent-hook.sh' "$C/settings.json" || fail "同組裡本機自加的 hook 被移除"
grep -q '/opt/my/stop'     "$C/settings.json" || fail "本機自加的 Stop hook 被移除"
grep -q '"my-model"'       "$C/settings.json" || fail "settings 合併弄丟既有值"
grep -q 'Custom(x)'        "$C/settings.json" || fail "settings 合併弄丟既有清單項"
grep -qF 'Bash(rm -rf *)' "$C/settings.json" && grep -qF 'Bash(rm -r -f *)' "$C/settings.json" || fail "誤刪既有 rm ask 規則"
grep -qF 'Bash(my-ask *)'  "$C/settings.json" || fail "本機自加的 ask 規則被移除"
# Windows 的 statusLine 改用 Git Bash 絕對路徑（內容由第 31 組驗）
WANT='bash ~/.claude/statusline.sh'
if command -v cygpath >/dev/null 2>&1; then WANT="/bin/bash.exe\\\" $(nat "$C")/statusline.sh"; fi
grep -qF "$WANT" "$C/settings.json" || fail "statusLine 未補上：$(grep statusline "$C/settings.json")"
if grep -q 'subagentStatusLine' "$C/settings.json"; then fail "已淘汰的 subagentStatusLine 未移除"; fi
[ "$(grep -o 'herdr-parent-tag.py' "$C/settings.json" | wc -l | tr -d ' ')" = 2 ] || fail "herdr-parent-tag 應有 Pre／Post 各一筆"
grep -q '"Notification"' "$C/settings.json" || fail "既有 Notification 事件應保留"
BK="$(ls -d "$C"/backups/plugharbor-* 2>/dev/null | head -1)"
[ -n "$BK" ] && grep -q 'guard.py' "$BK/settings.json" || fail "合併前未備份 settings.json"
# 重複偵測：沒 --yes 只報不搬
echo "$OUT" | grep -q '^DUP: skills/config-doctor' || fail "沒印 DUP: skills/config-doctor：$OUT"
echo "$OUT" | grep -q '^DUP: agents/skill-reviewer.md' || fail "沒印 DUP: agents/skill-reviewer.md"
if echo "$OUT" | grep -q 'DUP: skills/my-own'; then fail "非 plugharbor 的 skill 不該報 DUP"; fi
[ -f "$C/skills/config-doctor/SKILL.md" ] || fail "沒 --yes 不該搬走 config-doctor"
# CLI
echo "$OUT" | grep -q '^SKIP: pi' || fail "沒有 pi 應印 SKIP: pi"
grep -qx "claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git" "$STUB_LOG" || fail "claude 應以 GitHub 來源註冊 marketplace"
grep -qx "claude plugin install agent-ops@plugharbor --scope user" "$STUB_LOG" || fail "claude 未安裝 agent-ops"
grep -qx "claude plugin install research@plugharbor --scope user" "$STUB_LOG" || fail "claude 未安裝 research"
if grep -q "codex plugin add agent-ops@plugharbor" "$STUB_LOG"; then fail "codex 版號相同不該重裝 agent-ops"; fi
grep -qx "codex plugin add research@plugharbor" "$STUB_LOG" || fail "codex 版號不同應重裝 research"
# codex 的 marketplace 是本機目錄（plugin add 直接讀 clone），upgrade 只對 git 來源有效，呼叫必失敗
if grep -q 'codex plugin marketplace upgrade' "$STUB_LOG"; then fail "codex 本機目錄 marketplace 不該呼叫 upgrade"; fi
grep -q 'my-codex-stop' "$H/.codex/hooks.json" || fail "Codex hooks.json 使用者的條目被移除"
ls "$C"/backups/plugharbor-*/codex/hooks.json >/dev/null 2>&1 || fail "Codex hooks.json 改動前未備份"
echo "$OUT" | grep -q 'UP-TO-DATE: codex agent-ops' || fail "codex 版號相同應印 UP-TO-DATE"
[ ! -e "$JUNK/.pytest_cache" ] && [ ! -e "$JUNK/skills/.pytest_cache" ] && [ ! -e "$JUNK/.DS_Store" ] || fail "codex 重裝前未清掉來源的 .pytest_cache／.DS_Store"
if grep -q "codex plugin marketplace add" "$STUB_LOG"; then fail "codex 已有 plugharbor marketplace 不該再 add"; fi
if grep -q "agy plugin install $REPO_DIR/plugins/agent-ops" "$STUB_LOG"; then fail "agy 版號相同（CRLF 輸出）不該重裝 agent-ops"; fi
grep -qx "agy plugin install $REPO_DIR/plugins/research" "$STUB_LOG" || fail "agy 未安裝 research"
grep -qx "herdr plugin unlink kerry.sidebar" "$STUB_LOG" || fail "herdr 未 unlink kerry.sidebar"
grep -qx "herdr plugin link $REPO_DIR/setup/herdr/plugins/sidebar" "$STUB_LOG" || fail "herdr 未 link 新 sidebar"
[ -f "$H/.codex/AGENTS.md" ] || fail "adapter 未產生 Codex AGENTS.md"

# ---------- 2) 重跑：所有檔案 hash 不變 ----------
hashes "$H" > "$TMP/before"
run "$H" >/dev/null || fail "第二次 install exit 非 0"
hashes "$H" > "$TMP/after"
diff "$TMP/before" "$TMP/after" >/dev/null || fail "重跑不冪等：$(diff "$TMP/before" "$TMP/after" | head -5)"

# ---------- 3) --check 只報不改 ----------
echo "改過" > "$C/rules/git-safety.md"
hashes "$H" > "$TMP/before"
OUT="$(run "$H" --check)" || [ $? -eq 3 ] || fail "--check exit 不是 0／3"
hashes "$H" > "$TMP/after"
diff "$TMP/before" "$TMP/after" >/dev/null || fail "--check 改了檔案"
echo "$OUT" | grep -q 'DIFF: *rules/git-safety.md' || fail "--check 沒報 rules 差異：$OUT"
echo "$OUT" | grep -q 'DUP: skills/config-doctor' || fail "--check 沒報 DUP"

# ---------- 4) 衝突預設不覆蓋，--force 覆蓋且先備份 ----------
run "$H" >/dev/null
grep -q "改過" "$C/rules/git-safety.md" || fail "未加 --force 卻覆蓋使用者檔案"
run "$H" --force >/dev/null
if grep -q "改過" "$C/rules/git-safety.md"; then fail "--force 未覆蓋"; fi
ls "$C"/backups/plugharbor-*/rules/git-safety.md >/dev/null 2>&1 || fail "--force 未備份"

# ---------- 5) --yes 把重複的搬進備份 ----------
OUT="$(run "$H" --yes)" || fail "--yes exit 非 0"
[ ! -e "$C/skills/config-doctor" ]   || fail "--yes 後 config-doctor 應搬走"
[ ! -e "$C/agents/skill-reviewer.md" ] || fail "--yes 後 skill-reviewer.md 應搬走"
ls -d "$C"/backups/plugharbor-*/skills/config-doctor >/dev/null 2>&1 || fail "config-doctor 未搬進備份"
[ -d "$C/skills/my-own" ] || fail "非 plugharbor 的 skill 不該被搬"

# ---------- 6) 有 pi：packages 加相對路徑，保留其他項目，重跑不重複 ----------
bash "$REPO_DIR/setup/tests/lib/stub-cli.sh" "$STUB" "$TOOLS" pi
H="$TMP/h2"; mkdir -p "$H/.pi/agent"
printf '{\n  "packages": ["npm:keep-me"],\n  "defaultModel": "x"\n}\n' > "$H/.pi/agent/settings.json"
OUT="$(PLUGINS="agent-ops research" run "$H")" || fail "有 pi 的 install exit 非 0"
P="$H/.pi/agent/settings.json"
grep -q 'npm:keep-me' "$P" || fail "pi packages 既有項目被移除"
grep -q '"defaultModel": "x"' "$P" || fail "pi settings 其他鍵被動過"
REL_TK="$(sed -n 's/^ *"\(\.\.[^"]*plugins\/agent-ops\)",*$/\1/p' "$P")"
# pi 以字串方式（node path.resolve）解析相對 ~/.pi/agent 的路徑，不走實體 symlink（macOS 的 /var → /private/var）
ABS_TK="$(python3 -c 'import os,sys;print(os.path.normpath(os.path.join(sys.argv[1], sys.argv[2])))' "$H/.pi/agent" "$REL_TK")"
# 期望值也經同一個 python normpath：Windows 上兩邊都會變成 C:\ 形式，直接比 $REPO_DIR（/c/...）比不上
EXP_TK="$(python3 -c 'import os,sys;print(os.path.normpath(sys.argv[1]))' "$REPO_DIR/plugins/agent-ops")"
[ -n "$REL_TK" ] && [ "$ABS_TK" = "$EXP_TK" ] || fail "pi packages 未加指向 agent-ops 的相對路徑：$(cat "$P")"
[ "$(head -2 "$P" | tail -1 | tr -d ' ')" = '"packages":[' ] || fail "pi settings 鍵順序被改：$(cat "$P")"
if grep -q 'obra/superpowers' "$P"; then fail "pi 不應自動安裝 superpowers"; fi
PB="$(ls "$H"/.claude/backups/plugharbor-*/pi/settings.json 2>/dev/null | head -1)"
[ -n "$PB" ] && grep -q 'npm:keep-me' "$PB" && ! grep -q 'plugins/agent-ops' "$PB" || fail "pi settings 改動前未備份原檔"
cp "$P" "$TMP/pi1"; PLUGINS="agent-ops research" run "$H" >/dev/null
cmp -s "$P" "$TMP/pi1" || fail "pi packages 重跑不冪等"
python3 - "$P" <<'PYEOF'
import json, sys
from pathlib import Path
p = Path(sys.argv[1])
d = json.loads(p.read_text(encoding="utf-8"))
d["packages"].append("git:github.com/obra/superpowers")
p.write_text(json.dumps(d), encoding="utf-8")
PYEOF
cp "$P" "$TMP/pi-opt-in"
PLUGINS="agent-ops research" run "$H" >/dev/null || fail "已選用 superpowers 時安裝失敗"
cmp -s "$P" "$TMP/pi-opt-in" || fail "不應改寫已選用的 superpowers"
rm "$STUB/pi"

# ---------- 7) 沒有 node、沒有 herdr：清楚 SKIP，exit 0 ----------
mv "$STUB/herdr" "$TMP/herdr.off"; rm -f "$TOOLS/node"
H="$TMP/h3"; mkdir -p "$H"
if PATH="$BASE_PATH" command -v node >/dev/null 2>&1; then
  echo "NOTE: 系統目錄有 node，略過「沒有 node」案例"
else
  OUT="$(run "$H")" || fail "沒有 node 時 exit 非 0：$OUT"
  echo "$OUT" | grep -q '^SKIP: node' || fail "沒有 node 應印 SKIP: node：$OUT"
fi
OUT="$(run "$H")" || fail "沒有 herdr 時 exit 非 0"
echo "$OUT" | grep -q '^SKIP: herdr（未安裝）' || fail "沒有 herdr 應印 SKIP: herdr（未安裝）"
# 只有 Herdr Core（herdr-core，沒有舊版 herdr CLI）：不報未安裝，說明 Core 不需要側欄 plugin
printf '#!/usr/bin/env bash\nexit 0\n' > "$STUB/herdr-core"; chmod +x "$STUB/herdr-core"
OUT="$(run "$H")" || fail "只有 Herdr Core 時 exit 非 0"
echo "$OUT" | grep -q '^SKIP: herdr（偵測到 Herdr Core' || fail "只有 Herdr Core 應印偵測到 Core：$OUT"
rm "$STUB/herdr-core"
mv "$TMP/herdr.off" "$STUB/herdr"

# ---------- 8) 預設只裝 user 層 10 個（PH_USER_PLUGINS） ----------
H="$TMP/h4"; mkdir -p "$H"; : > "$STUB_LOG"
PLUGINS="" run "$H" >/dev/null || fail "預設 plugin 清單 install exit 非 0"
[ "$(grep -c '^claude plugin install ' "$STUB_LOG")" = 10 ] || fail "預設應只裝 user 層 10 個：$(grep '^claude plugin install ' "$STUB_LOG")"
for p in guardrails agent-ops session-style governance transcribe research graphify browser doc-convert workspace; do
  grep -qx "claude plugin install $p@plugharbor --scope user" "$STUB_LOG" || fail "預設應裝 user 層 $p"
done
if grep -q '^claude plugin install lifecycle' "$STUB_LOG"; then fail "專案層 lifecycle 不該裝到 user 層"; fi

# ---------- 9) 沒有 claude：舊 hook 保留並印 STALE（沒有擁有者 plugin 替代就不拿掉 guard） ----------
NOCLAUDE="$TMP/stub-noclaude"
bash "$REPO_DIR/setup/tests/lib/stub-cli.sh" "$NOCLAUDE" "$TOOLS" codex agy herdr
H="$TMP/h5"; mkdir -p "$H/.claude"; old_settings "$H/.claude/settings.json"
OUT="$(RUN_PATH="$NOCLAUDE:$TOOLS:/usr/bin:/bin" run "$H")" || fail "沒有 claude 時 exit 非 0"
echo "$OUT" | grep -q '^SKIP: claude' || fail "沒有 claude 應印 SKIP: claude"
grep -q 'agent-model-guard.py' "$H/.claude/settings.json" || fail "沒有 claude 時不該移除舊 guard hook"
echo "$OUT" | grep -q 'STALE: *settings.json hooks.PreToolUse agent-model-guard.py' || fail "沒有 claude 時應印 STALE：$OUT"
ls "$H"/.claude/backups/plugharbor-*/settings.json >/dev/null 2>&1 || fail "合併前應備份既有設定"

# ---------- 10) 沒選任何擁有者 plugin（只裝 research）：舊 hook 保留 ----------
H="$TMP/h6"; mkdir -p "$H/.claude"; old_settings "$H/.claude/settings.json"
OUT="$(PLUGINS="research" run "$H")" || fail "只裝 research 時 exit 非 0"
grep -q 'agent-model-guard.py' "$H/.claude/settings.json" || fail "沒裝擁有者 plugin 時不該移除舊 guard hook"
echo "$OUT" | grep -q '^STALE: ' || fail "沒裝擁有者 plugin 時應印 STALE"

# ---------- 11) guardrails 安裝失敗，仍保留所有既有 hook ----------
export STUB_STATE="$TMP/state-fail"; mkdir -p "$STUB_STATE"
echo "claude plugin install guardrails@plugharbor --scope user" > "$STUB_STATE/fail"
H="$TMP/h7"; mkdir -p "$H/.claude"; old_settings "$H/.claude/settings.json"
if OUT="$(run "$H")"; then fail "claude 安裝失敗時應 exit 1"; fi
echo "$OUT" | grep -q '^FAIL: claude plugin install guardrails' || fail "沒印 claude 安裝失敗：$OUT"
grep -q 'exec python3' "$H/.claude/settings.json" || fail "guardrails 沒裝好就不該移除舊 guard.py"
grep -q 'notification.sh' "$H/.claude/settings.json" || fail "guardrails 沒裝好就不該移除舊 notification.sh"
echo "$OUT" | grep -q '^STALE: *settings.json hooks.PreToolUse guard.py' || fail "guard.py 保留時應印 STALE：$OUT"
grep -q 'agent-model-guard.py' "$H/.claude/settings.json" || fail "即使 agent-ops 已裝好，也應保留既有 agent-model-guard.py"
grep -q 'ask-question-guard.py' "$H/.claude/settings.json" || fail "應保留既有 ask-question-guard.py"

# ---------- 11b) 部分成功：guardrails 裝好、session-style 裝失敗 → guard.py、ask-question-guard.py 都保留並印 STALE ----------
export STUB_STATE="$TMP/state-partial"; mkdir -p "$STUB_STATE"
echo "claude plugin install session-style@plugharbor --scope user" > "$STUB_STATE/fail"
H="$TMP/h7b"; mkdir -p "$H/.claude"; old_settings "$H/.claude/settings.json"
if OUT="$(run "$H")"; then fail "部分成功時應 exit 1"; fi
echo "$OUT" | grep -q '^FAIL: claude plugin install session-style' || fail "沒印 session-style 安裝失敗：$OUT"
grep -q 'exec python3' "$H/.claude/settings.json" || fail "guardrails 已裝好仍應保留原有 guard.py"
grep -q 'notification.sh' "$H/.claude/settings.json" || fail "應保留原有 notification.sh"
grep -q 'ask-question-guard.py' "$H/.claude/settings.json" || fail "session-style 沒裝好，ask-question-guard.py 應保留"
echo "$OUT" | grep -q '^STALE: *settings.json hooks.PreToolUse ask-question-guard.py' || fail "ask-question-guard.py 保留時應印 STALE：$OUT"
echo "$OUT" | grep -q '^STALE: *settings.json hooks.PreToolUse guard.py' || fail "應列出保留的 guard.py"
echo "---- 部分成功實際輸出 ----"; echo "$OUT" | grep -E '^(CLEAN|STALE|FAIL):' || true

# ---------- 12) claude 升級：版號相同 UP-TO-DATE、不同先 marketplace update 再 plugin update ----------
export STUB_STATE="$TMP/state-up"; mkdir -p "$STUB_STATE"
echo '[{"name": "plugharbor", "source": "git", "url": "https://github.com/KerryHuang/plugharbor.git"}]' > "$STUB_STATE/claude-mkt"
printf '[{"id": "agent-ops@plugharbor", "version": "%s", "scope": "user"},\n {"id": "research@plugharbor", "version": "0.0.1", "scope": "user"},\n {"id": "research@plugharbor", "version": "9.9.9", "scope": "project"}]\n' "$TOOLKIT_VER" > "$STUB_STATE/claude-list"
H="$TMP/h8"; mkdir -p "$H/.claude"; old_settings "$H/.claude/settings.json"; : > "$STUB_LOG"
OUT="$(run "$H")" || fail "claude 升級情境 exit 非 0：$OUT"
if grep -q 'claude plugin marketplace add' "$STUB_LOG"; then fail "已有 marketplace 不該再 add"; fi
echo "$OUT" | grep -q "UP-TO-DATE: claude agent-ops $TOOLKIT_VER" || fail "claude 版號相同應 UP-TO-DATE"
if grep -q 'claude plugin \(install\|update\) agent-ops' "$STUB_LOG"; then fail "claude 版號相同不該重裝 agent-ops"; fi
grep -qx 'claude plugin update research@plugharbor --scope user' "$STUB_LOG" || fail "claude 版號不同應 update research"
[ "$(grep -n '^claude plugin marketplace update plugharbor$' "$STUB_LOG" | cut -d: -f1)" -lt "$(grep -n '^claude plugin update research' "$STUB_LOG" | cut -d: -f1)" ] \
  || fail "claude update 前應先 marketplace update"
for old in 'exec python3' context-size-reminder.py agent-model-guard.py ask-question-guard.py notification.sh feedback-reminder.py feedback-capture.py; do
  grep -qF "$old" "$H/.claude/settings.json" || fail "升級不應刪除 $old"
done
# marketplace 更新失敗：只警告，照樣 update
echo "claude plugin marketplace update plugharbor" > "$STUB_STATE/fail"; : > "$STUB_LOG"
OUT="$(run "$H")" || fail "marketplace update 失敗不該讓 install 失敗：$OUT"
echo "$OUT" | grep -q '^WARN: claude plugin marketplace update plugharbor' || fail "marketplace update 失敗應印 WARN"
grep -qx 'claude plugin update research@plugharbor --scope user' "$STUB_LOG" || fail "marketplace update 失敗後仍應 update"
# 全新安裝新 plugin（guardrails 未裝）前也要先更新 marketplace 快取，否則舊快取找不到它
printf '[{"id": "agent-ops@plugharbor", "version": "0.0.1", "scope": "user"}]\n' > "$STUB_STATE/claude-list"
rm -f "$STUB_STATE/fail"; : > "$STUB_LOG"
H="$TMP/h8b"; mkdir -p "$H/.claude"
run "$H" >/dev/null || fail "guardrails 未裝的升級情境 exit 非 0"
MU="$(grep -n '^claude plugin marketplace update plugharbor$' "$STUB_LOG" | head -1 | cut -d: -f1)"
GI="$(grep -n '^claude plugin install guardrails@plugharbor' "$STUB_LOG" | head -1 | cut -d: -f1)"
[ -n "$MU" ] && [ -n "$GI" ] && [ "$MU" -lt "$GI" ] || fail "全新安裝 guardrails 前應先 marketplace update（update 行 ${MU:-無}、install 行 ${GI:-無}）"
export STUB_STATE="$TMP/state"

# ---------- 13) python 偵測：先 python3、要 3.6 以上 ----------
REAL_PY="$(command -v python3)"
PYS="$TMP/pys"; mkdir -p "$PYS"
printf '#!/bin/sh\nexit 1\n' > "$PYS/python3"
printf '#!/bin/sh\nexec "%s" "$@"\n' "$REAL_PY" > "$PYS/python"
chmod +x "$PYS/python3" "$PYS/python"
GOT="$(PATH="$PYS:/usr/bin:/bin" REPO_DIR="$REPO_DIR" bash -c '. "$REPO_DIR/setup/lib.sh"; echo "$PY"')"
[ "$GOT" = python ] || fail "python3 壞掉時應改用 python，實得「${GOT}」"
# 版本檢查失敗（例如 python 2.x）就不採用
printf '#!/bin/sh\ncase "$*" in *version_info*) exit 1 ;; esac\nexec "%s" "$@"\n' "$REAL_PY" > "$PYS/python"
GOT="$(PATH="$PYS:/usr/bin:/bin" REPO_DIR="$REPO_DIR" bash -c '. "$REPO_DIR/setup/lib.sh"; echo "$PY"')"
if [ "$GOT" = python ]; then fail "版本檢查沒過的 python 不該採用"; fi
GOT="$(PATH="$STUB:$TOOLS:/usr/bin:/bin" REPO_DIR="$REPO_DIR" bash -c '. "$REPO_DIR/setup/lib.sh"; echo "$PY"')"
[ "$GOT" = python3 ] || fail "python3 正常時應優先用 python3，實得「${GOT}」"

# ---------- 14) PLUGHARBOR_PLUGINS 有萬用字元或不存在的名字：拒絕 ----------
H="$TMP/h9"; mkdir -p "$H"
if (cd "$REPO_DIR/plugins" && PLUGINS='*' run "$H" >/dev/null); then fail "PLUGHARBOR_PLUGINS='*' 應被拒絕"; fi

# ---------- 15) marketplace 偵測：輸出很長（真實 codex plugin list 數百行）時，pipefail 下不能因 SIGPIPE 誤判沒有 ----------
. "$REPO_DIR/setup/lib.sh"
BIG="$(printf 'Marketplace `plugharbor`\n'; for i in $(seq 1 3000); do printf 'filler-%s@other  not installed  https://example.invalid/some/long/path/%s\n' "$i" "$i"; done)"
printf '%s\n' "$BIG" | ph_codex_has_marketplace || fail "codex 輸出很長時偵測不到 plugharbor marketplace"
BIGJ="$(printf '[{"name": "plugharbor"}'; for i in $(seq 1 3000); do printf ',{"name": "filler-%s", "source": "https://example.invalid/long/path/%s"}' "$i" "$i"; done; printf ']')"
printf '%s\n' "$BIGJ" | ph_claude_has_marketplace || fail "claude 輸出很長時偵測不到 plugharbor marketplace"
# 真實 codex plugin list 可達數 MB（2026-12-17 實測 4.5 MB），判空白不能用 ${out//…/}（bash 平方級，CPU 空轉不結束）
HUGE="$TMP/codex-huge"
for i in $(seq 1 20000); do printf 'filler-%s@other  not installed  0.1.0  https://example.invalid/%0180d\n' "$i" 0; done > "$HUGE"
( codex() { cat "$HUGE"; }; ph_codex_list > "$TMP/codex-huge.out" ) & LIST_PID=$!
for _ in $(seq 1 100); do kill -0 "$LIST_PID" 2>/dev/null || break; sleep 0.2; done
if kill -0 "$LIST_PID" 2>/dev/null; then kill "$LIST_PID"; fail "codex 輸出數 MB 時 ph_codex_list 20 秒內沒結束"; fi
wait "$LIST_PID" || fail "codex 輸出數 MB 時 ph_codex_list 失敗"
[ "$(wc -l < "$TMP/codex-huge.out")" -eq 20000 ] || fail "ph_codex_list 輸出行數不對"
( codex() { printf '  \n\n'; }; ph_codex_list ) 2>/dev/null && fail "codex 輸出全空白時 ph_codex_list 應失敗"

# ---------- 16) 舊的本機目錄 marketplace：先 remove 再以 GitHub 來源重加 ----------
export STUB_STATE="$TMP/state-dir"; mkdir -p "$STUB_STATE"
echo '[{"name": "plugharbor", "source": "directory", "path": "/old/clone"}]' > "$STUB_STATE/claude-mkt"
H="$TMP/h10"; mkdir -p "$H"; : > "$STUB_LOG"
OUT="$(run "$H")" || fail "目錄來源遷移 exit 非 0：$OUT"
RM="$(grep -n '^claude plugin marketplace remove plugharbor$' "$STUB_LOG" | cut -d: -f1)"
AD="$(grep -n '^claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git$' "$STUB_LOG" | cut -d: -f1)"
[ -n "$RM" ] && [ -n "$AD" ] && [ "$RM" -lt "$AD" ] || fail "目錄來源應先 remove 再加 GitHub 來源：$(cat "$STUB_LOG")"
OUT="$(run "$H" --check)" || [ $? -eq 3 ] || fail "--check exit 不是 0／3"
echo "$OUT" | grep -q 'STALE: claude marketplace plugharbor' || fail "--check 應報目錄來源 STALE：$OUT"
export STUB_STATE="$TMP/state"

# ---------- 17) 專案層 plugin 裝在 user 層：四個 CLI 都移除；專案 scope 不動；PLUGHARBOR_PLUGINS 指定的保留 ----------
bash "$REPO_DIR/setup/tests/lib/stub-cli.sh" "$STUB" "$TOOLS" pi
export STUB_STATE="$TMP/state-proj"; mkdir -p "$STUB_STATE"
echo '[{"name": "plugharbor", "source": "git"}]' > "$STUB_STATE/claude-mkt"
printf '[{"id": "lifecycle@plugharbor", "version": "1.0.0", "scope": "user"},\n {"id": "discovery@plugharbor", "version": "1.0.0", "scope": "user"},\n {"id": "ui-ux@plugharbor", "version": "1.0.0", "scope": "local", "projectPath": "/p"}]\n' > "$STUB_STATE/claude-list"
{
  echo 'Marketplace `plugharbor`'
  echo "lifecycle@plugharbor   installed, enabled  1.0.0    $REPO_DIR/plugins/lifecycle"
  echo "ui-ux@plugharbor    not installed       1.0.0    $REPO_DIR/plugins/ui-ux"
} > "$STUB_STATE/codex-list"
printf 'Installed plugins:\n- lifecycle (enabled, 1.0.0)\n' > "$STUB_STATE/agy-list"
H="$TMP/h11"; mkdir -p "$H/.pi/agent"
python3 -c 'import json,os,sys;h,r=sys.argv[1],sys.argv[2];d=os.path.join(h,".pi/agent");json.dump({"packages":["npm:keep-me",os.path.relpath(os.path.join(r,"plugins/lifecycle"),d).replace(os.sep,"/"),os.path.relpath(os.path.join(r,"plugins/agent-ops"),d).replace(os.sep,"/")]},open(os.path.join(d,"settings.json"),"w"))' "$H" "$REPO_DIR"
cp "$H/.pi/agent/settings.json" "$TMP/pi-before"
OUT="$(run "$H" --check)" || [ $? -eq 3 ] || fail "--check exit 不是 0／3"
for x in "claude lifecycle" "claude discovery" "codex lifecycle" "agy lifecycle" "pi lifecycle"; do
  echo "$OUT" | grep -q "STALE: ${x}（專案層" || fail "--check 應報 STALE: ${x}：$OUT"
done
cmp -s "$H/.pi/agent/settings.json" "$TMP/pi-before" || fail "--check 不該改 pi settings"
: > "$STUB_LOG"
OUT="$(PLUGINS="agent-ops research discovery" run "$H")" || fail "移除專案層 exit 非 0：$OUT"
grep -qx 'claude plugin uninstall lifecycle@plugharbor --scope user' "$STUB_LOG" || fail "claude 應移除 user 層 lifecycle"
if grep -q 'claude plugin uninstall discovery' "$STUB_LOG"; then fail "PLUGHARBOR_PLUGINS 指定的 discovery 不該移除"; fi
if grep -q 'uninstall ui-ux' "$STUB_LOG"; then fail "local scope 的 ui-ux 不該動"; fi
grep -qx 'codex plugin remove lifecycle@plugharbor' "$STUB_LOG" || fail "codex 應移除 lifecycle"
if grep -q 'codex plugin remove ui-ux' "$STUB_LOG"; then fail "codex 沒裝的 ui-ux 不該移除"; fi
grep -qx 'agy plugin uninstall lifecycle' "$STUB_LOG" || fail "agy 應移除 lifecycle"
P="$H/.pi/agent/settings.json"
if grep -q 'plugins/lifecycle' "$P"; then fail "pi packages 應移除 lifecycle：$(cat "$P")"; fi
grep -q 'npm:keep-me' "$P" && grep -q 'plugins/agent-ops' "$P" || fail "pi packages 其他項目被動到：$(cat "$P")"
ls "$H"/.claude/backups/plugharbor-*/pi/settings.json >/dev/null 2>&1 || fail "pi settings 移除前未備份"
rm "$STUB/pi"
export STUB_STATE="$TMP/state"

# ---------- 18) Git Bash（有 cygpath）：交給 Windows 原生 python 的 pi 路徑要先轉成 C:/ 形式 ----------
bash "$REPO_DIR/setup/tests/lib/stub-cli.sh" "$STUB" "$TOOLS" pi
export REAL_CYGPATH="$(command -v cygpath 2>/dev/null || true)"
cat > "$STUB/cygpath" <<'SH'
#!/usr/bin/env bash
[ "$1" = "-m" ] && shift
echo "cygpath -m $1" >> "$STUB_LOG"
# 真的 Git Bash 上轉呼叫原本的 cygpath：原樣回傳 /c/... 會讓 Windows 原生 python 比對不到路徑
if [ -n "${REAL_CYGPATH:-}" ]; then exec "$REAL_CYGPATH" -m "$1"; fi
printf '%s\n' "$1"
SH
chmod +x "$STUB/cygpath"
H="$TMP/h12"; mkdir -p "$H/.pi/agent"; : > "$STUB_LOG"
run "$H" >/dev/null || fail "有 cygpath 的 install exit 非 0"
grep -qx "cygpath -m $H/.pi/agent" "$STUB_LOG" || fail "pi 設定目錄應先經 cygpath -m 轉換：$(grep cygpath "$STUB_LOG")"
grep -qx "cygpath -m $REPO_DIR/plugins/agent-ops" "$STUB_LOG" || fail "pi package 路徑應先經 cygpath -m 轉換"
rm "$STUB/pi" "$STUB/cygpath"

# ---------- 19) 舊名→新名：--check 報 RENAME，實跑在四個 CLI 卸舊名，不裝舊名 ----------
bash "$REPO_DIR/setup/tests/lib/stub-cli.sh" "$STUB" "$TOOLS" pi
export STUB_STATE="$TMP/state-rename"; mkdir -p "$STUB_STATE"
echo '[{"name": "plugharbor", "source": "git"}]' > "$STUB_STATE/claude-mkt"
printf '[{"id": "old-tool@plugharbor", "version": "0.9.0", "scope": "user"}]\n' > "$STUB_STATE/claude-list"
{
  echo 'Marketplace `plugharbor`'
  echo "old-tool@plugharbor  installed, enabled  0.9.0    $REPO_DIR/plugins/old-tool"
} > "$STUB_STATE/codex-list"
printf 'Installed plugins:\n- old-tool (enabled, 0.9.0)\n' > "$STUB_STATE/agy-list"
H="$TMP/h13"; mkdir -p "$H/.pi/agent"
python3 -c 'import json,os,sys;h,r=sys.argv[1],sys.argv[2];d=os.path.join(h,".pi/agent");json.dump({"packages":["npm:keep-me",os.path.relpath(os.path.join(r,"plugins/old-tool"),d).replace(os.sep,"/")]},open(os.path.join(d,"settings.json"),"w"))' "$H" "$REPO_DIR"
cp "$H/.pi/agent/settings.json" "$TMP/pi-before"
OUT="$(PLUGHARBOR_RENAMES="old-tool:agent-ops" run "$H" --check)" || [ $? -eq 3 ] || fail "改名 --check exit 不是 0／3：$OUT"
for x in claude codex agy pi; do
  echo "$OUT" | grep -q "^RENAME: $x old-tool → agent-ops" || fail "--check 應報 RENAME: $x old-tool → agent-ops：$OUT"
done
cmp -s "$H/.pi/agent/settings.json" "$TMP/pi-before" || fail "--check 不該改 pi settings"
: > "$STUB_LOG"
OUT="$(PLUGHARBOR_RENAMES="old-tool:agent-ops" run "$H")" || fail "改名實跑 exit 非 0：$OUT"
grep -qx 'claude plugin uninstall old-tool@plugharbor --scope user' "$STUB_LOG" || fail "claude 應卸 old-tool：$(cat "$STUB_LOG")"
grep -qx 'codex plugin remove old-tool@plugharbor' "$STUB_LOG" || fail "codex 應卸 old-tool"
grep -qx 'agy plugin uninstall old-tool' "$STUB_LOG" || fail "agy 應卸 old-tool"
if grep -q ' install old-tool\| add old-tool' "$STUB_LOG"; then fail "不該安裝舊名"; fi
grep -qx 'claude plugin install agent-ops@plugharbor --scope user' "$STUB_LOG" || fail "新名 agent-ops 應照常安裝"
P="$H/.pi/agent/settings.json"
if grep -q 'plugins/old-tool' "$P"; then fail "pi 應移除 old-tool：$(cat "$P")"; fi
grep -q 'npm:keep-me' "$P" && grep -q 'plugins/agent-ops' "$P" || fail "pi 其他項目被動到或新名沒加：$(cat "$P")"

# ---------- 20) 舊名與新名都已安裝、新名是最新：只卸舊名，不重裝新名 ----------
printf '[{"id": "old-tool@plugharbor", "version": "0.9.0", "scope": "user"},\n {"id": "agent-ops@plugharbor", "version": "%s", "scope": "user"}]\n' "$TOOLKIT_VER" > "$STUB_STATE/claude-list"
mkdir -p "$TMP/h14" "$TMP/h15"; : > "$STUB_LOG"
OUT="$(PLUGHARBOR_RENAMES="old-tool:agent-ops" PLUGINS="agent-ops" run "$TMP/h14")" || fail "新舊並存 exit 非 0：$OUT"
grep -qx 'claude plugin uninstall old-tool@plugharbor --scope user' "$STUB_LOG" || fail "新舊並存應卸舊名"
if grep -q '^claude plugin \(install\|update\) agent-ops' "$STUB_LOG"; then fail "新名已是最新不該重裝：$(cat "$STUB_LOG")"; fi

# ---------- 21) 沒有改名對照（正式值）：不印 RENAME ----------
OUT="$(run "$TMP/h15" --check)" || [ $? -eq 3 ] || fail "無對照 --check exit 不是 0／3"
if echo "$OUT" | grep -q '^RENAME:'; then fail "沒有對照不該印 RENAME：$OUT"; fi
# 新名是專案層：訊息要指向 install-project.sh，不能說「新名照常安裝」
printf '[{"id": "old-discovery@plugharbor", "version": "0.9.0", "scope": "user"}]\n' > "$STUB_STATE/claude-list"
OUT="$(PLUGHARBOR_RENAMES="old-discovery:discovery" run "$TMP/h15" --check)" || [ $? -eq 3 ] || fail "專案層改名 --check exit 不是 0／3"
echo "$OUT" | grep -q '^RENAME: claude old-discovery → discovery.*install-project.sh' || fail "專案層新名應指向 install-project.sh：$OUT"
if echo "$OUT" | grep -q '^RENAME: claude old-discovery.*照常安裝'; then fail "專案層新名不該說照常安裝：$OUT"; fi

# ---------- 22) 正式對照 dev-flow → workspace：workspace 已是最新，四個 CLI 只卸 dev-flow、不重裝 workspace ----------
case " $(bash -c '. "$1/setup/lib.sh"; echo $PH_USER_PLUGINS' _ "$REPO_DIR") " in *" dev-flow "*) fail "PH_USER_PLUGINS 不該含 dev-flow" ;; esac
WS_VER="$(sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$REPO_DIR/plugins/workspace/.claude-plugin/plugin.json" | head -1)"
printf '[{"id": "dev-flow@plugharbor", "version": "0.9.0", "scope": "user"},\n {"id": "workspace@plugharbor", "version": "%s", "scope": "user"}]\n' "$WS_VER" > "$STUB_STATE/claude-list"
{
  echo 'Marketplace `plugharbor`'
  echo "dev-flow@plugharbor  installed, enabled  0.9.0    $REPO_DIR/plugins/dev-flow"
  echo "workspace@plugharbor  installed, enabled  $WS_VER    $REPO_DIR/plugins/workspace"
} > "$STUB_STATE/codex-list"
printf 'Installed plugins:\n- dev-flow (enabled, 0.9.0)\n- workspace (enabled, %s)\n' "$WS_VER" > "$STUB_STATE/agy-list"
H="$TMP/h16"; mkdir -p "$H/.pi/agent"
python3 -c 'import json,os,sys;h,r=sys.argv[1],sys.argv[2];d=os.path.join(h,".pi/agent");json.dump({"packages":[os.path.relpath(os.path.join(r,p),d).replace(os.sep,"/") for p in ("plugins/dev-flow","plugins/workspace")]},open(os.path.join(d,"settings.json"),"w"))' "$H" "$REPO_DIR"
OUT="$(PLUGINS="workspace" run "$H" --check)" || [ $? -eq 3 ] || fail "(22) --check exit 不是 0／3：$OUT"
for x in claude codex agy pi; do
  echo "$OUT" | grep -q "^RENAME: $x dev-flow → workspace" || fail "(22) --check 應報 RENAME: $x dev-flow → workspace：$OUT"
done
: > "$STUB_LOG"
OUT="$(PLUGINS="workspace" run "$H")" || fail "(22) 實跑 exit 非 0：$OUT"
grep -qx 'claude plugin uninstall dev-flow@plugharbor --scope user' "$STUB_LOG" || fail "(22) claude 應卸 dev-flow：$(cat "$STUB_LOG")"
grep -qx 'codex plugin remove dev-flow@plugharbor' "$STUB_LOG" || fail "(22) codex 應卸 dev-flow"
grep -qx 'agy plugin uninstall dev-flow' "$STUB_LOG" || fail "(22) agy 應卸 dev-flow"
if grep -q '^claude plugin \(install\|update\) workspace\|^codex plugin add workspace\|^agy plugin install .*/workspace$' "$STUB_LOG"; then fail "(22) workspace 已是最新不該重裝：$(cat "$STUB_LOG")"; fi
P="$H/.pi/agent/settings.json"
if grep -q 'plugins/dev-flow' "$P"; then fail "(22) pi 應移除 dev-flow：$(cat "$P")"; fi
[ "$(grep -c 'plugins/workspace' "$P")" = 1 ] || fail "(22) pi 的 workspace 應保留且不重複：$(cat "$P")"
rm "$STUB/pi"
export STUB_STATE="$TMP/state"

# ---------- 23) codex：marketplace 已移除舊名時 plugin list 不列它，改看 config.toml 的登記 ----------
printf '[{"id": "workspace@plugharbor", "version": "%s", "scope": "user"}]\n' "$WS_VER" > "$STUB_STATE/claude-list"
{
  echo 'Marketplace `plugharbor`'
  echo "workspace@plugharbor  installed, enabled  $WS_VER    $REPO_DIR/plugins/workspace"
} > "$STUB_STATE/codex-list"
printf 'Installed plugins:\n- workspace (enabled, %s)\n' "$WS_VER" > "$STUB_STATE/agy-list"
H="$TMP/h23"; mkdir -p "$H/.codex"
printf '[plugins."dev-flow@plugharbor"]\nenabled = true\n\n[plugins."workspace@plugharbor"]\nenabled = true\n' > "$H/.codex/config.toml"
OUT="$(PLUGINS="workspace" run "$H" --check)" || [ $? -eq 3 ] || fail "(23) --check exit 不是 0／3：$OUT"
echo "$OUT" | grep -q "^RENAME: codex dev-flow → workspace" || fail "(23) config.toml 登記的 dev-flow 應報 RENAME：$OUT"
: > "$STUB_LOG"
OUT="$(PLUGINS="workspace" run "$H")" || fail "(23) 實跑 exit 非 0：$OUT"
grep -qx 'codex plugin remove dev-flow@plugharbor' "$STUB_LOG" || fail "(23) codex 應卸 config.toml 登記的 dev-flow：$(cat "$STUB_LOG")"
if grep -q 'codex plugin remove workspace' "$STUB_LOG"; then fail "(23) workspace 不該被卸"; fi

# ---------- 24) PLUGHARBOR_PLUGINS 寫舊名：改用新名並提示，不 FAIL；新舊並列只裝一次 ----------
H="$TMP/h24"; mkdir -p "$H"
OUT="$(PLUGINS="dev-flow workspace" run "$H" --check || true)"
echo "$OUT" | grep -q "^NOTE: PLUGHARBOR_PLUGINS 的 dev-flow 已改名為 workspace" || fail "(24) 舊名應提示改用新名：$OUT"
if echo "$OUT" | grep -q "^FAIL"; then fail "(24) 舊名不該 FAIL：$OUT"; fi
[ "$(echo "$OUT" | grep -c "claude workspace")" -eq 1 ] || fail "(24) workspace 應只處理一次：$OUT"
rc=0; PLUGINS="workspace" run "$H" --check >/dev/null || rc=$?
[ "$rc" -eq 3 ] || fail "(24) --check 有差異應 exit 3，實際 ${rc}"

# ---------- 25) 只有 claude：codex、agy 印 SKIP 並照常完成，不呼叫它們 ----------
ONLYCLAUDE="$TMP/stub-onlyclaude"
bash "$REPO_DIR/setup/tests/lib/stub-cli.sh" "$ONLYCLAUDE" "$TOOLS" claude
H="$TMP/h25"; mkdir -p "$H"; : > "$STUB_LOG"
OUT="$(RUN_PATH="$ONLYCLAUDE:$TOOLS:/usr/bin:/bin" run "$H")" || fail "(25) 只有 claude 時 exit 非 0：$OUT"
echo "$OUT" | grep -q '^SKIP: codex（未安裝）' || fail "(25) 沒有 codex 應印 SKIP: codex：$OUT"
echo "$OUT" | grep -q '^SKIP: agy（未安裝）' || fail "(25) 沒有 agy 應印 SKIP: agy：$OUT"
if grep -qE '^(codex|agy) ' "$STUB_LOG"; then fail "(25) 沒裝的 CLI 不該被呼叫：$(cat "$STUB_LOG")"; fi

# ---------- 26) --check-projects：依 claude plugin list 的專案層紀錄逐一比對，只報不改 ----------
H="$TMP/h26"; mkdir -p "$H"; echo '[{"name": "plugharbor", "source": "git"}]' > "$STUB_STATE/claude-mkt"
P26="$TMP/p26"; mkdir -p "$P26"; git -C "$P26" init -q; P26="$(cd "$P26" && pwd -P)"
OK26="$TMP/ok26"; mkdir -p "$OK26"; git -C "$OK26" init -q; OK26="$(cd "$OK26" && pwd -P)"
# Windows：claude 記的 projectPath 是原生路徑（C:/…）；寫 /tmp/… 進假清單會在 Git Bash 傳參給 python 時兩邊對不上
P26="$(nat "$P26")"; OK26="$(nat "$OK26")"; T26="$(nat "$TMP")"
HOME="$H" PATH="$BASE_PATH" bash "$REPO_DIR/setup/install-project.sh" --legacy "$OK26" ui-ux >/dev/null || fail "(26) 前置安裝失敗"
UIV="$(sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$REPO_DIR/plugins/ui-ux/.claude-plugin/plugin.json" | head -1)"
printf '[{"id": "lifecycle@plugharbor", "version": "0.0.1", "scope": "local", "projectPath": "%s"},
 {"id": "ui-ux@plugharbor", "version": "%s", "scope": "local", "projectPath": "%s"},
 {"id": "blog@plugharbor", "version": "0.1.0", "scope": "local", "projectPath": "%s/gone"},
 {"id": "agent-ops@plugharbor", "version": "0.0.1", "scope": "user"},
 {"id": "other@elsewhere", "version": "1", "scope": "local", "projectPath": "%s"}]\n' \
  "$P26" "$UIV" "$OK26" "$T26" "$P26" > "$STUB_STATE/claude-list"
hashes "$P26" > "$TMP/before26"; : > "$STUB_LOG"
rc=0; OUT="$(run "$H" --check-projects)" || rc=$?
[ "$rc" -eq 3 ] || fail "(26) 有落後應 exit 3，實際 ${rc}：$OUT"
echo "$OUT" | grep -q "^PROJECT: ${P26}（local：lifecycle）" || fail "(26) 應列出落後的專案：$OUT"
echo "$OUT" | grep -q "^  OUTDATED: claude lifecycle 0.0.1 → " || fail "(26) 應帶出 install-project 的差異：$OUT"
echo "$OUT" | grep -q "^STALE: $T26/gone" || fail "(26) 不存在的專案目錄應報 STALE：$OUT"
echo "$OUT" | grep -q "^UP-TO-DATE: ${OK26}（" || fail "(26) 一致的專案應報 UP-TO-DATE：$OUT"
if echo "$OUT" | grep -q 'agent-ops\|other'; then fail "(26) user 層與其他 marketplace 不該列入：$OUT"; fi
if grep -qE 'plugin (install|update|uninstall)' "$STUB_LOG"; then fail "(26) 只報不改，不該安裝：$(cat "$STUB_LOG")"; fi
hashes "$P26" > "$TMP/after26"
diff "$TMP/before26" "$TMP/after26" >/dev/null || fail "(26) --check-projects 改了專案檔案"
# 只剩一致的專案 → exit 0；沒有 claude → SKIP、exit 0
printf '[{"id": "ui-ux@plugharbor", "version": "%s", "scope": "local", "projectPath": "%s"}]\n' "$UIV" "$OK26" > "$STUB_STATE/claude-list"
run "$H" --check-projects >/dev/null || fail "(26) 全部一致應 exit 0"
OUT="$(RUN_PATH="$TOOLS:/usr/bin:/bin" run "$H" --check-projects)" || fail "(26) 沒有 claude 應 exit 0：$OUT"
echo "$OUT" | grep -q '^SKIP: claude' || fail "(26) 沒有 claude 應印 SKIP：$OUT"
# 已有的 project scope 不需要額外的共用文件或 superpowers 宣告。
mkdir -p "$P26/.claude"
printf '{"enabledPlugins":{"lifecycle@plugharbor":true}}\n' > "$P26/.claude/settings.json"
LV="$(sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$REPO_DIR/plugins/lifecycle/.claude-plugin/plugin.json")"
printf '[{"id":"lifecycle@plugharbor","version":"%s","scope":"project","projectPath":"%s"}]\n' "$LV" "$P26" > "$STUB_STATE/claude-list"
hashes "$P26" > "$TMP/before26"
OUT="$(run "$H" --check-projects)" || fail "(26) 應接受單獨啟用 lifecycle：$OUT"
echo "$OUT" | grep -qF "UP-TO-DATE: ${P26}（project：lifecycle）" || fail "(26) 不可跳過已安裝的專案：$OUT"
hashes "$P26" > "$TMP/after26"
diff "$TMP/before26" "$TMP/after26" || fail "(26) 不應改動共用檔"
for invalid in '' 'null' '{}' '[{"id":"lifecycle@plugharbor","scope":"project"}]'; do
  echo "$invalid" > "$STUB_STATE/claude-list"
  rc=0; OUT="$(run "$H" --check-projects 2>&1)" || rc=$?
  [ "$rc" -eq 1 ] || fail "(26) 壞清單不可回報通過：$OUT"
done
echo 'claude plugin list --json' > "$STUB_STATE/fail"
rc=0; run "$H" --check-projects > "$TMP/list-failure" 2>&1 || rc=$?
[ "$rc" -eq 1 ] || fail "(26) Claude CLI 失敗不可回報通過"
rm "$STUB_STATE/fail"
rm "$STUB_STATE/claude-list"

# ---------- 27) setup/home 選配：預設不裝；--with-home 裝並留標記；CLAUDE.md 與 repo 一致不能代替選用 ----------
H="$TMP/h27"; mkdir -p "$H"
OUT="$(HOME_FLAG= run "$H")" || fail "(27) 不帶 --with-home 的 install exit 非 0：$OUT"
echo "$OUT" | grep -q '^SKIP: setup/home' || fail "(27) 沒印 SKIP setup/home：$OUT"
[ ! -e "$H/.claude/CLAUDE.md" ] && [ ! -e "$H/.claude/rules" ] && [ ! -e "$H/.claude/shared" ] || fail "(27) 預設不該裝個人規則"
[ ! -e "$H/.codex/AGENTS.md" ] && [ ! -e "$H/.pi/agent/APPEND_SYSTEM.md" ] || fail "(27) 預設不該產生 Codex／pi 規則副本"
[ -f "$H/.claude/statusline.sh" ] || fail "(27) 其他 user 層檔案應照裝"
[ ! -e "$H/.config/plugharbor/with-home" ] || fail "(27) 預設不該留標記"
run "$H" >/dev/null || fail "(27) --with-home exit 非 0"
[ -f "$H/.claude/rules/git-safety.md" ] && [ -f "$H/.codex/AGENTS.md" ] || fail "(27) --with-home 應裝個人規則與副本"
[ -f "$H/.config/plugharbor/with-home" ] || fail "(27) --with-home 應留標記"
OUT="$(HOME_FLAG= run "$H")" || fail "(27) 有標記重跑 exit 非 0"
if echo "$OUT" | grep -q '^SKIP: setup/home'; then fail "(27) 有標記卻略過個人規則"; fi
H="$TMP/h27b"; mkdir -p "$H/.claude"; HOME_SRC="$REPO_DIR/setup/home"; cp "$HOME_SRC/CLAUDE.md" "$H/.claude/CLAUDE.md"
OUT="$(HOME_FLAG= run "$H")" || fail "(27) 舊機器 install exit 非 0"
[ ! -e "$H/.config/plugharbor/with-home" ] && [ ! -e "$H/.claude/rules/git-safety.md" ] || fail "(27) 不應從既有檔案推定已選用個人規則"
cmp "$H/.claude/CLAUDE.md" "$HOME_SRC/CLAUDE.md" || fail "(27) 不應改動既有 CLAUDE.md"

# ---------- 28) 正式對照（邊界重整階段三）：已裝舊名的機器，--check 逐一報 RENAME 且不改檔；實跑四個 CLI 卸舊裝新 ----------
bash "$REPO_DIR/setup/tests/lib/stub-cli.sh" "$STUB" "$TOOLS" pi
export STUB_STATE="$TMP/state-b3"; mkdir -p "$STUB_STATE"
echo '[{"name": "plugharbor", "source": "git"}]' > "$STUB_STATE/claude-mkt"
B3_PAIRS="toolkit:agent-ops browser-docs:browser"
H="$TMP/h28"; mkdir -p "$H/.pi/agent" "$H/.claude"
printf '{"enabledPlugins":{"toolkit@plugharbor":true},"skillOverrides":{"toolkit:handoff":"off","handoff":"off","agent-ops:handoff":"off"}}\n' > "$H/.claude/settings.json"
{ printf '['; sep=""; for pair in $B3_PAIRS; do printf '%s{"id": "%s@plugharbor", "version": "0.1.0", "scope": "user"}' "$sep" "${pair%%:*}"; sep=","; done; printf ']\n'; } > "$STUB_STATE/claude-list"
{ echo 'Marketplace `plugharbor`'; for pair in $B3_PAIRS; do echo "${pair%%:*}@plugharbor  installed, enabled  0.1.0    $REPO_DIR/plugins/${pair%%:*}"; done; } > "$STUB_STATE/codex-list"
{ echo 'Installed plugins:'; for pair in $B3_PAIRS; do echo "- ${pair%%:*} (enabled, 0.1.0)"; done; } > "$STUB_STATE/agy-list"
python3 -c 'import json,os,sys;h,r=sys.argv[1],sys.argv[2];d=os.path.join(h,".pi/agent");json.dump({"packages":["npm:keep-me"]+[os.path.relpath(os.path.join(r,"plugins",x.split(":")[0]),d).replace(os.sep,"/") for x in sys.argv[3].split()]},open(os.path.join(d,"settings.json"),"w"))' "$H" "$REPO_DIR" "$B3_PAIRS"
NEW_PLUGINS="$(for pair in $B3_PAIRS; do printf '%s ' "${pair#*:}"; done)"
# 只比設定目錄：macOS 的系統 python 會在假 HOME 的 Library/ 寫 pyc 快取
{ hashes "$H/.claude"; hashes "$H/.pi"; } > "$TMP/before28"; : > "$STUB_LOG"
rc=0; OUT="$(PLUGINS="" run "$H" --check)" || rc=$?
[ "$rc" -eq 3 ] || fail "(28) --check 應 exit 3，實際 ${rc}：$OUT"
{ hashes "$H/.claude"; hashes "$H/.pi"; } > "$TMP/after28"
diff "$TMP/before28" "$TMP/after28" >/dev/null || fail "(28) --check 改了檔案"
if grep -qE 'plugin (install|update|uninstall|add|remove)' "$STUB_LOG"; then fail "(28) --check 不該安裝或卸載：$(cat "$STUB_LOG")"; fi
for pair in $B3_PAIRS; do
  old="${pair%%:*}"; new="${pair#*:}"
  for x in claude codex agy pi; do
    echo "$OUT" | grep -q "^RENAME: $x $old → ${new}（舊名，install 會卸載；新名照常安裝）" || fail "(28) --check 應報 RENAME: $x $old → ${new}：$OUT"
  done
  echo "$OUT" | grep -q "^MISSING: claude $new\$" || fail "(28) --check 應報缺 ${new}：$OUT"
done
: > "$STUB_LOG"
OUT="$(PLUGINS="" run "$H")" || fail "(28) 實跑 exit 非 0：$OUT"
for pair in $B3_PAIRS; do
  old="${pair%%:*}"; new="${pair#*:}"
  grep -qx "claude plugin uninstall $old@plugharbor --scope user" "$STUB_LOG" || fail "(28) claude 應卸 ${old}：$(cat "$STUB_LOG")"
  grep -qx "claude plugin install $new@plugharbor --scope user" "$STUB_LOG" || fail "(28) claude 應裝 $new"
  grep -qx "codex plugin remove $old@plugharbor" "$STUB_LOG" || fail "(28) codex 應卸 $old"
  grep -qx "codex plugin add $new@plugharbor" "$STUB_LOG" || fail "(28) codex 應裝 $new"
  grep -qx "agy plugin uninstall $old" "$STUB_LOG" || fail "(28) agy 應卸 $old"
  grep -qx "agy plugin install $REPO_DIR/plugins/$new" "$STUB_LOG" || fail "(28) agy 應裝 $new"
  if grep -qE " (install|add) $old(@| |\$)" "$STUB_LOG"; then fail "(28) 不該安裝舊名 $old"; fi
  if grep -q "plugins/$old\"" "$H/.pi/agent/settings.json"; then fail "(28) pi 應移除 $old"; fi
  grep -q "plugins/$new\"" "$H/.pi/agent/settings.json" || fail "(28) pi 應加入 ${new}：$(cat "$H/.pi/agent/settings.json")"
done
grep -q 'npm:keep-me' "$H/.pi/agent/settings.json" || fail "(28) pi 其他項目被動到"
# 舊版範本與使用者手動停用無法區分，不能代替使用者重新啟用。
for name in toolkit:handoff handoff agent-ops:handoff; do
  grep -q "\"$name\": \"off\"" "$H/.claude/settings.json" || fail "(28) $name 的 off 被刪除"
done
grep -q '"research:ai-radar": "off"' "$H/.claude/settings.json" || fail "(28) 範本其他 skillOverrides 應補上"
# PLUGHARBOR_PLUGINS 還寫舊名：改裝新名
OUT="$(PLUGINS="toolkit" run "$TMP/h28" --check || true)"
echo "$OUT" | grep -q "^NOTE: PLUGHARBOR_PLUGINS 的 toolkit 已改名為 agent-ops" || fail "(28) 舊名應提示改用新名：$OUT"
rm "$STUB/pi"

# ---------- 29) 新名沒裝成功就保留舊名（claude／codex／agy 各自判定）；裝成功的那組照常卸舊 ----------
printf '%s\n' "claude plugin install agent-ops@plugharbor --scope user" "codex plugin add agent-ops@plugharbor" \
  "agy plugin install $REPO_DIR/plugins/agent-ops" > "$STUB_STATE/fail"
H="$TMP/h29"; mkdir -p "$H"; : > "$STUB_LOG"
rc=0; OUT="$(PLUGINS="" run "$H")" || rc=$?
[ "$rc" -eq 1 ] || fail "(29) 有安裝失敗應 exit 1，實際 ${rc}：$OUT"
if grep -qE '(plugin uninstall|plugin remove) toolkit(@| |$)' "$STUB_LOG"; then fail "(29) agent-ops 沒裝成功卻卸了 toolkit：$(cat "$STUB_LOG")"; fi
for x in claude codex agy; do
  echo "$OUT" | grep -q "^KEEP: $x toolkit（新名 agent-ops 沒裝成功" || fail "(29) 應報 KEEP: $x toolkit：$OUT"
done
grep -qx "claude plugin uninstall browser-docs@plugharbor --scope user" "$STUB_LOG" || fail "(29) browser 裝成功，claude 應卸 browser-docs"
grep -qx "codex plugin remove browser-docs@plugharbor" "$STUB_LOG" || fail "(29) browser 裝成功，codex 應卸 browser-docs"
grep -qx "agy plugin uninstall browser-docs" "$STUB_LOG" || fail "(29) browser 裝成功，agy 應卸 browser-docs"
# claude：先裝新名才卸舊名
[ "$(grep -nx "claude plugin install browser@plugharbor --scope user" "$STUB_LOG" | cut -d: -f1)" -lt \
  "$(grep -nx "claude plugin uninstall browser-docs@plugharbor --scope user" "$STUB_LOG" | cut -d: -f1)" ] || fail "(29) claude 應先裝新名再卸舊名"
# 新名不在要裝的清單（只裝別的）：舊名照舊卸掉
rm "$STUB_STATE/fail"; : > "$STUB_LOG"
OUT="$(PLUGINS="research" run "$H")" || fail "(29) 只裝 research exit 非 0：$OUT"
grep -qx "claude plugin uninstall toolkit@plugharbor --scope user" "$STUB_LOG" || fail "(29) 新名不在清單時維持原行為：$(cat "$STUB_LOG")"
export STUB_STATE="$TMP/state"

# 30) 清單讀取失敗或空白，不應當成未安裝
for mode in failed empty; do
  : > "$STUB_LOG"
  : > "$STUB_STATE/codex-list"
  : > "$STUB_STATE/fail"
  if [ "$mode" = failed ]; then echo 'codex plugin list' > "$STUB_STATE/fail"; fi
  rc=0
  OUT="$(PLUGINS=research run "$H" 2>&1)" || rc=$?
  [ "$rc" -eq 1 ] && [[ "$OUT" == *"codex plugin list"* ]] || fail "(30) ${mode}：$OUT"
  if grep -E '^codex plugin (marketplace|add|remove)' "$STUB_LOG"; then fail "(30) 不應變更 Codex"; fi
done

# 31) Windows（有 cygpath）：statusLine 用 Git Bash 絕對路徑，--check 認得同一個值
WIN="$TMP/win-bin"; mkdir -p "$WIN"
printf '#!/bin/sh\n[ "$2" = / ] && echo "C:/Program Files/Git/" || echo "$2"\n' > "$WIN/cygpath"; chmod +x "$WIN/cygpath"
H="$TMP/h31"; mkdir -p "$H"
export STUB_STATE="$TMP/state31"; mkdir -p "$STUB_STATE"
OUT="$(RUN_PATH="$WIN:$BASE_PATH" run "$H" 2>&1)" || fail "(31) 安裝 exit 非 0：$OUT"
grep -qF "\"\\\"C:/Program Files/Git/bin/bash.exe\\\" $(nat "$H")/.claude/statusline.sh\"" "$H/.claude/settings.json" || fail "(31) statusLine 應為 Git Bash 絕對路徑：$(grep statusline "$H/.claude/settings.json")"
grep -qF 'bash ~/.claude/' "$H/.claude/settings.json" && fail "(31) 不應留下裸 bash：$(grep statusline "$H/.claude/settings.json")"
OUT="$(RUN_PATH="$WIN:$BASE_PATH" run "$H" --check 2>&1)" || true
echo "$OUT" | grep -q 'settings.json statusLine' && fail "(31) 同一台 --check 不應報 statusLine 差異：$OUT"
# 32) 家目錄含單引號：Git Bash 不會自動轉換這種路徑參數，要先轉成原生路徑，否則會寫到別的目錄
H="$TMP/user's home"; mkdir -p "$H"
OUT="$(run "$H" 2>&1)" || fail "(32) 安裝 exit 非 0：$OUT"
[ -f "$H/.claude/settings.json" ] && [ -f "$H/.claude/statusline.sh" ] || fail "(32) 設定沒有裝進家目錄：$OUT"
echo "PASS: install.sh（32 組）"

