#!/usr/bin/env bash
# uninstall.sh 驗證。HOME 導到暫存目錄、CLI 全換成 stub。
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
fail() { echo "FAIL: $1"; exit 1; }
# Git Bash 不會自動轉換含單引號的路徑參數，交給 Windows 原生程式前先轉
nat() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s\n' "$1"; fi; }
STUB="$TMP/stub"; TOOLS="$TMP/tools"
bash "$REPO_DIR/setup/tests/lib/stub-cli.sh" "$STUB" "$TOOLS" claude codex agy herdr pi
export STUB_LOG="$TMP/cli.log" STUB_STATE="$TMP/state"
mkdir -p "$STUB_STATE"
H="$TMP/home"; C="$H/.claude"
mkdir -p "$H/.pi/agent"
printf '{"packages": ["npm:keep-me"]}\n' > "$H/.pi/agent/settings.json"
run() { HOME="$H" PATH="$STUB:$TOOLS:/usr/bin:/bin" PLUGHARBOR_PLUGINS="agent-ops research" bash "$REPO_DIR/setup/$1" --legacy "${@:2}"; }

# 不曾選用個人規則，原有內容剛好與範本一致，不能拿來當移除證據。
HOME_RULES="$REPO_DIR/setup/home"
mkdir -p "$C/rules"
cp "$HOME_RULES/rules/dotnet.md" "$C/rules/dotnet.md"
run uninstall.sh >/dev/null || fail "沒有安裝紀錄時應可重複移除"
cmp "$C/rules/dotnet.md" "$HOME_RULES/rules/dotnet.md" || fail "原有 dotnet.md 被誤刪"
cp "$HOME_RULES/rules/python.md" "$C/rules/python.md"
mkdir -p "$H/.codex/support/plugharbor"
cp "$REPO_DIR/setup/adapters/runtime.md" "$H/.codex/support/plugharbor/runtime.md"
run install.sh --with-home >/dev/null || fail "install exit 非 0"
[ -f "$H/.codex/AGENTS.md" ] || fail "前置：adapter 未產生 AGENTS.md"
hooks="$H/.codex/hooks.json"; manifest="$H/.codex/plugharbor-manifest.json"
cp "$hooks" "$TMP/hooks.orig"
cp "$manifest" "$TMP/manifest.orig"
# 舊版缺紀錄、使用者改過或有兩份相同 handler 時，不能猜要刪哪個，也不能拔掉仍在用的腳本。
for mode in legacy edited duplicate home; do
  python3 - "$hooks" "$manifest" "$mode" <<'PY'
import json, sys
from pathlib import Path
hooks, manifest = map(Path, sys.argv[1:3])
mode = sys.argv[3]
path = manifest if mode == "legacy" else hooks
data = json.loads(path.read_text(encoding="utf-8"))
if mode == "legacy":
    data.pop("codexHooks", None)
else:
    handlers = data["hooks"]["Stop"][0]["hooks"]
    if mode == "edited":
        handlers[0]["timeout"] = 23
    elif mode == "home":
        handlers[0]["command"] = "node ~/.codex/support/plugharbor/notify.mjs"
    else:
        handlers.append(handlers[0])
path.write_text(json.dumps(data), encoding="utf-8")
PY
  cp "$hooks" "$TMP/hooks.before"
  cp "$manifest" "$TMP/manifest.before"
  : > "$STUB_LOG"
  if OUT="$(run uninstall.sh 2>&1)"; then fail "$mode 應明確回報未移除"; fi
  [[ "$OUT" == *"hooks.json"*"Stop"* ]] || fail "$mode 未指出衝突事件：$OUT"
  cmp "$hooks" "$TMP/hooks.before" && cmp "$manifest" "$TMP/manifest.before" || fail "$mode 改動了設定"
  [ -f "$H/.codex/support/plugharbor/notify.mjs" ] && [ -f "$C/statusline.sh" ] || fail "$mode 不應刪檔"
  [ ! -s "$STUB_LOG" ] || fail "$mode 不應先呼叫 CLI"
  cp "$TMP/hooks.orig" "$hooks"
  cp "$TMP/manifest.orig" "$manifest"
done
echo "使用者自改" > "$C/rules/dotnet.md"
python3 - "$C/settings.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p, encoding="utf-8")); d["foo"] = "bar"
d["hooks"]["PreToolUse"][0]["hooks"].append({"type": "command", "command": "my-protection"})
d["hooks"]["PreToolUse"].append({"matcher": "Bash", "hooks": [{"type": "command", "command": "python3 /opt/other/herdr-parent-tag.py"}]})
json.dump(d, open(p, "w", encoding="utf-8"), indent=2)
PY
mkdir -p "$C/backups/plugharbor-20260101-000000"; echo "# 舊備份" > "$C/backups/plugharbor-20260101-000000/CLAUDE.md"
mkdir -p "$C/projects/demo/memory"
echo "自己的" > "$H/.codex/my-note.md"
# 同一個 matcher 可有多個 handler，移除時須保留第三方的內容與順序。
python3 - "$H/.codex/hooks.json" "$TMP/expected.json" <<'PY'
import json, sys
from pathlib import Path
path, expected = map(Path, sys.argv[1:])
data = json.loads(path.read_text(encoding="utf-8"))
group = data["hooks"]["PreToolUse"][0]
group["hooks"].insert(0, {"type": "command", "command": "before"})
group["hooks"].append({"type": "command", "command": "after", "timeout": 9})
data["description"] = "保留"
path.write_text(json.dumps(data), encoding="utf-8")
del group["hooks"][1]
expected.write_text(json.dumps({"description": "保留", "hooks": {"PreToolUse": [group]}}), encoding="utf-8")
PY
# stub 回報已安裝，uninstall 才會呼叫移除
cat > "$STUB_STATE/claude-list" <<'J'
[{"id": "agent-ops@plugharbor", "version": "0.1.0", "scope": "user"}, {"id": "toolkit@plugharbor", "version": "0.1.0", "scope": "user"}, {"id": "other@x", "version": "1", "scope": "user"}]
J
echo '[{"name": "plugharbor", "source": "directory"}]' > "$STUB_STATE/claude-mkt"
printf 'PLUGIN  STATUS  VERSION  SOURCE\nresearch@plugharbor  installed, enabled  0.1.0  /x\nagent-ops@plugharbor  not installed    /x\n' > "$STUB_STATE/codex-list"
printf 'Installed plugins:\n- agent-ops (enabled, 0.1.0)\n- browser-docs (enabled, 0.1.0)\n' > "$STUB_STATE/agy-list"
# 改名前裝的舊名：marketplace 不再列它時 codex 只剩 config.toml 的登記；pi 的 packages 指向已不存在的目錄
printf '[plugins."toolkit@plugharbor"]\nenabled = true\n' >> "$H/.codex/config.toml"
python3 -c 'import json,os,sys;h,r=sys.argv[1],sys.argv[2];d=os.path.join(h,".pi","agent");p=os.path.join(d,"settings.json");j=json.load(open(p,encoding="utf-8"));j["packages"].append(os.path.relpath(os.path.join(r,"plugins","toolkit"),d).replace(os.sep,"/"));json.dump(j,open(p,"w",encoding="utf-8"))' "$H" "$REPO_DIR"
printf -- '- plugharbor.sidebar (Sidebar) enabled [local:/x]\n' > "$STUB_STATE/herdr-list"
: > "$STUB_LOG"
# Git Bash（有 cygpath）：從 stdin 交給 python 的 plugin 路徑不會被 MSYS 自動轉換，要先轉成 C:/ 形式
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
OUT="$(run uninstall.sh)" || fail "uninstall exit 非 0：$OUT"
grep -qx "cygpath -m $REPO_DIR/plugins/agent-ops" "$STUB_LOG" || fail "pi package 路徑應先經 cygpath -m 轉換"

[ ! -e "$C/CLAUDE.md" ]               || fail "未移除與 repo 一致的 CLAUDE.md"
[ ! -e "$H/.config/plugharbor/with-home" ] || fail "未移除 --with-home 標記"
[ ! -e "$C/rules/git-safety.md" ]     || fail "未移除與 repo 一致的 rule"
[ ! -e "$C/statusline.sh" ]           || fail "未移除 statusline.sh"
[ ! -e "$C/skills/subagent-row/hooks/register.mjs" ] || fail "未移除 subagent-row mod"
[ ! -e "$C/hooks/herdr-parent-tag.py" ] || fail "未移除 herdr-parent-tag.py"
cmp "$C/rules/python.md" "$HOME_RULES/rules/python.md" || fail "同內容既有規則不應被認領"
if grep -qi 'statusline' "$C/settings.json"; then fail "移除腳本後仍留下失效的狀態列設定"; fi
grep -q "使用者自改" "$C/rules/dotnet.md" || fail "使用者改過的檔案不該被移除"
grep -q '"foo": "bar"' "$C/settings.json" || fail "settings.json 其他內容被動過"
if grep -q '\.claude/hooks/herdr-parent-tag' "$C/settings.json"; then fail "hook 檔已移除，settings 的 herdr-parent-tag 條目應一併移除"; fi
grep -q 'my-protection' "$C/settings.json" || fail "不應移除同組第三方防護"
grep -q '/opt/other/herdr-parent-tag.py' "$C/settings.json" || fail "別的路徑的 herdr-parent-tag.py 條目不該移除"
ls "$C"/backups/plugharbor-uninstall-*/settings.json >/dev/null 2>&1 || fail "settings.json 改動前未備份"
ls "$C"/backups/plugharbor-uninstall-*/codex/hooks.json >/dev/null 2>&1 || fail "Codex hooks.json 改動前未備份"
PB="$(ls "$C"/backups/plugharbor-uninstall-*/pi/settings.json 2>/dev/null | head -1 || true)"
[ -n "$PB" ] && grep -q 'plugins/agent-ops' "$PB" || fail "pi settings 改動前未備份原檔"
[ -f "$C/backups/plugharbor-20260101-000000/CLAUDE.md" ] || fail "既有備份不該被移除"
[ -d "$C/projects/demo/memory" ] || fail "repo 不管的目錄不該被移除"
[ ! -e "$H/.codex/AGENTS.md" ] || fail "adapter manifest 的檔案未移除"
[ ! -e "$H/.codex/plugharbor-manifest.json" ] || fail "adapter manifest 未移除"
cmp "$H/.codex/support/plugharbor/runtime.md" "$REPO_DIR/setup/adapters/runtime.md" || fail "原有同內容檔案被動過"
[ ! -e "$H/.codex/support/plugharbor/notify.mjs" ] || fail "本次安裝的腳本未移除"
[ -f "$H/.codex/my-note.md" ] || fail "manifest 以外的檔案不該被移除"
if grep -q 'plugharbor' "$H/.codex/hooks.json" 2>/dev/null; then fail "Codex hooks.json 的 plugharbor 條目未移除"; fi
python3 - "$H/.codex/hooks.json" "$TMP/expected.json" <<'PY'
import json, sys
actual, expected = [json.load(open(p, encoding="utf-8")) for p in sys.argv[1:]]
assert actual == expected, f"同組第三方 hook 被更動：{actual}"
PY
grep -q 'npm:keep-me' "$H/.pi/agent/settings.json" || fail "pi 的其他 packages 被移除"
if grep -q 'plugins/agent-ops' "$H/.pi/agent/settings.json"; then fail "pi packages 的 plugharbor 項目未移除"; fi
grep -qx 'claude plugin uninstall agent-ops@plugharbor --scope user' "$STUB_LOG" || fail "claude 未移除 agent-ops"
if grep -q 'claude plugin uninstall research@plugharbor' "$STUB_LOG"; then fail "claude 沒裝的不該移除"; fi
grep -qx 'claude plugin marketplace remove plugharbor' "$STUB_LOG" || fail "claude 未移除 marketplace"
grep -qx 'codex plugin remove research@plugharbor' "$STUB_LOG" || fail "codex 未移除 research"
if grep -q 'codex plugin remove agent-ops@plugharbor' "$STUB_LOG"; then fail "codex not installed 的不該移除"; fi
grep -qx 'agy plugin uninstall agent-ops' "$STUB_LOG" || fail "agy 未移除 agent-ops"
grep -qx 'herdr plugin unlink plugharbor.sidebar' "$STUB_LOG" || fail "herdr 未 unlink plugharbor.sidebar"

# 改名前的舊名一起卸
grep -qx 'claude plugin uninstall toolkit@plugharbor --scope user' "$STUB_LOG" || fail "claude 未移除舊名 toolkit"
grep -qx 'codex plugin remove toolkit@plugharbor' "$STUB_LOG" || fail "codex 未移除舊名 toolkit（只剩 config.toml 登記）"
grep -qx 'agy plugin uninstall browser-docs' "$STUB_LOG" || fail "agy 未移除舊名 browser-docs"
if grep -q 'plugins/toolkit' "$H/.pi/agent/settings.json"; then fail "pi packages 的舊名項目未移除"; fi

# 移除後再跑，名稱相似的外部路徑也不能當成自己安裝的項目。
printf '%s\n' '{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"node /other/support/plugharbor/notify.mjs"}]}]}}' > "$hooks"
cp "$hooks" "$TMP/foreign.json"
run uninstall.sh >/dev/null || fail "第二次移除失敗"
cmp "$hooks" "$TMP/foreign.json" || fail "沒有 manifest 時改動了第三方 hook"

# 全新的 hooks.json 可整份移除。使用者原本就有的空檔則要留下。
for mode in fresh existing; do
  H="$TMP/$mode user's home"
  hooks="$H/.codex/hooks.json"
  mkdir -p "$H/.codex"
  if [ "$mode" = existing ]; then printf '%s\n' '{"hooks":{}}' > "$hooks"; fi
  for attempt in 1 2; do
    HOME="$H" PATH="$STUB:$TOOLS:/usr/bin:/bin" node "$REPO_DIR/setup/adapters/sync-user.mjs" --install --quiet --home "$(nat "$H")"
  done
  grep -q tool-policy.mjs "$hooks" || fail "$mode 未安裝 hook"
  run uninstall.sh >/dev/null || fail "$mode 移除失敗"
  if [ "$mode" = fresh ]; then
    [ ! -e "$hooks" ] && [ ! -e "$H/.claude/backups" ] || fail "全新安裝留下空設定或多餘備份"
  else
    python3 -c 'import json, sys; assert json.load(open(sys.argv[1], encoding="utf-8")) == {"hooks": {}}' "$(nat "$hooks")"
  fi
done

# 獨立驗 Claude 檔案和設定的歸屬，不需要呼叫其他 CLI。
python3 - "$REPO_DIR/setup/lib/claude_home.py" "$TMP" <<'PY'
import json, os, subprocess, sys
from pathlib import Path

helper, tmp = map(Path, sys.argv[1:])
def call(home, action, force=0, fail=False):
    backup = home / ".claude/backups" / ("plugharbor-" + action)
    res = subprocess.run([sys.executable, str(helper), action, str(home), str(backup), str(force), "1"], env=dict(os.environ, PYTHONUTF8="1"),
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert res.returncode == int(fail), res.stdout
    return res.stdout.decode("utf-8")

# 只遷移原範本。移除時原樣還原，不覆蓋使用者同名命令。
for name, command in (("old-row", "bash ~/.claude/subagent-statusline.sh"),
                      ("other-row", "bash /other/subagent-statusline.sh")):
    home = tmp / name
    settings = home / ".claude/settings.json"
    settings.parent.mkdir(parents=True)
    original = json.dumps({"subagentStatusLine": {"type": "command", "command": command}})
    settings.write_text(original, encoding="utf-8")
    call(home, "install")
    assert ("subagentStatusLine" in json.loads(settings.read_text(encoding="utf-8"))) == (name == "other-row")
    call(home, "remove")
    assert settings.read_text(encoding="utf-8") == original
    assert not (settings.parent / "skills/subagent-row").exists()

# 用舊來源真裝一次，未手改的 mod 可升級，使用者改過則整組保留。
import shutil
home = tmp / "upgrade-row"
current = helper
older = tmp / "previous-setup"
for folder in ("lib", "config", "home", "herdr/hooks"):
    shutil.copytree(current.parent.parent / folder, older / folder)
helper = older / "lib/claude_home.py"
row = Path("config/subagent-row/hooks/register.mjs")
(helper.parent.parent / row).write_text("previous", encoding="utf-8")
call(home, "install")
installed = home / ".claude/skills/subagent-row/hooks/register.mjs"
assert installed.read_text(encoding="utf-8") == "previous"
helper = current
call(home, "install")
assert installed.read_bytes() == (current.parent.parent / row).read_bytes()
installed.write_text("custom", encoding="utf-8")
call(home, "install", fail=True)
assert installed.read_text(encoding="utf-8") == "custom"

home = tmp / "foreign-row"
row = home / ".claude/skills/subagent-row"
(row / "hooks").mkdir(parents=True)
(row / "hooks/register.mjs").write_text("custom", encoding="utf-8")
call(home, "install", fail=True)
assert not (row / "hooks/hooks.json").exists()
assert (row / "hooks/register.mjs").read_text(encoding="utf-8") == "custom"

home = tmp / "preexisting"
rules = home / ".claude/rules"
rules.mkdir(parents=True)
dotnet = rules / "dotnet.md"
dotnet.write_text("personal", encoding="utf-8")
settings = home / ".claude/settings.json"
initial = {"permissions": {"ask": ["Bash(rm -rf *)"]}, "skillOverrides": {"agent-ops:handoff": "off"},
           "statusLine": {"type": "command", "command": "custom"}}
settings.write_text(json.dumps(initial), encoding="utf-8")
prior = settings.read_bytes()
call(home, "install", force=1)
call(home, "install")
assert dotnet.read_text(encoding="utf-8") != "personal"
assert json.loads(settings.read_text(encoding="utf-8"))["statusLine"] == initial["statusLine"]
call(home, "remove")
call(home, "remove")
assert dotnet.read_text(encoding="utf-8") == "personal"
assert settings.read_bytes() == prior, "使用者沒動過的設定應精確還原"

home = tmp / "custom"
call(home, "install")
settings = home / ".claude/settings.json"
data = json.loads(settings.read_text(encoding="utf-8"))
data["statusLine"]["padding"] = 2
data["hooks"]["PreToolUse"][0]["matcher"] = "Bash|Edit"
settings.write_text(json.dumps(data), encoding="utf-8")
out = call(home, "remove")
assert "未完全還原" in out
assert (home / ".claude/statusline.sh").is_file()
assert (home / ".claude/hooks/herdr-parent-tag.py").is_file()
left = json.loads(settings.read_text(encoding="utf-8"))
assert left == {"statusLine": data["statusLine"], "hooks": {"PreToolUse": data["hooks"]["PreToolUse"]}}

home = tmp / "conflict"
path = home / ".claude"
path.mkdir(parents=True)
script = path / "statusline.sh"
script.write_text("foreign", encoding="utf-8")
call(home, "install")
assert "statusLine" not in json.loads((path / "settings.json").read_text(encoding="utf-8")), "不可啟用不明的腳本"

home = tmp / "interrupted"
path = home / ".claude"
path.mkdir(parents=True)
(path / "rules").write_text("blocks mkdir", encoding="utf-8")
call(home, "install", fail=True)
assert (path / "statusline.sh").is_file()
settings = path / "settings.json"
settings.write_text('{"autoCompactWindow":400000}', encoding="utf-8")
call(home, "remove")
assert not (path / "statusline.sh").exists()
assert json.loads(settings.read_text(encoding="utf-8")) == {"autoCompactWindow": 400000}

home = tmp / "invalid"
call(home, "install")
receipt = home / ".config/plugharbor/claude-install.json"
original = json.loads(receipt.read_text(encoding="utf-8"))
extra = home / "private"
extra.mkdir()
settings = home / ".claude/settings.json"
before = settings.read_bytes()
for invalid in [dict(original, dirs=["private"]), dict(original, fields={"permissions": {}}), {}]:
    receipt.write_text(json.dumps(invalid), encoding="utf-8")
    call(home, "remove", fail=True)
    assert extra.is_dir() and settings.read_bytes() == before
receipt.write_text(json.dumps(original), encoding="utf-8")
call(home, "remove")
assert extra.is_dir() and not settings.exists()

home = tmp / "manual"
call(home, "install")
path = home / ".claude/rules/git-safety.md"
path.write_text("user edit", encoding="utf-8")
if os.name != "nt":
    link = home / ".claude/rules/dotnet.md"
    saved = tmp / "saved.md"
    link.rename(saved)
    link.symlink_to(saved)
    call(home, "verify", fail=True)
    assert link.is_symlink() and (home / ".claude/settings.json").is_file()
    link.unlink()
    saved.rename(link)
    link.chmod(link.stat().st_mode ^ 0o100)
out = call(home, "remove")
assert "未完全還原" in out and path.read_text(encoding="utf-8") == "user edit"
if os.name != "nt":
    assert link.is_file(), "權限改過的檔案應保留"
PY

echo "PASS: uninstall.sh"
