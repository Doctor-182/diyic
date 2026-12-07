# 一次性测试入口：没有 pytest 也能把 tests/test_*.py 全跑一遍，按退出码与输出里的失败关键字判定
"""tests/ 下的脚本都是「打印结论」式的独立脚本，不是 pytest 用例：没有 assert 收集，也没有夹具。

这里补一个统一入口：逐个用当前解释器跑一遍，把「退出码非 0」「输出里出现有失败/FAIL/Traceback」
任一情况判为失败，最后打一张总表。要跑单个文件就 `python tools/run_tests.py echo`。
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tests")
BAD_WORDS = ("有失败", "SOME FAILED", "Traceback (most recent call last)", "AssertionError")


def env_for() -> dict:
    """测试必须能 import vrdub：把仓库根和便携依赖目录一起塞进 PYTHONPATH。"""
    env = dict(os.environ)
    parts = [ROOT]
    pylibs = os.path.join(ROOT, ".pylibs")
    if os.path.isdir(pylibs):
        parts.append(pylibs)
    old = env.get("PYTHONPATH", "")
    if old:
        parts.append(old)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    return env


def run_one(path: str, timeout: float = 300.0) -> tuple:
    """跑一个脚本，返回（是否通过、耗时秒、失败原因）。"""
    t0 = time.time()
    try:
        p = subprocess.run([sys.executable, path], cwd=ROOT, env=env_for(),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout)
        out = p.stdout.decode("utf-8", "replace")
        rc = p.returncode
    except subprocess.TimeoutExpired as e:
        return False, time.time() - t0, "超时 %.0f s" % timeout, (e.output or b"").decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return False, time.time() - t0, "启动失败：%r" % (e,), ""
    why = ""
    if rc != 0:
        why = "退出码 %d" % rc
    else:
        for w in BAD_WORDS:
            if w in out:
                why = "输出里出现「%s」" % w
                break
    return (not why), time.time() - t0, why, out


def main(argv) -> int:
    want = argv[0].lower() if argv else ""
    files = sorted(f for f in os.listdir(TESTS)
                   if f.startswith("test_") and f.endswith(".py") and want in f.lower())
    if not files:
        print("没有匹配的测试文件")
        return 2
    fails = []
    print("跑 %d 个测试（%s）" % (len(files), sys.executable))
    print("-" * 64)
    for name in files:
        ok, sec, why, out = run_one(os.path.join(TESTS, name))
        print("%s %-28s %6.1fs %s" % ("通过" if ok else "失败", name, sec, why))
        if not ok:
            fails.append((name, why, out))
    print("-" * 64)
    print("总计 %d 个：通过 %d，失败 %d" % (len(files), len(files) - len(fails), len(fails)))
    for name, why, out in fails:
        print()
        print("=== %s（%s）===" % (name, why))
        tail = [ln for ln in out.strip().splitlines()][-12:]
        print("\n".join(tail))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
