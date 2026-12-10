# -*- coding: utf-8 -*-
"""MT 解耦回归：provider spec 切换不改变业务逻辑，默认 dashscope 与解耦前等价。"""
import os
import sys
import tempfile

os.environ["VRDUB_HOME"] = tempfile.mkdtemp(prefix="vrdub_char_mt_")
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest
from vrdub import cfg as cfgmod
from vrdub.engines import mt, providers


class FakeNet:
    def __init__(self, content="こんにちは"):
        self.content = content
        self.calls = []          # (path, body)

    def post_json(self, path, body, timeout=15.0, extra=None, retries=2):
        self.calls.append((path, body))
        return {"choices": [{"message": {"content": self.content}}]}

    def stream(self, path, body, timeout=20.0, extra=None, first_retries=1):
        self.calls.append((path, body))
        import json
        chunk = {"choices": [{"delta": {"content": self.content}}]}
        yield ("data: " + json.dumps(chunk) + "\n\n").encode("utf-8")
        yield b"data: [DONE]\n\n"


def make_cfg(**kw):
    # 每次独立临时 settings 路径，避免测试间通过落盘配置互相污染。
    p = os.path.join(tempfile.mkdtemp(prefix="vrdub_mt_cfg_"), "settings.json")
    c = cfgmod.Cfg(path=p)
    if kw:
        c.update(kw)
    return c


class TestMTProvider(unittest.TestCase):
    def test_default_dashscope_equivalent(self):
        c = make_cfg()
        net = FakeNet()
        tr = mt.Translator(c, net, log=lambda *a, **k: None)
        r = tr.translate("你好", src="zh", dst="ja")
        self.assertEqual(r["text"], "こんにちは")
        path, body = net.calls[0]
        self.assertEqual(path, "/compatible-mode/v1/chat/completions")
        self.assertEqual(body["model"], "qwen3.6-flash")
        self.assertIs(body["enable_thinking"], False)

    def test_openai_provider(self):
        c = make_cfg(mt_provider="openai", mt_model="")
        net = FakeNet(content="Hello")
        tr = mt.Translator(c, net, log=lambda *a, **k: None)
        tr.translate("你好", src="zh", dst="en")
        path, body = net.calls[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(body["model"], "gpt-4o-mini")
        self.assertNotIn("enable_thinking", body)

    def test_unknown_provider_clamped(self):
        # clamp 由 app/api_cfg 单独调（不在 update 内）；clamp_cfg 应拦截未知 provider。
        cl = cfgmod.clamp_cfg({"mt_provider": "bogus"})
        self.assertEqual(cl["mt_provider"], "dashscope")
        # 运行期双保险：即便漏 clamp，mt_spec 也回落 dashscope。
        self.assertEqual(providers.mt_spec("bogus").id, "dashscope")

    def test_same_lang_passthrough_no_net(self):
        c = make_cfg()
        net = FakeNet()
        tr = mt.Translator(c, net, log=lambda *a, **k: None)
        r = tr.translate("你好世界", src="zh", dst="zh")
        self.assertEqual(r["text"], "你好世界")
        self.assertTrue(r.get("same_lang"))
        self.assertEqual(net.calls, [])

    def test_stream_uses_spec_path(self):
        c = make_cfg(mt_provider="openai", mt_model="")
        net = FakeNet(content="Hello")
        tr = mt.Translator(c, net, log=lambda *a, **k: None)
        list(tr.stream_clauses("你好", src="zh", dst="en", want_rate=True))
        self.assertEqual(net.calls[0][0], "/v1/chat/completions")

    def test_spec_registry(self):
        self.assertEqual(providers.mt_spec("dashscope").extra_body, {"enable_thinking": False})
        self.assertEqual(providers.mt_spec("openai").extra_body, {})
        self.assertEqual(providers.mt_spec("nope").id, "dashscope")


class TestMTEndpoint(unittest.TestCase):
    def test_mt_base_default_empty(self):
        self.assertEqual(make_cfg().get("mt_base"), "")

    def test_mt_base_clamp_strip(self):
        cl = cfgmod.clamp_cfg({"mt_base": "  https://api.openai.com  "})
        self.assertEqual(cl["mt_base"], "https://api.openai.com")

    def test_mt_net_shared_by_default(self):
        from vrdub import app as appmod
        a = appmod.App.__new__(appmod.App)
        a.cfg = make_cfg()
        sentinel = object()
        a.net = sentinel
        self.assertIs(a._mt_net(), sentinel)   # 空 mt_base → 共用，零回归

    def test_mt_net_independent_when_base_set(self):
        from vrdub import app as appmod
        from vrdub import net as netmod
        a = appmod.App.__new__(appmod.App)
        a.cfg = make_cfg(mt_base="https://api.openai.com")
        a.cfg.mt_key = "sk-test"
        a.net = object()
        n = a._mt_net()
        self.assertIsInstance(n, netmod.Net)
        self.assertIsNot(n, a.net)


if __name__ == "__main__":
    unittest.main(verbosity=2)