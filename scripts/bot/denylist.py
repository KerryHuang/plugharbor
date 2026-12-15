"""直推 main 前的嚴格檢查：外洩黑名單一定要在、讀得懂、而且有規則。

validate.py 沒黑名單照樣通過（公開 CI 沒有這個檔），無人值守直推不能沿用那個判準。
用法：python3 scripts/bot/denylist.py  → exit 0 可直推；exit 1 不可。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import validate  # noqa: E402  查找順序與解析一律照它

sys.stdout.reconfigure(encoding="utf-8")

HINT = "查找順序見 AGENTS.md「外洩規則」"


def problem() -> str | None:
    """可直推回 None，否則回原因。原因會進公開報告，不帶路徑與檔案內容。"""
    try:
        path = next((c for c in validate.denylist_candidates() if c.is_file()), None)
        if path is None:
            return f"找不到外洩黑名單，不直推（{HINT}）"
        # BOM 會黏在第一行，那條規則永遠比不中
        if path.read_bytes().startswith(b"\xef\xbb\xbf"):
            return "外洩黑名單開頭有 BOM，第一行規則會失效，不直推（改存成無 BOM 的 UTF-8）"
        if not validate.load_denylist():
            return f"外洩黑名單沒有任何有效規則，不直推（{HINT}）"
    except Exception as e:
        return f"外洩黑名單解析失敗（{type(e).__name__}），不直推（{HINT}）"
    return None


def main() -> int:
    reason = problem()
    print(reason or "外洩黑名單可用")
    return 1 if reason else 0


if __name__ == "__main__":
    sys.exit(main())
