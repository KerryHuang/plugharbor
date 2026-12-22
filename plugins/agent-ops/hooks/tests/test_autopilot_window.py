"""看門狗不得用 DETACHED_PROCESS：沒有主控台的父行程，每開一個子程序 Windows 就彈一個視窗。"""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location("autopilot", Path(__file__).resolve().parents[1] / "autopilot.py")
autopilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(autopilot)


def test_watchdog_gets_hidden_console_on_windows(monkeypatch):
    calls = []
    monkeypatch.setattr(autopilot, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(autopilot.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(autopilot.subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200, raising=False)
    monkeypatch.setattr(autopilot.subprocess, "DETACHED_PROCESS", 0x8, raising=False)
    monkeypatch.setattr(autopilot.subprocess, "Popen", lambda cmd, **kw: calls.append(kw["creationflags"]))
    autopilot.spawn_watchdog(Path("s.json"), "t")
    assert calls == [0x08000000 | 0x200]
