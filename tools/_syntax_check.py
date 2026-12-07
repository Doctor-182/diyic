# -*- coding: utf-8 -*-
"""全仓语法检查：只 compile 不写 pyc（后端在跑会把 pyc 锁住，compileall 会误报拒绝访问）。"""
import pathlib
import sys

bad = []
for root in ("vrdub", "tests", "tools"):
    for p in pathlib.Path(root).rglob("*.py"):
        try:
            compile(p.read_text(encoding="utf-8"), str(p), "exec")
        except SyntaxError as e:
            bad.append(f"{p}:{e.lineno}: {e.msg}")
print("语法检查：失败 %d" % len(bad))
for b in bad:
    print("  " + b)
sys.exit(1 if bad else 0)
