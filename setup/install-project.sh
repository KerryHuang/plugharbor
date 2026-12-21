#!/usr/bin/env bash
# 專案層 plugin → 指定專案：Claude Code 裝到 local（預設，不進 git）或 project（--shared，進 git 與團隊共用）scope；
# pi 寫專案的 .pi/settings.json；Codex、agy 在專案 .agents/skills 建 symlink，有 agy 時改複製（兩者都只限 local）。user 層 plugin 由 install.sh 負責。
# --no-claude：略過整段 Claude Code，只裝 pi／Codex／agy（local 規則）；不可與 --shared 併用。
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$REPO_DIR/setup/lib.sh"

usage() { echo "用法：install-project.sh [--shared] [--no-claude] [--check] <專案根> <plugin…>"; exit 2; }
SHARED=0; NOCLAUDE=0; CHECK=0; ROOT=""; WANT=""
for a in "$@"; do
  case "$a" in
    --shared) SHARED=1 ;;
    --no-claude) NOCLAUDE=1 ;;
    --check) CHECK=1 ;;
    -*) usage ;;
    *) if [ -z "$ROOT" ]; then ROOT="$a"; else WANT="$WANT $a"; fi ;;
  esac
done
[ -n "$ROOT" ] && [ -n "$WANT" ] || usage
[ "$SHARED" -eq 0 ] || [ "$NOCLAUDE" -eq 0 ] || usage  # --shared 與 --no-claude 互斥
[ -d "$ROOT" ] || { echo "FAIL: 專案根不存在：${ROOT}"; exit 2; }
ROOT="$(cd "$ROOT" && pwd -P)"
SCOPE=local; [ "$SHARED" -eq 0 ] || SCOPE=project

PLUGINS=""
for p in $WANT; do
  if new="$(ph_rename_new "$p")"; then echo "RENAME: ${p} → ${new}（改用新名）"; p="$new"; fi
  if [ ! -f "$REPO_DIR/plugins/$p/.claude-plugin/plugin.json" ]; then echo "FAIL: 找不到 plugin「${p}」"; exit 2; fi
  if ph_is_user_plugin "$p"; then echo "SKIP: ${p} 是 user 層，已由 install.sh 安裝"; continue; fi
  case " $PLUGINS " in *" $p "*) ;; *) PLUGINS="$PLUGINS $p" ;; esac  # 多個舊名對同一新名只裝一次
done

DIFFS=0; FAILS=0
note_diff() { echo "$1"; DIFFS=$((DIFFS + 1)); }
run() { echo "RUN:  $*"; "$@" || { echo "FAIL: $*"; FAILS=$((FAILS + 1)); }; }

# lifecycle 拆分遷移：舊版 lifecycle 含 ticket 流程，專案設定有 ticket: 區塊就一併補 tickets
case " $PLUGINS " in
  *" lifecycle "*)
    case " $PLUGINS " in
      *" tickets "*) ;;
      *) if [ -f "$ROOT/.plugharbor/lifecycle.yml" ] && grep -q '^ticket:' "$ROOT/.plugharbor/lifecycle.yml"; then
           PLUGINS="$PLUGINS tickets"; echo "ADD: tickets（.plugharbor/lifecycle.yml 有 ticket: 區塊）"
         fi ;;
    esac ;;
esac

# 這次要裝的新名所對應的舊名（改名對照）；每行「舊名 新名」
# （寫成函式：bash 3.2 解析 $( ) 裡的 case 會出錯）
renamed_pairs() {
  local o n
  while read -r o n; do
    [ -n "$o" ] || continue
    case " $PLUGINS " in *" $n "*) echo "$o $n" ;; esac
  done <<< "$(ph_rename_pairs)"
}
RENAMED="$(renamed_pairs)"

[ "$CHECK" -eq 1 ] && echo "比對專案層 plugin（${SCOPE}）↔ ${ROOT}（只報不改）" || echo "安裝專案層 plugin（${SCOPE}）→ ${ROOT}"

# claude plugin list --json：印出 <plugin>@plugharbor 在本專案、指定 scope 的版號
claude_ver() {  # $1=plugin
  [ -n "$PY" ] || { cat >/dev/null; return 0; }
  "$PY" -c '
import json, os, sys
try:
    items = json.load(sys.stdin)
except Exception:
    items = []
pid, scope, root = sys.argv[1] + "@plugharbor", sys.argv[2], os.path.realpath(sys.argv[3])
for x in items if isinstance(items, list) else []:
    pp = x.get("projectPath")
    if x.get("id") == pid and x.get("scope") == scope and pp and os.path.realpath(pp) == root:
        print(x.get("version", "")); break
' "$1" "$SCOPE" "$ROOT"
}

# 專案 .claude/settings.json 已登記 plugharbor marketplace
project_has_mkt() {
  [ -f "$ROOT/.claude/settings.json" ] && [ -n "$PY" ] || return 1
  "$PY" -c '
import json, sys
try:
    d = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    sys.exit(1)
sys.exit(0 if isinstance(d, dict) and "plugharbor" in (d.get("extraKnownMarketplaces") or {}) else 1)
' "$ROOT/.claude/settings.json"
}

# ---------- Claude Code：在專案根執行，scope 才會落在這個專案 ----------
if [ -z "$PLUGINS" ]; then
  :
elif [ "$NOCLAUDE" -eq 1 ]; then
  echo "SKIP: claude（--no-claude）"
elif command -v claude >/dev/null 2>&1; then
  cd "$ROOT"
  if [ "$SHARED" -eq 1 ]; then
    if ! project_has_mkt; then
      if [ "$CHECK" -eq 1 ]; then note_diff "MISSING: claude marketplace plugharbor（專案 scope）"
      else run claude plugin marketplace add "$PH_REPO_URL" --scope project; fi
    fi
  else
    out="$(claude plugin marketplace list --json 2>/dev/null | tr -d '\r')" || out=""
    if ! printf '%s\n' "$out" | ph_claude_has_marketplace; then
      if [ "$CHECK" -eq 1 ]; then note_diff "MISSING: claude marketplace plugharbor（user 層，先跑 setup/install.sh）"
      else run claude plugin marketplace add "$PH_REPO_URL"; fi
    fi
  fi
  out="$(claude plugin list --json 2>/dev/null | tr -d '\r')" || out=""
  while read -r o n; do
    [ -n "$o" ] && [ -n "$(printf '%s\n' "$out" | claude_ver "$o")" ] || continue
    if [ "$CHECK" -eq 1 ]; then note_diff "RENAME: claude ${o} → ${n}（舊名，install-project 會卸載後裝新名）"
    else run claude plugin uninstall "$o@plugharbor" --scope "$SCOPE"; fi
  done <<< "$RENAMED"
  REFRESHED=0
  for p in $PLUGINS; do
    cur="$(printf '%s\n' "$out" | claude_ver "$p")"; want="$(ph_version "$p")"
    if [ -n "$cur" ] && [ "$cur" = "$want" ]; then
      echo "UP-TO-DATE: claude $p $want"
    elif [ "$CHECK" -eq 1 ]; then
      if [ -n "$cur" ]; then note_diff "OUTDATED: claude $p $cur → $want"; else note_diff "MISSING: claude $p"; fi
    elif [ -n "$cur" ]; then
      if [ "$REFRESHED" -eq 0 ]; then
        REFRESHED=1; echo "RUN:  claude plugin marketplace update plugharbor"
        claude plugin marketplace update plugharbor || echo "WARN: marketplace update 失敗，照舊更新"
      fi
      run claude plugin update "$p@plugharbor" --scope "$SCOPE"
    else
      run claude plugin install "$p@plugharbor" --scope "$SCOPE"
    fi
  done
else
  echo "SKIP: claude（未安裝）"
fi

# ---------- 專案層接點（--shared + lifecycle）：AGENTS.md 段落、CLAUDE.md 引用、宣告 superpowers ----------
case " $PLUGINS " in *" lifecycle "*) HAS_LC=1 ;; *) HAS_LC=0 ;; esac
if [ "$SHARED" -eq 1 ] && [ "$HAS_LC" -eq 1 ]; then
  if [ -z "$PY" ]; then
    echo "WARN: 找不到 python 3，略過 AGENTS.md／settings.json 接點"
  else
    mode=apply; [ "$CHECK" -eq 0 ] || mode=check
    hout="$(PYTHONUTF8=1 "$PY" "$(ph_native_path "$REPO_DIR/setup/lib/project_hooks.py")" "$(ph_native_path "$ROOT")" \
      "$(ph_native_path "$REPO_DIR/plugins/lifecycle/templates/agents-md-section.md")" "$mode" | tr -d '\r')" && rc=0 || rc=$?
    [ -z "$hout" ] || echo "$hout"
    DIFFS=$((DIFFS + $(printf '%s\n' "$hout" | grep -c -E '^(MISSING|DIFF):' || true)))
    [ "$rc" -eq 0 ] || FAILS=$((FAILS + 1))
  fi
fi

# ---------- pi：專案 .pi/settings.json 的 packages（絕對路徑，只限 local） ----------
PI_PKGS=""; PI_OLD=""
for p in $PLUGINS; do
  grep -q '"pi"' "$REPO_DIR/plugins/$p/package.json" 2>/dev/null && PI_PKGS="$PI_PKGS $(ph_native_path "$REPO_DIR/plugins/$p")"
done
while read -r o n; do
  [ -z "$o" ] || PI_OLD="$PI_OLD $(ph_native_path "$REPO_DIR/plugins/$o")=$n"
done <<< "$RENAMED"
if [ -z "$PI_PKGS" ]; then
  :
elif ! command -v pi >/dev/null 2>&1; then
  echo "SKIP: pi（未安裝）"
elif [ "$SHARED" -eq 1 ]; then
  echo "SKIP: pi 不支援 --shared（packages 是本機絕對路徑，進 git 別人用不了）"
elif git -C "$ROOT" ls-files --error-unmatch .pi/settings.json >/dev/null 2>&1; then
  echo "WARN: pi 的 .pi/settings.json 已進版控，不寫入本機路徑；請手動在 pi 安裝，或把該檔移出版控"
elif [ -z "$PY" ]; then
  echo "FAIL: pi 設定需要 python 3"; FAILS=$((FAILS + 1))
else
  PYTHONUTF8=1 "$PY" -c '
import json, os, sys
path, check, pkgs = sys.argv[1], sys.argv[2] == "1", sys.argv[3].split()
renamed = dict(r.split("=", 1) for r in sys.argv[4].split())  # 舊路徑=新名
try:
    d = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
except Exception as e:
    print(f"FAIL: 讀不了 {path}：{e}"); sys.exit(1)
cur = d.setdefault("packages", [])
old = [p for p in cur if p in renamed]
for p in old:
    print(f"RENAME: pi {os.path.basename(p)} → {renamed[p]}" if check else f"OK:   pi 移除舊名 {os.path.basename(p)}（改名為 {renamed[p]}）")
if old and not check:
    cur[:] = [p for p in cur if p not in renamed]
add = [p for p in pkgs if p not in cur]
for p in pkgs:
    name = os.path.basename(p)
    if p in cur: print(f"UP-TO-DATE: pi {name}")
    elif check: print(f"MISSING: pi {name}")
if (add or old) and not check:
    cur.extend(add)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2); f.write("\n")
    for p in add: print(f"OK:   pi {os.path.basename(p)}")
sys.exit(2 if (add or old) and check else 0)
' "$(ph_native_path "$ROOT/.pi/settings.json")" "$CHECK" "$PI_PKGS" "$PI_OLD" && rc=0 || rc=$?
  case "$rc" in 0) ;; 2) DIFFS=$((DIFFS + 1)) ;; *) FAILS=$((FAILS + 1)) ;; esac
  if [ "$CHECK" -eq 0 ] && [ "$rc" -eq 0 ]; then
    ex="$(git -C "$ROOT" rev-parse --git-path info/exclude 2>/dev/null)" || ex=""
    if [ -n "$ex" ]; then
      case "$ex" in /*|[A-Za-z]:*) ;; *) ex="$ROOT/$ex" ;; esac  # Git for Windows 回 C:/… 也是絕對路徑
      mkdir -p "$(dirname "$ex")"; touch "$ex"
      grep -qxF '.pi/settings.json' "$ex" || echo '.pi/settings.json' >> "$ex"
    fi
    echo "NOTE: 第一次在 pi 開這個專案時要信任專案，packages 才會載入"
  fi
fi

# ---------- Codex／agy：都讀 <專案>/.agents/skills/<skill>/SKILL.md（Codex 跟隨 symlink，agy 不跟隨）----------
# .agents/plugharbor/<plugin> → clone 的 plugins/<plugin>；.agents/skills/<skill> → ../plugharbor/<plugin>/skills/<skill>。
# skill 用 ${CLAUDE_PLUGIN_ROOT} 時以 SKILL.md 的 realpath 往上兩層為 plugin 根。
# 建不了 symlink（Windows 沒開開發人員模式）就複製 skill，同目錄 .plugharbor-root 記 plugin 根。
# 本機有 agy 也預設複製：agy 只載入實體檔，目錄或檔案 symlink 都不會出現在它的 skill 清單（2026-11-15 實測）。
AG="$ROOT/.agents"
AGY_COPY=0
if [ -n "${PLUGHARBOR_LINK_MODE:-}" ]; then LINK_MODE="$PLUGHARBOR_LINK_MODE"
elif command -v agy >/dev/null 2>&1; then LINK_MODE=copy; AGY_COPY=1
else LINK_MODE=symlink; fi
ours_link() {  # $1=link 路徑；指向 plugharbor 的才算
  local t; t="$(readlink "$1")" || return 1
  case "$t" in ../plugharbor/*|"$REPO_DIR"/plugins/*) return 0 ;; *) return 1 ;; esac
}
link_conflict() {
  if [ "$CHECK" -eq 1 ]; then note_diff "CONFLICT: $1 已存在且不是 plugharbor 的 link"
  else echo "SKIP: $1 已存在且不是 plugharbor 的 link"; fi
}
try_link() {  # $1=目標 $2=link；成功建出 symlink 才 return 0
  [ "$LINK_MODE" = symlink ] || return 1
  MSYS=winsymlinks:nativestrict ln -s "$1" "$2" 2>/dev/null && [ -L "$2" ] && return 0
  rm -rf "$2"; return 1
}
WARNED_COPY=0
# 複本裡的 ${CLAUDE_PLUGIN_ROOT} 換成 clone 的 plugin 絕對路徑：複本不是 symlink，Codex 追不到 plugin 根，也不讀 .plugharbor-root
pin_root() {  # $1=目錄 $2=plugin 根（原生形式）
  local rep f
  rep="$(printf '%s' "$2" | sed 's/[&|\\]/\\&/g')"
  # 沒有檔案含 plugin 根時 grep 回 1，在 pipefail 下會讓整支腳本無聲中止
  { grep -rl --include='*.md' '\${CLAUDE_PLUGIN_ROOT}' "$1" 2>/dev/null || true; } | while IFS= read -r f; do
    sed "s|\${CLAUDE_PLUGIN_ROOT}|$rep|g" "$f" > "$f.ph-tmp" && mv "$f.ph-tmp" "$f"
  done
}
copy_skill() {  # $1=plugin $2=skill
  local d="$AG/skills/$2" root
  if [ "$WARNED_COPY" -eq 0 ]; then
    if [ "$AGY_COPY" -eq 1 ]; then echo "NOTE: 偵測到 agy（不載入 symlink 的 skill），使用複製模式；plugharbor 更新後要重跑本腳本（要 symlink 設 PLUGHARBOR_LINK_MODE=symlink）"
    elif [ "$LINK_MODE" = copy ]; then echo "NOTE: PLUGHARBOR_LINK_MODE=copy，使用複製模式；plugharbor 更新後要重跑本腳本"
    else echo "WARN: 無法建 symlink，改用複製；plugharbor 更新後要重跑本腳本"; fi
    WARNED_COPY=1
  fi
  root="$(ph_native_path "$REPO_DIR/plugins/$1")"
  rm -rf "$d"; cp -R "$REPO_DIR/plugins/$1/skills/$2" "$d"
  pin_root "$d" "$root"
  printf '%s\n' "$root" > "$d/.plugharbor-root"
}
same_copy() {  # $1=複本 $2=來源 $3=plugin；內容（換過 plugin 根之後）相同且 .plugharbor-root 指向目前的 clone
  local root t rc
  root="$(ph_native_path "$REPO_DIR/plugins/$3")"
  [ "$(cat "$1/.plugharbor-root" 2>/dev/null)" = "$root" ] || return 1
  t="$(mktemp -d)"; cp -R "${2%/}" "$t/s"; pin_root "$t/s" "$root"
  diff -rq -x .plugharbor-root "$1" "$t/s" >/dev/null 2>&1; rc=$?
  rm -rf "$t"; return "$rc"
}
moved_note() {  # $1=skill 名 $2=舊 plugin：這個 skill 現在在別的 plugin 就提示
  local np
  for np in "$REPO_DIR"/plugins/*/; do
    np="$(basename "$np")"
    [ "$np" != "$2" ] && [ -d "$REPO_DIR/plugins/$np/skills/$1" ] || continue
    if ph_is_user_plugin "$np"; then echo "NOTE: ${1} 已搬到 ${np}（user 層，由 setup/install.sh 安裝）"
    else echo "NOTE: ${1} 已搬到 ${np}（install-project.sh <專案根> ${np}）"; fi
    return 0
  done
}
EXCLUDES=""
if [ -z "$PLUGINS" ]; then
  :
elif ! command -v codex >/dev/null 2>&1 && ! command -v agy >/dev/null 2>&1; then
  echo "SKIP: codex／agy（未安裝）"
elif [ "$SHARED" -eq 1 ]; then
  echo "SKIP: codex/agy 不支援 --shared（link 是本機路徑）"
else
  # 失效的 plugharbor link：--check 報 BROKEN，實跑移除
  for l in "$AG"/skills/* "$AG"/plugharbor/*; do
    [ -L "$l" ] && [ ! -e "$l" ] && ours_link "$l" || continue
    old="$(basename "$(dirname "$(dirname "$(readlink "$l" 2>/dev/null || true)")")")"
    if [ "$CHECK" -eq 1 ]; then note_diff "BROKEN: ${l}"; else rm -f "$l"; echo "OK:   移除失效 link ${l}"; fi
    moved_note "$(basename "$l")" "$old"
  done
  # 複製模式的複本：.plugharbor-root 指的 plugin 已不存在（clone 裡被移除或改名）
  for l in "$AG"/skills/*; do
    [ -d "$l" ] && [ ! -L "$l" ] && [ -f "$l/.plugharbor-root" ] || continue
    r="$(cat "$l/.plugharbor-root")"
    [ "$(basename "$(dirname "$r")")" = plugins ] || continue
    [ ! -d "$REPO_DIR/plugins/$(basename "$r")/skills/$(basename "$l")" ] || continue
    if [ "$CHECK" -eq 1 ]; then note_diff "BROKEN: ${l}"; else rm -rf "$l"; echo "OK:   移除失效複本 ${l}"; fi
    moved_note "$(basename "$l")" "$(basename "$r")"
  done
  for p in $PLUGINS; do
    [ -d "$REPO_DIR/plugins/$p/skills" ] || continue
    pl="$AG/plugharbor/$p"; copy=0
    if [ -L "$pl" ] && ! ours_link "$pl"; then
      link_conflict "$pl"; continue
    elif [ -e "$pl" ] && [ ! -L "$pl" ]; then
      link_conflict "$pl"; continue
    elif [ "$LINK_MODE" = copy ]; then
      copy=1
    elif [ -L "$pl" ] && [ "$(readlink "$pl")" = "$REPO_DIR/plugins/$p" ]; then
      :
    elif [ "$CHECK" -eq 1 ]; then
      [ ! -L "$pl" ] || note_diff "DIFF: plugin link $pl"
    else
      mkdir -p "$AG/plugharbor"; rm -f "$pl"
      try_link "$REPO_DIR/plugins/$p" "$pl" || { copy=1; rmdir "$AG/plugharbor" 2>/dev/null || true; }
    fi
    [ "$copy" -eq 1 ] || EXCLUDES="$EXCLUDES .agents/plugharbor/"
    for sd in "$REPO_DIR/plugins/$p/skills"/*/; do
      [ -d "$sd" ] || continue
      s="$(basename "$sd")"; l="$AG/skills/$s"; want="../plugharbor/$p/skills/$s"
      if [ -L "$l" ] && ! ours_link "$l"; then
        link_conflict "$l"; continue
      elif [ -d "$l" ] && [ ! -L "$l" ] && [ ! -f "$l/.plugharbor-root" ]; then
        link_conflict "$l"; continue
      elif [ -e "$l" ] && [ ! -L "$l" ] && [ ! -d "$l" ]; then
        link_conflict "$l"; continue
      fi
      EXCLUDES="$EXCLUDES .agents/skills/$s"
      if [ "$copy" -eq 0 ] && [ -L "$l" ] && [ "$(readlink "$l")" = "$want" ] && [ -e "$l" ]; then
        echo "UP-TO-DATE: link $s"
      elif [ -d "$l" ] && [ ! -L "$l" ] && same_copy "$l" "$sd" "$p"; then
        echo "UP-TO-DATE: link $s"
      elif [ "$CHECK" -eq 1 ]; then
        if [ -L "$l" ] && [ "$copy" -eq 1 ]; then note_diff "DIFF: ${l} 需改為複本"
        elif [ -d "$l" ] && [ ! -L "$l" ]; then note_diff "DIFF: 複本 ${l} 與 plugharbor 不同"
        else note_diff "MISSING: codex/agy link $s"; fi
      else
        mkdir -p "$AG/skills"; rm -rf "$l"
        if [ "$copy" -eq 0 ] && try_link "$want" "$l"; then echo "OK:   codex/agy link $s"
        else copy_skill "$p" "$s"; echo "OK:   codex/agy 複製 $s"; fi
      fi
    done
  done
  if [ "$CHECK" -eq 0 ] && [ -n "$EXCLUDES" ]; then
    ex="$(git -C "$ROOT" rev-parse --git-path info/exclude 2>/dev/null)" || ex=""
    if [ -n "$ex" ]; then
      case "$ex" in /*|[A-Za-z]:*) ;; *) ex="$ROOT/$ex" ;; esac  # Git for Windows 回 C:/… 也是絕對路徑
      mkdir -p "$(dirname "$ex")"; touch "$ex"
      for e in $EXCLUDES; do grep -qxF "$e" "$ex" || echo "$e" >> "$ex"; done
    fi
  fi
fi

if [ "$FAILS" -gt 0 ]; then echo "完成，但有 ${FAILS} 項失敗"; exit 1; fi
if [ "$CHECK" -eq 1 ]; then echo "差異 ${DIFFS} 項"; else echo "完成"; fi
# --check 的 exit：0 一致、3 有差異、1 有步驟失敗（2 是用法錯誤）
[ "$CHECK" -eq 0 ] || [ "$DIFFS" -eq 0 ] || exit 3
