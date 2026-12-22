#!/usr/bin/env bash
# 預設只處理具名的隔離套件。舊版宿主整合僅在明確指定 --legacy 時使用。
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$REPO_DIR/setup/lib.sh"
[ "${1:-}" = --legacy ] || ph_portable install "$@"
shift
TARGET="$HOME/.claude"

FORCE=0; CHECK=0; YES=0; PROJECTS=0; WITH_HOME=0
for a in "$@"; do
  case "$a" in
    --force) FORCE=1 ;;
    --check) CHECK=1 ;;
    --yes) YES=1 ;;
    --check-projects) PROJECTS=1 ;;
    --with-home) WITH_HOME=1 ;;
    *) echo "用法：install.sh [--check] [--force] [--yes] [--with-home] | --check-projects"; exit 2 ;;
  esac
done

# --check-projects：清單不另存，從這台機器的 claude plugin list 推算裝過專案層 plugin 的專案，逐一 install-project.sh --check
if [ "$PROJECTS" -eq 1 ]; then
  command -v claude >/dev/null 2>&1 && [ -n "$PY" ] || { echo "SKIP: claude 或 python 未安裝，查不到專案層紀錄"; exit 0; }
  PROJ_LIST="$(claude plugin list --json 2>/dev/null | tr -d '\r' | "$PY" -c '
import json, sys
try:
    items = json.load(sys.stdin)
except Exception:
    items = []
groups = {}
for x in items if isinstance(items, list) else []:
    pid, scope, path = x.get("id", ""), x.get("scope"), x.get("projectPath")
    if pid.endswith("@plugharbor") and scope in ("local", "project") and path:
        names = groups.setdefault((path, scope), [])
        if pid[:-11] not in names: names.append(pid[:-11])
for (path, scope), names in sorted(groups.items()):
    print("\t".join([scope, path, " ".join(names)]))
' | tr -d '\r')" || PROJ_LIST=""  # Windows 的 python stdout 是 CRLF，不剝掉的話每行最後一個 plugin 名帶 \r
  [ -n "$PROJ_LIST" ] || { echo "沒有專案層 plugharbor plugin 的紀錄"; exit 0; }
  BEHIND=0; STALE=0; PFAILS=0
  while IFS="$(printf '\t')" read -r scope path names; do
    if [ ! -d "$path" ]; then echo "STALE: ${path}（專案目錄不存在；在別處用 claude plugin uninstall 清掉紀錄）"; STALE=$((STALE + 1)); continue; fi
    shared=""; [ "$scope" = local ] || shared="--shared"
    rc=0; out="$(bash "$REPO_DIR/setup/install-project.sh" --legacy $shared --check "$path" $names 2>&1)" || rc=$?
    case "$rc" in
      0) echo "UP-TO-DATE: ${path}（${scope}：${names}）" ;;
      3) echo "PROJECT: ${path}（${scope}：${names}）"; printf '%s\n' "$out" | grep -E '^(OUTDATED|MISSING|DIFF|RENAME|BROKEN|DISABLE):' | sed 's/^/  /'
         echo "  修正：setup/install-project.sh --legacy ${shared:+$shared }\"$path\" $names"; BEHIND=$((BEHIND + 1)) ;;
      *) echo "FAIL: ${path}（install-project.sh exit ${rc}）"; printf '%s\n' "$out" | sed 's/^/  /'; PFAILS=$((PFAILS + 1)) ;;
    esac
  done <<< "$PROJ_LIST"
  echo "落後 ${BEHIND} 個專案、目錄不存在 ${STALE} 個、失敗 ${PFAILS} 個"
  [ "$BEHIND" -eq 0 ] || echo "更新後，開著的舊 session 用 /reload-plugins（pi 用 /reload）才會載入新版"
  [ "$PFAILS" -eq 0 ] || exit 1
  [ "$BEHIND" -eq 0 ] && [ "$STALE" -eq 0 ] || exit 3
  exit 0
fi
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$TARGET/backups/plugharbor-$STAMP-$$"
DIFFS=0; FAILS=0
PLUGINS="$(ph_plugins)"
# PLUGHARBOR_PLUGINS 寫舊名：換成新名（與 install-project.sh 同），新舊並列只留一個
MAPPED=""
while IFS= read -r p; do
  [ -n "$p" ] || continue
  if new="$(ph_rename_new "$p")"; then echo "NOTE: PLUGHARBOR_PLUGINS 的 ${p} 已改名為 ${new}，改裝 ${new}"; p="$new"; fi
  case " $MAPPED " in *" $p "*) ;; *) MAPPED="$MAPPED $p" ;; esac
done <<< "$PLUGINS"
PLUGINS="$(set -f; printf '%s\n' $MAPPED)"
# 專案層 plugin 不該留在 user 層（PLUGHARBOR_PLUGINS 明確指定的除外）
REMOVE=""
for p in $(ph_project_plugins); do
  case " $(echo $PLUGINS) " in *" $p "*) ;; *) REMOVE="$REMOVE $p" ;; esac
done
# 改名對照的舊名一律從 user 層卸掉（新名在 PLUGINS 裡照常安裝）
while read -r p _; do
  [ -n "$p" ] || continue
  case " $REMOVE " in *" $p "*) ;; *) REMOVE="$REMOVE $p" ;; esac
done <<< "$(ph_rename_pairs)"
while IFS= read -r p; do
  [ -f "$REPO_DIR/plugins/$p/.claude-plugin/plugin.json" ] || { echo "FAIL: 找不到 plugin「${p}」（PLUGHARBOR_PLUGINS）"; exit 2; }
done <<< "$PLUGINS"

note_diff() { echo "$1"; DIFFS=$((DIFFS + 1)); }
LAST_OK=0
run() {  # 執行 CLI 指令；失敗只記下（LAST_OK=0），繼續做其他步驟
  echo "RUN:  $*"
  if "$@"; then LAST_OK=1; else LAST_OK=0; echo "FAIL: $*"; FAILS=$((FAILS + 1)); fi
}
backup_once() {  # $1=原檔 $2=備份目錄下的相對路徑；同一次執行只留第一份
  [ -f "$1" ] && [ ! -e "$BACKUP/$2" ] || return 0
  mkdir -p "$(dirname "$BACKUP/$2")"; cp "$1" "$BACKUP/$2"
}

# Claude 檔案與設定共用一份安裝紀錄；無法核對來源就不寫。
[ -n "$PY" ] || { echo "FAIL: 找不到 Python 3，無法記錄 Claude 檔案來源"; exit 1; }
mode=install
if [ "$CHECK" -eq 1 ]; then mode=check; echo "比對 plugharbor ↔ 本機（只報不改）"; else echo "安裝 plugharbor → $HOME"; fi
git_bash=""
if command -v cygpath >/dev/null 2>&1; then git_bash="$(cygpath -m /)"; git_bash="${git_bash%/}/bin/bash.exe"; fi
out="$(PH_GIT_BASH="$git_bash" PYTHONUTF8=1 "$PY" "$REPO_DIR/setup/lib/claude_home.py" "$mode" "$HOME" "$BACKUP" "$FORCE" "$WITH_HOME")" || { echo "$out"; exit 1; }
if [ -n "$out" ]; then
  echo "$out"
  if [ "$CHECK" -eq 1 ]; then DIFFS=$((DIFFS + $(printf '%s\n' "$out" | wc -l))); fi
fi
OK_PLUGINS=""

# ---------- 4) 跟 plugharbor plugin 同名的 user 層 skill／agent ----------
dup() {  # $1=~/.claude 下相對路徑  $2=plugin
  if [ "$YES" -eq 1 ] && [ "$CHECK" -eq 0 ]; then
    mkdir -p "$BACKUP/$(dirname "$1")"
    mv "$TARGET/$1" "$BACKUP/$1"
    echo "MOVED: $1 → $BACKUP/$1（已由 plugin $2 提供）"
  else
    echo "DUP: $1（plugin $2 有同名的；--yes 會搬進 $TARGET/backups/）"
    [ "$CHECK" -eq 0 ] || DIFFS=$((DIFFS + 1))
  fi
}
for p in $PLUGINS; do
  for d in "$REPO_DIR/plugins/$p/skills"/*/; do
    [ -d "$d" ] || continue
    n="$(basename "$d")"
    if [ -e "$TARGET/skills/$n" ] || [ -L "$TARGET/skills/$n" ]; then dup "skills/$n" "$p"; fi
  done
  for f in "$REPO_DIR/plugins/$p/agents"/*.md; do
    [ -f "$f" ] || continue
    n="$(basename "$f")"
    if [ -e "$TARGET/agents/$n" ] || [ -L "$TARGET/agents/$n" ]; then dup "agents/$n" "$p"; fi
  done
done

# 改名後新名的去處：user 層由本腳本裝，專案層要在各專案跑 install-project.sh
rename_hint() { if ph_is_user_plugin "$1"; then echo "新名照常安裝"; else echo "新名是專案層，改用 setup/install-project.sh 在各專案安裝"; fi; }
# 專案層 plugin 與改名的舊名從 user 層移除；$1=CLI $2=plugin，其餘＝移除指令
stale_remove() {
  local cli="$1" p="$2" new; shift 2
  if [ "$CHECK" -eq 0 ]; then run "$@"
  elif new="$(ph_rename_new "$p")"; then note_diff "RENAME: ${cli} ${p} → ${new}（舊名，install 會卸載；$(rename_hint "$new")）"
  else note_diff "STALE: ${cli} ${p}（專案層 plugin 裝在 user 層，install 會移除；改用 setup/install-project.sh）"; fi
}

# 卸舊名前：新名要裝在 user 層（在 PLUGINS）而這個 CLI 沒裝成功，就保留舊名，免得兩邊都沒有。
# $1=CLI $2=舊名 $3=這個 CLI 裝好（或已是最新）的清單；回 0＝保留。--check 只報不改，一律照常列 RENAME
keep_old() {
  local new
  [ "$CHECK" -eq 0 ] || return 1
  new="$(ph_rename_new "$2")" || return 1
  case " $(echo $PLUGINS) " in *" $new "*) ;; *) return 1 ;; esac
  case " $3 " in *" $new "*) return 1 ;; esac
  echo "KEEP: $1 $2（新名 ${new} 沒裝成功，先保留舊名；排除失敗原因後重跑 install.sh）"
}

# ---------- 5、6) 各 CLI 註冊 plugin；版號相同就不重裝 ----------
REFRESHED=" "
refresh_marketplace() {  # 安裝或更新前先更新 marketplace 目錄（每個 CLI 一次）；失敗只警告
  case "$REFRESHED" in *" $1 "*) return 0 ;; esac
  REFRESHED="$REFRESHED$1 "
  case "$1" in
    claude) set -- claude plugin marketplace update plugharbor ;;
    *) return 0 ;;
  esac
  echo "RUN:  $*"
  "$@" || echo "WARN: $* 失敗，照舊重裝"
}
# $1=CLI  $2=plugin  $3=已安裝版號  其餘＝安裝指令；LAST_OK=1 表示裝好或已是最新
sync_plugin() {
  local cli="$1" p="$2" cur="$3" want
  shift 3
  want="$(ph_version "$p")"
  LAST_OK=0
  if [ -n "$cur" ] && [ "$cur" = "$want" ]; then
    echo "UP-TO-DATE: $cli $p $want"; LAST_OK=1
  elif [ "$CHECK" -eq 1 ]; then
    if [ -n "$cur" ]; then note_diff "OUTDATED: $cli $p $cur → $want"; else note_diff "MISSING: $cli $p"; fi
  else
    refresh_marketplace "$cli"  # 新裝也要：舊快取可能還沒有這個 plugin
    run "$@"
  fi
}

if command -v claude >/dev/null 2>&1; then
  out="$(claude plugin marketplace list --json 2>/dev/null | tr -d '\r')" || out=""
  if printf '%s\n' "$out" | ph_claude_mkt_is_dir; then
    # 舊版用本機目錄（就地載入）；改成 git 來源，remove 會一併解除其 plugin，下面重裝
    if [ "$CHECK" -eq 1 ]; then
      note_diff "STALE: claude marketplace plugharbor（本機目錄來源，install 會改成 ${PH_REPO_URL}）"
    else
      run claude plugin marketplace remove plugharbor
      run claude plugin marketplace add "$PH_REPO_URL"
    fi
  elif ! printf '%s\n' "$out" | ph_claude_has_marketplace; then
    if [ "$CHECK" -eq 1 ]; then note_diff "MISSING: claude marketplace plugharbor"; else run claude plugin marketplace add "$PH_REPO_URL"; fi
  fi
  out="$(claude plugin list --json 2>/dev/null | tr -d '\r')" || out=""
  for p in $PLUGINS; do
    cur="$(printf '%s\n' "$out" | ph_claude_ver "$p")"
    if [ -n "$cur" ]; then
      sync_plugin claude "$p" "$cur" claude plugin update "$p@plugharbor" --scope user
    else
      sync_plugin claude "$p" "" claude plugin install "$p@plugharbor" --scope user
    fi
    [ "$LAST_OK" -ne 1 ] || OK_PLUGINS="$OK_PLUGINS $p"
  done
  for p in $REMOVE; do
    [ -n "$(printf '%s\n' "$out" | ph_claude_ver "$p")" ] || continue
    keep_old claude "$p" "$OK_PLUGINS" || stale_remove claude "$p" claude plugin uninstall "$p@plugharbor" --scope user
  done
else
  echo "SKIP: claude（未安裝）"
fi

if command -v codex >/dev/null 2>&1; then
  out="$(ph_codex_list)" || exit 1
  if ! printf '%s\n' "$out" | ph_codex_has_marketplace; then
    if [ "$CHECK" -eq 1 ]; then note_diff "MISSING: codex marketplace plugharbor"; else run codex plugin marketplace add "$REPO_DIR"; fi
  fi
  # codex 把來源目錄整個複製進快取並算 hook 信任 hash（只略過 __pycache__ 等）；殘留的 .pytest_cache、.DS_Store 會讓信任失效
  codex_add() {
    find "$REPO_DIR/plugins/$1" \( -name .pytest_cache -type d -prune -exec rm -rf {} + \) -o \( -name .DS_Store -type f -exec rm -f {} + \)
    codex plugin add "$1@plugharbor"
  }
  ok=""
  for p in $PLUGINS; do
    sync_plugin codex "$p" "$(printf '%s\n' "$out" | ph_codex_ver "$p")" codex_add "$p"
    [ "$LAST_OK" -ne 1 ] || ok="$ok $p"
  done
  # marketplace 移除舊名後 plugin list 就不列它，但 config.toml 的登記與快取還在
  codex_cfg="${CODEX_HOME:-$HOME/.codex}/config.toml"
  for p in $REMOVE; do
    if [ -n "$(printf '%s\n' "$out" | ph_codex_ver "$p")" ] \
      || { [ -f "$codex_cfg" ] && grep -qF "[plugins.\"$p@plugharbor\"]" "$codex_cfg"; }; then
      keep_old codex "$p" "$ok" || stale_remove codex "$p" codex plugin remove "$p@plugharbor"
    fi
  done
else
  echo "SKIP: codex（未安裝）"
fi

if command -v agy >/dev/null 2>&1; then
  out="$(agy plugin list 2>/dev/null | tr -d '\r')" || out=""
  ok=""
  for p in $PLUGINS; do
    sync_plugin agy "$p" "$(printf '%s\n' "$out" | ph_agy_ver "$p")" agy plugin install "$REPO_DIR/plugins/$p"
    [ "$LAST_OK" -ne 1 ] || ok="$ok $p"
  done
  for p in $REMOVE; do
    [ -n "$(printf '%s\n' "$out" | ph_agy_ver "$p")" ] || continue
    keep_old agy "$p" "$ok" || stale_remove agy "$p" agy plugin uninstall "$p"
  done
  # Windows（有 cygpath）：agy 安裝時丟掉 commandWindows，cmd 找不到 sh → 每個 hook 失敗；改成絕對路徑。macOS／Linux 不動
  if command -v cygpath >/dev/null 2>&1 && [ -n "$PY" ]; then
    mode=apply; [ "$CHECK" -eq 0 ] || mode=check
    # Git for Windows 的 bin/sh.exe 是啟動器、會補 /usr/bin；usr/bin/sh.exe 不會，hook 裡的 dirname 就找不到
    sh_bin="$(cygpath -m /)"; sh_bin="${sh_bin%/}/bin"
    [ -x "$sh_bin/sh.exe" ] || sh_bin="$(dirname "$(command -v sh)")"
    hout="$(PYTHONUTF8=1 "$PY" "$(ph_native_path "$REPO_DIR/setup/lib/agy_hooks.py")" \
      "$(ph_native_path "$HOME/.gemini/config/plugins")" \
      "$(ph_native_path "$sh_bin")" "$mode" $PLUGINS | tr -d '\r')" && rc=0 || rc=$?
    [ -z "$hout" ] || echo "$hout"
    DIFFS=$((DIFFS + $(printf '%s\n' "$hout" | grep -c '^DIFF:' || true)))
    [ "$rc" -eq 0 ] || FAILS=$((FAILS + 1))
  fi
else
  echo "SKIP: agy（未安裝）"
fi

if ! command -v pi >/dev/null 2>&1; then
  echo "SKIP: pi（未安裝）"
elif [ -z "$PY" ]; then
  echo "WARN: 找不到能執行的 python，pi 的 packages 未更新"
else
  PI_DIRS=""
  for p in $PLUGINS; do
    if grep -q '"pi"' "$REPO_DIR/plugins/$p/package.json" 2>/dev/null; then
      PI_DIRS="$PI_DIRS
$(ph_native_path "$REPO_DIR/plugins/$p")"
    else
      echo "SKIP: pi ${p}（沒有 pi package 設定）"
    fi
  done
  set +e
  PI_OUT="$(printf '%s\n' "$PI_DIRS" | PYTHONUTF8=1 "$PY" -c '
import json, os, shutil, sys
start, check, backup = sys.argv[1], sys.argv[2] == "1", sys.argv[3]
remove = {}  # 正規化絕對路徑 → plugin 名
for d in sys.argv[4].split():
    remove[os.path.normcase(os.path.normpath(d))] = os.path.basename(d)
path = os.path.join(start, "settings.json")
try:
    cur = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
except ValueError as e:
    print(f"FAIL: {path} 不是合法 JSON，未更新：{e}"); sys.exit(1)
pkgs = cur.get("packages", [])
def norm(x): return os.path.normcase(os.path.normpath(x))
def local(x): return isinstance(x, str) and not x.startswith(("npm:", "git:", "http"))
stale = [x for x in pkgs if local(x) and norm(os.path.join(start, x)) in remove]
renames = dict(r.split(":", 1) for r in sys.argv[5].split() if ":" in r)
user_layer = set(sys.argv[6].split())
for x in stale:
    name = remove[norm(os.path.join(start, x))]
    if name in renames:
        hint = "新名照常安裝" if renames[name] in user_layer else "新名是專案層，改用 setup/install-project.sh 在各專案安裝"
        print(f"RENAME: pi {name} → {renames[name]}（舊名，install 會卸載；{hint}）" if check else f"OK:   pi package 移除 {x}（改名為 {renames[name]}；{hint}）")
    else:
        print(f"STALE: pi {name}（專案層 plugin 裝在 user 層，install 會移除；改用 setup/install-project.sh）" if check else f"OK:   pi package 移除 {x}（專案層）")
pkgs = [x for x in pkgs if x not in stale]
have = {norm(os.path.join(start, x)) for x in pkgs if local(x)}
added = []
for d in (l.strip() for l in sys.stdin):
    if not d or norm(d) in have:
        continue
    try:
        rel = os.path.relpath(d, start)
    except ValueError:   # Windows 跨磁碟機時沒有相對路徑
        rel = d
    added.append(rel.replace(os.sep, "/"))
# superpowers 自帶 pi manifest（skills＋extension），pi 沒有 Claude 的 marketplace，改掛 git 來源（pin 到 tag）
SP = "git:github.com/obra/superpowers"
if not any(isinstance(x, str) and x.split("@")[0] == SP for x in pkgs) and not any(isinstance(x, dict) and str(x.get("source", "")).split("@")[0] == SP for x in pkgs):
    added.append(SP + "@v7.0.2")
for a in added:
    print(("MISSING: pi package " if check else "OK:   pi package ") + a)
if (added or stale) and not check:
    cur["packages"] = pkgs + added
    if os.path.exists(path):
        os.makedirs(os.path.join(backup, "pi"), exist_ok=True)
        shutil.copy2(path, os.path.join(backup, "pi", "settings.json"))
    os.makedirs(start, exist_ok=True)
    open(path, "w", encoding="utf-8", newline="\n").write(json.dumps(cur, ensure_ascii=False, indent=2) + "\n")
' "$(ph_native_path "$HOME/.pi/agent")" "$CHECK" "$(ph_native_path "$BACKUP")" "$(for p in $REMOVE; do printf '%s ' "$(ph_native_path "$REPO_DIR/plugins/$p")"; done)" "$PH_RENAMES" "$PH_USER_PLUGINS")"
  rc=$?
  set -e
  if [ -n "$PI_OUT" ]; then
    echo "$PI_OUT"
    if [ "$CHECK" -eq 1 ]; then DIFFS=$((DIFFS + $(printf '%s\n' "$PI_OUT" | wc -l))); fi
  fi
  [ "$rc" -eq 0 ] || FAILS=$((FAILS + 1))
fi

# ---------- herdr：換掉舊的 kerry.sidebar；config.toml 各機器不同，只提示不覆蓋 ----------
if command -v herdr >/dev/null 2>&1; then
  out="$(herdr plugin list 2>/dev/null | tr -d '\r')" || out=""
  # kerry.sidebar 是 plugharbor 之前（claude-home 時代）的舊 herdr plugin id，這裡遷移成 plugharbor.sidebar
  if printf '%s\n' "$out" | grep '^- kerry\.sidebar ' >/dev/null; then
    if [ "$CHECK" -eq 1 ]; then note_diff "STALE: herdr kerry.sidebar（install 會 unlink，改 link plugharbor.sidebar）"; else run herdr plugin unlink kerry.sidebar; fi
  fi
  if printf '%s\n' "$out" | grep '^- plugharbor\.sidebar ' >/dev/null; then
    echo "UP-TO-DATE: herdr plugharbor.sidebar"
  elif [ "$CHECK" -eq 1 ]; then
    note_diff "MISSING: herdr plugharbor.sidebar"
  else
    run herdr plugin link "$SIDEBAR_DIR"
  fi
  HCONF="$HOME/.config/herdr/config.toml"
  if ! cmp -s "$REPO_DIR/setup/herdr/config.toml" "$HCONF"; then
    echo "NOTE: herdr 的 config.toml 不自動覆蓋（new_cwd 等各機器不同），需要的話對照 $REPO_DIR/setup/herdr/config.toml 手動改 $HCONF"
  fi
elif command -v herdr-core >/dev/null 2>&1; then
  # Herdr.app／Herdr Core 沒有 herdr plugin 與 config.toml，這一段只管舊版 herdr CLI
  echo "SKIP: herdr（偵測到 Herdr Core；側欄 plugin 與 config.toml 只適用舊版 herdr CLI，Core 不需要）"
else
  echo "SKIP: herdr（未安裝）"
fi

# ---------- 7) Codex／pi／agy 的 user 層規則副本 ----------
if [ "$CHECK" -eq 1 ]; then
  :
elif command -v node >/dev/null 2>&1; then
  # adapter 會合併 ~/.codex/hooks.json（含使用者自己的 hook）；內容有變才把原檔留進備份
  CODEX_HOOKS="$HOME/.codex/hooks.json"; CODEX_HOOKS_ORIG=""
  if [ -f "$CODEX_HOOKS" ]; then CODEX_HOOKS_ORIG="$(mktemp)"; cp "$CODEX_HOOKS" "$CODEX_HOOKS_ORIG"; fi
  # --home：Windows 的 node 不看 HOME（讀 USERPROFILE），明確傳入
  if node "$REPO_DIR/setup/adapters/sync-user.mjs" --install --quiet --repo "$REPO_DIR" --home "$(ph_native_path "$HOME")"; then
    echo "OK:   adapter（Codex／pi／agy user 層副本）"
  else
    echo "FAIL: adapter（setup/adapters/sync-user.mjs）"; FAILS=$((FAILS + 1))
  fi
  if [ -n "$CODEX_HOOKS_ORIG" ]; then
    cmp -s "$CODEX_HOOKS_ORIG" "$CODEX_HOOKS" || backup_once "$CODEX_HOOKS_ORIG" codex/hooks.json
    rm -f "$CODEX_HOOKS_ORIG"
  fi
else
  echo "SKIP: node（未安裝；Codex／pi／agy 的 user 層規則副本未產生，裝好 node 後重跑）"
fi

echo "---"
if [ "$CHECK" -eq 1 ]; then
  [ "$DIFFS" -eq 0 ] && echo "一致：repo 與本機無差異" || echo "$DIFFS 項有差異；跑 install.sh 補上（內容不同的檔案要 --force，會先備份）"
  # exit：0 一致、3 有差異、1 有步驟失敗（2 是用法錯誤）
  [ "$FAILS" -eq 0 ] || exit 1
  [ "$DIFFS" -eq 0 ] || exit 3
  exit 0
fi
[ -d "$BACKUP" ] && echo "備份：$BACKUP"
if [ "$FAILS" -gt 0 ]; then echo "完成，但有 $FAILS 個步驟失敗（見上方 FAIL）"; exit 1; fi
echo "完成。"
