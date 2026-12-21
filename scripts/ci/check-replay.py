"""用本機的 Playwright 專案和 Chrome 測試回放。用法：check-replay.py <含 node_modules 的目錄> <Chrome 執行檔>。"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread

EMIT = Path(__file__).resolve().parents[2] / "plugins/browser/skills/live-drive/scripts/emit_spec.py"


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write("""<button onclick="let r=new XMLHttpRequest();r.open('POST','/save',false);
            r.send();document.body.textContent=r.responseText">儲存</button>""".encode())

    def do_POST(self):
        self.server.posts += 1
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(self.server.message.encode())


def check(project, srv, chrome):
    url = f"http://127.0.0.1:{srv.server_port}"
    (project / "package.json").write_text('{"devDependencies":{"@playwright/test":"*"}}')
    (project / "login").write_text("live-drive-username: fake-account\nlive-drive-password: dummy-password\n")
    (project / "pii").write_text("")
    case = {"id": "T01", "title": "儲存", "requires": [], "codegen":
            f"await page.goto('{url}/');\nawait page.getByRole('button', {{ name: '儲存' }}).click();"}
    for name, extra, messages, response, count, code, status in [
        ("multiple", "projects:[{name:'a'}, {name:'b'}]", ["成功"], "成功", 0, 0, "SKIP_REPLAY"),
        ("deps", "projects:[{dependencies:['setup']}]", ["成功"], "成功", 0, 0, "SKIP_REPLAY"),
        ("setup", "globalSetup:'./setup.js'", ["成功"], "成功", 0, 0, "SKIP_REPLAY"),
        ("url", "use:{baseURL:'https://other.example.test'}", ["成功"], "成功", 0, 0, "SKIP_REPLAY"),
        ("empty", "", [], "失敗", 0, 0, "ACTION_ONLY T01"),
        ("spaces", "", ["   "], "失敗", 0, 0, "ACTION_ONLY T01"),
        ("negative", "projects:[{name:'only', retries:2, repeatEach:2}]", ["成功"], "失敗", 1, 5, "REPLAY T01 failed"),
        ("noisy", "", ["成功"], "成功", 1, 0, "REPLAY T01 passed"),
        ("positive", "", ["成功"], "成功", 1, 0, "REPLAY T01 passed"),
    ]:
        cfg = ("module.exports={testDir:'./tests',retries:2,repeatEach:2,expect:{timeout:1000},"
               "use:{baseURL:process.env.BASE_URL, launchOptions:{executablePath:" + json.dumps(chrome) + "}},"
               + extra + "}")
        if name == "noisy":
            cfg = "console.log('loaded config');" + cfg
        (project / "playwright.config.js").write_text(cfg, encoding="utf-8")
        cases = [dict(case, expect_messages=messages), dict(case, id="T02", expect_messages=[])]
        data = dict(source="live-drive", feature=name, login=None, cases=cases)
        (project / "input.json").write_text(json.dumps(data), encoding="utf-8")
        srv.posts, srv.message = 0, response
        run = subprocess.run([sys.executable, str(EMIT), "input.json", "--pii", "pii", "--project", ".",
                              "--base-url", url, "--fallback-dir", ".", "--secrets", "login", "--prefix",
                              "live-drive", "--replay"], cwd=project, capture_output=True, text=True, timeout=60)
        print(name, run.returncode, srv.posts, run.stdout.splitlines()[:-1], flush=True)
        assert (run.returncode, srv.posts) == (code, count) and status in run.stdout, run.stderr
        assert "ACTION_ONLY T02" in run.stdout and (project / "tests" / f"{name}.qa.spec.ts").is_file()


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1", 0), Fake) as server, tempfile.TemporaryDirectory(dir=sys.argv[1]) as temp:
        root = Path(temp).resolve()
        (root / "node_modules").symlink_to(root.parent / "node_modules", target_is_directory=True)
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            check(root, server, sys.argv[2])
        finally:
            server.shutdown()
