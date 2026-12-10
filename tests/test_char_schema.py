# -*- coding: utf-8 -*-
"""schema 等价性 + 漂移守卫：schema_clamp 必须与 clamp_cfg 对覆盖键逐条一致。

这是批次 2.4 委托重构的安全网：先证等价，再让 clamp_cfg 删手写行委托 schema。
"""
import os
import sys
import tempfile

os.environ["VRDUB_HOME"] = tempfile.mkdtemp(prefix="vrdub_char_schema_")
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest
from vrdub import cfg as cfgmod
from vrdub import cfg_schema as cs


class TestSchemaDrift(unittest.TestCase):
    def test_defaults_match(self):
        for k, s in cs.SCHEMA.items():
            self.assertIn(k, cfgmod.DEFAULTS, f"{k} 不在 DEFAULTS")
            self.assertEqual(s.default, cfgmod.DEFAULTS[k],
                             f"{k} schema 默认 {s.default} != DEFAULTS {cfgmod.DEFAULTS[k]}")


class TestSchemaEquivalence(unittest.TestCase):
    def _cmp(self, d):
        a = cs.schema_clamp(d)
        b = cfgmod.clamp_cfg(d)
        for k in cs.SCHEMA:
            self.assertEqual(a[k], b[k], f"键 {k} 不等价：schema={a[k]!r} clamp={b[k]!r} 输入={d!r}")

    def test_empty_and_defaults(self):
        self._cmp({})
        self._cmp(dict(cfgmod.DEFAULTS))

    def test_per_key_extremes(self):
        for k, s in cs.SCHEMA.items():
            if s.kind in ("float", "int"):
                vals = [s.default]
                if s.lo is not None:
                    vals.append(s.lo - 1000)
                if s.hi is not None:
                    vals.append(s.hi + 1000)
                for v in vals:
                    self._cmp({k: v})
                self._cmp({k: str(s.default)})       # 字符串数字
                if s.or_default:
                    self._cmp({k: None})
                    self._cmp({k: 0})
            elif s.kind == "enum":
                self._cmp({k: "bogus"})
                self._cmp({k: None})
                self._cmp({k: s.choices[0]})
                if s.lower:
                    self._cmp({k: s.choices[0].upper()})
                    self._cmp({k: ""})
            elif s.kind == "str":
                self._cmp({k: "  hello  "})
                self._cmp({k: "x" * (s.cap + 50)})
                self._cmp({k: None})
            elif s.kind == "bool":
                for v in (0, 1, True, False, "x"):
                    self._cmp({k: v})

    def test_mixed_partial(self):
        self._cmp({"tts_engine": "LOCAL", "asr_engine_a": "sv",
                   "whisper_beam": 99, "mt_provider": "openai",
                   "tts_local_ctx": 0, "speed": 5.0})


if __name__ == "__main__":
    unittest.main(verbosity=2)