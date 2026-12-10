# -*- coding: utf-8 -*-
"""unittest 运行器：退出码即判定（取代子串匹配，杜绝「永绿」）。

只跑 unittest 风格的可靠套件（默认 test_char_*.py）。旧的打印式脚本仍由
tools/run_tests.py 跑，但其中需真实环境/网络/模型的应单独标记，不进 CI。

用法：
    python tools/run_unittest.py            # 跑全部 test_char_*.py
    python tools/run_unittest.py char_pure  # 只跑名字含 char_pure 的
退出码：0 全过 / 1 有失败 / 2 无匹配。
"""
from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tests")


def main(argv) -> int:
    want = argv[0].lower() if argv else ""
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.path.insert(0, ROOT)
    pylibs = os.path.join(ROOT, ".pylibs")
    if os.path.isdir(pylibs):
        sys.path.insert(0, pylibs)

    files = sorted(f[:-3] for f in os.listdir(TESTS)
                   if f.startswith("test_char_") and f.endswith(".py")
                   and want in f.lower())
    if not files:
        print("没有匹配的 unittest 套件")
        return 2
    suite = unittest.TestSuite()
    loader = unittest.TestLoader()
    for name in files:
        suite.addTests(loader.loadTestsFromName("tests." + name))
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))