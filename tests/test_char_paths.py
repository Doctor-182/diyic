# -*- coding: utf-8 -*-
"""paths.ascii_dir 回归（批次 3.4）：保证 C 库拿到纯 ASCII 目录，中文用户名也安全。"""
import os
import sys
import tempfile

os.environ["VRDUB_HOME"] = tempfile.mkdtemp(prefix="vrdub_char_paths_")
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest
from vrdub import paths


def _is_ascii(s):
    return all(ord(c) < 128 for c in s)


class TestAsciiDir(unittest.TestCase):
    def test_ascii_dir_is_ascii(self):
        d = paths.ascii_dir()
        self.assertTrue(_is_ascii(d), d)
        self.assertTrue(os.path.isdir(d))

    def test_ascii_dir_subdir(self):
        d = paths.ascii_dir("espeak-ng-data")
        self.assertTrue(_is_ascii(d))
        self.assertTrue(d.endswith("espeak-ng-data"))
        self.assertTrue(os.path.isdir(d))

    def test_non_ascii_home_fallback(self):
        old = paths.HOME
        try:
            paths.HOME = "C:\\Users\\中文用户\\AppData\\Local\\VRDub"   # 非 ASCII
            d = paths.ascii_dir("sub")
            self.assertTrue(_is_ascii(d), f"HOME 非 ASCII 时仍须返回 ASCII：{d}")
        finally:
            paths.HOME = old

    def test_espeak_dir_ascii_and_ready(self):
        from vrdub.engines.tts import piper
        d = piper.espeak_dir()
        self.assertTrue(_is_ascii(d), d)
        self.assertTrue(os.path.isfile(os.path.join(d, "phontab")), "espeak 音素表应就位")


if __name__ == "__main__":
    unittest.main(verbosity=2)