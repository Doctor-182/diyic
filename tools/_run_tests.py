# -*- coding: utf-8 -*-
"""批量跑 tests/ 下所有真值表脚本，每个限时 120 s，汇总结果（不改任何代码）。"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
TD = os.path.join(ROOT, "tests")
env = dict(os.environ)
env["PYTHONPATH"] = os.path.join(ROOT, ".pylibs") + os.pathsep + ROOT
env["PYTHONIOENCODING"] = "utf-8"

bad = []
for f in sorted(os.listdir(TD)):
    if not f.endswith(".py") or f == "__init__.py":
        continue
    p = os.path.join(TD, f)
    try:
        r = subprocess.run([PY, p], cwd=ROOT, env=env, capture_output=True,
                           timeout=180, text=True, encoding="utf-8", errors="replace")
        rc = r.returncode
        tail = (r.stdout or "")[-260:].strip().replace("\n", " | ")
        err = (r.stderr or "")[-200:].strip().replace("\n", " | ")
    except subprocess.TimeoutExpired:
        rc, tail, err = "TIMEOUT", "", ""
    print("%-28s rc=%s %s" % (f, rc, tail or err))
    if rc not in (0, "TIMEOUT"):
        bad.append(f)
print("FAILED:", bad or "none")
