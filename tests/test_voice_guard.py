# 音色空值三处防线：配置文件、合成请求体、后端 /api/cfg 都不许出现空 voice（云端会回 400 Request voice is invalid!，整条链每句都失败）
"""音色空值防线的真值表：clamp_cfg / Synth._body 各挡一层，都不联网。"""
import sys
sys.path.insert(0, '.')
from vrdub import cfg as C
from vrdub.engines.tts.cloud import Synth, VOICE_T3

ok = bad = 0


def chk(name, cond):
    global ok, bad
    if cond:
        ok += 1
        print("  OK   " + name)
    else:
        bad += 1
        print("  FAIL " + name)


class FakeCfg(dict):
    def get(self, k, d=None):
        return dict.get(self, k, d)


print("[1] clamp_cfg 把空音色拉回默认")
chk("空串 -> 默认 t3", C.clamp_cfg({"voice": ""})["voice"] == C.DEFAULTS["voice"])
chk("纯空白 -> 默认 t3", C.clamp_cfg({"voice": "   "})["voice"] == C.DEFAULTS["voice"])
chk("默认值就是 VOICE_T3", C.DEFAULTS["voice"] == VOICE_T3)
chk("合法 id 原样保留",
    C.clamp_cfg({"voice": "qwen-audio-3.0-tts-plus-t9-deadbeef"})["voice"]
    == "qwen-audio-3.0-tts-plus-t9-deadbeef")
chk("局部 dict 不带 voice 时不硬塞",
    "voice" not in C.clamp_cfg({"card": "natural"}))

print("[2] Synth._body 发出去的 voice 永不为空")
s = Synth(FakeCfg({"voice": ""}), None, log=lambda *a, **k: None)
b = s._body("テスト", "", "ja")
chk("参数空 + 配置空 -> VOICE_T3", b["input"]["voice"] == VOICE_T3)
s1 = Synth(FakeCfg({"voice": "qwen-audio-3.0-tts-plus-t1-x"}), None,
           log=lambda *a, **k: None)
chk("参数空 -> 配置里的音色", s1._body("テスト", "", "ja")["input"]["voice"]
    == "qwen-audio-3.0-tts-plus-t1-x")
chk("参数带空格 -> 去掉空格", s1._body("テスト", "  t9-abc  ", "ja")["input"]["voice"]
    == "t9-abc")

print()
print("通过 %d 项，失败 %d 项" % (ok, bad))
sys.exit(1 if bad else 0)
