#!/usr/bin/env python3
"""把 qa-verify 的 plan／run-ui／verdict 轉成 emit_spec.py 的中立輸入（spec-input.json）。

qa_spec_input.py <plan.yml> <run-ui.yml> <verdict.json> <out.json>
只收判定 PASS 且 run-ui 有 codegen 的案例；`寫入: 刪除` 不收（印 `SKIP_DELETE <id>`），其餘 `寫入 ≠ 無` 印 `WRITES <id> <寫入>`。exit 0 寫出；一條都沒有就印 `NO_PASS`、exit 2、不寫檔。
"""
import json
import sys

# Windows 預設 cp950：印中文會亂碼
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")


def build(plan: dict, run_ui: dict, verdict: dict) -> dict:
    planned = {c["id"]: c for c in plan["cases"]}
    cases = []
    for judged in verdict["cases"]:
        if judged["狀態"] != "PASS":
            continue
        cid = judged["id"]
        codegen = run_ui["rules"][cid].get("codegen")
        if not codegen or not codegen.strip():
            continue
        case, expect = planned[cid], planned[cid]["預期"]
        if case.get("寫入") == "刪除":  # 刪除類重跑會真的刪資料，不收
            print(f"SKIP_DELETE {cid}")
            continue
        if case.get("寫入", "無") != "無":
            print(f"WRITES {cid} {case['寫入']}")
        cases.append({
            "id": cid,
            "title": f"{case['類型']} {case['欄位']}" if case["欄位"] is not None else case["類型"],
            "codegen": codegen,
            "expect_messages": [expect["訊息"]] if expect["訊息比對"] == "逐字" and expect["訊息"] else [],
            "requires": [p["條件"] for p in case["前置資料"]],
        })
    return {"feature": plan["meta"]["功能碼"], "source": "qa-verify",
            "login": run_ui["_meta"].get("login_codegen"), "cases": cases}


def main(argv):
    if len(argv) != 5:
        print("用法: qa_spec_input.py <plan.yml> <run-ui.yml> <verdict.json> <out.json>", file=sys.stderr)
        return 1
    try:
        import yaml
    except ImportError:
        try:  # 相依可能裝在 plugin venv：改用它重跑；失敗就照原本的缺件處理
            from pathlib import Path
            sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
            from deps_bootstrap import reexec_in_venv
            reexec_in_venv(__file__)
        except Exception:
            pass
        raise

    def load(path, parse):
        with open(path, encoding="utf-8-sig") as f:
            return parse(f.read())

    out = build(load(argv[1], yaml.safe_load), load(argv[2], yaml.safe_load), load(argv[3], json.loads))
    if not out["cases"]:
        print("NO_PASS")
        return 2
    with open(argv[4], "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"WROTE {argv[4]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
