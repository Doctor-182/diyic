# -*- coding: utf-8 -*-
"""server 安全回归：/shot/ 目录约束（_safe_child）禁路径穿越。"""
import os
import sys
import tempfile

os.environ["VRDUB_HOME"] = tempfile.mkdtemp(prefix="vrdub_char_srv_")
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest
from vrdub import server


class TestSafeChild(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="vrdub_shot_base_")

    def test_accepts_normal(self):
        fp = server._safe_child(self.base, "hud_shot.png")
        self.assertIsNotNone(fp)
        self.assertTrue(os.path.abspath(fp).startswith(os.path.abspath(self.base) + os.sep))

    def test_accepts_subdir(self):
        self.assertIsNotNone(server._safe_child(self.base, "sub/a.png"))

    def test_rejects_parent_traversal(self):
        self.assertIsNone(server._safe_child(self.base, "../secret.txt"))
        self.assertIsNone(server._safe_child(self.base, "../../windows/win.ini"))

    def test_absolute_is_contained(self):
        # 绝对路径会被重根到 base 下（lstrip('/')），不得逃出 base。
        fp = server._safe_child(self.base, "/etc/passwd")
        if fp is not None:
            self.assertTrue(os.path.abspath(fp).startswith(os.path.abspath(self.base) + os.sep))

    def test_rejects_backslash_traversal(self):
        self.assertIsNone(server._safe_child(self.base, "..\\..\\secret.txt"))


class TestHostOriginGuard(unittest.TestCase):
    def test_host_allowed(self):
        self.assertTrue(server._host_allowed("127.0.0.1:8899"))
        self.assertTrue(server._host_allowed("localhost:8899"))
        self.assertTrue(server._host_allowed("[::1]:8899"))
        self.assertTrue(server._host_allowed("127.0.0.1"))

    def test_host_rejects_rebinding(self):
        self.assertFalse(server._host_allowed("evil.com"))
        self.assertFalse(server._host_allowed("evil.com:8899"))
        self.assertFalse(server._host_allowed(""))

    def test_origin_absent_allowed(self):
        self.assertTrue(server._origin_allowed(None))
        self.assertTrue(server._origin_allowed(""))

    def test_origin_local_allowed(self):
        self.assertTrue(server._origin_allowed("http://127.0.0.1:8899"))
        self.assertTrue(server._origin_allowed("http://localhost:8899"))

    def test_origin_cross_site_rejected(self):
        self.assertFalse(server._origin_allowed("https://evil.com"))
        self.assertFalse(server._origin_allowed("http://evil.com:8899"))


if __name__ == "__main__":
    unittest.main(verbosity=2)