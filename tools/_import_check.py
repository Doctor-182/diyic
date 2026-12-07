# -*- coding: utf-8 -*-
"""重构后自检：编译全部模块并逐个 import，抓出搬家用坏的相对导入。"""
from __future__ import annotations

import compileall
import importlib
import os
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ok = compileall.compile_dir(os.path.join(ROOT, "vrdub"), quiet=1, force=True)
print("compileall:", "OK" if ok else "FAIL")

mods = []
for base, dirs, files in os.walk(os.path.join(ROOT, "vrdub")):
    dirs[:] = [d for d in dirs if d != "__pycache__"]
    for f in files:
        if not f.endswith(".py"):
            continue
        rel = os.path.relpath(os.path.join(base, f), ROOT)
        mods.append(rel.replace(os.sep, ".")[:-3])
mods.sort()

bad = 0
for m in mods:
    if m.endswith(".__init__"):
        m = m[: -len(".__init__")]
    try:
        importlib.import_module(m)
    except Exception:
        bad += 1
        print("IMPORT FAIL", m)
        traceback.print_exc()
        if bad >= 6:
            break
print("import 测试：%d 个模块，失败 %d" % (len(mods), bad))
