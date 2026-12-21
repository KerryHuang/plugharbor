#!/usr/bin/env python3
"""把驗收通過的 Playwright codegen 收成 spec：清秘密、網址改相對、補訊息斷言。

emit_spec.py <spec-input.json> --secrets <檔> --prefix <名> --base-url <url>
             --project <專案根> --fallback-dir <目錄> --pii <個資清單> [--pass ID,ID] [--force] [--replay]
exit 0 寫出（最後一行 `WROTE <路徑>`）、1 輸入錯或秘密外洩（不落檔）、
3 目標檔已存在且內容不同（印 unified diff，不落檔）、
4 產出含個資清單的值（只印 `PII <case id> 第 N 行`，不印值、不落檔），
5 已產檔，回放失敗或無法核對（不重試）。預設不執行測試。
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile
from urllib.parse import unquote, unquote_plus, urlsplit

SOURCES = ("qa-verify", "live-drive")
NOISE = ("browser.close(", ".screenshot(", "page.evaluate(")
CONFIGS = tuple(f"playwright.config.{ext}" for ext in ("ts", "js", "mjs", "cjs"))
IMPORT = "import { test, expect } from '@playwright/test';"
# 註解與三種引號的字串字面值；註解要先認，裡面的引號才不會被當成字串開頭
TOKEN = re.compile(
    r"""(?P<comment>//[^\n]*|/\*.*?\*/)|(?P<str>'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`)""",
    re.S)
ESCAPE = re.compile(r"\\(?:u\{([0-9a-fA-F]+)\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})|(\r\n|.))", re.S)
SIMPLE = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0", "\n": "", "\r\n": ""}
# 緊接在字串字面值前面的輸入類方法呼叫（認方法自己的引數，不認 locator 的字面值）
TYPING = re.compile(r"\.\s*(press|type|pressSequentially|insertText|fill)\s*\(\s*\Z")
MODIFIERS = ("Shift", "Control", "Meta", "Alt", "ControlOrMeta")
# press 允許清單：裸修飾鍵；非可印鍵（可帶修飾鍵）；帶 Shift 以外修飾鍵的快捷鍵
ALLOWED_KEY = re.compile(
    r"(?:(?:{m})\+)*(?:{m}|Enter|Tab|Escape|Backspace|Delete|Arrow(?:Up|Down|Left|Right)|Home|End|PageUp|PageDown"
    r"|F(?:[1-9]|1\d|2[0-4]))"
    r"|(?:Shift\+)*(?:Control|Meta|Alt|ControlOrMeta)\+(?:(?:{m})\+)*(?:[^+]+|\+)".format(m="|".join(MODIFIERS)))
ARROW_BODY = re.compile(r"=>\s*\{")
AWAIT = re.compile(r"\bawait\b\s*")
CRED_LINE = re.compile(r"\s*(?:-\s+)?([^\s:]+)-(username|password)\s*:\s*(.*?)\s*")


class PiiError(Exception):
    """產出含個資清單的值。訊息只帶位置，不帶值。"""


class LeakError(Exception):
    """產出含秘密值或環境主機名稱。訊息不得帶秘密值。"""


def _read(path: str) -> str:
    with open(path, encoding="utf-8-sig") as f:
        return f.read()


def _unescape(text: str) -> str:
    def one(m):
        code = m.group(1) or m.group(2) or m.group(3)
        return chr(int(code, 16)) if code else SIMPLE.get(m.group(4), m.group(4))
    # 把 \uD83D\uDE00 這類代理對併回一個字
    return ESCAPE.sub(one, text).encode("utf-16", "surrogatepass").decode("utf-16", "surrogatepass")


def _cred_lines(path: str):
    for line in _read(path).splitlines():
        m = CRED_LINE.fullmatch(line)
        if m:
            yield m.groups()


def load_creds(path: str, prefix: str) -> dict[str, str]:
    found = {}
    for name, kind, value in _cred_lines(path):
        if name != prefix:
            continue
        if kind.upper() in found:
            raise ValueError(f"{prefix}-{kind} 重複")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        found[kind.upper()] = value
    missing = [f"{prefix}-{k}" for k in ("username", "password") if not found.get(k.upper())]
    if missing:
        raise ValueError(f"{path} 缺 {'、'.join(missing)}")
    return found


def secret_values(path: str) -> set[str]:
    values = set()
    for _, _, value in _cred_lines(path):
        if not value:
            continue
        values.add(value)
        if len(value) > 2 and value[0] == value[-1] and value[0] in "'\"`":
            values.add(value[1:-1])
    return values


def env_name(prefix: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "_", prefix).upper()


def scrub(code: str, creds: dict[str, str], env: str, base_url: str) -> str:
    parts = urlsplit(base_url)
    # 只截 origin：路徑要留著，new URL('/x', baseURL) 會丟掉 baseURL 的路徑
    origin = f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}"

    def one(m):
        literal = m.group("str")
        if literal is None:
            return m.group(0)
        quote, body = literal[0], literal[1:-1]
        value = _unescape(body)
        for key, secret in creds.items():
            if value == secret:
                return f"process.env.{env}_{key}"
        if parts.netloc and body.startswith(origin):
            rest = body[len(origin):]
            if not rest or rest[0] in "/?#":  # 前綴相同的別台主機不算
                return f"{quote}{rest or '/'}{quote}"
        return literal

    kept = "\n".join(line for line in code.split("\n") if not any(n in line for n in NOISE))
    return TOKEN.sub(one, kept)


def _has_secret(text: str, secrets: set[str]) -> bool:
    """原文、逐層解開 JS 跳脫、網址解碼後，任一種寫法含秘密值就算。"""
    while True:
        if any(s in form for form in (text, unquote(text), unquote_plus(text)) for s in secrets):
            return True
        decoded = _unescape(text)
        if decoded == text:
            return False
        text = decoded


MAX_CANDIDATES = 64  # 每欄候選字串上限；超過就拒絕（fail-closed）


def _locator_key(text: str, masked: str, call_start: int) -> str:
    """方法呼叫前、同一個陳述式裡的 locator 表達式（空白正規化）。

    陳述式起點取 `;`、函式本體的 `=> {`、`await` 三者最後出現的位置（缺分號也切得開）。
    片段（陳述式起點到呼叫起點）括號不平衡，表示起點在括號內（如 `(await x).type`、`Promise.all([x.type`），判讀不到。
    沒有 locator（page.keyboard）或判讀不到，一律回 "?"，呼叫端當成每一欄。
    """
    start = masked.rfind(";", 0, call_start) + 1
    for mark in ARROW_BODY.finditer(masked, start, call_start):
        start = mark.end()
    for mark in AWAIT.finditer(masked, start, call_start):
        start = mark.end()
    piece = masked[start:call_start]
    if sum(piece.count(c) for c in ")]}") != sum(piece.count(c) for c in "([{"):
        return "?"
    expr = " ".join(text[start:call_start].split()).rstrip("?!")  # `keyboard?.type`、`keyboard!.type`
    return "?" if not expr or expr.endswith(".keyboard") else expr


def _assert_typing_clean(text: str, secrets: set[str]) -> None:
    """逐鍵、分段輸入：press 只放行不會打出字的鍵；其餘輸入方法的值接起來比對。"""
    # 全域三組累積器（不分欄）：typed／edited 不看 fill（別欄的 fill 夾在中間也不能打斷），refilled 在 fill 後重算。
    # fields 依 locator 分開、fill 重設該欄，只當額外一層：同一欄的不同寫法會被當成兩欄，全域累積才是底線。
    # 每欄存候選字串集合：判讀不到 locator（"?"）的輸入可能落在任何欄，Backspace 可能刪也可能沒刪，兩種都留。
    typed, edited, refilled, fields, end, unknown = [], [], [], {}, 0, {""}
    masked = TOKEN.sub(lambda m: " " * len(m.group(0)), text)  # 字串與註解裡的 `;` 不算陳述式結尾

    def apply(cands: set[str], fn) -> set[str]:
        out = fn(cands)
        if len(out) > MAX_CANDIDATES:
            raise LeakError("分段輸入的可能組合太多，無法確認不含帳密，不落檔；請改用 fill／browser_type 一次輸入")
        return out

    for m in TOKEN.finditer(text):
        call = m.group("str") and TYPING.search(text[end:m.start()])
        call_start, end = end + (call.start() if call else 0), m.end()
        if not call:
            continue
        value = _unescape(m.group("str")[1:-1])
        method = call.group(1)
        key = _locator_key(text, masked, call_start)
        if method == "fill":  # fill 整欄取代：之後的補字接在它後面
            refilled = list(value)
            if key == "?":  # 不知道是哪一欄：可能是任何一欄，每欄都多一個候選（原內容可能被取代、也可能沒有）
                unknown = apply(unknown, lambda c: c | {value})
                for k in fields:
                    fields[k] = apply(fields[k], lambda c: c | {value})
            else:
                fields[key] = {value}
            continue
        if method == "press" and not ALLOWED_KEY.fullmatch(value):
            raise LeakError("逐鍵輸入可印字元，無法確認不含帳密，不落檔；請改用 fill／browser_type 一次輸入")
        if method == "press" and value != "Backspace":
            continue
        if key != "?":
            fields.setdefault(key, set(unknown))  # 新欄第一次出現：帶入先前判讀不到的輸入
        targets = [*fields] if key == "?" else [key]
        if method == "press":  # Backspace
            del edited[-1:]
            del refilled[-1:]
            if key == "?":
                unknown = apply(unknown, lambda c: c | {x[:-1] for x in c})
                for k in targets:
                    fields[k] = apply(fields[k], lambda c: c | {x[:-1] for x in c})
            else:
                fields[key] = {x[:-1] for x in fields[key]}
        else:
            typed += value
            edited += value
            refilled += value
            if key == "?":
                unknown = {x + value for x in unknown}
            for k in targets:
                fields[k] = {x + value for x in fields[k]}
    candidates = [typed, edited, refilled, *unknown, *(c for cands in fields.values() for c in cands)]
    if any(_has_secret("".join(c), secrets) for c in candidates):
        raise LeakError("分段輸入的值接起來含帳密值，不落檔；請改用 fill／browser_type 一次輸入")


def assert_clean(text: str, secrets: set[str], base_url: str) -> None:
    """查整份輸出：主機名稱，以及拆開輸入的帳密（字面值串接、逐鍵與分段輸入）。

    原文比對不在這裡做（樣板常數會誤擋），見 assert_inputs_clean。
    """
    host = urlsplit(base_url).hostname
    if not host:
        raise ValueError("--base-url 要是含 scheme 的完整網址")
    literals = (m.group("str") for m in TOKEN.finditer(text.replace(IMPORT, "")) if m.group("str"))
    # 串原始內容：_has_secret 會先比原文、再逐層解跳脫，兩種寫法都涵蓋
    if _has_secret("".join(v[1:-1] for v in literals), secrets):
        raise LeakError("字串字面值串接後含帳密值，不落檔（逐鍵輸入的帳密，或帳密值太短而湊出來；後者請改用較長的測試帳號）")
    _assert_typing_clean(text, secrets)
    if host.lower() in _unescape(text).lower():
        raise LeakError("產出仍含 --base-url 的主機名稱（網址沒清乾淨），不落檔")


def assert_inputs_clean(inp: dict, pass_ids: set[str] | None, env: str, secrets: set[str]) -> None:
    """逐一比對會進產出的輸入片段（login、codegen 須已 scrub）。訊息只指出欄位位置。"""
    inserted = (f"process.env.{env}_USERNAME", f"process.env.{env}_PASSWORD")

    def check(where: str, text: str, is_code: bool = False) -> None:
        for placeholder in inserted:
            text = text.replace(placeholder, " ")
        if not (_has_secret(text, secrets) or _has_secret(_one_line(text), secrets)):
            return
        # 只撞在字串與註解以外的程式碼上（如帳號 page 撞 page.）不是外洩，但一樣不能寫
        if is_code and _has_secret(TOKEN.sub(" ", text), secrets) and not any(
                _has_secret(m.group("str"), secrets) for m in TOKEN.finditer(text) if m.group("str")):
            raise LeakError(f"{where}：帳密值與程式碼字詞重疊，請改用較長的測試帳號")
        raise LeakError(f"{where}：含登入設定檔內的帳號或密碼，不落檔")

    check("feature", inp["feature"])
    check("login", inp["login"] or "", is_code=True)
    for i, case in enumerate(inp["cases"]):
        if pass_ids is not None and case["id"] not in pass_ids:
            continue
        check(f"cases[{i}].codegen", case["codegen"] or "", is_code=True)
        for key in ("id", "title"):
            check(f"cases[{i}].{key}", case[key])
        for key in ("expect_messages", "requires"):
            for value in case[key]:
                check(f"cases[{i}].{key}", value)
        # 檔頭註解行由多個欄位拼成，要比對拼好的樣子
        check(f"cases[{i}] 檔頭行",
              _one_line(case["id"]) + "：" + "、".join(_one_line(r) for r in case["requires"]))


def detect_project(root: str) -> dict | None:
    root = os.path.abspath(root)
    config = next((p for p in (os.path.join(root, n) for n in CONFIGS) if os.path.isfile(p)), None)
    package = os.path.join(root, "package.json")
    if not config or not os.path.isfile(package):
        return None
    pkg = json.loads(_read(package))
    if not any("@playwright/test" in pkg.get(k, {}) for k in ("dependencies", "devDependencies")):
        return None
    source = TOKEN.sub(lambda m: m.group("str") or "", _read(config))  # 拿掉註解
    test_dir = re.search(r"""\btestDir\s*:\s*(['"`])(.+?)\1""", source)
    return {"config": config,
            "test_dir": os.path.normpath(os.path.join(root, test_dir.group(2) if test_dir else ".")),
            "has_base_url": bool(re.search(r"\bbaseURL\b", source))}


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _js(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _strings(case: dict, key: str) -> list[str]:
    value = case[key]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError(f"{case['id']}.{key} 必須是字串陣列")
    return value


def _body(code: str) -> list[str]:
    return [f"  {line.strip()}" for line in code.split("\n") if line.strip()]


def _messages(case: dict) -> list[str]:
    return [m for m in _strings(case, "expect_messages") if m.strip()]


def _replay(args, project, path, checked, creds, env):
    """僅在可信任專案回放。檢查與執行共用同一次 config 載入，避免預檢後又選到別的 project。"""
    cli = os.path.abspath(os.path.join(args.project, "node_modules", "@playwright", "test", "cli.js"))
    if not project or not os.path.isfile(cli) or not checked:
        print("SKIP_REPLAY 缺少本機 Playwright 專案或可驗結果的案例")
        return 0
    # 不繼承 reporter、擷取檔案與額外測試。結果只取 ID 及狀態，原始輸出可能含秘密。
    try:
        with tempfile.TemporaryDirectory() as tmp:
            config = os.path.join(tmp, "replay.config.ts")
            marker = os.path.join(tmp, "selected")
            report = os.path.join(tmp, "status.json")
            reporter = os.path.join(tmp, "reporter.cjs")
            _write(reporter, """
const fs = require('node:fs');
module.exports = class {
  onBegin(config, suite) { this.suite = suite; }
  onEnd(run) {
    const tests = this.suite.allTests().map(t => [t.title, t.results.map(r => r.status)]);
    fs.writeFileSync(__dirname + '/status.json', JSON.stringify({status: run.status, tests}));
  }
};
""")
            _write(config, f"""
import original from {_js(project['config'])};
import {{ writeFileSync }} from 'node:fs';
const projects = original.projects === undefined ? [{{}}] : original.projects;
if (!Array.isArray(projects) || projects.length !== 1 || original.globalSetup ||
    original.globalTeardown || original.webServer) throw Error('unsupported setup');
const p = projects[0];
const use = {{...original.use, ...p.use}};
if (p.dependencies?.length || p.teardown ||
    ('baseURL' in use && use.baseURL !== process.env.BASE_URL)) throw Error('unsafe project');
export default {{
  testDir: {_js(os.path.dirname(path))}, testMatch: new RegExp({_js('^' + re.escape(path) + '$')}),
  expect: p.expect ?? original.expect, timeout: p.timeout ?? original.timeout,
  use: {{...use, baseURL: process.env.BASE_URL, trace: 'off', video: 'off', screenshot: 'off'}},
  workers: 1, retries: 0, repeatEach: 1, outputDir: {_js(os.path.join(tmp, 'results'))},
}};
writeFileSync({_js(marker)}, '1');
""")
            child = os.environ.copy()
            child.update({f"{env}_{k}": v for k, v in creds.items()}, BASE_URL=args.base_url)
            run = subprocess.run(["node", cli, "test", "--config", config, "--no-deps", "--reporter", reporter],
                                 cwd=args.project, env=child, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if not os.path.isfile(marker):
                print("SKIP_REPLAY 無法確認單一 project、啟停設定或 baseURL")
                return 0
            summary = json.loads(_read(report))
            results = {}
            for title, statuses in summary["tests"]:
                status, = statuses
                if title in results:
                    raise ValueError
                results[title] = status
            if {k for k, v in results.items() if v != "skipped"} != set(checked):
                raise ValueError
            for title, cid in checked.items():
                print("REPLAY", cid, results[title])
            return 5 if run.returncode or summary["status"] != "passed" or any(results[t] != "passed" for t in checked) else 0
    except (OSError, ValueError, TypeError, KeyError):
        print("REPLAY_UNKNOWN 無法核對回放結果，可能已寫入，禁止自動重跑")
        return 5


def render(inp: dict, pass_ids: set[str] | None, env: str, has_base_url: bool) -> str:
    cases = inp["cases"]
    if pass_ids is not None:
        unknown = pass_ids - {c["id"] for c in cases}
        if unknown:
            raise ValueError(f"--pass 指定了不存在的案例：{', '.join(sorted(unknown))}")
        cases = [c for c in cases if c["id"] in pass_ids]
    if not cases:
        raise ValueError("沒有可收的案例，不寫空 spec")

    if len({c["id"] for c in cases}) != len(cases):
        raise ValueError("案例 id 重複，不能確認回放次數")

    out = [f"// 由 {inp['source']} 產生，重跑前先備妥下列前置資料（不在本檔建立）"]
    for c in cases:
        requires = "、".join(_one_line(r) for r in _strings(c, "requires"))
        out.append(f"//   {_one_line(c['id'])}：{requires or '（無）'}")
    out += [f"// 帳密讀環境變數 {env}_USERNAME、{env}_PASSWORD",
            "// 只在已授權環境用 emit_spec.py --replay 限次回放。test.skip 僅驗操作，缺少結果斷言。",
            IMPORT]
    if not has_base_url:
        out += ["", "test.use({ baseURL: process.env.BASE_URL });"]
    login = _body(inp["login"] or "")
    if login:
        out += ["", "test.beforeEach(async ({ page }) => {", *login, "});"]
    for c in cases:
        steps = _body(c["codegen"] or "")
        if not steps:
            raise ValueError(f"{c['id']} 沒有可用的 codegen，空的 test 會假綠燈")
        messages = _messages(c)
        test = "test" if messages else "test.skip"
        steps += [f"  await expect(page.getByText({_js(m)}, {{ exact: true }})).toBeVisible();"
                  for m in messages]
        out += ["", f"{test}({_js(c['id'] + ' ' + c['title'])}, async ({{ page }}) => {{", *steps, "});"]
    return "\n".join(out) + "\n"


def assert_no_pii(text: str, pii_path: str, case_ids: list[str]) -> None:
    """清單逐行比對整份產出（含檔頭註解）；命中只報案例與清單行號。"""
    if not os.path.isfile(pii_path):
        raise ValueError("個資清單不存在，無法檢查")
    lines = text.split("\n")
    owner, owned = "（檔頭或登入）", {}
    for cid in case_ids:  # 檔頭 `//   <id>：…` 與 test("<id> …") 區塊都算該案例
        for i, line in enumerate(lines):
            if line.startswith(f"//   {_one_line(cid)}：") or re.match(r"test(?:\.skip)?" + re.escape("(" + _js(cid)[:-1]) + r"[ ,]", line):
                owned.setdefault(cid, []).append(i)
    blocks = {}
    for cid, starts in owned.items():
        for i in starts:
            j = i
            if lines[i].startswith("test"):
                while j < len(lines) and lines[j] != "});":
                    j += 1
            blocks.setdefault(cid, []).append("\n".join(lines[i:j + 1]))
    for n, line in enumerate(_read(pii_path).split("\n"), 1):
        value = line.strip()
        if len(value) < 2:
            continue
        if _has_secret(text, {value}):
            where = next((cid for cid, bs in blocks.items() if _has_secret("\n".join(bs), {value})), owner)
            raise PiiError(f"PII {where} 第 {n} 行")


def _write(path: str, text: str) -> None:
    """先寫暫存檔再換名；任何失敗都不留半成品。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "x", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _emit(args) -> int:
    inp = json.loads(_read(args.spec_input))
    feature = inp["feature"]
    if not re.fullmatch(r"[^./\\\x00-\x1f][^/\\\x00-\x1f]*", feature):
        raise ValueError("feature 要能直接當檔名（不含路徑分隔符、不以 . 開頭）")
    if inp["source"] not in SOURCES:
        raise ValueError(f"source 只能是 {'、'.join(SOURCES)}")

    creds = load_creds(args.secrets, args.prefix)
    secrets = secret_values(args.secrets)
    env = env_name(args.prefix)
    clean = lambda code: scrub(code or "", creds, env, args.base_url)
    login = inp["login"] or ""
    for kind in ("username", "password"):
        alias = f"{args.prefix}-{kind}"
        # MCP 解析成功會產生 process.env['代號']。裸字串表示代號被當成一般文字填入。
        for quote in ("'", '"'):
            key = quote + alias + quote
            login = login.replace(f"process.env[{key}]", f"process.env.{env}_{kind.upper()}")
            if key in login:
                raise ValueError("登入代號未解析，請確認 Playwright MCP 的 --secrets")
    if re.search(r"process\.env\s*\[", login):
        raise ValueError("登入代號與目標環境不符")
    inp["login"] = clean(login)
    for case in inp["cases"]:
        case["codegen"] = clean(case["codegen"])

    pass_ids = None
    if args.pass_ids is not None:
        pass_ids = {i.strip() for i in args.pass_ids.split(",") if i.strip()}
    project = detect_project(args.project)
    text = render(inp, pass_ids, env, bool(project and project["has_base_url"]))
    assert_inputs_clean(inp, pass_ids, env, secrets)
    assert_clean(text, secrets, args.base_url)
    case_ids = [c["id"] for c in inp["cases"] if pass_ids is None or c["id"] in pass_ids]
    assert_no_pii(text, args.pii, case_ids)
    name = f"{feature}.qa.spec.ts"
    assert_clean(feature, secrets, args.base_url)  # 檔名也不能帶主機名稱
    path = os.path.abspath(os.path.join(project["test_dir"] if project else args.fallback_dir, name))

    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as f:
            old = f.read()
        if old != text and not args.force:
            try:
                assert_no_pii(old, args.pii, case_ids)
            except PiiError:  # 舊檔可能是手寫的、含個資，不能照印 diff
                print("舊檔含個資，不顯示 diff")
                print(f"目標檔已存在且內容不同，未寫入（確認要覆寫再加 --force）：{path}", file=sys.stderr)
                return 3
            for line in difflib.unified_diff(old.splitlines(), text.splitlines(), path, "新產出", lineterm=""):
                # 舊檔可能是手寫的、含秘密，不能照印
                print(f"{line[:1]}（本行含秘密值，不顯示）" if _has_secret(line, secrets) else line)
            print(f"目標檔已存在且內容不同，未寫入（確認要覆寫再加 --force）：{path}", file=sys.stderr)
            return 3
    _write(path, text)
    if not project:
        print("NO_PLAYWRIGHT")
    checked = {}
    for case in inp["cases"]:
        if case["id"] in case_ids:
            if _messages(case):
                checked[case["id"] + " " + case["title"]] = case["id"]
            else:
                print("ACTION_ONLY", case["id"])
    code = _replay(args, project, path, checked, creds, env) if args.replay else 0
    print(f"WROTE {path}")
    return code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="把驗收通過的 Playwright codegen 收成 spec")
    ap.add_argument("spec_input")
    ap.add_argument("--secrets", required=True)
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--project", required=True)
    ap.add_argument("--fallback-dir", required=True)
    ap.add_argument("--pii", required=True)
    ap.add_argument("--pass", dest="pass_ids")
    ap.add_argument("--replay", action="store_true", help="只在已授權的可信專案限次回放")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    try:
        return _emit(args)
    except PiiError as e:
        print(e)
        print("未寫入：產出含個資清單的值（位置如上，不顯示值）", file=sys.stderr)
        return 4
    except KeyError as e:
        print(f"輸入缺欄位：{e}", file=sys.stderr)
    except (LeakError, ValueError, TypeError, AttributeError, OSError) as e:
        print(f"未寫入：{e}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # Windows 主控台預設不是 UTF-8
    sys.exit(main())
