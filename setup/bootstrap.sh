#!/usr/bin/env bash
# 一般安裝只在暫存目錄取來源，legacy 才使用長期 checkout。
set -euo pipefail
REPO_URL="${PLUGHARBOR_REPO:-https://github.com/KerryHuang/plugharbor.git}"
if [ "${1:-}" != --legacy ]; then
  if [ "$#" -eq 0 ]; then echo "請指定要安裝的套件，例如 tickets" >&2; exit 2; fi
  temp="$(mktemp -d)"
  trap 'rm -rf "$temp"' EXIT
  git clone --depth 1 --no-tags "$REPO_URL" "$temp/source"
  [ -f "$temp/source/setup/portable.py" ] || { echo "來源不支援獨立安裝，已停止" >&2; exit 2; }
  bash "$temp/source/setup/install.sh" "$@"
  exit
fi
DEST="${PLUGHARBOR_SRC:-$HOME/plugharbor}"

if [ ! -d "$DEST/.git" ]; then
  git clone "$REPO_URL" "$DEST"
else
  git -C "$DEST" pull --ff-only
fi
bash "$DEST/setup/install.sh" "$@"
