#!/usr/bin/env python3
import unittest

from check_feature_tickets import problems, tickets


class FeatureTickets(unittest.TestCase):
    def test_only_trailing_numbers_of_items_and_headings(self):
        text = "## 節 #8\n- [x] 甲（PR #120） #9\n- [ ] 📋 乙 #10\r\n- [x] 丙 #11（PR #12）\n內文 #13\n"
        self.assertEqual(tickets(text), [8, 9, 10])

    def test_ok(self):
        self.assertEqual(problems([8, 9], {8: False, 9: False}), [])

    def test_missing_pr_and_duplicate(self):
        out = "\n".join(problems([1, 2, 3, 3], {2: True, 3: False}))
        for needle in ("#1 不存在", "#2 是 PR", "#3 在清單出現 2 次"):
            self.assertIn(needle, out)

    def test_empty_input_fails(self):
        self.assertTrue(problems([], {1: False}))
        self.assertTrue(problems([1], {}))


if __name__ == "__main__":
    unittest.main()
