#!/usr/bin/env bash
# CI 與本機共用的測試入口：.github/workflows/validate.yml 呼叫本檔，本機也跑本檔，兩邊不會各寫一套。
# 本機自動在 repo 根建 .venv、裝相依（pyyaml、pytest、opencc），不碰系統 Python；CI 以 CI=true 直接用 runner 的 Python。
# 用法：scripts/ci/run-tests.sh [validate|scripts|node|hooks|setup]…（不給＝全部）。成敗看 exit code。
# demo-video 端到端測試要 ffmpeg、Chrome，只在 CI 跑（validate.yml 另一步）。
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT" || exit 1
DEPS=(pyyaml pytest opencc-python-reimplemented)

if [ "${CI:-}" = "true" ]; then
  PY=python
  python -m pip install -q "${DEPS[@]}" || exit 1
else
  VENV="$ROOT/.venv"
  PY="$VENV/bin/python"; [ -x "$PY" ] || PY="$VENV/Scripts/python.exe"
  # CI 用 3.12，測試會用到 3.10 語法；macOS 系統的 python3 是 3.9，所以挑最新的、低於 3.10 的 .venv 重建
  if ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    BASE=""
    for c in python3.14 python3.13 python3.12 python3.11 python3.10 python3 python; do
      p="$(command -v "$c")" || continue
      "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null && { BASE="$p"; break; }
    done
    [ -n "$BASE" ] || { echo "找不到 Python 3.10 以上（CI 用 3.12）：先安裝，例如 brew install python" >&2; exit 1; }
    rm -rf "$VENV" && "$BASE" -m venv "$VENV" || exit 1
    PY="$VENV/bin/python"; [ -x "$PY" ] || PY="$VENV/Scripts/python.exe"
  fi
  # 已裝齊就不連網
  "$PY" -c "import yaml, pytest, opencc" 2>/dev/null || "$PY" -m pip install -q "${DEPS[@]}" || exit 1
fi

status=0
run() { echo "::group::$*"; "$@" || { echo "✗ 失敗：$*" >&2; status=1; }; echo "::endgroup::"; }

step_validate() {
  run "$PY" scripts/ci/validate.py
  run "$PY" scripts/ci/test_validate.py
}
step_scripts() {
  # pytest 寫的測試（hooks、transcribe）在 hooks 步驟用 pytest 跑，這裡排除
  for t in $(git ls-files 'plugins/**/test_*.py' ':!:plugins/*/hooks/tests/*' ':!:plugins/transcribe/skills/transcribe/tests/*' 'scripts/bot/test_*.py'); do
    run "$PY" "$t"
  done
}
step_node() {
  # shellcheck disable=SC2046
  run node --test $(git ls-files 'plugins/**/*.test.mjs') 'setup/adapters/tests/*.test.mjs' 'setup/tests/*.test.mjs'
}
step_hooks() {
  run "$PY" -m pytest plugins/*/hooks/tests plugins/transcribe/skills/transcribe/tests -q
  for t in $(git ls-files 'plugins/**/tests/*.sh' ':!:**/tests/lib/*'); do
    run bash "$t"
  done
}
step_setup() {
  run "$PY" -B setup/tests/packs.py
  for t in $(git ls-files 'setup/tests/*.sh' ':!:setup/tests/lib/*'); do
    PATH="$(dirname "$PY"):$PATH" run bash "$t"
  done
}

steps=("$@"); [ ${#steps[@]} -eq 0 ] && steps=(validate scripts node hooks setup)
for s in "${steps[@]}"; do
  case "$s" in
    validate|scripts|node|hooks|setup) "step_$s" < /dev/null ;;
    *) echo "未知步驟：${s}（可用 validate、scripts、node、hooks、setup）" >&2; exit 2 ;;
  esac
done
[ $status -eq 0 ] && echo "✓ 全部通過" || echo "✗ 有失敗（見上方 ✗ 行）"
exit $status
