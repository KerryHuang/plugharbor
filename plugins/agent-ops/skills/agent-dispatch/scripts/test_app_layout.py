"""app_layout.relayout 單元測試：主 pane 要在最左上；兩格不 resize；三格以上（close 後）拉寬。"""
import importlib.util
import unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("app_layout_t", Path(__file__).with_name("app_layout.py"))
al = importlib.util.module_from_spec(spec)
spec.loader.exec_module(al)


def ls(*pairs, name="主題"):
    return {"spaces": [{"tabs": [{"id": "tb1", "name": name,
                                  "terminals": [{"terminal": t, "pane": p} for t, p in pairs]}]}]}


class Relayout(unittest.TestCase):
    def run_relayout(self, listing, after=None, fn=None, **kw):
        """after：第二次起 ls 回傳的內容（模擬 swap 之後 tab 名稱被換掉）。"""
        self.calls = []
        orig_app, listings = al.app, [listing]

        def fake(*args):
            self.calls.append(" ".join(args))
            if args == ("ls",):
                return listings.pop(0) if len(listings) > 1 else listings[0]
            return {}
        if after is not None:
            listings.append(after)
        al.app = fake
        try:
            return (fn or (lambda: al.relayout("pm", **kw)))()
        finally:
            al.app = orig_app

    def test_two_panes_main_first_does_nothing(self):
        r = self.run_relayout(ls(("t1", "pm"), ("t2", "p2")))
        self.assertEqual(r, {"swapped": False, "widened": False, "panes": 2})
        self.assertEqual(self.calls[0], "ls")
        self.assertFalse([c for c in self.calls if "swap" in c or "resize" in c])

    def test_two_panes_main_second_swaps_without_resize(self):
        r = self.run_relayout(ls(("t2", "p2"), ("t1", "pm")))
        self.assertEqual((r["swapped"], r["widened"]), (True, False))
        self.assertIn("do pane.swap --pane pm --target p2", self.calls)
        self.assertFalse([c for c in self.calls if "resize" in c])

    def test_three_panes_widens(self):
        r = self.run_relayout(ls(("t2", "p2"), ("t1", "pm"), ("t3", "p3")))
        self.assertEqual((r["swapped"], r["widened"], r["panes"]), (True, True, 3))
        self.assertIn("do pane.resize --pane pm --direction right --px 320", self.calls)

    def test_no_widen_flag(self):
        r = self.run_relayout(ls(("t1", "pm"), ("t2", "p2"), ("t3", "p3")), widen=False)
        self.assertEqual((r["swapped"], r["widened"]), (False, False))

    def test_alone_does_nothing(self):
        r = self.run_relayout(ls(("t1", "pm")))
        self.assertEqual((r["swapped"], r["widened"], r["panes"]), (False, False, 1))
        self.assertFalse([c for c in self.calls if "swap" in c or "resize" in c])

    def test_gone_terminal_excluded_after_timeout(self):
        orig = al.time.time
        t = [0.0]
        al.time.time = lambda: (t.__setitem__(0, t[0] + 2) or t[0])
        orig_sleep = al.time.sleep
        al.time.sleep = lambda s: None
        try:
            r = self.run_relayout(ls(("t1", "pm"), ("t9", "p9")), gone="t9")
        finally:
            al.time.time, al.time.sleep = orig, orig_sleep
        self.assertEqual(r["panes"], 1)

    def test_relayout_titles_main_with_star(self):
        self.run_relayout(ls(("t1", "pm"), ("t2", "p2")))
        self.assertIn("do pane.rename --pane pm --name ★ 主題", self.calls)
        self.assertFalse([c for c in self.calls if "pane.rename --pane p2" in c])

    def test_relayout_restores_tab_name_after_swap(self):
        self.run_relayout(ls(("t2", "p2"), ("t1", "pm"), name="主題"), after=ls(("t1", "pm"), ("t2", "p2"), name="w-名稱"))
        self.assertIn("do tab.rename --id tb1 --name 主題", self.calls)

    def test_relayout_leaves_tab_name_when_unchanged(self):
        self.run_relayout(ls(("t1", "pm"), ("t2", "p2")))
        self.assertFalse([c for c in self.calls if "tab.rename" in c])

    def test_name_panes_main_and_worker(self):
        r = self.run_relayout(ls(("t1", "pm"), ("t2", "p2")), fn=lambda: al.name_panes("pm", "p2", "dev-db-220-2b"))
        self.assertEqual(r, {"main": "★ 主題", "worker": "↳ 主題 › dev-db-220-2b"})
        self.assertIn("do pane.rename --pane p2 --name ↳ 主題 › dev-db-220-2b", self.calls)

    def test_name_panes_without_worker(self):
        r = self.run_relayout(ls(("t1", "pm")), fn=lambda: al.name_panes("pm"))
        self.assertEqual(r["worker"], None)

    def test_name_falls_back_to_terminal_when_tab_unnamed(self):
        r = self.run_relayout(ls(("t1", "pm"), name=""), fn=lambda: al.name_panes("pm"))
        self.assertEqual(r["main"], "★ t1")

    def run_own_tab(self, status, label="w1", listing=None):
        """status：依序回傳的 status（最後一個重複用）；keep 是非同步的，新分頁晚一點才建好並搶走焦點。"""
        self.calls = []
        orig, statuses = al.app, list(status)

        def fake(*args):
            self.calls.append(" ".join(args))
            if args == ("status",):
                return statuses.pop(0) if len(statuses) > 1 else statuses[0]
            if args == ("ls",):
                return listing or ls(("t9", "p9"))
            return {"pane": "p9", "tab": "tb9"} if args[:2] == ("do", "terminal.keep") else {}
        al.app = fake
        try:
            with mock.patch.object(al.time, "sleep"):
                return al.own_tab("t9", label)
        finally:
            al.app = orig

    def test_own_tab_waits_for_new_tab_before_restoring_focus(self):
        r = self.run_own_tab([{"focused_pane": "pu"}, {"focused_pane": "pu"}, {"focused_pane": "p9"}])
        self.assertEqual(r, {"pane": "p9", "visible": True, "tab": "tb9"})
        self.assertEqual(self.calls, ["status", "do terminal.keep --terminal t9", "status", "status",
                                      "do tab.rename --id tb9 --name w1", "do pane.focus --pane pu"])

    def test_own_tab_user_moved_focus_but_tab_exists(self):
        r = self.run_own_tab([{"focused_pane": "pu"}], listing=ls(("t9", "p9")))
        self.assertTrue(r["visible"])
        self.assertEqual(self.calls[-1], "do pane.focus --pane pu")

    def test_own_tab_never_created_is_an_error(self):
        with self.assertRaises(al.LayoutError):
            self.run_own_tab([{"focused_pane": "pu"}], listing=ls(("t1", "pu")))
        self.assertEqual(self.calls[-1], "do pane.focus --pane pu")

    def test_own_tab_without_focused_pane_skips_restore(self):
        self.run_own_tab([{}])
        self.assertFalse([c for c in self.calls if "pane.focus" in c])

    def test_main_missing_raises(self):
        with self.assertRaises(al.LayoutError):
            self.run_relayout(ls(("t2", "p2")))


class RemoteApp(unittest.TestCase):
    """HERDR_APP_ON：遠端 PATH 沒有 herdr-app 時改用 ~/.local/bin 的完整路徑，參數原樣帶過去。"""

    def test_cli_not_on_remote_path_uses_home_local_bin(self):
        calls = []

        def fake(argv, **kw):
            calls.append(argv)
            if "sh" in argv:
                return mock.Mock(returncode=0, stdout='{"ok":true}', stderr="")
            return mock.Mock(returncode=1, stdout="", stderr="cannot start herdr-app: No such file or directory")
        with mock.patch.dict(al.os.environ, {"HERDR_APP_ON": "mac"}), mock.patch.object(al.subprocess, "run", side_effect=fake):
            self.assertEqual(al.app("do", "tab.rename", "--name", "主題 a b"), {"ok": True})
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][:5], ["hc", "exec", "--on", "mac", "--"])
        self.assertEqual(calls[1][-4:], ["do", "tab.rename", "--name", "主題 a b"])

    def test_other_failure_is_not_retried(self):
        with mock.patch.dict(al.os.environ, {"HERDR_APP_ON": "mac"}), mock.patch.object(
                al.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="", stderr="boom")) as r:
            with self.assertRaises(al.LayoutError):
                al.app("ls")
        self.assertEqual(r.call_count, 1)


if __name__ == "__main__":
    unittest.main()
