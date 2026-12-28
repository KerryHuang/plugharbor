#!/usr/bin/env bash
# 從保留的主工作區驗證；0 已移除，1 仍存在，2 無法驗證。
set -u
[[ $# == 2 && -n $2 ]] || exit 2
case $1 in
  tree)
    parent="$(cd -P -- "$(dirname -- "$2")" && pwd -P)" || exit 2
    target="$parent/$(basename -- "$2")"
    [[ ! -e "$target" && ! -L "$target" ]] || exit 1
    # Git Bash 的 pwd 是 /c/…，git 列出的是 C:/…，先轉成同一種寫法再比
    if command -v cygpath >/dev/null 2>&1; then target="$(cygpath -m -- "$target")" || exit 2; fi
    list="$(mktemp)" || exit 2
    trap 'rc=$?; rm -f "$list"; exit "$rc"' EXIT
    git worktree list --porcelain -z >"$list" || exit 2
    seen=0
    while IFS= read -r -d '' field; do
      [[ $field == 'worktree '* ]] || continue
      seen=1
      [[ $field != "worktree $target" ]] || exit 1
    done <"$list"
    [[ $seen == 1 ]] || exit 2 ;;
  branch)
    git check-ref-format "refs/heads/$2" || exit 2
    git show-ref --verify --quiet "refs/heads/$2"
    case $? in 0) exit 1 ;; 1) exit 0 ;; *) exit 2 ;; esac ;;
  *) exit 2 ;;
esac
