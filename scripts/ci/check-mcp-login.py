"""用假帳密測試 Playwright MCP 代號。用法：check-mcp-login.py <@playwright/mcp/cli.js>。"""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from threading import Thread
from urllib.parse import parse_qs


class Form(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b'<form method="post"><input name="username"><input name="password" type="password">'
                         b'<button>Login</button></form>')

    def do_POST(self):
        values = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        self.server.attempts.append(values == {k: [v] for k, v in self.server.login.items()})
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Rejected" if len(self.server.attempts) == 1 else b"Accepted")


def check(server, root, cli):
    server.login = {k: secrets.token_hex(20) for k in ("username", "password")}
    server.attempts = []
    private = root / "login"
    private.write_text("".join(f"dev-{k}: {v}\n" for k, v in server.login.items()), encoding="utf-8")
    cmd = ["node", str(cli), "--isolated", "--headless", "--secrets", str(private), "--output-dir", str(root)]
    proc = subprocess.Popen(cmd, cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
    seq = 0

    def clean(text):
        assert all(v not in text for v in server.login.values()), "工具請求或回應含原值"

    def rpc(method, params, notify=False):
        nonlocal seq
        seq += 1
        msg = dict(jsonrpc="2.0", method=method, params=params)
        if not notify:
            msg["id"] = seq
        data = json.dumps(msg)
        clean(data)
        proc.stdin.write(data + "\n")
        proc.stdin.flush()
        if notify:
            return
        for line in proc.stdout:
            clean(line)
            reply = json.loads(line)
            if reply.get("id") == seq:
                return reply["result"]
        raise RuntimeError("MCP 未回應")

    def call(name, **kwargs):
        result = rpc("tools/call", dict(name=name, arguments=kwargs))
        assert not result.get("isError"), name
        return "\n".join(item.get("text", "") for item in result["content"])

    try:
        rpc("initialize", dict(protocolVersion="2025-06-18", capabilities={}, clientInfo=dict(name="local-test", version="1")))
        rpc("notifications/initialized", {}, True)
        url = f"http://127.0.0.1:{server.server_port}/"
        for before, outcome in enumerate(("Rejected", "Accepted")):
            call("browser_tabs", action="new", isolatedContext=outcome, url=url)
            unresolved = call("browser_type", target="input[name=username]", text="unknown-username")
            assert "process.env" not in unresolved and len(server.attempts) == before
            call("browser_navigate", url=url)
            for field in server.login:
                code = call("browser_type", target=f"input[name={field}]", text=f"dev-{field}")
                assert f"process.env['dev-{field}']" in code
            call("browser_snapshot")
            call("browser_click", target="button")
            assert outcome in call("browser_snapshot")
            call("browser_tabs", action="close")
        assert server.attempts == [True, True]
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait()
    assert proc.returncode == 0
    for file in root.rglob("*"):
        if file.is_file() and file != private:
            assert all(v.encode() not in file.read_bytes() for v in server.login.values())
    print("代號缺漏未送出，登入失敗與成功各一次，工具參數、回應及輸出檔未含假值")


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1", 0), Form) as server, tempfile.TemporaryDirectory() as tmp:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            check(server, Path(tmp).resolve(), Path(sys.argv[1]).resolve())
        finally:
            server.shutdown()
