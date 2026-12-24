"""讀取 Claude 的專案安裝清單。無參數時列出專案，指定 scope 和路徑時列出版號。"""
import json
import re
import sys
from pathlib import Path


def main():
    items = json.load(sys.stdin)
    if not isinstance(items, list):
        raise ValueError("plugin list 應為陣列")
    groups = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise ValueError("plugin 清單缺少 id")
        pid = item["id"]
        if not pid.endswith("@plugharbor"):
            continue
        scope = item.get("scope")
        if scope in ("user", "managed"):
            continue
        path, version = item.get("projectPath"), item.get("version")
        name = pid.split("@")[0]
        if (scope not in ("local", "project") or not re.fullmatch(r"[a-z0-9-]+@plugharbor", pid)
                or not isinstance(path, str) or not path or any(c in path for c in "\t\r\n")
                or not isinstance(version, str) or not version or any(c.isspace() for c in version)):
            raise ValueError(f"{pid} 專案安裝紀錄不完整")
        versions = groups.setdefault((path, scope), {})
        if name in versions and versions[name] != version:
            raise ValueError(f"{pid} 同一專案與範圍有多個版本")
        versions[name] = version

    if len(sys.argv) == 1:
        for (path, scope), versions in sorted(groups.items()):
            print("\t".join([scope, path, " ".join(versions)]))
        return

    scope, root = sys.argv[1:]
    root = Path(root).resolve()
    settings = root / ".claude" / ("settings.json" if scope == "project" else "settings.local.json")
    if settings.exists():
        config = json.loads(settings.read_text(encoding="utf-8-sig"))
        if not isinstance(config, dict) or not isinstance(config.get("enabledPlugins", {}), dict):
            raise ValueError(f"{settings} 設定格式錯誤")
    for (path, recorded_scope), versions in groups.items():
        if recorded_scope == scope and Path(path).resolve() == root:
            for name, version in versions.items():
                print(name, version)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(f"FAIL: 無法核對 Claude 專案安裝：{exc}")
