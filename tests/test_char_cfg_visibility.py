# -*- coding: utf-8 -*-
"""5.1 可见失败：配置写盘失败 / 读损坏都要「不静默、不崩」。"""
import os
import sys
import tempfile

os.environ["VRDUB_HOME"] = tempfile.mkdtemp(prefix="vrdub_char_cfgv_")
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest
from vrdub import cfg as cfgmod, util


class TestCfgVisible(unittest.TestCase):
    def test_save_failure_logged_not_raised(self):
        c = cfgmod.Cfg(path=os.path.join(tempfile.mkdtemp(prefix="vrdub_cfgv_"), "settings.json"))
        recs = []
        util.add_sink(lambda r: recs.append(r))
        c.path = "Z:/vrdub_nonexistent_xyz/settings.json"   # 写不了
        c._d["hud_alpha"] = 93
        c.save()                                            # 不应抛异常
        self.assertTrue(any("写盘失败" in r.get("msg", "") for r in recs),
                        "配置写盘失败应写进日志")

    def test_read_corrupt_logged(self):
        d = tempfile.mkdtemp(prefix="vrdub_cfgcorrupt_")
        p = os.path.join(d, "settings.json")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("{ this is not valid json")
        recs = []
        util.add_sink(lambda r: recs.append(r))
        cfgmod.Cfg(path=p)                                  # 不应抛异常
        self.assertTrue(any("损坏" in r.get("msg", "") for r in recs),
                        "配置损坏应写进日志")


if __name__ == "__main__":
    unittest.main(verbosity=2)