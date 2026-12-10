# -*- coding: utf-8 -*-
"""Characterization 测试：钉住「现状」行为，作为批次 1-2 重构的回归网。

用 stdlib unittest（零依赖、退出码可靠）。运行：
    set VRDUB_HOME=<临时目录>  &&  python -m unittest tests.test_char_pure -v
本文件在 import vrdub 之前就把 VRDUB_HOME 指到临时目录，绝不碰真实用户配置。

注意：标 [BUG] 的用例钉的是「当前已知缺陷」的现状值；修复时这些用例会被有意改写，
那是预期变更，不是回归。其余用例钉的是「应当保持不变」的行为。
"""
import os
import sys
import tempfile

# 必须在 import vrdub 之前设置：paths/util/cfg 在导入时即建目录、读配置。
_TMP_HOME = tempfile.mkdtemp(prefix="vrdub_char_home_")
os.environ["VRDUB_HOME"] = _TMP_HOME
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest

from vrdub import util
from vrdub import cfg as cfgmod
from vrdub.pipeline import chains


class FakeCfg:
    """最小配置假对象：只供 _is_echo / engine 读几个键，不落盘。"""
    def __init__(self, **kw):
        self._d = dict(kw)

    def get(self, k, default=None):
        return self._d.get(k, default)


class FakeChain:
    """供未绑定方法 _is_echo / engine 调用的假 self。"""
    def __init__(self, cfg, src_key="mic", corr=0.0, off=0.0, gap=0.0):
        self.cfg = cfg
        self.src_key = src_key
        self.name = "A" if src_key == "mic" else "B"
        self._v = (corr, off, gap)
        self.log = lambda *a, **k: None

    def echo_match(self, audio, t0, t1):
        return self._v


class TestUtilText(unittest.TestCase):
    def test_char_count_ignores_punct(self):
        self.assertEqual(util.char_count("你好，世界！"), 4)

    def test_kana_ratio_util(self):
        self.assertAlmostEqual(util.kana_ratio("こんにちは"), 1.0)
        self.assertEqual(util.kana_ratio("你好世界"), 0.0)

    def test_lang_ok(self):
        self.assertTrue(util.lang_ok("こんにちは", "ja"))
        self.assertFalse(util.lang_ok("你好世界", "ja"))
        self.assertTrue(util.lang_ok("你好世界", "zh"))
        self.assertTrue(util.lang_ok("hello world", "en"))
        self.assertTrue(util.lang_ok("嗯", "ja"))  # 太短不判

    def test_strip_anno(self):
        self.assertEqual(util.strip_anno("(happy)你好"), "你好")
        self.assertEqual(util.strip_anno("你好[笑]"), "你好")
        self.assertEqual(util.strip_anno("*叹气*你好"), "你好")
        self.assertEqual(util.strip_anno("你好(end)"), "你好")

    def test_clean_translation(self):
        self.assertEqual(util.clean_translation("原文→译文"), "译文")
        self.assertEqual(util.clean_translation("译文：你好"), "你好")

    def test_similarity(self):
        self.assertAlmostEqual(util.similarity("你好世界", "你好世界"), 1.0)
        self.assertLess(util.similarity("你好世界", "完全不同"), 0.5)

    def test_split_sentences(self):
        self.assertEqual(util.split_sentences("你好。世界！"), ["你好。", "世界！"])


class TestUtilAudio(unittest.TestCase):
    def test_db_of_silence(self):
        import numpy as np
        # [DRIFT] docstring 称「静音给 -100」，实际全零 = 20*log10(1e-9) = -180；
        # -100 仅在空数组时返回。钉住实际行为。
        self.assertEqual(util.db_of(np.zeros(100, np.float32)), -180.0)
        self.assertEqual(util.db_of(np.zeros(0, np.float32)), -100.0)

    def test_pcm16_roundtrip(self):
        import numpy as np
        x = np.array([0.0, 0.5, -0.5, 0.1], np.float32)
        b = util.float_to_pcm16(x)
        y = util.pcm16_to_float(b)
        self.assertEqual(len(y), 4)
        self.assertAlmostEqual(float(y[1]), 0.5, places=3)

    def test_pcm16_odd_length(self):
        import numpy as np
        y = util.pcm16_to_float(b"\x00\x00\x00")  # 奇数长度丢半个采样
        self.assertEqual(len(y), 1)

    def test_resample_down(self):
        import numpy as np
        x = np.ones(480, np.float32)
        y = util.resample(x, 48000, 16000)
        self.assertEqual(len(y), 160)


class TestChainsPure(unittest.TestCase):
    def test_find_cut_punct(self):
        self.assertEqual(chains.find_cut("你好，世界", 0, 3), 3)

    def test_norm_cjk_space(self):
        self.assertEqual(chains._norm("这个 酒馆"), "这个酒馆")

    def test_suspect(self):
        self.assertTrue(chains._suspect("测a恋"))
        self.assertFalse(chains._suspect("你好"))

    def test_common_prefix(self):
        self.assertEqual(chains.common_prefix("abc", "abd"), 2)

    def test_kana_ratio_chains(self):
        self.assertAlmostEqual(chains.kana_ratio("こんにちは"), 1.0)

    def test_lang_leak(self):
        self.assertTrue(chains.lang_leak("你好世界啊呀", "ja"))   # 6 字无假名 → 串台
        self.assertFalse(chains.lang_leak("你好世界啊", "ja"))    # 5 字 <6 不判
        self.assertFalse(chains.lang_leak("こんにちは", "ja"))
        self.assertFalse(chains.lang_leak("你好世界啊呀", "zh"))  # 非 ja 不判

    def test_engine_sv_whitelist_bug(self):
        # [BUG] chains.py:390 白名单漏 sv：选 sv 静默回落 asr_engine。
        # 钉住现状；批次 1.3 修复后本用例改为断言返回 "sv"。
        c = FakeCfg(asr_engine_a="sv", asr_engine="hybrid")
        f = FakeChain(c, src_key="mic")
        self.assertEqual(chains.StreamChain.engine(f), "hybrid")


class TestCfg(unittest.TestCase):
    def test_defaults_key_values(self):
        d = cfgmod.DEFAULTS
        self.assertEqual(d["out_dev"], -1)
        self.assertEqual(d["commit_chars"], 8)
        self.assertEqual(d["mem_soft_mb"], 2200.0)
        self.assertEqual(d["mem_hard_mb"], 3600.0)
        self.assertEqual(d["dst_lang"], "ja")
        self.assertEqual(d["src_lang"], "auto")

    def test_host_of(self):
        self.assertEqual(cfgmod._host_of("https://host/path"), "host")
        self.assertEqual(cfgmod._host_of("http://127.0.0.1:8787"), "http://127.0.0.1:8787")
        self.assertEqual(cfgmod._host_of(""), "token-plan.cn-beijing.maas.aliyuncs.com")
        self.assertEqual(cfgmod._host_of("https://host:8443/"), "https://host:8443")

    def test_coerce(self):
        self.assertIs(cfgmod._coerce("mic_on", "on", True), True)
        self.assertIs(cfgmod._coerce("mic_on", "off", True), False)
        self.assertEqual(cfgmod._coerce("hud_rows", "8", 8), 8)
        self.assertEqual(cfgmod._coerce("dev_names", "{'out': 'x'}", {}), {"out": "x"})

    def test_clamp(self):
        d = cfgmod.clamp_cfg({"mic_db": -999, "tts_engine": "bogus",
                              "dst_lang": "fr", "voice": ""})
        self.assertEqual(d["mic_db"], -70.0)
        self.assertEqual(d["tts_engine"], "cloud")
        self.assertEqual(d["dst_lang"], "ja")
        self.assertEqual(d["voice"], cfgmod.DEFAULTS["voice"])

    def test_clamp_dst_lang_allows_zh_bug(self):
        # [BUG] cfg.py:620 注释说 zh 不该出现，白名单却含 zh。钉住现状。
        d = cfgmod.clamp_cfg({"dst_lang": "zh"})
        self.assertEqual(d["dst_lang"], "zh")


class TestIsEcho(unittest.TestCase):
    def setUp(self):
        with chains._SPOKEN_LK:
            chains._SPOKEN.clear()

    def tearDown(self):
        with chains._SPOKEN_LK:
            chains._SPOKEN.clear()

    def _call(self, text, src_key="mic", corr=0.0, gap=0.0, **cfgkw):
        base = {"echo_guard": True, "echo_corr": 0.22, "dst_lang": "ja"}
        base.update(cfgkw)
        f = FakeChain(FakeCfg(**base), src_key=src_key, corr=corr, gap=gap)
        return chains.StreamChain._is_echo(f, text, {"t0": 0.0}, 1.0, b"x")

    def test_guard_off(self):
        self.assertFalse(self._call("こんにちは", echo_guard=False))

    def test_wave_electrical_loop(self):
        self.assertTrue(self._call("任意文本", corr=0.98, gap=0.0))

    def test_wave_speaker_leak(self):
        self.assertTrue(self._call("任意文本", corr=0.45, gap=20.0))

    def test_wave_my_voice_over_leak(self):
        self.assertFalse(self._call("这一句是复述的话", corr=0.30, gap=-9.0))

    def test_wave_low_corr_rephrase(self):
        self.assertFalse(self._call("这一句是复述的话", corr=0.02, gap=-6.0))

    def test_kana_gate(self):
        self.assertTrue(self._call("こんにちは", corr=0.0, gap=0.0))

    def test_kana_gate_off_when_dst_zh(self):
        self.assertFalse(self._call("こんにちは", corr=0.0, gap=0.0, dst_lang="zh"))

    def test_bchain_text_gate(self):
        chains.note_spoken("你好世界")
        self.assertTrue(self._call("你好世界", src_key="loop", corr=0.0, gap=0.0))


if __name__ == "__main__":
    unittest.main(verbosity=2)