"""逐包比對來源與實際交付物。--hosts 額外呼叫三端 CLI，不連線或登入。"""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import subprocess
import sys
import tempfile

import yaml

REPO = Path(__file__).resolve().parents[2]


def run(*args, cwd, data=None):
    home = cwd / "home"
    home.mkdir(exist_ok=True)
    env = dict(PATH=os.environ["PATH"], HOME=str(home), USERPROFILE=str(home),
               CODEX_HOME=str(home / ".codex"), PYTHONDONTWRITEBYTECODE="1",
               LANG="en_US.UTF-8", PYTHONUTF8="1")
    for key in ("SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "PATHEXT", "COMSPEC"):
        if key in os.environ:
            env[key] = os.environ[key]
    result = subprocess.run(args, cwd=cwd, env=env, input=data, capture_output=True,
                            text=True, encoding="utf-8", timeout=60)
    if result.returncode:
        raise AssertionError((args, result.returncode, result.stderr[-700:], result.stdout[-500:]))
    return result.stdout


def scope_checks(root, wd):
    # 插件只輸出候選設定，此處取出真實指令送入各宿主的 JSON。
    project, other = wd / "one", wd / "two"
    project.mkdir()
    other.mkdir()
    sub = project / "sub"
    sub.mkdir()
    nested = project / "nested"
    (nested / ".git").mkdir(parents=True)
    for host in ("claude", "codex", "agy"):
        for scope in ("project", "session", "both"):
            flags = []
            if scope != "session":
                flags.extend(["--project", str(project)])
            if scope != "project":
                flags.extend(["--session", "s1"])
            preview = json.loads(run(sys.executable, "-B", root / "git_guard.py",
                                     "--preview", "--host", host, *flags, cwd=wd))
            if host == "agy":
                (group,) = preview["plugharbor-git"]["PreToolUse"]
                assert group["matcher"] == "run_command"
            else:
                (group,) = preview["hooks"]["PreToolUse"]
            handlers = group["hooks"]
            (handler,) = handlers
            command = shlex.split(handler["command"])

            def check(cmd, blocked, directory=sub, sid="s1"):
                payload = {"cwd": str(directory)}
                if host == "agy":
                    payload.update(conversationId=sid, toolCall={"name": "run_command", "args": {"CommandLine": cmd}})
                else:
                    payload.update(session_id=sid, tool_name="Bash", tool_input={"command": cmd})
                raw = run(*command, cwd=wd, data=json.dumps(payload))
                if not blocked:
                    assert raw == "", (host, cmd, raw)
                else:
                    obj = json.loads(raw)
                    assert (obj["decision"] if host == "agy" else obj["hookSpecificOutput"]["permissionDecision"]) == "deny"

            check("git status", False)
            check("git add file.md", False)
            for cmd in ("git add -A", "git add .", "git reset --hard", "git clean -fd",
                        "git push --force origin main", "git push origin --delete feature",
                        "git push -d origin feature", "git push origin :feature", "git push origin +a:b"):
                check(cmd, True)
            check("git add .", False, other, "s2")
            check("git add .", False, nested, "s2")
            check("git add .", scope != "session", sub, "s2")
            check("git add .", scope != "project", other)
            assert "deny" in run(*command, cwd=wd, data="{invalid")
    # 啟動失敗不算攔截成功。
    script = root / "hooks/guard.py"
    saved = script.with_suffix(".save")
    script.rename(saved)
    try:
        check("git status", True)
    finally:
        saved.rename(script)


def check_package(root, wd, name, host):
    src = REPO / "plugins" / name
    expected = {p.parent.name for p in src.glob("skills/*/SKILL.md")}
    agents = {p.stem for p in src.glob("agents/*.md")}
    if name in ("guardrails", "session-style"):
        expected.add(name)
    assert expected and not any(root.glob("**/hooks.json"))
    assert not (root / "rules").exists()
    for path in root.rglob("*deps.json"):
        for dep in json.loads(path.read_text(encoding="utf-8"))["deps"]:
            assert dep["tier"] != "auto"
    assert set(run(sys.executable, root / "ph.py", "list", cwd=wd).splitlines()) == expected
    declarations = sorted(root.glob("skills/*/deps.json"))
    if declarations:
        scripts = root / "scripts"
        bootstrap = runpy.run_path(str(scripts / "deps_bootstrap.py"))
        assert bootstrap["plugin_root"](declarations[0]) == root
        assert bootstrap["plugin_name"](root) == name
        deps = runpy.run_path(str(scripts / "ensure-deps.py"))
        for declaration in declarations:
            deps["load_items"](root, declaration.parent.name)
    if name == "tickets":
        result = json.loads(run(sys.executable, "-B", root / "scripts/ensure-deps.py", "ticket-ops",
                                "--check", "--json", cwd=wd))
        assert result["exit"] == 0 and [item["name"] for item in result["items"]] == ["PyYAML"]
    manual = set()
    for skill in sorted(expected):
        path = root / "skills" / skill
        source = src / "skills" / skill / "SKILL.md"
        if source.exists() and yaml.safe_load(source.read_text(encoding="utf-8").split("---\n", 2)[1]).get("disable-model-invocation"):
            manual.add(skill)
        if host == "agy" and skill in manual:
            assert not (path / "SKILL.md").exists()
            assert "MANUAL.md" in run(sys.executable, root / "ph.py", "show", skill, cwd=wd)
            body = (path / "MANUAL.md").read_text(encoding="utf-8")
        else:
            body = (path / "SKILL.md").read_text(encoding="utf-8")
        front = yaml.safe_load(body.split("---\n", 2)[1])
        assert front["name"] == skill and "triggers" not in front
        assert "installed_plugins.json" not in body and ".agents/plugharbor/" not in body
        assert str(REPO) not in body
        if source.is_file():
            refs = re.findall(r"[$][{]CLAUDE_(SKILL_DIR|PLUGIN_ROOT)[}]/([\w./-]+\.[a-z0-9]{2,5})\b",
                              source.read_text(encoding="utf-8"))
            for origin, ref in refs:
                file = ((path if origin == "SKILL_DIR" else root) / ref).resolve()
                if host == "agy" and file.name == "SKILL.md" and file.with_name("MANUAL.md").is_file():
                    assert str(file.with_name("MANUAL.md")) in body and str(file) not in body
                    file = file.with_name("MANUAL.md")
                assert root in file.parents and file.is_file(), (skill, file)
        if skill == "ticket-ops":
            assert 'python3 -B "' in body and "ensure-deps.py" in body
        if host == "portable":
            assert set(front) == {"name", "description"}
            out = run(sys.executable, root / "ph.py", "show", skill, cwd=wd)
            assert str(path) in out and len(out) > len(body)
        if host == "codex" and skill in manual:
            policy = yaml.safe_load((path / "agents/openai.yaml").read_text(encoding="utf-8"))["policy"]
            assert policy["allow_implicit_invocation"] is False
    if host == "claude":
        report = json.loads(run("claude", "plugin", "validate", root, "--strict", "--json", cwd=wd))
        found = report["provides"]
        assert report["success"] and not found["hooks"]
        assert set(found["skills"]) == {name + ":" + n for n in expected}, found
        assert set(found["agents"]) == {name + ":" + n for n in agents}, found
    if host == "agy":
        report = json.loads(run("agy", "plugin", "validate", root, "--strict", "--json", cwd=wd))
        found = report["components"]
        assert report["name"] == name and found["hooks"] == found["rules"] == 0
        assert found["skills"] == len(expected - manual) and found["agents"] == len(agents), found
        for agent in agents:
            data = (root / "agents" / (agent + ".md")).read_text(encoding="utf-8")
            options = yaml.safe_load(data.split("---\n", 2)[1])
            if "tools" in options:
                allowed = {"read_file", "write_file", "edit_file", "run_command", "search_web"}
                assert options["tools"] and set(options["tools"]) <= allowed
            if "mcp__" in (src / "agents" / (agent + ".md")).read_text(encoding="utf-8").split("---\n", 2)[1]:
                assert "尚未確認可用" in data
        if name == "guardrails":
            hooks = root / "hooks.json"
            hooks.write_text(run(sys.executable, "-B", root / "git_guard.py", "--preview",
                                 "--host", "agy", "--project", wd, cwd=wd), encoding="utf-8")
            try:
                report = json.loads(run("agy", "plugin", "validate", root, "--strict", "--json", cwd=wd))
                assert report["components"]["hooks"] == 1, report
            finally:
                hooks.unlink()
    if host == "codex":
        (wd / "home/.codex").mkdir()
        run("git", "init", "-q", cwd=wd)
        def prompt():
            return json.dumps(json.loads(run("codex", "debug", "prompt-input", "--disable", "hooks",
                                             "test", cwd=wd)), ensure_ascii=False)
        assert str(root / "skills") not in prompt()
        link = wd / ".agents/skills"
        link.parent.mkdir()
        link.symlink_to(root / "skills", target_is_directory=True)
        try:
            text = prompt()
            visible = set(re.findall(r"- " + re.escape(name) + r":([\w-]+): \(file:", text))
            assert visible == expected - manual, (visible, expected - manual)
        finally:
            link.unlink()
        assert str(root / "skills") not in prompt()
    if host == "portable" and name == "guardrails":
        scope_checks(root, wd)
    if name in {"lifecycle", "discovery", "delivery"}:
        actual = run(sys.executable, "-B", root / "scripts/config.py", "get", "spec.dir", cwd=wd)
        assert actual.strip() == "docs/superpowers/specs"
    if name == "agent-ops":
        project = wd / "blank"
        project.mkdir()
        data = json.loads(run(sys.executable, "-B", root / "skills/project-setup/scripts/detect.py",
                              project, cwd=wd))
        assert data["is_empty"] and not data["suggested_plugins"] and not list(project.iterdir())
    if name == "tickets":
        state = wd / "board"
        script = root / "skills/ticket-ops/scripts/test_handoff.py"
        for step in ("start", "interrupt", "resume"):
            r = json.loads(run(sys.executable, "-B", script, step, state, cwd=wd))
            assert r["step"] == step and r["writes"] == ([] if step == "start" else ["comment", "create", "close"])
    run(sys.executable, root / "ph.py", "verify", cwd=wd)
    run(sys.executable, root / "ph.py", "remove", cwd=wd)
    assert not root.exists() and not root.parent.exists()
    return len(expected), len(agents), len(manual)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--hosts", action="store_true")
    hosts = ["claude", "codex", "agy"] if args.parse_args().hosts else ["portable"]
    catalog = json.loads((REPO / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))["plugins"]
    names = [p["name"] for p in catalog]
    assert names and len(set(names)) == len(names)
    for host in hosts:
        counts = []
        for name in names:
            with tempfile.TemporaryDirectory() as tmp:
                wd = Path(tmp).resolve()
                root = wd / "installed" / name
                run(sys.executable, "-B", REPO / "setup/portable.py", "install", "--root",
                    root.parent, "--host", host, name, cwd=wd)
                counts.append(check_package(root, wd, name, host))
                print(host, name, "OK", flush=True)
        print(host, "packages", len(counts), "skills/agents/manual", *map(sum, zip(*counts)))


if __name__ == "__main__":
    main()
