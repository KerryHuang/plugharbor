"""自動駕駛查 pane worker 狀態時的後端：主 session 在 Orca 時，worker 開在 Herdr.app，要指定 hc。"""
import importlib.util
import os
import subprocess
from pathlib import Path
from unittest import mock

import pytest

HOOK = Path(__file__).resolve().parents[1] / "autopilot.py"
TERMINAL_VARS = ("ORCA_TERMINAL_HANDLE", "HC_TERMINAL_ID", "HERDR_PANE_ID", "HERDR_ENV", "MUX_BACKEND")


def load():
    spec = importlib.util.spec_from_file_location("autopilot_under_test", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("extra,expected", [
    ({"ORCA_TERMINAL_HANDLE": "term_w"}, "hc"),
    ({"ORCA_TERMINAL_HANDLE": "term_w", "HC_TERMINAL_ID": "t1"}, None),
    ({"ORCA_TERMINAL_HANDLE": "term_w", "MUX_BACKEND": "none"}, "none"),
    ({"HC_TERMINAL_ID": "t1"}, None),
])
def test_backend_passed_to_mux(extra, expected):
    seen = []

    def run(cmd, **kwargs):
        env = kwargs.get("env") or os.environ
        seen.append(env.get("MUX_BACKEND"))
        return subprocess.CompletedProcess(cmd, 0, '{"status":"working"}', "")

    env = {k: v for k, v in os.environ.items() if k not in TERMINAL_VARS}
    with mock.patch.dict(os.environ, {**env, **extra}, clear=True):
        mod = load()
        with mock.patch.object(mod.subprocess, "run", run):
            assert mod.pane_running(["t9"]) == ("t9", [])
    assert seen == [expected]
