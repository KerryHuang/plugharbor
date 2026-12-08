#!/usr/bin/env bash
# sync-user.mjs 產的 ~/.codex/agents/*.toml 要能被 TOML 解析器讀過，且 reviewer 一律 read-only、停用 manifest 記的 MCP
# 起因：sync-user.test.mjs 只比對字串，格式壞掉要到 Codex 載入才發現。需要 Python 3.11+（tomllib），沒有就 SKIP。
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
py=""
for c in python3 python3.13 python3.12 python3.11 python; do
  p="$(command -v "$c" 2>/dev/null)" || continue
  "$p" -c 'import tomllib' 2>/dev/null && { py="$p"; break; }
done
[ -n "$py" ] || { echo "SKIP codex-agents-toml：找不到有 tomllib 的 Python（需 3.11+）"; exit 0; }

tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/.codex"
echo '{"files":{},"mcpNames":["example-mcp","linear"]}' > "$tmp/.codex/plugharbor-manifest.json"
node "$root/setup/adapters/sync-user.mjs" --home "$tmp" --repo "$root" --quiet

PYTHONUTF8=1 "$py" - "$tmp/.codex/agents" <<'EOF'
import glob, sys, tomllib
files = sorted(glob.glob(sys.argv[1] + "/*.toml"))
if not files:
    sys.exit("FAIL 沒有產出任何 agent toml")
for f in files:
    with open(f, "rb") as fh:
        d = tomllib.load(fh)  # 格式錯誤直接拋例外，exit 非 0
    for k in ("name", "description", "developer_instructions"):
        if not d.get(k):
            sys.exit(f"FAIL {f}：缺 {k}")
    if d.get("sandbox_mode") != "read-only":
        sys.exit(f"FAIL {f}：sandbox_mode 應為 read-only，實際 {d.get('sandbox_mode')!r}")
    mcp = d.get("mcp_servers", {})
    for n in ("example-mcp", "linear"):
        if mcp.get(n, {}).get("enabled") is not False:
            sys.exit(f"FAIL {f}：MCP {n} 未停用")
print(f"OK codex-agents-toml（{len(files)} 個）")
EOF
