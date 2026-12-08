#!/bin/bash
# 備妥 demo-video 的工作目錄：playwright-core 只裝在這個目錄（不做全域安裝），並檢查 gitignore。
# 系統工具（Chrome、node、npm、ffmpeg、uvx）由 skill 第一步的相依檢查（ensure-deps.py demo-video）負責。
#   ./prepare-workdir.sh --dir <video 目錄>          檢查並安裝
#   ./prepare-workdir.sh --dir <video 目錄> --check  只檢查不安裝
CHECK_ONLY=0; DIR=""
while [ $# -gt 0 ]; do
  case "$1" in
    --check) CHECK_ONLY=1 ;;
    --dir) DIR="$2"; shift ;;
  esac
  shift
done
[ -n "$DIR" ] || { echo "用法: $0 --dir <video 目錄> [--check]"; exit 2; }
MISSING=0
say() { printf "%-24s %s\n" "$1" "$2"; }

# 1) playwright-core —— 只裝在工作目錄
if [ -d "$DIR/node_modules/playwright-core" ]; then
  say "playwright-core" "✅  ($DIR)"
else
  say "playwright-core" "❌ $DIR 沒有"
  if [ $CHECK_ONLY -eq 0 ]; then
    mkdir -p "$DIR"
    echo "   → (cd $DIR && npm install playwright-core)"
    # 不用 npm init -y：它拿資料夾名稱當 package name，中文或大寫開頭、點開頭的名稱會失敗
    [ -f "$DIR/package.json" ] || printf '{\n  "name": "demo-video-work",\n  "private": true\n}\n' > "$DIR/package.json"
    (cd "$DIR" && npm install --silent playwright-core) \
      && say "playwright-core" "✅ 已安裝" || MISSING=1
  else MISSING=1; fi
fi

# 2) gitignore —— --dir 在 git repo 裡時，確認產物與暫存目錄已被忽略；只提示，不改檔、不算 MISSING
ANC="$DIR"; REST=""
while [ ! -d "$ANC" ] && [ "$ANC" != "." ] && [ "$ANC" != "/" ]; do
  REST="$(basename "$ANC")${REST:+/$REST}"; ANC="$(dirname "$ANC")"
done
TOP=$(git -C "$ANC" rev-parse --show-toplevel 2>/dev/null)
if [ -z "$TOP" ]; then
  say "gitignore" "⚠ 不在 git repo，略過"
else
  REL="$(git -C "$ANC" rev-parse --show-prefix)${REST}"; REL="${REL%/}"
  P="${REL:+$REL/}"
  NEED=""
  add() { git -C "$TOP" check-ignore -q --no-index "$1" || NEED="$NEED   $2"$'\n'; }
  add "${P}x/out/a.mp4" "${P}**/out/"
  add "${P}.data/x" "${P}.data/"
  add "${P}x/.tts-cache/a" "${P}**/.tts-cache/"
  add "${P}.build/x" "${P}.build/"
  add "${P}node_modules/x" "${P}node_modules/"
  if [ -z "$NEED" ]; then say "gitignore" "✅"
  else say "gitignore" "⚠ 請在 .gitignore 補上："; printf "%s" "$NEED"; fi
fi

echo
if [ $MISSING -eq 0 ]; then echo "✅ 工作目錄就緒"; else echo "⚠ playwright-core 沒裝好，見上面訊息"; exit 1; fi
