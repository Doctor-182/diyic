# -*- coding: utf-8 -*-
"""后端总装：把 cfg / net / asr / mt / tts / audio / chains / ocr / server / hud / hotkey
接成一个进程。启动它，网页就活了。

    python -m vrdub.app            正常启动（自动开浏览器）
    python -m vrdub.app --no-hud   不开浮窗
    python -m vrdub.app --no-web   不开浏览器
    python -m vrdub.app --selftest 只做本地自检（模型/设备/端点），不起链路
"""
from __future__ import annotations

import collections
import json
import os
import queue
import re
import signal
import subprocess
import traceback
import sys
import threading
import time
import webbrowser

from .audio import io as audio
from . import bus as busmod
from .pipeline import chains
from . import metrics
from . import cfg as cfgmod
from .engines import mt as mtmod
from .pipeline import persona as personamod
from .engines.tts import voices as voicemod
from . import net as netmod
from .bridge import osc as oscmod
from .audio import procloop as procloopmod
from . import server as srvmod
from .engines.tts import cloud as ttsmod
from .engines.tts import local as ttslocalmod
from .engines.tts import piper as ttspipermod
from . import util
from . import version
from . import paths as pathmod
from . import child as childmod
from .engines.asr import transcriber as asr_mod
from .engines.asr import gguf as asr_gguf
from . import vram as vrammod
from .engines import speaker as speakermod
from .engines.asr.transcriber import Transcriber
from .audio.vad import Segmenter

ROOT = cfgmod.ROOT

# ---- 子进程不能闪黑框 -------------------------------------------------------
# hud/danmaku/ocr_overlay 都是 Qt 程序，用 python.exe 起会在屏幕上闪控制台窗口。
# 起步方式统一问 child 模块：源码是 pythonw.exe + 脚本，装成 exe 之后是
# VRDub.exe --child NAME（同一个 exe 自己再进来一次，跑那个子程序就退出）。
CREATE_NO_WINDOW = childmod.CREATE_NO_WINDOW

# 兼容老调用点（tools/dev 里的探针可能还引用它）
_child_py = childmod.python


class App:
    def __init__(self, use_hud=True, use_web=True):
        self.t0 = time.time()
        self.cfg = cfgmod.Cfg()
        self.bus = busmod.Bus()
        self.use_hud = use_hud
        self.use_web = use_web
        self.stopping = False
        self.net = netmod.Net("ali", self.cfg.host, self.cfg.key, slots=10)
        # 按量付费端点单独一条（音色复刻不一定在套餐里；只有克隆会用到，懒连接）
        self.net_payg = (netmod.Net("payg", self.cfg.payg_host, self.cfg.payg_key, slots=2)
                         if getattr(self.cfg, "payg_key", "") else None)
        self.synth = ttsmod.Synth(self.cfg, self.net)
        self.asr = Transcriber(self.cfg, self.net)
        self.mt = mtmod.Translator(self.cfg, self._mt_net())
        self.cloner = voicemod.Cloner(self.cfg, self.net, self.net_payg)
        self.voice_job = None        # 克隆任务状态（前端轮询 /api/voice_clone）
        self.player = None
        self.through = None
        self.mic_cap = None
        self.loop_cap = None
        self.proc_loop = None        # B 链输入：VRChat 进程回环（只出这个进程树的声音）
        self._proc_q = queue.Queue(maxsize=64)
        # 麦克风与 B 链那一路的电平包络（20ms 一格，各留 12 秒）：
        # 用来判断「麦克风听到的其实是耳机漏出来的那一路」——同一个声音两路一起响，
        # 电平曲线会高度相关。这比猜语言可靠（日语被中文 ASR 听成乱码时语言判据全失效）。
        self._env_mic = collections.deque(maxlen=600)
        self._env_loop = collections.deque(maxlen=600)
        self._proc_th = None
        self._proc_next = 0.0        # 下次尝试连 VRChat 的时间
        self._cap_fail = {}          # 采集流看门狗的失败计数：kind -> {"n": 次数, "next": 下次重开时刻}
        self._mic_loud = time.time()  # 麦克风最后一次「不是死数字」的时刻（数字静音看门狗用）
        self._mic_silent_fix = {"n": 0, "next": 0.0}
        self.seg_a = None
        self.seg_b = None
        # 分人（说话人分离）：只挂 B 链。模型不在/算失败都不影响字幕，编号只是晚到。
        self.spk = speakermod.Speaker(self.cfg, log=util.log, on_result=self._spk_done)
        self.chain_a = chains.StreamChain("A", True, self.cfg, self.bus, self.asr, self.mt,
                                         self.synth, player=None, src_key="mic")
        self.chain_b = chains.StreamChain("B", False, self.cfg, self.bus, self.asr, self.mt,
                                         self.synth, player=None, src_key="loop",
                                         spk=self.spk)
        # VRChat chatbox：只给 A 链用（B 链译文绝不外发）
        self.osc = oscmod.OscChatbox(self.cfg, util.log)
        self.chain_a.osc = self.osc
        # A 链说话前问一句：麦克风听到的是不是耳机漏出来的那一路？
        self.chain_a.leak_check = self._a_leak
        self.chain_a.out_check = self._out_echo
        self.chain_a.echo_match = self._echo_match
        self.ocr_bridge = chains.OcrBridge(self.cfg, self.bus)
        self.ocr_bridge.raw_hook = self._ocr_raw      # 原文先浮
        self.ocr_bridge.show_hook = self._ocr_show    # 译文原地替换
        self.ocr = None
        self.overlay = None
        self.overlay_log = None
        self._ocr_ids = {}          # 屏幕位置 → 稳定 id（同一处不叠气泡）
        self.server = None
        self.hud = None
        self.hud_log = None
        self.danmaku = None
        self.danmaku_log = None
        self._ui = {}              # {"ball": Popen, "spkui": Popen} 两个小窗口
        self._win_seen = {}        # {名字: (pid, ts)} 小窗口每次轮询自己报的到
        # 悬浮球「长按说话」：一条独立输入流，按下开、松手停，识别出的字塞回输入框。
        # 它不看 mic_on（CapsLock 闭麦）—— 那正是用户要的：闭麦只挡自动 A 链，手动的照说。
        self.ptt = None
        self._ptt_lk = threading.Lock()
        self._ptt_at = 0.0
        self._ptt_n = 0
        self._ui_log = {}
        self._io_lk = threading.Lock()
        self.last_crop = None
        self._dev_cache = (0.0, None)
        self._calib = None
        self._calib_b = None
        self._stop = threading.Event()
        util.add_sink(lambda rec: self.bus.emit("log", {"lv": rec["lv"], "msg": rec["msg"],
                                                        "tag": rec.get("tag", "")}))

    # ================================================================ 启动
    def start(self):
        rot = util.rotate_logs()          # 先转日志，别让上一轮的 8 MB 又长上去
        util.log(f"{version.full()} · pid={os.getpid()} · 冻结={version.frozen()} · 根目录 {ROOT}",
                 "info", "boot")
        util.log(f"用户目录 {pathmod.HOME}（配置 {pathmod.CONFIG_DIR} · 日志 {pathmod.LOG_DIR} · "
                 f"输出 {pathmod.OUT}）", "info", "boot")
        moved = list(getattr(self.cfg, "migrated", []) or [])
        if moved:
            util.log("已从程序目录搬到用户目录：" + "、".join(moved), "info", "boot")
        if rot:
            util.log("日志轮转：" + "、".join(rot), "info", "boot")
        pc = personamod.set_custom(str(self.cfg.get("persona_custom") or ""))
        util.log(f"人设卡：{self.cfg.get('card')} · 自定义口吻 "
                 f"{'空' if not pc else str(len(pc)) + ' 字'}", "info", "boot")
        self._check()
        if not self.cfg.key:
            util.log("没有 DASHSCOPE_TOKENPLAN_KEY（.env.local），云端功能会全挂", "err", "boot")
        threading.Thread(target=self.asr.warm, name="warm", daemon=True).start()
        self._warm_gguf()                   # 选了 GGUF 档就后台先载入，别等第一句话
        if self.synth.engine() == "local" and bool(self.cfg.get("tts_local_server", True)):
            # 后台拉起，别把启动流程堵在 33 s 载入上
            threading.Thread(target=self._warm_tts, name="tts-warm", daemon=True).start()
        elif self.synth.engine() == "piper":
            ttslocalmod.server_stop()
            threading.Thread(target=self._warm_piper, name="piper-warm", daemon=True).start()
        else:
            # 启动对账：引擎在云端就别留着上次的孤儿服务占 2.6 GB 显存（没有就静默）
            ttslocalmod.server_stop()
        self.chain_a.start()
        self.chain_b.start()
        if self.cfg.get("chatbox_on", True):
            self.osc.start()
            util.log(f"chatbox 输出开：OSC {self.cfg.get('osc_host')}:{self.cfg.get('osc_port')}"
                     f"（只发 A 链日文译文）", "info", "osc")
        self.start_player()
        self.start_mic()
        self.start_loop()
        self.server = srvmod.Server(self)
        port = self.server.start()
        if self.use_hud and self.cfg.get("hud_on", True):
            self.hud_start()
        if self.use_hud and self.cfg.get("danmaku", True):
            self.danmaku_start()
        if self.use_hud and self.cfg.get("ocr_overlay", True):
            self.overlay_start()
        # 小窗口：悬浮球（点开改语言/设备、打一句中文发聊天框）+ 说话人名单窗口。
        # 它们不接 stdin 管道，全部靠 HTTP 轮询后端，所以和后端谁先谁后都没关系。
        if self.cfg.get("ball_on", True):
            self.ui_start("ball")
        if self.cfg.get("spkui_on", True):
            self.ui_start("spkui")
        threading.Thread(target=self._fanout, name="fanout", daemon=True).start()
        threading.Thread(target=self._tick, name="tick", daemon=True).start()
        threading.Thread(target=self._mem_watch, name="mem", daemon=True).start()
        threading.Thread(target=self._dev_watch, name="dev-watch", daemon=True).start()
        self.bus.set_status("run", "运行中")
        self.bus.set_mic(on=bool(self.cfg.get("mic_on", True)))
        self.apply_ocr()
        self.hotkeys = self._hotkeys()
        if self.use_web:
            threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{port}/")).start()
        try:
            d = self.devices().get("out") or []
            nm = next((x.get("name", "") for x in d
                       if int(x.get("index", -1)) == int(self.cfg.get("out_dev", -1))), "")
            if "CABLE" in nm.upper():
                util.log("VRChat 里「麦克风」必须选 CABLE Output (VB-Audio Virtual Cable)，"
                         "否则对方听不到日语合成音", "info", "boot")
        except Exception:
            pass
        util.log(f"就绪 · http://127.0.0.1:{port}/ · A链→{self.cfg.get('dst_lang')} "
                 f"· 音色 {str(self.cfg.get('voice'))[-8:]}", "info", "boot")

    def _check(self):
        try:
            self.asr.local.ready()
            util.log(f"本地识别：{self.asr.local.note}", "info" if self.asr.local.ready() else "warn", "asr")
        except Exception as e:                          # noqa: BLE001
            util.log(f"本地识别不可用：{e!r}", "warn", "asr")

    def _hotkeys(self):
        from .bridge.hotkey import Hotkeys
        hk = Hotkeys(on_mic=lambda on: self.set_mic(on),
                     on_b=lambda: self.api_chains({"in_on": not self.cfg.get("in_on", True)}),
                     on_clear=lambda flag=False: (self.bus.clear() if flag else self.bus.clear()),
                     on_ocr=lambda: self.api_chains({"ocr_on": not self.cfg.get("ocr_on", False)}),
                     on_shot=lambda: threading.Thread(target=self._shot_bg,
                                                      name="ocr-shot", daemon=True).start(),
                     on_pick=lambda: threading.Thread(target=self._pick_bg,
                                                      name="ocr-pick", daemon=True).start())
        hk.start()
        return hk

    # ================================================================ 音频
    # ---------------------------------------------------------------- 设备绑定
    def _dev(self, kind, key, nk=None):
        """按「名字优先」解析设备索引。

        Windows 每次进程启动的 WASAPI 枚举顺序不固定（实测重启后 #19
        从 CABLE Input 变成扬声器 Rapoo），所以号码只能兜底，名字才是真身份。
        """
        try:
            idx = int(self.cfg.get(key, -1) if self.cfg.get(key) is not None else -1)
        except Exception:                               # noqa: BLE001
            idx = -1
        names = self.cfg.get("dev_names") or {}
        nm = names.get(nk or kind) if isinstance(names, dict) else None
        try:
            return audio.resolve_named(kind, idx, nm)
        except Exception as e:                          # noqa: BLE001
            keep = idx if idx >= 0 else 0
            util.log(f"设备解析失败 {key}={idx}（{e!r}），沿用号码 #{keep}", "warn", "audio")
            return keep

    def _bind(self, kind, key, nk=None):
        """解析 + 回写索引与名字（下次启动就能按名字找回来）。"""
        i = self._dev(kind, key, nk)
        # 配置里是 -1（自动）时不回写号码：一旦写回具体号码，「自动」就永久退化成
        # 「永远用这台机器上次枚举到的那个设备」，换设备/换机器又要人工改。
        try:
            cur = int(self.cfg.get(key, -1) if self.cfg.get(key) is not None else -1)
        except Exception:                               # noqa: BLE001
            cur = -1
        if cur >= 0 and i != cur:
            self.cfg.update({key: i})
        try:
            nm = audio.name_of(kind, i)
        except Exception:                               # noqa: BLE001
            nm = ""
        if nm:
            raw = self.cfg.get("dev_names")
            names = dict(raw) if isinstance(raw, dict) else {}
            if names.get(nk or kind) != nm:
                names[nk or kind] = nm
                self.cfg.update({"dev_names": names})
        return i

    def start_player(self):
        self.stop_player()
        try:
            out_i = self._bind("out", "out_dev", "out")
            mon_i = self._bind("out", "mon_dev", "mon") if self.cfg.get("mon_on", True) else 0
            if mon_i and mon_i == out_i:
                # 测听和输出撞到同一台设备＝自己听自己（还会二次混音），宁可关掉测听
                util.log(f"测听设备与输出是同一个（#{mon_i}），已关掉测听", "warn", "audio")
                mon_i = 0
            self.player = audio.Player(out_i, mon_idx=mon_i, log=util.log)
            self.player.duck = float(self.cfg.get("duck", 0.0))
            self.player.gain_tts = float(self.cfg.get("gain", 1.0))
            try:
                self.player.mon_gain = float(self.cfg.get("mon_gain", 1.0))
            except Exception:
                pass
            self.player.start()
            self.chain_a.player = self.player
            self.start_through()
        except Exception as e:                          # noqa: BLE001
            self.player = None
            util.log(f"播放设备打不开：{e!r}", "err", "audio")
            util.dbg(traceback.format_exc())

    def start_through(self):
        """只把「VRChat 那条线」放回耳机。

        为什么：B 链如果直接听扬声器回环，听到的是耳机里的一切（对方 + 自己的 TTS
        监听 + 系统提示音），自己的日语会被当成对方说话。让 VRChat 的输出走一根独立
        虚拟线（CABLE In 16ch），B 链只读那条线，我们自己再把那条线直通回耳机——
        用户照旧听得见对方，B 链身上只有对方。
        """
        self.stop_through()
        if not bool(self.cfg.get("pass_on", True)):
            return
        # 进程回环模式下 VRChat 的声音本来就进耳机，再直通一遍就是双份（自己听自己加倍）
        if str(self.cfg.get("loop_src", "process") or "process").lower() != "device":
            util.log("B 链走 VRChat 进程回环：声音本来就到你耳机里 → 不开直通", "info", "audio")
            return
        try:
            lo = self._dev("loop", "loop_dev", "loop")
            mo = self._dev("out", "mon_dev", "mon")
        except Exception:                               # noqa: BLE001
            return
        if not lo or not mo or lo == mo:
            return
        if not audio.is_virtual(lo):
            util.log("回环是耳机自己的 Loopback：VRChat 的声音本来就在耳机里 → 不开直通", "info", "audio")
            return
        # 同一个虚拟线的进出：直通会把「我们自己放进线的 TTS」再放回耳机（实测双份）
        try:
            src = audio.name_of("out", self._dev("out", "out_dev", "out"))
            dst = audio.name_of("loop", lo)
            if src and audio.cable_key(src) == audio.cable_key(dst):
                util.log(f"直通线和 TTS 输出是同一根虚拟线（{src}）→ 不开直通，否则自己听两遍", "info", "audio")
                return
        except Exception:                               # noqa: BLE001
            pass
        try:
            th = audio.Through(lo, mo, gain=float(self.cfg.get("pass_gain", 1.0)), log=util.log)
            th.duck_fn = (lambda: (float(self.cfg.get("pass_duck", 0.35))
                                   if (self.player is not None and self.player.playing) else 1.0))
            th.start()
            self.through = th
        except Exception as e:                          # noqa: BLE001
            self.through = None
            util.log(f"直通开不了：{e!r}", "warn", "audio")

    def stop_through(self):
        th = getattr(self, "through", None)
        if th is not None:
            try:
                th.stop()
            except Exception:                           # noqa: BLE001
                pass
            self.through = None

    def stop_player(self):
        self.stop_through()
        if self.player is not None:
            try:
                self.player.stop()
            except Exception:
                pass
            self.player = None

    def start_mic(self):
        self.stop_mic()
        try:
            idx = self._bind("in", "mic_dev", "in")
            self.seg_a = self.seg_a or Segmenter(self.cfg, self.chain_a.on_seg, name="A")
            self.seg_a.thr = float(self.cfg.get("mic_db", -32))
            self.seg_a.on_level = lambda db: self.bus.level("A", db)
            self._calib = {"kind": "mic", "t0": time.time(), "dbs": []}
            self.mic_cap = audio.Capture(idx, self._mic_block, log=util.log, kind="mic")
            self.mic_cap.start()
            self.bus.set_mic(on=bool(self.cfg.get("mic_on", True)), dev=idx, reason="")
        except Exception as e:                          # noqa: BLE001
            util.log(f"麦克风打不开：{e!r}", "err", "audio")
            util.dbg(traceback.format_exc())
            self.bus.set_mic(on=False, dev=None, reason=f"麦克风打不开 {e!r}"[:60])

    def stop_mic(self):
        if self.mic_cap is not None:
            try:
                self.mic_cap.stop()
            except Exception:
                pass
            self.mic_cap = None

    def start_loop(self):
        """B 链输入。默认走进程回环：只采 VRChat 这个进程树的声音。

        为什么不用扬声器回环：那会把用户自己的麦克风、自己的 TTS 监听、系统提示音
        一起喂给 B 链（用户投诉：「你把我的麦克风也监听进去了」），B 链就会把自己
        说的话再翻一遍。VB-CABLE 也没法拆成两根线（实测 19/20/24/26/27 全串通）。
        进程回环是 Windows 10 2004+ 的 AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK，
        精确到进程树，不需要额外驱动。
        """
        self.stop_loop()
        if not self.cfg.get("in_on", True):
            return
        self.seg_b = self.seg_b or Segmenter(self.cfg, self.chain_b.on_seg, name="B")
        self.seg_b.thr = float(self.cfg.get("loop_db", -24))
        self.seg_b.on_level = lambda db: self.bus.level("B", db)
        self._calib_b = {"kind": "loop", "t0": time.time(), "dbs": []}
        src = str(self.cfg.get("loop_src", "process") or "process").lower()
        if src != "device":
            self._start_proc_loop()
            return
        try:
            idx = self._bind("loop", "loop_dev", "loop")
            self.loop_cap = audio.Capture(idx, self._loop_block, log=util.log, kind="loop")
            self.loop_cap.start()
            if audio.is_virtual(idx):
                util.log(f"B 链只听 #{idx}（虚拟线回环）：VRChat 的「输出设备」要选 "
                         f"CABLE In 16ch，否则听不到对方；选好后这路声音由直通放回耳机",
                         "info", "audio")
        except Exception as e:                          # noqa: BLE001
            util.log(f"回环采集打不开（B 链停摆）：{e!r}", "err", "audio")
            util.dbg(traceback.format_exc())

    def _start_proc_loop(self) -> bool:
        """连 VRChat 进程回环。没连上不算错：VRChat 没开的时候本来就该安静。"""
        name = str(self.cfg.get("loop_proc", "VRChat.exe") or "VRChat.exe")
        try:
            pl = procloopmod.ProcLoop(name=name, on_pcm=self._proc_block, log=util.log, mono=True)
            pl.start()
        except Exception as e:                          # noqa: BLE001
            self.proc_loop = None
            self._proc_next = time.time() + 10.0
            util.log(f"VRChat 进程回环没连上：{e!r}（每 10 s 重试，VRChat 起来会自动接上）",
                     "warn", "audio")
            return False
        self.proc_loop = pl
        if self._proc_th is None or not self._proc_th.is_alive():
            self._proc_th = threading.Thread(target=self._proc_writer, name="procloop-feed",
                                             daemon=True)
            self._proc_th.start()
        util.log(f"B 链只听 VRChat 进程 pid={pl.pid}（{pl.init_format}）："
                 f"麦克风、系统音、自己的 TTS 都不会进 B 链", "info", "audio")
        return True

    def _proc_block(self, pcm, rate):
        """进程回环的事件线程（20 ms 一块、50 次/秒）里只丢队列，绝不在这里干活。"""
        try:
            self._proc_q.put_nowait((pcm, int(rate)))
        except queue.Full:
            try:
                self._proc_q.get_nowait()
                self._proc_q.put_nowait((pcm, int(rate)))
            except Exception:                           # noqa: BLE001
                pass

    def _proc_writer(self):
        while not self._stop.is_set():
            try:
                item = self._proc_q.get(timeout=0.2)
            except queue.Empty:
                continue
            if item is None:
                break
            pcm, rate = item
            try:
                self._loop_block(pcm, rate)
            except Exception as e:                      # noqa: BLE001
                util.log(f"B 链喂块出错：{e!r}", "warn", "audio")

    def stop_loop(self):
        if self.proc_loop is not None:
            try:
                self.proc_loop.stop()
            except Exception:                           # noqa: BLE001
                pass
            self.proc_loop = None
        if self.loop_cap is not None:
            try:
                self.loop_cap.stop()
            except Exception:
                pass
            self.loop_cap = None

    def _noise_tick(self, which, db):
        """开麦/开回环的头 0.9 s 量本底噪声，据此定门限。

        真机踩过：默认 -32 dB 的门限挡不住房间底噪，云端 ASR 会把空调声「听成」
        「时常使用短句。」「识别识别。」这种幻觉，还带着 7–10 s 的耗时把链路堵住。
        """
        c = self._calib if which == "mic" else self._calib_b
        if not c or not bool(self.cfg.get("auto_noise", True)):
            return
        c["dbs"].append(db)
        if time.time() - c["t0"] < 0.9:
            return
        if which == "mic":
            self._calib = None
        else:
            self._calib_b = None
        dbs = sorted(d for d in c["dbs"] if d > -95.0)
        if len(dbs) < 20:
            return
        floor = dbs[len(dbs) // 2]
        margin = float(self.cfg.get("noise_margin", 12.0))
        key = "mic_db" if which == "mic" else "loop_db"
        old = float(self.cfg.get(key, -32.0))
        # 麦克风门限不低于 -46：头戴麦说话峰值远高于它，再往下压只会收进环境噪声
        lo = -46.0 if which == "mic" else -48.0
        # 上界只到 -30：原来夹在 -18，放歌/连续人声时本底 -21 会把门限顶到 -18，
        # 结果所有正常音量的句子都被当「太安静」丢掉（B 链整段没字幕）。
        hi = -30.0
        # 音源本身就很吵（VRChat 在放歌）时，门限只能贴着本底走，不能高过它
        if floor > hi - 6.0:
            thr = floor + 4.0
        else:
            thr = floor + (margin if which == "mic" else min(margin, 8.0))
        thr = round(max(lo, min(hi, thr)), 1)
        seg = self.seg_a if which == "mic" else self.seg_b
        if abs(thr - old) < 1.0:
            util.log(f"{'麦克风' if which == 'mic' else '回环'}本底 {floor:.1f} dBFS，门限 {old:.1f} 不变",
                     "info", "vad")
            return
        self.cfg.update({key: thr})
        if seg is not None:
            seg.thr = thr
        util.log(f"{'麦克风' if which == 'mic' else '回环'}本底 {floor:.1f} dBFS → 门限 {thr:.1f}"
                 f"（原 {old:.1f}）", "info", "vad")

    def _env_push(self, kind, db):
        (self._env_mic if kind == "mic" else self._env_loop).append((time.time(), float(db)))

    def _recent_db(self, kind="mic", win=4.0):
        """最近 win 秒里那一路的音量中位数（dBFS）；没数据返回 None。

        为什么用它：长按说话抓到「整段静音」时，得先分清是「这台设备整体没拾音」
        还是「只有长按说话这条流没打开」。A 链本来就在记电平（_env_mic），
        直接读它就行——不额外开任何设备流，也就不会碰到用户担心的设备 bug。
        """
        try:
            q = list(self._env_mic if kind == "mic" else self._env_loop)
            if not q:
                return None
            t1 = time.time()
            v = [d for t, d in q if t >= t1 - float(win)]
            if not v:
                return None
            v.sort()
            return round(v[len(v) // 2], 1)
        except Exception:                               # noqa: BLE001
            return None

    def _out_echo(self, t0, t1):
        """麦克风 vs 我们自己刚放出去的音频：返回 (最大相关, 麦克风均值dB, 输出均值dB)。

        真实回声（耳机漏音、外放）在物理上就是那段合成音，包络随它一起起伏，
        两路 dB 曲线做时移相关（±0.6 s，覆盖声学延迟和缓冲抖动）会非常高；
        而用户把同一句话说第二遍时，包络是另一场「演奏」，和合成音几乎不相关。
        这是唯一能把「我自己在说话」和「我的声音漏回来」分开的判据。
        """
        try:
            import numpy as np
            pl = getattr(self, "player", None)
            if pl is None:
                return 0.0, -99.0, -99.0
            with getattr(pl, "env_lock", threading.Lock()):
                env = list(getattr(pl, "env", ()) or ())
            a = [(t, d) for t, d in list(self._env_mic) if t0 - 0.15 <= t <= t1 + 0.15]
            b = [(t, d) for t, d in env if t0 - 1.5 <= t <= t1 + 1.2]
            if len(a) < 8 or len(b) < 12:
                return 0.0, -99.0, -99.0
            ta = np.array([x[0] for x in a], dtype=np.float64)
            va = np.clip(np.array([x[1] for x in a], dtype=np.float64), -70.0, 0.0)
            tb = np.array([x[0] for x in b], dtype=np.float64)
            vb = np.clip(np.array([x[1] for x in b], dtype=np.float64), -70.0, 0.0)
            if va.std() < 0.5:
                return 0.0, float(va.mean()), -99.0
            best, bmean = 0.0, -99.0
            for lag in np.arange(-0.60, 0.61, 0.02):
                v2 = np.interp(ta + lag, tb, vb)
                if v2.std() < 1.5:
                    continue
                c = float(np.corrcoef(va, v2)[0, 1])
                if c == c and c > best:
                    best, bmean = c, float(v2.mean())
            return best, float(va.mean()), bmean
        except Exception:                       # noqa: BLE001
            return 0.0, -99.0, -99.0

    def _echo_match(self, audio, t0, t1):
        """麦克风那一段 vs 我们刚放出去的波形：归一化互相关（匹配滤波）。

        返回 (峰值相关, 相对偏移秒, 能量差 dB)。
        · 真实漏音 = 同一段音频 → 峰值 0.3~0.9（实测）；
        · 用户把同一句话说第二遍 = 完全不同的波形 → 峰值 <0.05。
        这是回声检测的主判据；电平包络 / 文本相似度都只是辅助。
        """
        try:
            import numpy as np
            pl = getattr(self, "player", None)
            if pl is None or audio is None:
                return 0.0, 0.0, 0.0
            y = np.asarray(audio)
            if y.dtype == np.int16:
                y = y.astype(np.float32) / 32768.0
            else:
                y = y.astype(np.float32)
            if y.ndim > 1:
                y = y.mean(axis=1)
            y8 = util.resample(y, 16000, 8000)
            if len(y8) < 1600:                       # 少于 0.2 s 不做，样本太少没意义
                return 0.0, 0.0, 0.0
            pt0, x = pl.hist_window(float(t0) - 1.2, float(t1) + 0.2)
            if len(x) < len(y8):
                return 0.0, 0.0, 0.0
            k0 = int(round((float(t0) - pt0) * 8000.0))
            span = int(1.2 * 8000)
            c, lag, gap = util.xcorr_norm(x, y8, k0 - span, k0 + span)
            return float(c), (lag - k0) / 8000.0, float(gap)
        except Exception:                            # noqa: BLE001
            return 0.0, 0.0, 0.0

    def _a_leak(self, t0, t1):
        """麦克风是不是在听同一路声音？返回 (相关系数, 麦克风均值dB, 线里均值dB)。"""
        try:
            import numpy as np
            a = [(t, d) for t, d in list(self._env_mic) if t0 - 0.15 <= t <= t1 + 0.15]
            b = [(t, d) for t, d in list(self._env_loop) if t0 - 0.15 <= t <= t1 + 0.15]
            if len(a) < 8 or len(b) < 8:
                return 0.0, -99.0, -99.0
            ta = np.array([x[0] for x in a])
            va = np.array([x[1] for x in a])
            va = np.clip(va, -70.0, 0.0)
            tb = np.array([x[0] for x in b])
            vb = np.clip(np.array([x[1] for x in b]), -70.0, 0.0)
            vb = np.interp(ta, tb, vb)
            if va.std() < 0.5 or vb.std() < 0.5:
                return 0.0, float(va.mean()), float(vb.mean())
            c = float(np.corrcoef(va, vb)[0, 1])
            return (0.0 if c != c else c), float(va.mean()), float(vb.mean())
        except Exception:                       # noqa: BLE001
            return 0.0, -99.0, -99.0

    def _cb_err(self, kind, exc):
        """音频回调里的异常只在前几次和每 200 次记一条：回调每秒跑几百次，一处错位就能
        刷出几万行日志（2026-12-07 实测 VAD 越界刷 44,626 行、srv.log 涨到 3.7 MB，
        文件写锁本身还会拖慢整个后端，连带网页的事件通道看起来「不刷新」）。"""
        try:
            if not hasattr(self, "_cb_n"):
                self._cb_n = {}
            n = int(self._cb_n.get(kind, 0)) + 1
            self._cb_n[kind] = n
            if n <= 3 or n % 200 == 0:
                who = "麦克风" if kind == "mic" else "回环"
                util.log(f"{who}回调：{exc!r}（同类第 {n} 次）", "warn", "audio")
        except Exception:                       # noqa: BLE001
            pass

    def _mic_block(self, block, rate):
        try:
            mono = block.mean(axis=1) if getattr(block, "ndim", 1) == 2 else block
            _db = util.db_of(mono)
            if _db > -110.0:                      # 只要不是死数字就记一笔（见 _cap_watch 的数字静音判据）
                self._mic_loud = time.time()
                if self._mic_silent_fix.get("n"):
                    self._mic_silent_fix = {"n": 0, "next": 0.0}
            self._env_push("mic", _db)
            self._noise_tick("mic", _db)
            on = bool(self.cfg.get("mic_on", True))
            if on and (bool(self.cfg.get("passthru")) or self.cfg.get("mode") == "pass"):
                if self.player is not None:
                    self.player.push_mic(mono, rate)
            # 硬闸：A 链关掉 / 识别总闸关掉 / 直通模式 → 连音频都不进分段器。
            # 以前这里只判 mic_on，于是「全部停止」之后照样识别、照样翻译、照样上字幕
            # （用户 m05780：字幕还在翻，只是不出声）。
            a_on = (on and bool(self.cfg.get("asr_on", True))
                    and bool(self.cfg.get("out_on", True))
                    and str(self.cfg.get("mode", "trans")) != "pass")
            # 长按说话正在录这一段时，自动 A 链先让开：否则同一句话会被识别两遍，
            # 一遍进手写框、一遍自己翻成日语发出去（用户只会觉得「怎么重复了」）。
            if self.ptt is not None:
                a_on = False
            if a_on and self.seg_a is not None:
                self.seg_a.feed(mono, rate)
        except Exception as e:                          # noqa: BLE001
            self._cb_err("mic", e)

    def _loop_block(self, block, rate):
        try:
            if not self.cfg.get("in_on", True):
                return
            mono = block.mean(axis=1) if getattr(block, "ndim", 1) == 2 else block
            _db = util.db_of(mono)
            self._env_push("loop", _db)
            self._noise_tick("loop", _db)
            if self.seg_b is not None and bool(self.cfg.get("asr_on", True)):
                self.seg_b.feed(mono, rate)
        except Exception as e:                          # noqa: BLE001
            self._cb_err("loop", e)

    # ================================================================ 周期
    def _proc_watch(self):
        """VRChat 重启 / 换音频设备都会让进程回环失效（running 变 False），要重建。"""
        if str(self.cfg.get("loop_src", "process") or "process").lower() == "device":
            return
        if not self.cfg.get("in_on", True):
            return
        if time.time() < float(self._proc_next or 0.0):
            return
        pl = self.proc_loop
        if pl is not None and pl.running:
            return
        if pl is not None:
            util.log("VRChat 进程回环断了（VRChat 退出或换了音频设备）→ 重建", "warn", "audio")
            try:
                pl.stop()
            except Exception:                           # noqa: BLE001
                pass
            self.proc_loop = None
        self._start_proc_loop()

    def _cap_watch(self):
        """采集流看门狗：回调停了 2 s 以上就是流死了。

        以前没有任何代码在看这件事（|vrdub/audio/io.py| 的 Capture 既不接 finished_callback，
        也没人读 self._err）：设备被拔、独占被 VRChat 抢走、WASAPI 关流之后，
        回调彻底不来了，但界面还亮着「麦克风 开」，A/B 链安静得像没人说话，
        用户只能靠重启进程。现在发现就明确把状态改成关（网页能看见原因），再按
        3/6/9…30 s 退避自动重开。
        """
        now = time.time()
        reopen = False
        for obj, kind, label in ((self.mic_cap, "mic", "麦克风"),
                                 (self.loop_cap, "loop", "回环")):
            if obj is None:
                self._cap_fail.pop(kind, None)
                continue
            try:
                ok = obj.alive(2.0)
            except Exception:                          # noqa: BLE001
                ok = True                              # 探测本身出错不当作流死，避免误重开
            if ok:
                self._cap_fail.pop(kind, None)
                continue
            st = self._cap_fail.get(kind)
            if st is None:
                st = self._cap_fail[kind] = {"n": 0, "next": 0.0}
            if now < float(st.get("next") or 0.0):
                continue
            st["n"] += 1
            wait = min(30.0, 3.0 * st["n"])
            st["next"] = now + wait
            frames = int(getattr(obj, "frames", 0) or 0)
            util.log(f"{label}采集流断了（设备 #{obj.idx}，已收 {frames} 帧，第 {st['n']} 次）"
                     f"→ 状态改成关，{wait:.0f} 秒后自动重开", "warn", "audio")
            if kind == "mic":
                self.bus.set_mic(on=False, dev=obj.idx, reason="采集流断了（设备被拔/独占被抢），正在自动重开")
            # 连续失败 2 次以上：多半是共享 PortAudio 实例卡在主机错误（OSError -9999），
            # 单条流 start 再多次也开不出来（实测重试 72 次全败，而新进程一开就成）。
            # 这种必须整体重建 PortAudio。单个失败的当次只做 per-stream 重开。
            if st["n"] >= 2:
                reopen = True
            else:
                try:
                    (self.start_mic if kind == "mic" else self.start_loop)()
                except Exception as e:                 # noqa: BLE001
                    util.log(f"{label}重开失败：{e!r}", "warn", "audio")
        if reopen:
            util.log("采集流连续失败 → 重建 PortAudio 整体重开音频（自愈卡死的 -9999）", "warn", "audio")
            try:
                self.reopen_audio()
            except Exception as e:                     # noqa: BLE001
                util.log(f"音频自愈重开失败：{e!r}", "warn", "audio")

        # 数字静音：流活着、回调也在跑，但每块都是 -110 dB 以下的死数字（真正安静的房间
        # 也就 -85 左右，-126 这种只可能是全零）。WASAPI 在
        # 「插拔耳机、默认设备被别的程序改、共享格式变了」之后会这样：流不报错也不停，
        # 只是永远吐零。实测（2026-12-08）同一个设备重新开一条流立刻有 -46 dB，所以
        # 按「重开一次」处理——否则界面显示麦克风开着、电平条贴着底、字幕永远不出来。
        cap = self.mic_cap
        if cap is not None and bool(self.cfg.get("mic_on", True)):
            quiet = now - float(getattr(self, "_mic_loud", now))
            fx = self._mic_silent_fix
            if quiet > 8.0 and now >= float(fx.get("next") or 0.0) and int(fx.get("n", 0)) < 2:
                fx["n"] = int(fx.get("n", 0)) + 1
                fx["next"] = now + 30.0
                util.log(f"麦克风 {quiet:.0f} 秒没有任何声音（全是死数字，设备 #{cap.idx}）"
                         f"→ 重开采集流（第 {fx['n']} 次）", "warn", "audio")
                try:
                    self.start_mic()
                except Exception as e:                 # noqa: BLE001
                    util.log(f"麦克风重开失败：{e!r}", "warn", "audio")
                self._mic_loud = time.time()

    # ---------------------------------------------------------------- 内存看门狗
    # 这台机器只有 16 GB，VRChat + 本地 ASR + OCR + 两个 Qt 子进程一起跑很容易撞顶，
    # 一旦真的分配不出来就是 MemoryError 整个进程消失（网页直接打不开）。
    # 所以主动盯着自己：软线先释放能释放的，硬线自己退出让 run.bat 的循环把它拉起来。
    def _rss_mb(self):
        try:
            import ctypes
            import ctypes.wintypes as wt

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            c = PMC()
            c.cb = ctypes.sizeof(PMC)
            h = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(h, ctypes.byref(c), c.cb):
                return c.WorkingSetSize / 1048576.0
        except Exception:                       # noqa: BLE001
            pass
        return 0.0

    def _mem_watch(self):
        soft = float(self.cfg.get("mem_soft_mb", 2200.0))
        hard = float(self.cfg.get("mem_hard_mb", 3600.0))
        peak = 0.0
        while not self._stop.is_set():
            self._stop.wait(15.0)
            if self._stop.is_set():
                return
            mb = self._rss_mb()
            peak = max(peak, mb)
            if mb <= 0:
                continue
            if mb >= soft:
                freed = []
                try:
                    if self.asr.ja is not None and self.asr.ja.unload():   # 精修模型 约 1.1GB
                        freed.append("日语精修")
                except Exception:                   # noqa: BLE001
                    pass
                try:
                    if self.asr.local.unload():     # 本地识别模型 228MB
                        freed.append("本地识别")
                except Exception:                   # noqa: BLE001
                    pass
                try:
                    import gc
                    gc.collect()
                except Exception:                   # noqa: BLE001
                    pass
                util.log(f"内存 {mb:.0f}MB 偏高（峰值 {peak:.0f}MB）→ 已释放{'/'.join(freed) or '缓存'}",
                         "warn", "mem")
            if mb >= hard:
                util.log(f"内存 {mb:.0f}MB 超过硬线 {hard:.0f}MB → 主动重启后端（日志不会被清，"
                         f"run.bat 会在 2 秒内拉起）", "err", "mem")
                try:
                    self.quit()
                except Exception:                   # noqa: BLE001
                    pass
                os._exit(9)
                return
            if self.cfg.get("dbg_timing", False):
                util.log(f"内存 {mb:.0f}MB", "info", "mem")

    def _tick(self):
        last_ping = 0.0
        last_proc = 0.0
        while not self._stop.is_set():
            now = time.time()
            if now - last_proc > 2.0:
                last_proc = now
                try:
                    self._proc_watch()
                except Exception as e:                  # noqa: BLE001
                    util.log(f"进程回环守护出错：{e!r}", "warn", "audio")
                try:
                    self._cap_watch()
                except Exception as e:                  # noqa: BLE001
                    util.log(f"采集流守护出错：{e!r}", "warn", "audio")
            if now - last_ping > 5.0:
                last_ping = now
                self.hud_send({"op": "ping"})
                try:                                        # 精修模型空闲就还显存给 VRChat
                    if self.asr.idle():
                        util.log("日语精修模型空闲，已释放显存", "info", "asr.whisper")
                except Exception:                           # noqa: BLE001
                    pass
                self.danmaku_send({"op": "ping"})
                self.overlay_send({"op": "ping"})
                if self.cfg.get("hud_on", True) and self.use_hud:
                    if self.hud is None or self.hud.poll() is not None:
                        self.hud_start()
                elif self.hud is not None:
                    self.hud_stop()
                if self.cfg.get("danmaku", True) and self.use_hud:
                    if self.danmaku is None or self.danmaku.poll() is not None:
                        self.danmaku_start()
                elif self.danmaku is not None:
                    self.danmaku_stop()
                if self.cfg.get("ocr_overlay", True) and self.use_hud:
                    if self.overlay is None or self.overlay.poll() is not None:
                        self.overlay_start()
                    else:
                        self.overlay_send(self._overlay_cfg())
                elif self.overlay is not None:
                    self.overlay_stop()
                for nm, key in (("ball", "ball_on"), ("spkui", "spkui_on")):
                    st = self.ui_state(nm)
                    if bool(self.cfg.get(key, True)) and self.use_hud:
                        # alive 里算上了「窗口自己报到」（adopted）：那种窗口不归我们管，
                        # 但确实活着，不能再起一个（单实例互斥会让新的立刻退出，白起）。
                        if not st["alive"]:
                            self.ui_start(nm)
                    elif st["alive"]:
                        self.ui_stop(nm)
            time.sleep(0.25)

    # ================================================================ 小窗口
    def ui_start(self, name):
        """起一个小窗口子进程（ball=悬浮球 / spkui=说话人名单）。

        和 hud/danmaku 的区别：这两个窗口不接 stdin 管道，全部靠 HTTP 轮询后端
        （/api/state、/api/spk、/api/text_send），所以不需要 ping 保活、也不需要
        往下推配置——界面自己拉。好处是后端重启（端口不变）它们能自己缓过来。
        """
        if not self.use_hud or not childmod.exists(name):
            return False
        cur = self._ui.get(name)
        if cur is not None and cur.poll() is None:
            return True
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
        try:
            env["VRDUB_PORT"] = str(int(getattr(self.server, "port", 0)
                                       or os.environ.get("VRDUB_PORT") or 8899))
        except Exception:                               # noqa: BLE001
            pass
        try:
            log = open(os.path.join(cfgmod.OUT, name + ".log"), "ab")
            p = subprocess.Popen(childmod.argv(name), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=log,
                                 cwd=ROOT, env=env, creationflags=CREATE_NO_WINDOW)
            childmod.attach(p)
            self._ui[name] = p
            self._ui_log[name] = log
            util.log(f"{name} 起 pid={p.pid}", "info", name)
            return True
        except Exception as e:                          # noqa: BLE001
            util.log(f"{name} 起不来：{e!r}", "warn", name)
            return False

    def ui_stop(self, name):
        p = self._ui.pop(name, None)
        pid = int(getattr(p, "pid", 0) or 0)
        if p is not None:
            try:
                p.terminate()
            except Exception:                           # noqa: BLE001
                pass
            util.log(f"{name} 停", "info", name)
        else:
            # 不归我们管的（后端重启前起的那一个）：按它报到的 pid 关掉，
            # 否则开关关不掉窗口，用户会以为「这个开关没用」。
            seen = self._win_seen.get(name) or (0, 0.0)
            spid, ts = int(seen[0] or 0), float(seen[1] or 0.0)
            if spid and spid != pid and (time.time() - ts) < 6.0:
                try:
                    os.kill(spid, signal.SIGTERM)
                    util.log(f"{name} 停（接管的老窗口 pid={spid}）", "info", name)
                except Exception as e:                  # noqa: BLE001
                    util.log(f"{name} 老窗口 pid={spid} 关不掉：{e!r}", "warn", name)
        self._win_seen.pop(name, None)
        fh = self._ui_log.pop(name, None)
        if fh is not None:
            try:
                fh.close()
            except Exception:                           # noqa: BLE001
                pass

    def note_win(self, name, pid):
        """小窗口轮询时自己报个到：/api/state?win=ball&pid=12345。

        为什么不能只看 Popen：后端重启后 self._ui 是空的，可老窗口还活着（它只是轮询
        HTTP，端口没变就自己缓过来了）；只看 Popen 会判「没开」再起一个，桌面上就摞出
        好几个球。反过来，窗口自己报到的 pid 是新鲜的，就用它当真话。
        """
        if name not in ("ball", "spkui"):
            return
        try:
            pid = int(pid)
        except Exception:                               # noqa: BLE001
            return
        old = self._win_seen.get(name)
        self._win_seen[name] = (pid, time.time())
        if old is None or int(old[0]) != pid:
            util.log(f"{name} 窗口报到 pid={pid}", "info", name)

    def ui_state(self, name):
        p = self._ui.get(name)
        pid0 = int(getattr(p, "pid", 0) or 0)
        alive0 = bool(p is not None and p.poll() is None)
        seen = self._win_seen.get(name) or (0, 0.0)
        spid, ts = int(seen[0] or 0), float(seen[1] or 0.0)
        fresh = (time.time() - ts) < 6.0 and spid > 0
        # 纸片（窗口自己写的 pid 文件）比心跳可靠：收起面板时不轮询也不会误判。
        paper = 0
        try:
            paper = int(childmod.alive_pid(name) or 0)
        except Exception:                           # noqa: BLE001
            paper = 0
        live_pid = pid0 if alive0 else (spid if fresh else (paper or pid0))
        return {"on": bool(self.cfg.get(name + "_on", True)),
                "pid": live_pid,
                "alive": bool(alive0 or fresh or paper),
                "adopted": bool(not alive0 and (fresh or paper)),
                "paper": paper}

    # ================================================================ 浮窗
    def hud_start(self):
        self.hud_stop()
        if not self.use_hud:
            return
        if not childmod.exists("hud"):
            util.log("hud 子程序不在，浮窗跳过", "warn", "hud")
            return
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
        self.hud_log = open(os.path.join(cfgmod.OUT, "hud.log"), "ab")
        try:
            self.hud = subprocess.Popen(childmod.argv("hud"),
                                                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                                    stderr=self.hud_log, cwd=ROOT, env=env,
                                                    creationflags=CREATE_NO_WINDOW)
            childmod.attach(self.hud)
            self.hud_send({"op": "cfg", "alpha": int(self.cfg.get("hud_alpha", 92)),
                           "scale": int(self.cfg.get("hud_scale", 100)),
                           "rows": int(self.cfg.get("hud_rows", 8)),
                           "click": bool(self.cfg.get("hud_click", False)),
                           "x": int(self.cfg.get("hud_x", -1)),
                           "y": int(self.cfg.get("hud_y", -1))})
            self.hud_send({"op": "mic", "on": bool(self.cfg.get("mic_on", True))})
            util.log(f"浮窗起 pid={self.hud.pid}", "info", "hud")
        except Exception as e:                          # noqa: BLE001
            self.hud = None
            util.log(f"浮窗起不来：{e!r}", "warn", "hud")

    def hud_stop(self):
        if self.hud is not None:
            try:
                self.hud_send({"op": "quit"})
                self.hud.terminate()
            except Exception:
                pass
            self.hud = None

    def hud_send(self, obj):
        if self.hud is None or self.hud.stdin is None:
            return
        try:
            with self._io_lk:
                self.hud.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
                self.hud.stdin.flush()
        except Exception:
            self.hud = None

    # ---------------------------------------------------------------- C 链原位浮现
    @staticmethod
    def _dpr():
        """系统 DPI 缩放（150% → 1.5）。截图是物理像素，Qt 窗口是逻辑像素。"""
        try:
            import ctypes
            d = ctypes.windll.user32.GetDpiForSystem()
            if d:
                return float(d) / 96.0
        except Exception:                           # noqa: BLE001
            pass
        return 1.0

    def _ocr_box_screen(self, box):
        """region 相对（物理像素）→ 屏幕绝对（逻辑像素）。"""
        r = self.cfg.get("ocr_region") or [0, 0, 0, 0]
        d = self._dpr()
        b = list(box or [0, 0, 0, 0]) + [0, 0, 0, 0]
        return ((float(r[0]) + float(b[0])) / d, (float(r[1]) + float(b[1])) / d,
                float(b[2]) / d, float(b[3]) / d)

    def _overlay_cfg(self):
        return {"op": "cfg",
                "hold": float(self.cfg.get("ocr_hold", 3.5)),
                "fade": float(self.cfg.get("ocr_fade", 0.6)),
                "show_src": bool(self.cfg.get("ocr_overlay_src", True)),
                "font": int(self.cfg.get("ocr_font", 17)),
                "max_live": int(self.cfg.get("ocr_max_live", 12))}

    def overlay_start(self):
        self.overlay_stop()
        if not self.use_hud or not bool(self.cfg.get("ocr_overlay", True)):
            return
        if not childmod.exists("ocr_overlay"):
            util.log("ocr_overlay 子程序不在，原位浮现跳过", "warn", "overlay")
            return
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        self.overlay_log = open(os.path.join(cfgmod.OUT, "overlay.log"), "ab")
        try:
            self.overlay = subprocess.Popen(childmod.argv("ocr_overlay"),
                                                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                                    stderr=self.overlay_log, cwd=ROOT, env=env,
                                                    creationflags=CREATE_NO_WINDOW)
            childmod.attach(self.overlay)
            self.overlay_send(self._overlay_cfg())
            util.log(f"C 链原位浮现起 pid={self.overlay.pid}", "info", "overlay")
        except Exception as e:                      # noqa: BLE001
            self.overlay = None
            util.log(f"原位浮现起不来：{e!r}", "warn", "overlay")

    def overlay_stop(self):
        if self.overlay is not None:
            try:
                self.overlay_send({"op": "quit"})
                self.overlay.terminate()
            except Exception:
                pass
            self.overlay = None

    def overlay_send(self, obj):
        if self.overlay is None or self.overlay.stdin is None:
            return
        try:
            with self._io_lk:
                self.overlay.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
                self.overlay.stdin.flush()
        except Exception:
            self.overlay = None

    def _ocr_stable_id(self, key, box):
        """同一个屏幕位置始终用同一个 id。

        实测：同一行字被 det 切成两块、跨帧重识别一次，key 就变了 → 原位浮现会在同一处
        叠三四个气泡。这里按「框重叠 >= 50% 就算同一处」把新 key 影射回旧 id。
        """
        now = time.time()
        x, y, w, h = self._ocr_box_screen(box)
        best, best_ov = None, 0.0
        for k, (bx, by, bw, bh, ts) in list(self._ocr_ids.items()):
            if now - ts > 8.0:
                self._ocr_ids.pop(k, None)
                continue
            ix = max(0.0, min(x + w, bx + bw) - max(x, bx))
            iy = max(0.0, min(y + h, by + bh) - max(y, by))
            inter = ix * iy
            small = max(1.0, min(w * h, bw * bh))
            ov = inter / small
            if ov > best_ov:
                best, best_ov = k, ov
        if best is not None and best_ov >= 0.5:
            self._ocr_ids[best] = (x, y, w, h, now)
            return best
        self._ocr_ids[key] = (x, y, w, h, now)
        return key

    def _ocr_raw(self, items):
        """OCR 一出来就先把原文浮在原处（大约比译文早 0.2-0.4 s）。"""
        if self.overlay is None:
            return
        out = []
        for it in items or []:
            x, y, w, h = self._ocr_box_screen(it.get("box"))
            out.append({"id": self._ocr_stable_id(it.get("key"), it.get("box")),
                        "x": round(x, 1), "y": round(y, 1),
                        "w": round(w, 1), "h": round(h, 1), "src": it.get("src", "")})
        if out:
            self.overlay_send({"op": "show", "items": out})

    def _ocr_show(self, key, src, dst, box, mt_ms=None):
        """译文到位：同一个 id 就地替换成中文（气泡重新计时）。"""
        if self.overlay is None or not dst:
            return
        x, y, w, h = self._ocr_box_screen(box)
        key = self._ocr_stable_id(key, box)
        self.overlay_send({"op": "show", "items": [
            {"id": key, "x": round(x, 1), "y": round(y, 1), "w": round(w, 1),
             "h": round(h, 1), "src": src, "dst": dst}]})
        if self.cfg.get("dbg_timing"):
            cap = 0.0
            try:
                cap = float(self.ocr.stats().get("cap_ts") or 0.0)
            except Exception:                       # noqa: BLE001
                cap = 0.0
            ms = (time.time() - cap) * 1000.0 if cap else 0.0
            ocr_ms = 0.0
            try:
                s2 = self.ocr.stats()
                ocr_ms = float(s2.get("last_ms") or 0.0) + float(s2.get("last_cap_ms") or 0.0)
            except Exception:                   # noqa: BLE001
                ocr_ms = 0.0
            util.log(f"C 链抓屏→浮现 {ms:.0f}ms（识别 {ocr_ms:.0f} + 翻译 {float(mt_ms or 0):.0f}）"
                     f"框({x:.0f},{y:.0f} {w:.0f}x{h:.0f}) '{dst[:16]}'", "info", "overlay")

    # ---------------------------------------------------------------- 弹幕
    def danmaku_start(self):
        self.danmaku_stop()
        if not self.use_hud:
            return
        if not childmod.exists("danmaku"):
            util.log("danmaku 子程序不在，弹幕跳过", "warn", "danmaku")
            return
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
        self.danmaku_log = open(os.path.join(cfgmod.OUT, "danmaku.log"), "ab")
        try:
            self.danmaku = subprocess.Popen(childmod.argv("danmaku"),
                                                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                                    stderr=self.danmaku_log, cwd=ROOT, env=env,
                                                    creationflags=CREATE_NO_WINDOW)
            childmod.attach(self.danmaku)
            self.danmaku_send(self._danmaku_cfg())
            util.log(f"弹幕浮窗起 pid={self.danmaku.pid}", "info", "danmaku")
        except Exception as e:                          # noqa: BLE001
            self.danmaku = None
            util.log(f"弹幕浮窗起不来：{e!r}", "warn", "danmaku")

    def _danmaku_cfg(self):
        return {"op": "cfg",
                "lanes": int(self.cfg.get("danmaku_lanes", 4)),
                "dur_s": float(self.cfg.get("danmaku_speed", 7.0)),
                "top_ratio": float(self.cfg.get("danmaku_top", 0.12)),
                "max_live": int(self.cfg.get("danmaku_max", 6)),
                # 大小与样式：弹幕自己的旋钮，不跟字幕浮窗共用
                "scale": int(self.cfg.get("danmaku_scale", 100)),
                "alpha": int(self.cfg.get("danmaku_alpha", 100)),
                "style": str(self.cfg.get("danmaku_style", "card") or "card")}

    def danmaku_stop(self):
        if self.danmaku is not None:
            try:
                self.danmaku_send({"op": "quit"})
                self.danmaku.terminate()
            except Exception:
                pass
            self.danmaku = None

    def danmaku_send(self, obj):
        if self.danmaku is None or self.danmaku.stdin is None:
            return
        try:
            with self._io_lk:
                self.danmaku.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
                self.danmaku.stdin.flush()
        except Exception:
            self.danmaku = None

    def _fanout(self):
        """总线上所有的段/麦克风/清屏事件 → 浮窗与弹幕（同一套 stdin 协议）。"""
        sid, q = self.bus.sub()
        try:
            while not self._stop.is_set():
                try:
                    ev = q.get(timeout=0.5)
                except Exception:
                    continue
                k = ev.get("k")
                if k == "seg":
                    seg = ev.get("seg") or {}
                    lab = seg.get("spk_name") or (str(seg.get("spk")) if seg.get("spk") else "")
                    if lab and seg.get("dst"):
                        # 分人标签直接写进字幕首字：「阿明 你好啊」/「2 你好啊」——原地换字时
                        # 弹幕/浮窗走的是同 id 覆盖，所以标签是「补上去」的，不会新飘一条。
                        seg = dict(seg)
                        seg["dst"] = "%s %s" % (lab, seg["dst"])
                    self.hud_send({"op": "seg", "seg": seg})
                    if not self.cfg.get("danmaku_src", True) and seg.get("src"):
                        seg = dict(seg)
                        seg["src"] = ""          # 只要译文：副行原文关掉
                    self.danmaku_send({"op": "seg", "seg": seg})
                elif k == "mic":
                    self.hud_send({"op": "mic", "on": bool(ev.get("on", True))})
                elif k == "clear":
                    self.hud_send({"op": "clear"})
                    self.danmaku_send({"op": "clear"})
        finally:
            self.bus.unsub(sid)

    # ================================================================ 状态
    def devices(self, force: bool = False):
        """设备表（4 s 缓存）。force=True 时换子进程重新枚举，能看到刚插上的设备。"""
        t, d = self._dev_cache
        if not force and d is not None and time.time() - t < 4.0:
            return d
        if force:
            audio.invalidate_devices()
            d = audio.list_devices_fresh()
        else:
            d = audio.list_devices()
        self._dev_cache = (time.time(), d)
        return d

    @staticmethod
    def _dev_sig_of(d):
        sig = []
        for k in ("input", "output", "loop"):
            for x in (d or {}).get(k) or []:
                sig.append((k, int(x.get("i", -1)), str(x.get("name", ""))))
        return tuple(sorted(sig))

    def rescan_devices(self, notify: bool = True):
        """重新枚举设备并和上一次比：有增减就广播给网页（下拉立刻多出新设备）。"""
        old = getattr(self, "_dev_sig", None)
        if not isinstance(old, tuple):
            old = None          # 还没比过（或撞上同名方法）就当第一次
        d = self.devices(force=True)
        sig = self._dev_sig_of(d)
        self._dev_sig = sig
        added, removed = [], []
        if old is not None and sig != old:
            olds, news = set(old), set(sig)
            added = [{"kind": k, "i": i, "name": n} for (k, i, n) in (news - olds)]
            removed = [{"kind": k, "i": i, "name": n} for (k, i, n) in (olds - news)]
            if added or removed:
                bits = []
                if added:
                    bits.append("新增 " + "、".join(
                        "%s #%s %s" % (a["kind"], a["i"], a["name"]) for a in added[:4]))
                if removed:
                    bits.append("移除 " + "、".join(
                        "%s #%s %s" % (a["kind"], a["i"], a["name"]) for a in removed[:4]))
                util.log("音频设备有变化：" + "；".join(bits), "info", "audio")
                if notify:
                    try:
                        self.bus.emit("dev", {"devices": d, "added": added, "removed": removed})
                    except Exception:                 # noqa: BLE001
                        pass
        return {"ok": True, "changed": bool(added or removed), "devices": d,
                "added": added, "removed": removed}

    def _dev_report(self, d):
        """当前绑定的设备被拔了/被独占，就明确写一条日志（以前表现成「突然没声音」）。"""
        names = self.cfg.get("dev_names") or {}
        if not isinstance(names, dict):
            return
        buckets = {"in": ("input",), "out": ("output",),
                   "mon": ("output",), "loop": ("loop", "input")}
        gone = getattr(self, "_dev_gone", None)
        if gone is None:
            gone = self._dev_gone = set()
        for k, bk in buckets.items():
            nm = str(names.get(k) or "").strip()
            if not nm:
                continue
            have = any(str(x.get("name", "")).strip() == nm
                       for b in bk for x in ((d or {}).get(b) or []))
            key = (k, nm)
            if not have and key not in gone:
                gone.add(key)
                util.log("设备「%s」（%s）不在了：拔掉/换口/被别的程序独占，会先回落到可用设备，插回来自动恢复" % (nm, k),
                         "warn", "audio")
            elif have and key in gone:
                gone.discard(key)
                util.log("设备「%s」（%s）回来了" % (nm, k), "info", "audio")

    def _dev_watch(self):
        """设备看门狗：每 10 s 换进程重枚举一次音频设备。

        为什么要换进程：常驻的 PortAudio 实例只在启动时装一次 WASAPI 设备表，
        之后插上的耳机、声卡永远不会出现在下拉里（只能重启后端）。这里每 10 s
        起一个探针子进程重新枚举，变了就广播给网页，网页把下拉原地更新。
        """
        self._dev_sig = None
        self._dev_gone = set()
        while not self._stop.is_set():
            try:
                r = self.rescan_devices()
                self._dev_report(r.get("devices") or {})
            except Exception:                         # noqa: BLE001
                pass
            self._stop.wait(10.0)

    def host_cond(self):
        """机器条件（缓存 60 s）：控制台要能看到「这台机器能跑什么、选了什么」。"""
        g = getattr(self, "_host_c", None)
        if g and (time.time() - g[0]) < 60.0:
            return g[1]
        try:
            from .engines.asr import registry as asr_engines
            v = asr_engines.probe()
            v = {"cores": v.get("cores"), "ram_gb": round((v.get("ram_total_mb") or 0) / 1024.0, 1),
                 "ram_free_mb": v.get("ram_free_mb"), "vram_free_mb": v.get("vram_free_mb"),
                 "gpu": v.get("gpu")}
        except Exception:                          # noqa: BLE001
            v = {}
        self._host_c = (time.time(), v)
        return v

    def _spk_done(self, seg, nid, sim, name=""):
        """说话人算完了：补编号（+ 起过名字就带上名字）。弹幕/浮窗同 id 原地换字。"""
        try:
            kw = {"spk": int(nid), "spk_sim": round(float(sim), 2)}
            if name:
                kw["spk_name"] = str(name)
            self.bus.upd(seg, **kw)
        except Exception:                       # noqa: BLE001
            pass

    # ---------------------------------------------------------------- 分人名单
    def _spk_deco(self, st):
        """给说话人统计补一行「最近说了什么」——窗口里只有编号看不出是谁，加一句最有用。"""
        rows = (st or {}).get("list") or []
        last = {}
        try:
            segs = list(self.bus.segs)[-160:]
        except Exception:                               # noqa: BLE001
            segs = []
        for s in reversed(segs):
            k = s.get("spk")
            if not k:
                continue
            try:
                k = int(k)
            except Exception:                           # noqa: BLE001
                continue
            if k in last:
                continue
            txt = str(s.get("dst") or s.get("src") or "").strip()
            if txt:
                last[k] = txt[:40]
        for r in rows:
            try:
                r["last"] = last.get(int(r.get("id") or 0), "")
            except Exception:                           # noqa: BLE001
                r["last"] = ""
        return st

    def api_spk(self, body):
        """GET（空 body）→ 名单；POST {action: name|forget|reset, id, name}。"""
        body = body or {}
        act = str(body.get("action") or "").strip().lower()
        if act == "name":
            ok = self.spk.set_name(body.get("id"), body.get("name"))
            return {"ok": ok, "spk": self._spk_deco(self.spk.stats()),
                    "err": "" if ok else "没有这个编号"}
        if act == "forget":
            ok = self.spk.forget(body.get("id"))
            return {"ok": ok, "spk": self._spk_deco(self.spk.stats()),
                    "err": "" if ok else "没有这个编号"}
        if act == "reset":
            self.spk.reset()
            return {"ok": True, "spk": self._spk_deco(self.spk.stats())}
        return {"ok": True, "spk": self._spk_deco(self.spk.stats())}

    def api_stacks(self, body=None):
        r"""把当前所有线程的调用栈抓出来（排查「某个接口卡住」时唯一的硬证据）。

        只写文件、不打断任何线程：卡住的 handler 线程会带着它的帧留在栈里。
        """
        import sys
        import traceback
        frames = sys._current_frames()
        parts = []
        for tid, fr in frames.items():
            parts.append("=== thread %s ===" % tid)
            parts.extend(traceback.format_stack(fr))
        txt = chr(10).join(parts)
        p = os.path.join(pathmod.LOG_DIR, "stacks.txt")
        try:
            os.makedirs(pathmod.LOG_DIR, exist_ok=True)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(txt)
        except Exception:                               # noqa: BLE001
            p = ""
        return {"ok": True, "path": p, "text": txt[:6000]}

    def state(self):
        t0 = [time.time()]

        def lap(name):
            now = time.time()
            dt = (now - t0[0]) * 1000.0
            t0[0] = now
            if dt > 400:
                util.log("state 慢：%s 花了 %.0f ms" % (name, dt), "warn", "srv")

        c = cfgmod.clamp_cfg(self.cfg.all())
        segs = self.bus.segs
        devs = self.devices()
        lap("cfg+devices")
        voices = self.voice_list()
        met = {k: metrics.summarize(segs, k) for k in ("A", "B", "C")}
        lap("voices+metrics")
        spkst = self._spk_deco(self.spk.stats())
        win = {nm: self.ui_state(nm) for nm in ("ball", "spkui")}
        lap("spk+win")
        last = self.bus.recent(50)
        ocr_ready = bool(self.ocr is not None)
        ocr_stat = (self.ocr.stats() or {}) if self.ocr is not None else {}
        lap("recent+ocr")
        asrd = {"engine": self.asr.engine(), "local": self.asr.local.note,
                "sv_dir": self.asr.local.sv_dir,
                "a": self.chain_a.engine(), "b": self.chain_b.engine(),
                "pick": {lg: (self.asr.pick_local(lg)[0] or "-") for lg in ("zh", "ja")},
                "host": self.host_cond(),
                "refine": str(c.get("asr_refine", "auto")),
                "ja": (self.asr.ja.stat() if self.asr.ja is not None
                       else {"device": "-", "note": "未加载"}),
                "vram": vrammod.probe(),
                "gguf": asr_gguf.RES.info(),
                "gguf_models": asr_gguf.catalog(c)}
        lap("asr")
        logs = util.recent_logs(30)
        lap("logs")
        return {
            "ok": True, "ver": version.short(), "ver_full": version.full(),
            "frozen": version.frozen(), "pid": os.getpid(),
            "uptime_s": round(time.time() - self.t0, 1),
            "cfg": c, "devices": devs, "voices": voices,
            # 链上实时电平（dBFS）。事件通道静默时前端靠这个字段把电平条续上，
            # 否则「日志不动 + 电平不动」看起来就像后端死了。
            "levels": dict(self.bus.levels or {}),
            "voice_job": (dict(self.voice_job) if isinstance(self.voice_job, dict) else None),
            # 人设卡（预设 + 自定义口吻）。前端只读这里，不写死三张卡的名字。
            "persona": personamod.describe(),
            # 合成引擎（cloud/local）与本地档的自检（模型齐不齐、显存够不够、上次多快）
            "tts": {"engine": self.synth.engine(),
                    "local": dict(ttslocalmod.status(c),
                                  server=ttslocalmod.server_status(c))},
            "metrics": met,
            # 分人：几个簇、每簇几段、耗时（界面上的「分人」行读这个）
            "spk": spkst,
            "hud": {"on": bool(c.get("hud_on")), "pid": getattr(self.hud, "pid", 0) or 0,
                    "alive": bool(self.hud is not None and self.hud.poll() is None)},
            "danmaku": {"on": bool(c.get("danmaku")),
                        "pid": getattr(self.danmaku, "pid", 0) or 0,
                        "alive": bool(self.danmaku is not None and self.danmaku.poll() is None)},
            # 小窗口（悬浮球 / 说话人）——前端和窗口自己都读这里
            "win": win,
            # 长按说话：悬浮球靠 rec 决定按钮是「按住说话」还是「松手结束」
            "ptt": {"on": bool(c.get("ptt_on", True)),
                    "rec": self.ptt is not None,
                    "secs": round(time.time() - self._ptt_at, 1) if self.ptt is not None else 0.0,
                    "n": self._ptt_n},
            "overlay": {"on": bool(c.get("ocr_overlay")),
                        "pid": getattr(self.overlay, "pid", 0) or 0,
                        "alive": bool(self.overlay is not None and self.overlay.poll() is None),
                        "hold": float(c.get("ocr_hold", 3.5)),
                        "fade": float(c.get("ocr_fade", 0.6))},
            "ocr": {"mode": str(c.get("ocr_mode", "hotkey")),
                    "src": str(c.get("ocr_src", "auto")),
                    "on": bool(c.get("ocr_on")) and not bool(c.get("ocr_sealed")),
                    "sealed": bool(c.get("ocr_sealed")),
                    "region": list(c.get("ocr_region") or []),
                    "ready": ocr_ready,
                    "vl": int(ocr_stat.get("vl", 0)),
                    "vl_ms": float(ocr_stat.get("last_vl_ms", 0.0)),
                    "strip": bool(c.get("ocr_label_strip", False))},
            "key": dict(getattr(getattr(self, "hotkeys", None), "last", {}) or {}),
            "osc": {"on": bool(c.get("chatbox_on")), "host": c.get("osc_host"),
                    "port": c.get("osc_port"), "stat": dict(getattr(self.osc, "stat", {}) or {})},
            "last": last,
            # live：这条采集流现在真的在出数据吗（以前 bus.mic["live"] 从没人写过，
            # 于是界面永远显示「开 · 没在采音」，看着像坏了）。quiet：多少秒没有超过 -95 dB
            # 的声音，用来区分「流活着但一直死数字」和「就是没说话」。
            "mic": dict(self.bus.mic,
                        live=bool(self.mic_cap is not None and self.mic_cap.alive(2.0)),
                        quiet=round(max(0.0, time.time() - float(getattr(self, "_mic_loud", 0.0))), 1)),
            "status": dict(self.bus.status),
            # 注意：这里绝不能调 refiner()——它会把精修模型 load 进来，光是打开控制台
            # 就吃掉 1.1 GB 显存。只报「已经载着的」状态。
            "asr": asrd,
            "loop": {"src": str(c.get("loop_src", "process")),
                     "proc": str(c.get("loop_proc", "VRChat.exe")),
                     "pid": int(getattr(self.proc_loop, "pid", 0) or 0),
                     "alive": bool(self.proc_loop is not None and self.proc_loop.running),
                     "stat": dict(getattr(self.proc_loop, "stats", {}) or {})},
            "logs": logs,
        }

    def _st_event(self):
        c = cfgmod.clamp_cfg(self.cfg.all())
        segs = self.bus.segs
        self.bus.emit("st", {"cfg": c, "metrics": {k: metrics.summarize(segs, k)
                                                   for k in ("A", "B", "C")}})

    def api_metrics(self, send):
        segs = self.bus.segs
        send({"ok": True, "A": metrics.summarize(segs, "A"),
              "B": metrics.summarize(segs, "B"), "C": metrics.summarize(segs, "C"),
              "rows": self.bus.recent(50)})

    # ================================================================ 密钥
    def api_env(self, body):
        r"""看/写密钥。这是安装版里唯一必须手填的东西。

        - GET（空 body）：返回状态，密钥只给后 6 位。
        - POST {"key": "sk-...", "host": "..."}：写 %LOCALAPPDATA%\VRDub\config\.env.local
          并热生效，不用重启；exe 里永不内置任何 key。
        """
        body = body if isinstance(body, dict) else {}
        key = str(body.get("key") or "").strip()
        host = str(body.get("host") or "").strip()
        if key or host:
            cur = {}
            try:
                cur = cfgmod._load_env(pathmod.ENV_FILE) or {}
            except Exception:                       # noqa: BLE001
                cur = {}
            if key:
                cur["DASHSCOPE_TOKENPLAN_KEY"] = key
            if host:
                cur["DASHSCOPE_TOKENPLAN_BASE"] = host
            os.makedirs(pathmod.CONFIG_DIR, exist_ok=True)
            tmp = pathmod.ENV_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write("# VRDub 本地密钥（只在这台机器上，不要提交到仓库）\n")
                for k, v in cur.items():
                    fh.write(f"{k}={v}\n")
            os.replace(tmp, pathmod.ENV_FILE)
            if key:
                self.cfg.key = key
            if host:
                self.cfg.host = cfgmod._host_of(host)
            try:
                self.net.reset(host=self.cfg.host, key=self.cfg.key)
            except Exception:                       # noqa: BLE001
                pass
            util.log(f"密钥已保存到 {pathmod.ENV_FILE}（后 6 位 …{self.cfg.key[-6:]}，"
                     f"端点 {self.cfg.host}）", "info", "key")
            # 换完 key 立刻验一次，别让用户猜为什么还是没声音
            try:
                st, _ = self.net.post("/compatible-mode/v1/chat/completions",
                                      {"model": self.cfg.get("mt_model") or "qwen3.6-flash",
                                       "messages": [{"role": "user", "content": "hi"}],
                                       "max_tokens": 1, "stream": False},
                                      timeout=12.0, retries=0)
                self._key_ok = (st == 200)
                util.log(f"密钥连通性自检：HTTP {st}", "info" if st == 200 else "err", "key")
            except Exception as e:                  # noqa: BLE001
                self._key_ok = False
                util.log(f"密钥连通性自检失败：{e!r}", "err", "key")
        k = self.cfg.key or ""
        probe = getattr(self, "_key_ok", None)
        return {"ok": True, "has_key": bool(k), "tail": k[-6:] if k else "",
                "host": self.cfg.host, "path": pathmod.ENV_FILE,
                "probe": "ok" if probe is True else ("fail" if probe is False else "未测")}

    # ================================================================ 改配置
    def _gguf_fit_error(self, patch):
        """切到 GGUF 档之前先算显存：装不下就返回一段人话，装得下返回空串。"""
        pairs = []
        if "asr_engine" in patch:
            pairs.append(("asr_engine", patch.get("asr_engine")))
        for k in ("asr_engine_a", "asr_engine_b"):
            if k in patch:
                pairs.append((k, patch.get(k)))
        for k, eid in pairs:
            eid = str(eid or "")
            if eid not in asr_gguf.ENGINES:
                continue
            ok, why = asr_gguf.fits(eid)
            if not ok:
                return "%s → %s：%s" % (k, eid, why)
        return ""

    def api_cfg(self, patch):
        patch = {k: v for k, v in (patch or {}).items() if k in cfgmod.DEFAULTS}
        # 空音色等于没音色（云端 400），前端误传空串时宁可不改，也别把空值写进配置
        if "voice" in patch and not str(patch.get("voice") or "").strip():
            patch.pop("voice", None)
        # 控制台那张「识别方式（默认）」是两条链一起改的快捷方式
        if "asr_engine" in patch:
            for k in ("asr_engine_a", "asr_engine_b"):
                patch.setdefault(k, patch["asr_engine"])
        # 显存看门：装不下的档不许切（切了不是慢，是 CUDA 分配失败 + VRChat 一起掉帧，
        # 而且旧模型已经被卸掉，两条链会一起哑）。拒绝时把当前配置原样发回去，前端好回滚。
        bad = self._gguf_fit_error(patch)
        if bad:
            util.log("拒绝切档：" + bad, "warn", "cfg")
            return {"ok": False, "err": bad, "cfg": cfgmod.clamp_cfg(self.cfg.all()),
                    "vram": vrammod.probe()}
        changed = self.cfg.update(patch)
        if changed:
            cl = cfgmod.clamp_cfg(self.cfg.all())
            self.cfg.update({k: cl[k] for k in cl})
            # 用户手选设备：把名字一起记住（Windows 下次启动号码会变）
            for key, kind, nk in (("mic_dev", "in", "in"), ("out_dev", "out", "out"),
                                  ("mon_dev", "out", "mon"), ("loop_dev", "loop", "loop")):
                if key not in changed:
                    continue
                try:
                    nm = audio.name_of(kind, int(self.cfg.get(key)))
                except Exception:                       # noqa: BLE001
                    nm = ""
                if nm:
                    raw = self.cfg.get("dev_names")
                    names = dict(raw) if isinstance(raw, dict) else {}
                    names[nk] = nm
                    self.cfg.update({"dev_names": names})
            self.apply(changed)
            self._st_event()
            util.log("配置更新：" + ", ".join(f"{k}={v}" for k, v in changed.items()), "info", "cfg")
        return {"ok": True, "cfg": cfgmod.clamp_cfg(self.cfg.all())}

    def _apply_chain_gates(self, keys):
        """链开关 / 识别总闸 / 翻译总闸 / 工作模式变了：立刻把在途的活作废。

        光改配置是不够的：已经进识别队列的块、已经排队等合成的句子、
        已经塞进播放器缓冲的音频，都不会自己消失。用户按「停止」看到的
        「还在动、还在响」全部来自这里没清。
        """
        asr_on = bool(self.cfg.get("asr_on", True))
        mt_on = bool(self.cfg.get("mt_on", True))
        mic_on = bool(self.cfg.get("mic_on", True))
        out_on = bool(self.cfg.get("out_on", True))
        in_on = bool(self.cfg.get("in_on", True))
        pass_mode = str(self.cfg.get("mode", "trans")) == "pass"

        # 只在「真的关掉」的那一刻清在途。这些开关共用一条 apply 路径，翻任何一个都会
        # 重新算一遍全量状态；要是无条件清，那么「打开」也会把正在说的话砍掉，
        # 而且会在日志里刷假的「A 链已停」（实测：麦克风本来就闭着，一改 mt_on 就误报）。
        a_off = ((not out_on and "out_on" in keys)
                 or (not mic_on and "mic_on" in keys)
                 or (not asr_on and "asr_on" in keys)
                 or (pass_mode and "mode" in keys))
        b_off = ((not in_on and "in_on" in keys)
                 or (not asr_on and "asr_on" in keys))
        a_live = mic_on and asr_on and out_on and not pass_mode
        if a_off:
            why = ("麦克风闭着" if not mic_on
                   else ("识别总闸关着" if not asr_on
                         else ("直通模式（原声直通）" if pass_mode else "A 链开关关着")))
            if self.seg_a is not None:
                self.seg_a.reset()
            n = 0
            if getattr(self, "chain_a", None) is not None:
                n = self.chain_a.cancel_all("A 链停：" + why)
            if self.player is not None:
                try:
                    self.player.tts.clear()
                    self.player.mic.clear()
                except Exception:                   # noqa: BLE001
                    pass
            util.log(f"A 链已停（{why}）：在途 {n} 项作废；麦克风照采、直通照旧",
                     "info", "cfg")
        if b_off:
            why = "识别总闸关着" if not asr_on else "B 链开关关着"
            if self.seg_b is not None:
                self.seg_b.reset()
            n = 0
            if getattr(self, "chain_b", None) is not None:
                n = self.chain_b.cancel_all("B 链停：" + why)
            util.log(f"B 链已停（{why}）：在途 {n} 项作废", "info", "cfg")
        if not mt_on and "mt_on" in keys and a_live:
            # 只关翻译：识别继续，只出原文；已经排好队的日语译文必须撤掉，不然还会念出来
            n = 0
            if getattr(self, "chain_a", None) is not None:
                n = self.chain_a.cancel_all("翻译总闸关着：撤掉未播的译文")
            if self.player is not None:
                try:
                    self.player.tts.clear()
                except Exception:                   # noqa: BLE001
                    pass
            util.log(f"翻译已停：撤掉 {n} 条未播译文（识别继续，只出原文）", "info", "cfg")

    def _apply_tts_engine(self):
        """按引擎分配资源：本地 Qwen3-TTS 拉 llama-server，Piper 预载 ONNX，云端把显存还回去。"""
        eng = self.synth.engine()
        if eng == "piper":
            # Piper 是 CPU 档，用不到 llama-server：留着纯属白占 2.6 GB 显存
            try:
                ttslocalmod.server_stop()
            except Exception:                             # noqa: BLE001
                pass
            threading.Thread(target=self._warm_piper, name="piper-warm", daemon=True).start()
            return
        if eng == "local" and bool(self.cfg.get("tts_local_server", True)):
            threading.Thread(target=self._warm_tts, name="tts-warm", daemon=True).start()
        else:
            try:
                ttslocalmod.server_stop()
            except Exception:                             # noqa: BLE001
                pass

    def _warm_piper(self):
        """后台把 Piper 模型载进来：日语冷启要 9.7 s，提前付掉，用户第一句话就是热态。"""
        p = self.synth._piper()
        for lang in ("ja", "zh"):
            try:
                if ttspipermod.available(self.cfg, lang):
                    p.warm(lang)
            except Exception as e:                        # noqa: BLE001
                util.log("Piper 预载 %s 失败（%s）" % (lang, str(e)[:160]), "warn", "tts")

    def _warm_tts(self):
        """后台把常驻服务拉起来并预热：载入 3.3–4.7 s 只付一次，之后每句 1.2–3.4 s。"""
        try:
            st = ttslocalmod.server_start(self.cfg, log=util.log)
            util.log("本地 TTS 常驻服务：端口 %s，载入 %.1f s，预热 %s" % (
                st.get("port"), float(st.get("load_ms") or 0) / 1000.0,
                "完成" if st.get("warm") else "未完成"), "info", "tts")
        except Exception as e:                            # noqa: BLE001
            msg = str(e)[:200]
            lvl = "info" if "切回云端" in msg else "warn"
            util.log("本地 TTS 常驻服务没起来（%s）：本地档会退回一次性进程" % msg, lvl, "tts")

    def _warm_gguf(self):
        r"""启动就预热 GGUF 档。

        第一次载入 1.7B 要 52 s（读 1.4 GB 权重 + 建 CUDA 上下文），这一下要是等
        用户开口才发生，第一句话就会卡住半分钟。所以启动后立刻在后台载入，
        显存不够时看门会拒绝并写日志——那是启动时的正常结论，不是错误。
        """
        ea = str(self.cfg.get("asr_engine_a") or "")
        eb = str(self.cfg.get("asr_engine_b") or "")
        if ea in asr_gguf.ENGINES or eb in asr_gguf.ENGINES:
            self._apply_gguf(set())

    def _apply_gguf(self, keys):
        r"""GGUF 档的进与出：同一时刻只驻留一个模型。

        真机踩过：三引擎同时驻留时出现 12–20 s 的离群延迟（显存与上下文互相挤），
        所以这里的原则是「先卸后载」，而且只留两条链里真正在用的那一个——
        B 链（对方说话）优先，因为它的段更密。
        """
        ea = str(self.cfg.get("asr_engine_a") or "")
        eb = str(self.cfg.get("asr_engine_b") or "")
        want = [x for x in (eb, ea) if x in asr_gguf.ENGINES]
        if not want:
            had = self.asr.gguf_release("两条链都不再用 GGUF 档")
            if had:
                util.log("GGUF 显存已放掉（两条链都不再用 GGUF 档）", "info", "cfg")
            return
        keep = want[0]
        if len(set(want)) > 1:
            util.log("两条链选了不同的 GGUF 档（A=%s B=%s）：只驻留 %s，另一条链用到时会换档"
                     "（换档要 2–4 s 载入，建议两边选同一个）" % (ea, eb, keep), "warn", "cfg")
        t = threading.Thread(target=self.asr.gguf_warm, args=(keep,),
                             name="gguf-warm", daemon=True)
        t.start()

    def _mt_net(self):
        """MT 的网络客户端（批次 2.5）：mt_base 空 = 共用主 net（现状，零回归）；
        填了独立端点则走自己的 Net，密钥取 cfg.mt_key（env MT_API_KEY），空回落主 key。"""
        base = str(self.cfg.get("mt_base") or "").strip()
        if base:
            return netmod.Net("mt", cfgmod._host_of(base),
                              self.cfg.mt_key or self.cfg.key, slots=4)
        return self.net

    def apply(self, changed):
        keys = set(changed)
        if keys & {"out_dev", "mic_dev", "loop_dev", "mon_dev", "mon_on",
                    "pass_on", "pass_gain", "loop_src", "loop_proc"}:
            self.reopen_audio()
        if "in_on" in keys:
            # B 链开关不再走「整机关音频重开」（那会把 A 链的采集也一起抖一下），
            # 只按需起停回环这一路。
            if bool(self.cfg.get("in_on", True)):
                self.start_loop()
            else:
                self.stop_loop()
            util.log("B 链（对方→我）" + ("开" if self.cfg.get("in_on", True) else "关"),
                     "info", "cfg")
        if keys & {"out_on", "in_on", "asr_on", "mt_on", "mode", "mic_on"}:
            self._apply_chain_gates(keys)
        if keys & {"asr_engine", "asr_engine_a", "asr_engine_b",
                   "asr_gguf_dir", "asr_gguf_backend", "asr_gguf_hint"}:
            self._apply_gguf(keys)
        if "sv_dir" in keys:
            # 换本地 SenseVoice 权重（衍生微调版）：热卸载 → 下次用到按新目录载入。
            msg = self.asr.reload_local()
            util.log(msg, "info", "cfg")
        if keys & {"tts_engine", "tts_local_server", "tts_local_port"}:
            self._apply_tts_engine()
        if "mt_base" in keys:
            self.mt.net = self._mt_net()
            util.log("MT 端点：" + (str(self.cfg.get("mt_base")) or "共用主端点"), "info", "cfg")
        if keys & {"card", "persona_custom"}:
            if "persona_custom" in keys:
                pc = personamod.set_custom(str(self.cfg.get("persona_custom") or ""))
                util.log(f"人设口吻已更新：{'空（只用预设卡）' if not pc else str(len(pc)) + ' 字'}",
                         "info", "cfg")
            else:
                util.log(f"人设卡 → {self.cfg.get('card')}", "info", "cfg")
        if "mic_on" in keys:
            self.bus.set_mic(on=bool(self.cfg.get("mic_on", True)),
                             dev=self.cfg.get("mic_dev"), reason="")
        if self.player is not None:
            self.player.duck = float(self.cfg.get("duck", 0.0))
            self.player.gain_tts = float(self.cfg.get("gain", 1.0))
            try:
                self.player.mon_gain = float(self.cfg.get("mon_gain", 1.0))
            except Exception:
                pass
        if self.seg_a is not None and "mic_db" in keys:
            self.seg_a.thr = float(self.cfg.get("mic_db", -32))
        if self.seg_b is not None and "loop_db" in keys:
            self.seg_b.thr = float(self.cfg.get("loop_db", -24))
        if keys & {"hud_alpha", "hud_scale", "hud_rows", "hud_click", "hud_x", "hud_y", "hud_on"}:
            if self.cfg.get("hud_on", True):
                if self.hud is None:
                    self.hud_start()
                else:
                    self.hud_send({"op": "cfg", "alpha": int(self.cfg.get("hud_alpha", 92)),
                                   "scale": int(self.cfg.get("hud_scale", 100)),
                                   "rows": int(self.cfg.get("hud_rows", 8)),
                                   "click": bool(self.cfg.get("hud_click", False)),
                                   "x": int(self.cfg.get("hud_x", -1)),
                                   "y": int(self.cfg.get("hud_y", -1))})
            else:
                self.hud_stop()
        if keys & {"ocr_overlay", "ocr_overlay_src", "ocr_hold", "ocr_fade", "ocr_font",
                    "ocr_max_live", "ocr_region"}:
            if self.cfg.get("ocr_overlay", True) and self.use_hud:
                if self.overlay is None or self.overlay.poll() is not None:
                    self.overlay_start()
                else:
                    self.overlay_send(self._overlay_cfg())
            elif self.overlay is not None:
                self.overlay_stop()
            util.log("原位浮现：" + ("开" if (self.cfg.get("ocr_overlay", True) and self.overlay)
                                    else "关"), "info", "overlay")
        if keys & {"danmaku", "danmaku_speed", "danmaku_lanes", "danmaku_top",
                   "danmaku_max", "danmaku_scale", "danmaku_alpha", "danmaku_style"}:
            if self.cfg.get("danmaku", True) and self.use_hud:
                if self.danmaku is None or self.danmaku.poll() is not None:
                    self.danmaku_start()
                else:
                    self.danmaku_send(self._danmaku_cfg())
            elif self.danmaku is not None:
                self.danmaku_stop()
            util.log("弹幕浮窗：" + ("开" if self.cfg.get("danmaku", True) else "关"),
                     "info", "danmaku")
        if keys & {"ball_on", "spkui_on"}:
            for nm in ("ball", "spkui"):
                if (nm + "_on") not in keys:
                    continue
                if self.cfg.get(nm + "_on", True) and self.use_hud:
                    self.ui_start(nm)
                else:
                    self.ui_stop(nm)
                util.log(("悬浮球" if nm == "ball" else "说话人窗口")
                         + ("：开" if self.cfg.get(nm + "_on", True) else "：关"), "info", nm)
        if keys & {"chatbox_on", "chatbox_notify", "osc_host", "osc_port"}:
            self.osc.host = str(self.cfg.get("osc_host", "127.0.0.1"))
            self.osc.port = int(self.cfg.get("osc_port", 9000))
            self.osc.refresh()
            if self.osc.on:
                self.osc.start()
            util.log("chatbox 输出：" + ("开" if self.osc.on else "关"), "info", "osc")
        if "ocr_on" in keys or "ocr_region" in keys or "ocr_mode" in keys or "ocr_src" in keys:
            # ocr_mode 从 hotkey 切到 poll 必须重建：轮询线程只在 start() 里起，
            # 复用旧实例会「配置改了但一帧都不抓」（实测 10 s 零输出）。
            self.apply_ocr(force=True)

    def reopen_audio(self):
        """换设备：先把三路流全关掉、重建 PortAudio 实例，再按新设备开。

        WASAPI 在「还有别的流开着」时换设备会偶发 OSError -9999（实测），
        所以不能一路一路地 close/open，必须整体重来。
        """
        self.stop_player()
        self.stop_mic()
        self.stop_loop()
        time.sleep(0.08)
        try:
            audio.reset_pa()
        except Exception as e:                          # noqa: BLE001
            util.log(f"音频实例重建失败：{e!r}", "warn", "audio")
        self.start_player()
        self.start_mic()
        self.start_loop()

    # ================================================================ 麦克风 / 链
    def set_mic(self, on):
        self.cfg.update({"mic_on": bool(on)})
        self.bus.set_mic(on=bool(on))
        self.hud_send({"op": "mic", "on": bool(on)})
        util.log("麦克风 " + ("开" if on else "闭"), "info", "mic")
        self._st_event()
        return {"ok": True, "mic_on": bool(on)}

    def api_mic(self, body):
        return self.set_mic(bool((body or {}).get("on", not self.cfg.get("mic_on", True))))

    def api_chains(self, body):
        patch = {k: bool(v) for k, v in (body or {}).items()
                 if k in ("out_on", "in_on", "ocr_on", "asr_on", "mt_on")}
        if patch.get("ocr_on") and self.cfg.get("ocr_sealed"):
            patch.pop("ocr_on")
            util.log("C 链已封存，不开", "warn", "ocr")
        self.api_cfg(patch)
        return {"ok": True, **{k: bool(self.cfg.get(k))
                               for k in ("out_on", "in_on", "ocr_on", "asr_on", "mt_on")}}

    def api_dk_preview(self, body):
        """弹幕试放：只往总线上丢一条假段，不合成、不出声、不花钱。
        改样式/大小/透明度时用它对着屏幕调，比等自己说一句话快得多。"""
        txt = str(body.get("dst") or "").strip() or "テスト、この字幕は見えますか？"
        src = str(body.get("src") or "").strip() or "测试，这个字幕看得见吗？"
        ch = str(body.get("chain") or "A").upper()[:1]
        if ch not in ("A", "B", "C"):
            ch = "A"
        seg = self.bus.new_seg(ch, src_lang="zh", dst_lang="ja", engine="preview")
        self.bus.upd(seg, src=src, dst=txt, state="done")
        return {"ok": True, "id": seg.get("id")}

    def api_inject(self, body):
        """闭环自测：合成一句（默认中文）直接从 out_dev 播出去，让对面那条线真的收到声音。

        用途：不接真人也能验「A 链 = 麦 → 识别 → 翻译 → 日语出声」整条链路。
        """
        body = body or {}
        text = (body.get("text") or "这是回环自测，一二三四五。").strip()
        lang = body.get("lang") or "zh"
        voice = body.get("voice") or self.cfg.get("voice")
        t0 = time.time()
        # 走真链路（除 ASR 外）：翻译 → 上字幕/弹幕 → 合成 → 播进 out_dev → 发 chatbox
        dst_lang = str(self.cfg.get("dst_lang", "ja")) if lang == "zh" else "zh"
        seg = self.bus.new_seg("A", src_lang=lang, dst_lang=dst_lang, engine="inject")
        self.bus.upd(seg, src=text, state="mt")
        dst = text
        mt_ms = 0.0
        try:
            tr = self.mt.translate(text, src=lang, dst=dst_lang, card=self.cfg.get("card"),
                                   custom=str(self.cfg.get("persona_custom") or ""))
            dst = tr.get("text") or text
            mt_ms = float(tr.get("ms") or 0.0)
        except Exception as e:                          # noqa: BLE001
            util.log(f"注入翻译失败：{e!r}", "warn", "test")
        self.bus.upd(seg, dst=dst, mt_ms=round(mt_ms, 1), state="speak")
        pcm, first, total = self.synth.synth(dst, voice, dst_lang,
                                             rate=(float(self.cfg.get("speed", 1.0)) or None))
        audio_s = len(pcm) / 2.0 / 24000.0
        dev = int(body.get("dev") or 0) or self._dev("out", "out_dev", "out")
        if self.player is not None and not body.get("dev"):
            # 走播放环：和 A 链真出声同一条路（CABLE Input + 监听耳机都拿到）
            self.player.push_tts_pcm(pcm, 24000)
        else:
            threading.Thread(target=lambda: audio.play_pcm(dev, pcm, 24000,
                                                           float(self.cfg.get("gain", 1.0)),
                                                           log=util.log),
                             name="inject", daemon=True).start()
        if self.osc is not None and dst:
            # 只有「我说的话」（中文→日语）才进 chatbox；
            # 注入日语是模拟对方说话，那是 B 链的活儿，绝不能回灌聊天框。
            if lang == "zh" and str(dst_lang) != "zh":
                try:
                    self.osc.send(dst)
                except Exception:
                    pass
        e2e = (time.time() - t0) * 1000.0
        self.bus.upd(seg, state="done", tts_ms=round(first, 1), audio_ms=round(audio_s * 1000.0),
                     e2e_ms=round(e2e, 1), note="注入测试")
        res = {"ok": True, "text": text, "dst": dst, "lang": lang, "audio_s": round(audio_s, 2),
               "dev": dev, "first_pkt_ms": round(first, 1), "mt_ms": round(mt_ms, 1),
               "chatbox": bool(self.osc is not None and getattr(self.osc, "on", False)),
               "ms": round((time.time() - t0) * 1000, 1)}
        util.log(f"回环注入：{text[:20]} → {dst[:20]} → #{dev} {audio_s:.1f}s", "info", "test")
        return res

    # ---------------------------------------------------------------- 小窗口 / 打一句
    def api_win(self, body):
        """GET（空 body）→ 两个小窗口的状态；POST {name:"ball"|"spkui", on:bool} → 起/停。"""
        body = body or {}
        name = str(body.get("name") or "").strip().lower()
        if name and name not in ("ball", "spkui"):
            return {"ok": False, "err": "没有这个窗口：%s" % name}
        if name and "on" in body:
            self.api_cfg({name + "_on": bool(body.get("on"))})
        return {"ok": True, "win": {nm: self.ui_state(nm) for nm in ("ball", "spkui")}}

    def api_ptt(self, body):
        r"""悬浮球「长按说话」：start 开录、stop 停录并识别成文字，其它值当 status。

        为什么单开一条路，而不是复用 A 链：
          · A 链看 mic_on（CapsLock 闭麦），而这个按钮的语义就是「我现在就要说一句」；
          · A 链边识别边翻译边出声，这里只要**文字** —— 拿到字就塞进输入框，
            人自己瞄一眼改掉错字，再点「发送」才翻（用户 m10504 的原话：主要是为了方便改识别错的地方，
            他不怎么会打字）。
        识别引擎跟着 A 链的档走（asr_engine_a），想要更准就在控制台把 A 链切到云端 / GGUF 档，
        不为它单独加按钮（用户 m10486：「没必要再多加一个按钮」）。
        """
        body = body or {}
        act = str(body.get("action") or "status").lower()
        if not bool(self.cfg.get("ptt_on", True)) and act != "status":
            return {"ok": False, "err": "长按说话关着（配置 ptt_on）"}
        with self._ptt_lk:
            rec = self.ptt
            if act == "start":
                if rec is not None:
                    return {"ok": True, "already": True, "secs": round(time.time() - self._ptt_at, 2)}
                dev = int(self.cfg.get("ptt_dev") or 0) or self._dev("in", "mic_dev", "in")
                dname = audio.name_of("in", dev)
                rec = audio.PttRec(dev, log=util.log)
                try:
                    rec.start()
                except Exception as e:                  # noqa: BLE001
                    return {"ok": False, "dev": dev, "dev_name": dname,
                            "err": "打不开这个输入设备（#%d %s）：%s" % (dev, dname[:28], e)}
                self.ptt = rec
                self._ptt_name = dname
                self._ptt_at = time.time()
                self._ptt_watchdog(rec, float(self.cfg.get("ptt_max", 30.0)))
                return {"ok": True, "rec": True, "dev": dev, "dev_name": dname}
            if act != "stop":
                return {"ok": True, "rec": rec is not None,
                        "secs": round(time.time() - self._ptt_at, 2) if rec else 0.0,
                        "n": self._ptt_n}
            self.ptt = None
            if rec is None:
                return {"ok": False, "err": "刚才没在录（按钮状态和后端对不上了，重按一次）"}
        got = rec.stop()
        secs = float(got.get("secs") or 0.0)
        rms_db = float(got.get("rms_db") or -120.0)
        if got.get("err"):
            util.log("长按说话：录音流报错 %r" % (got.get("err"),), "warn", "ptt")
        if secs < float(self.cfg.get("ptt_min", 0.35)):
            return {"ok": False, "err": "太短了（%.2f s）：按住说话、说完再松手" % secs, "secs": round(secs, 2)}
        if rms_db < -50.0:
            # 分清「设备整体没拾音」和「只有这条流没打开」——只看 A 链已经在记的电平，
            # 不额外开设备流（用户明确不希望为了诊断去碰设备）。
            mic_db = self._recent_db("mic")
            dname = str(getattr(self, "_ptt_name", "") or "")[:28] or ("#%d" % int(rec.idx))
            extra = ""
            if mic_db is not None and mic_db > -48.0:
                extra = ("；但 A 链刚才那一路是 %.0f dBFS，同一个麦克风有声音——"
                         "说明只有长按说话这条流读到了空数据，把「麦克风」换一个设备再试" % mic_db)
            elif mic_db is not None:
                extra = "；A 链那一路同期也是 %.0f dBFS，是设备整体没拾音" % mic_db
            return {"ok": False, "secs": round(secs, 2), "rms_db": round(rms_db, 1),
                    "mic_db": mic_db, "dev_name": dname,
                    "err": "这段几乎是静音（%d dBFS，%s）%s" % (int(rms_db), dname, extra)}
        try:
            import numpy as _np
            x = got.get("pcm")
            sr = int(got.get("rate") or 48000)
            if x is None or not len(x):
                return {"ok": False, "err": "没录到东西", "secs": round(secs, 2)}
            if sr != 16000:
                x = util.resample(_np.asarray(x, dtype=_np.float32), sr, 16000)
            # 注意：上游 transcribe_fast / LocalASR.transcribe 吃的是 **int16 数组**，不是 bytes。
            # 早先这里 .tobytes() 了一下，于是 _fbank 把 bytes 当字符串转 float → ValueError
            # （而且 repr 会把整段二进制打进日志和接口返回，一条错误几十 KB）。
            pcm16 = (_np.clip(x, -1.0, 1.0) * 32767.0).astype("<i2")
            t0 = time.time()
            text, engine, ms = self.asr.transcribe_fast(pcm16, "zh", e=self.chain_a.engine())
            text = util.clean_text(text or "")
            ms = ms or round((time.time() - t0) * 1000.0, 1)
        except Exception as e:                          # noqa: BLE001
            msg = str(e)[:300]                     # 别把整段二进制 repr 塞进日志和返回体
            util.log("长按说话：识别失败 %s: %s" % (type(e).__name__, msg), "warn", "ptt")
            return {"ok": False, "err": "识别失败（%s）：%s" % (type(e).__name__, msg),
                    "secs": round(secs, 2)}
        if not text:
            util.log("长按说话：%.2f s 没听出字（%s）" % (secs, engine), "warn", "ptt")
            return {"ok": False, "secs": round(secs, 2), "rms_db": round(rms_db, 1), "engine": engine,
                    "err": "没听出字（%.1f dBFS）：凑近一点、说清楚一点再试" % rms_db}
        self._ptt_n += 1
        util.log("长按说话：%.2f s →「%s」（%s，%.0f ms）" % (secs, text[:40], engine, ms), "info", "ptt")
        return {"ok": True, "text": text, "engine": engine, "asr_ms": round(float(ms), 1),
                "secs": round(secs, 2), "rms_db": round(rms_db, 1)}

    def _ptt_watchdog(self, rec, limit):
        """按下去忘了松手也别一直占着麦克风：到 ptt_max 自动停（前端会跟着收）。"""
        def run():
            time.sleep(max(1.0, limit))
            with self._ptt_lk:
                if self.ptt is rec:
                    self.ptt = None
                else:
                    return
            try:
                got = rec.stop()
                util.log("长按说话：录到上限 %.0f s 自动停了（松手没被收到？）" % limit, "warn", "ptt")
            except Exception:                           # noqa: BLE001
                pass
        threading.Thread(target=run, name="ptt-wd", daemon=True).start()

    def api_text_send(self, body):
        r"""悬浮球里打一句中文：翻成 A 链目标语言，可选合成出声、可选发 VRChat 聊天框。

        和 api_inject 的区别：那边是「闭环自测」（固定播测试音、必发 chatbox、走 out_dev），
        这边是给人用的——参数全由调用方给，空文本直接拒，任何一个勾选关掉就真的不做。
        翻译失败**不拿中文顶上去发聊天框**：对面看不懂中文，那等于往外发垃圾。
        """
        body = body or {}
        text = re.sub(r"s+", " ", str(body.get("text") or "")).strip()
        if not text:
            return {"ok": False, "err": "空文本"}
        text = text[:400]
        dst_lang = str(body.get("lang") or self.cfg.get("dst_lang", "ja"))
        if dst_lang not in ("ja", "zh", "en", "ko"):
            dst_lang = "ja"
        src_lang = "zh"
        want_tts = bool(body.get("tts", True))
        want_cb = bool(body.get("chatbox", True))
        voice = body.get("voice") or self.cfg.get("voice")
        t0 = time.time()
        seg = self.bus.new_seg("A", src_lang=src_lang, dst_lang=dst_lang, engine="text")
        self.bus.upd(seg, src=text, state="mt")
        dst, mt_ms, err = text, 0.0, ""
        if dst_lang != src_lang:
            try:
                tr = self.mt.translate(text, src=src_lang, dst=dst_lang,
                                       card=self.cfg.get("card"),
                                       custom=str(self.cfg.get("persona_custom") or ""))
                dst = str(tr.get("text") or "").strip() or text
                mt_ms = float(tr.get("ms") or 0.0)
            except Exception as e:                      # noqa: BLE001
                err = "翻译失败：%r" % (e,)
                util.log("文字发送：" + err, "warn", "send")
        if err:
            self.bus.upd(seg, dst="", state="drop", note="翻译失败，没发出去")
            return {"ok": False, "err": err, "src": text}
        self.bus.upd(seg, dst=dst, mt_ms=round(mt_ms, 1),
                     state="speak" if want_tts else "done")
        tts_ms, audio_s, spoke = 0.0, 0.0, False
        if want_tts and dst:
            try:
                pcm, first, _total = self.synth.synth(
                    dst, voice, dst_lang, rate=(float(self.cfg.get("speed", 1.0)) or None))
                tts_ms = float(first or 0.0)
                if pcm:
                    audio_s = len(pcm) / 2.0 / 24000.0
                    if self.player is not None:
                        self.player.push_tts_pcm(pcm, 24000)
                    else:
                        dev = int(self.cfg.get("out_dev", -1))
                        threading.Thread(target=lambda: audio.play_pcm(
                            dev, pcm, 24000, float(self.cfg.get("gain", 1.0)), log=util.log),
                            name="textsend", daemon=True).start()
                    spoke = True
            except Exception as e:                      # noqa: BLE001
                err = (err + "；" if err else "") + "合成失败：%r" % (e,)
                util.log("文字发送合成失败：%r" % (e,), "warn", "send")
        sent, cb_note = False, ""
        if want_cb and dst:
            if self.osc is None or not bool(self.cfg.get("chatbox_on", True)):
                cb_note = "聊天框关着（控制台里把「聊天框」打开）"
            else:
                try:
                    self.osc.send(dst)
                    sent = True
                except Exception as e:                  # noqa: BLE001
                    cb_note = "聊天框发送失败：%r" % (e,)
        ms = (time.time() - t0) * 1000.0
        self.bus.upd(seg, state="done", tts_ms=round(tts_ms, 1), audio_ms=round(audio_s * 1000, 1),
                     e2e_ms=round(ms, 1), note="文字发送")
        util.log("文字发送：「%s」→「%s」（翻译 %.0f ms · 合成 %.0f ms · %s%s%s）"
                 % (text[:24], dst[:24], mt_ms, tts_ms,
                    "已出声" if spoke else "不出声", " · 已发聊天框" if sent else "",
                    (" · " + cb_note) if cb_note else ""), "info", "send")
        return {"ok": not err, "err": err, "src": text, "dst": dst, "lang": dst_lang,
                "mt_ms": round(mt_ms, 1), "tts_ms": round(tts_ms, 1),
                "audio_s": round(audio_s, 2), "spoke": spoke, "sent": sent,
                "cb_note": cb_note, "ms": round(ms, 1)}

    # ================================================================ 试听
    # ================================================================ 音色
    def voice_list(self):
        """控制台音色下拉的数据源：内置 4 个 + 自己克隆的。"""
        out = []
        for v in cfgmod.VOICES:
            out.append({"id": v["id"], "name": v["name"], "note": v.get("note", ""),
                        "custom": False, "model": "qwen-audio-3.0-tts-plus"})
        for v in (self.cfg.get("voices_custom") or []):
            if not isinstance(v, dict) or not v.get("id"):
                continue
            out.append({"id": str(v["id"]),
                        "name": str(v.get("name") or ("克隆 " + str(v["id"])[-6:])),
                        "note": "克隆 · " + str(v.get("model") or "").replace("qwen-audio-", ""),
                        "custom": True, "model": str(v.get("model") or "")})
        return out

    def _voice_dir(self):
        p = os.path.join(pathmod.OUT, "voice")
        os.makedirs(p, exist_ok=True)
        return p

    def api_voice_sample(self, body):
        """录一段克隆样本（默认 15 s），顺便把它转成云端要的形状。

        action=record（默认）录新的；action=play 重放上一次的样本，方便试听。
        """
        body = body or {}
        act = str(body.get("action") or "record").strip().lower()
        d = self._voice_dir()
        raw = os.path.join(d, "sample_raw.wav")
        dst = os.path.join(d, "sample.wav")
        if act == "play":
            if not os.path.exists(dst):
                return {"ok": False, "err": "还没有录音"}
            try:
                import wave
                with wave.open(dst, "rb") as w:
                    sr = w.getframerate()
                    pcm = w.readframes(w.getnframes())
                dev = self._dev("out", "mon_dev", "mon")
                threading.Thread(target=lambda: audio.play_pcm(
                    dev, pcm, sr, float(self.cfg.get("gain", 1.0)), log=util.log),
                    name="voice-play", daemon=True).start()
                return {"ok": True, "play": True, "secs": round(len(pcm) / 2.0 / sr, 2)}
            except Exception as e:                      # noqa: BLE001
                return {"ok": False, "err": "播放失败：" + repr(e)}
        try:
            secs_want = float(body.get("seconds") or 15.0)
        except Exception:                                # noqa: BLE001
            secs_want = 15.0
        secs_want = max(3.0, min(30.0, secs_want))
        dev = self._dev("in", "mic_dev", "in")
        # 录音期间把 A 链采集让出来：同一支麦上两路流，WASAPI 共享模式虽然允许，
        # 但采样率协商会互相拖（实测偶发 -9999），不如干脆让一下。
        had_mic = self.mic_cap is not None
        try:
            if had_mic:
                self.stop_mic()
            util.log("开始录音色样本 %.0f s（设备 #%d）" % (secs_want, dev), "info", "voice")
            got = audio.record(dev, secs_want, raw, log=util.log)
        except Exception as e:                          # noqa: BLE001
            util.log("录音色样本失败：%r" % (e,), "err", "voice")
            return {"ok": False, "err": "录音失败：" + repr(e)}
        finally:
            if had_mic:
                try:
                    self.start_mic()
                except Exception:                        # noqa: BLE001
                    pass
        try:
            meta = voicemod.to_clone_wav(raw, dst, sr=voicemod.SR_MIN)
        except Exception as e:                          # noqa: BLE001
            util.log("样本转码失败：%r" % (e,), "err", "voice")
            return {"ok": False, "err": "转码失败：" + repr(e), "raw": raw}
        meta.update({"ok": True, "recorded": round(got, 2), "path": dst})
        # 把这次的客观指标写在小文件里：重启后仍然知道"这份样本够不够格"，
        # 免得用户录了一段静音、半小时后点克隆，云端白跑一趟。
        try:
            with open(os.path.join(d, "sample.json"), "w", encoding="utf-8") as fh:
                json.dump({"secs": meta["secs"], "rms_db": meta["rms_db"],
                           "peak": meta["peak"], "ts": time.time()}, fh)
        except Exception:                                # noqa: BLE001
            pass
        # 顺手把「这段话听起来怎么样」报出来，前端不用自己算
        if meta["secs"] < voicemod.SEC_MIN:
            meta["hint"] = "太短了，再录长一点（≥ %.0f s）" % voicemod.SEC_MIN
        elif meta["rms_db"] < -60.0:
            # 全零/接近全零不是「声音小」，是设备根本没在工作（被静音或选错）
            meta["hint"] = ("这段几乎是数字静音（%.0f dBFS）：麦克风被静音了，或者选错了设备"
                            "——去系统音量里取消静音，或换一个输入设备再录" % meta["rms_db"])
        elif meta["rms_db"] < -34.0:
            meta["hint"] = "声音偏小（%.0f dBFS），离麦近一点或把麦克风增益调高" % meta["rms_db"]
        else:
            meta["hint"] = "可以了，点「克隆」交给云端"
        util.log("样本就绪：%.1f s / %d Hz / %.0f dBFS / 增益 %.1f×"
                 % (meta["secs"], meta["sr"], meta["rms_db"], meta["gain"]), "info", "voice")
        return meta

    def api_voice_clone(self, body):
        """启动克隆（后台线程）。body 里的 name 只是给人看的标签。"""
        body = body or {}
        job = self.voice_job if isinstance(self.voice_job, dict) else None
        if job and job.get("on"):
            return {"ok": False, "err": "上一个克隆还在跑", "job": dict(job)}
        dst = os.path.join(self._voice_dir(), "sample.wav")
        if not os.path.exists(dst):
            return {"ok": False, "err": "先录一段样本"}
        name = str(body.get("name") or "").strip()[:40]
        model = str(body.get("model") or self.cfg.get("voice_clone_model")
                    or "qwen-audio-3.0-tts-plus").strip()
        try:
            secs = float(body.get("secs") or 0.0)
        except Exception:                                # noqa: BLE001
            secs = 0.0
        self.voice_job = {"on": True, "phase": "准备", "err": "", "voice_id": "",
                          "name": name or time.strftime("克隆 %m-%d %H:%M"),
                          "model": model, "t0": time.time(), "tries": 0, "tries_max": 40}
        th = threading.Thread(target=self._voice_clone_worker,
                              args=(dst, name, model, secs), name="voice-clone", daemon=True)
        th.start()
        return {"ok": True, "job": dict(self.voice_job)}

    def _voice_clone_worker(self, path, name, model, secs):
        job = self.voice_job if isinstance(self.voice_job, dict) else {}
        try:
            meta = {}
            try:
                with open(os.path.join(os.path.dirname(path), "sample.json"),
                          "r", encoding="utf-8") as fh:
                    meta = json.load(fh) or {}
            except Exception:                            # noqa: BLE001
                meta = {}
            secs = secs or float(meta.get("secs") or 0.0)
            rms = float(meta.get("rms_db") or 0.0)
            if rms and rms < -46.0:
                raise voicemod.VoiceError(
                    "这段样本几乎是静音（%.0f dBFS）：先确认麦克风没被静音、选的是对的那个、"
                    "对着它说话再录（系统音量里取消静音，耳机上的静音键也看一眼）" % rms)
            voicemod.check_sample(path, secs=secs or None)
            job.update(phase="上传样本", tries=0)
            r = self.cloner.create(path, name=name or "vdub", target_model=model,
                                   secs_hint=secs or None)
            vid = r["voice_id"]
            job.update(voice_id=vid, phase="云端部署", endpoint=r.get("endpoint", ""))

            def prog(i, n, st):
                job.update(tries=i, tries_max=n,
                           phase="云端部署" + ((" · " + st) if st else ""))

            res = self.cloner.wait(vid, progress=prog)
            lst = [x for x in (self.cfg.get("voices_custom") or [])
                   if isinstance(x, dict) and str(x.get("id")) != vid]
            lst.append({"id": vid, "name": job.get("name") or "克隆", "model": model,
                        "ts": time.time()})
            self.api_cfg({"voices_custom": lst, "voice": vid, "voice_clone_model": model})
            job.update(on=False, phase="完成", err="",
                       msg="已切到新音色（%s）" % (res.get("status") or "OK"),
                       secs=round(time.time() - float(job.get("t0") or time.time()), 1))
            util.log("音色克隆完成：%s → 已切过去" % vid, "info", "voice")
        except Exception as e:                           # noqa: BLE001
            msg = str(e) or repr(e)
            job.update(on=False, phase="失败", err=msg[:300],
                       secs=round(time.time() - float(job.get("t0") or time.time()), 1))
            util.log("音色克隆失败：%s" % msg[:300], "err", "voice")

    def api_voice_job(self, body=None):
        job = self.voice_job if isinstance(self.voice_job, dict) else None
        return {"ok": True, "job": (dict(job) if job else None),
                "voices": self.voice_list(), "cur": str(self.cfg.get("voice") or "")}

    def api_voice_use(self, body):
        vid = str((body or {}).get("id") or "").strip()
        if not vid:
            return {"ok": False, "err": "缺 id"}
        known = {v["id"] for v in self.voice_list()}
        if vid not in known:
            return {"ok": False, "err": "不认识的音色"}
        self.api_cfg({"voice": vid})
        util.log("音色切到 %s" % vid, "info", "voice")
        return {"ok": True, "cur": vid}

    def api_voice_del(self, body):
        """从列表里删掉（云端那份也顺手删，失败不影响本地）。"""
        vid = str((body or {}).get("id") or "").strip()
        if not vid:
            return {"ok": False, "err": "缺 id"}
        lst = [x for x in (self.cfg.get("voices_custom") or [])
               if isinstance(x, dict) and str(x.get("id")) != vid]
        patch = {"voices_custom": lst}
        if str(self.cfg.get("voice") or "") == vid:
            patch["voice"] = cfgmod.VOICE_T3
        self.api_cfg(patch)
        try:
            self.cloner.remove(vid)
            util.log("云端音色已删：%s" % vid, "info", "voice")
        except Exception as e:                           # noqa: BLE001
            util.log("云端删除失败（本地已移除）：%r" % (e,), "warn", "voice")
        return {"ok": True, "voices": self.voice_list(), "cur": str(self.cfg.get("voice") or "")}

    def api_tts_local(self, body):
        """本地 TTS 档的自检 / 装参考样本 / 试一句。

        action 省略时：给了 ref 就当 set，否则当 status。
        """
        body = body or {}
        act = str(body.get("action") or ("set" if body.get("ref") else "status")).strip().lower()
        if act == "set":
            try:
                r = ttslocalmod.set_ref(self.cfg, body.get("ref"), body.get("text") or "")
            except Exception as e:                        # noqa: BLE001
                return {"ok": False, "err": str(e)[:300]}
            patch = {"tts_local_ref": r["ref"]}
            if r["text"]:
                patch["tts_local_reftext"] = r["text"]
            if body.get("engine"):
                patch["tts_engine"] = str(body["engine"])
            self.api_cfg(patch)
            util.log("本地 TTS 参考样本已装入 %s（%.2f s）" % (r["ref"], r["secs"]), "info", "tts")
            return {"ok": True, "ref": r["ref"], "secs": r["secs"], "text": r["text"],
                    "local": ttslocalmod.status(self.cfg)}
        if act in ("server_start", "server_stop"):
            try:
                r = (ttslocalmod.server_start(self.cfg) if act == "server_start"
                     else ttslocalmod.server_stop())
            except Exception as e:                        # noqa: BLE001
                return {"ok": False, "err": str(e)[:300], "local": ttslocalmod.status(self.cfg),
                        "server": ttslocalmod.server_status(self.cfg)}
            return {"ok": True, "server": r, "local": ttslocalmod.status(self.cfg)}
        if act == "preview":
            text = str(body.get("text") or "こんにちは、こっちの声はどう？").strip()
            lang = str(body.get("lang") or self.cfg.get("dst_lang", "ja"))
            info = {}
            if self.synth.engine() == "piper":
                # Piper 档没有 llama-server 可管，但这个按钮也该能试它
                if not ttspipermod.available(self.cfg, lang):
                    return {"ok": False, "engine": "piper",
                            "err": "Piper 没有 %s 的模型（models/tts/piper/）" % lang}
                t0 = time.time()
                try:
                    pcm = b"".join(self.synth.stream(text, "", lang, None, None, 30.0))
                except Exception as e:                    # noqa: BLE001
                    return {"ok": False, "err": str(e)[:300], "engine": "piper"}
                info = {"ms": int((time.time() - t0) * 1000),
                        "audio_s": round(len(pcm) / 2.0 / 24000.0, 3), "engine": "piper"}
            else:
                try:
                    pcm, info = ttslocalmod.synth(self.cfg, text, lang, log=util.log)
                except Exception as e:                    # noqa: BLE001
                    return {"ok": False, "err": str(e)[:300], "local": ttslocalmod.status(self.cfg)}
            if body.get("play", True) and pcm:
                dev = self._dev("out", "mon_dev", "mon")
                threading.Thread(target=lambda: audio.play_pcm(dev, pcm, 24000,
                                                               float(self.cfg.get("gain", 1.0)),
                                                               log=util.log),
                                 name="tts-local-test", daemon=True).start()
            return {"ok": True, "ms": info["ms"], "audio_s": info["audio_s"],
                    "synth_s": info.get("synth_s"), "gen_s": info.get("gen_s"),
                    "vocoder_s": info.get("vocoder_s"), "text": text, "lang": lang,
                    "engine": info.get("engine") or "local",
                    "ttfa_s": info.get("ttfa_s"),
                    "local": ttslocalmod.status(self.cfg),
                    "server": ttslocalmod.server_status(self.cfg)}
        return {"ok": True, "local": ttslocalmod.status(self.cfg)}

    def api_tts_test(self, body):
        body = body or {}
        text = (body.get("text") or "こんにちは、聞こえてますか。こちらはテストです。").strip()
        lang = body.get("lang") or self.cfg.get("dst_lang", "ja")
        voice = body.get("voice") or self.cfg.get("voice")
        play = bool(body.get("play", True))
        try:
            spd = float(body.get("speed") or self.cfg.get("speed", 1.0))
        except Exception:
            spd = 1.0
        rate = None if abs(spd - 1.0) < 0.02 else max(0.6, min(1.6, spd))
        t0 = time.time()
        pcm, first, total = self.synth.synth(text, voice, lang, rate=rate)
        ms = (time.time() - t0) * 1000.0
        audio_s = len(pcm) / 2.0 / 24000.0
        res = {"ok": True, "ms": round(ms, 1), "first_pkt_ms": round(first, 1),
               "audio_s": round(audio_s, 2), "text": text, "lang": lang,
               "speed": round(spd, 2), "rate": rate, "engine": self.synth.engine()}
        self.bus.emit("tts_test", res)
        util.log(f"试听：首包 {first:.0f}ms / 共 {ms:.0f}ms / {audio_s:.1f}s 音频", "info", "tts")
        if play and pcm:
            dev = self._dev("out", "mon_dev", "mon")
            threading.Thread(target=lambda: audio.play_pcm(dev, pcm, 24000,
                                                           float(self.cfg.get("gain", 1.0)),
                                                           log=util.log),
                             name="tts-test", daemon=True).start()
        return res

    # ================================================================ OCR
    def apply_ocr(self, force: bool = False):
        sealed = bool(self.cfg.get("ocr_sealed"))
        if sealed and bool(self.cfg.get("ocr_on")):
            util.log("C 链已封存（ocr_sealed），忽略 ocr_on", "warn", "ocr")
        on = (bool(self.cfg.get("ocr_on")) and not sealed
              and bool(self.cfg.get("in_on", True)))
        if force and self.ocr is not None:
            try:
                self.ocr.stop()
            except Exception:                           # noqa: BLE001
                pass
            self.ocr = None
        if on and self.ocr is None:
            try:
                from .engines.ocr.pipeline import OcrChain
                self.ocr = OcrChain(self.cfg, on_text=self.ocr_bridge.on_text,
                                    on_clear=self.ocr_bridge.on_clear, log=util.log,
                                    translator=self.mt,
                                    on_raw=self.ocr_bridge.on_raw,   # 原文先浮，不等翻译
                                    net=self.net)
                self.ocr.start()
                util.log("屏幕翻译（C 链）开", "info", "ocr")
            except Exception as e:                      # noqa: BLE001
                self.ocr = None
                util.log(f"C 链起不来：{e!r}", "err", "ocr")
        elif not on and self.ocr is not None:
            try:
                self.ocr.stop()
            except Exception:
                pass
            self.ocr = None
            util.log("屏幕翻译（C 链）停", "info", "ocr")

    def _ensure_ocr(self):
        """单帧识别 / 截图用：C 链总开关关着也要能建一个「只干这一下」的链。

        以前这里直接调 apply_ocr()，而 apply_ocr 的开链条件是
        ocr_on and in_on——C 链关着的时候 F6 只会回 ocr_not_ready，
        用户看到的就是「按了没反应」。单帧本来就该随手可用。
        """
        if self.ocr is not None:
            return self.ocr
        try:
            from .engines.ocr.pipeline import OcrChain
            self.ocr = OcrChain(self.cfg, on_text=self.ocr_bridge.on_text,
                                on_clear=self.ocr_bridge.on_clear, log=util.log,
                                translator=self.mt,
                                on_raw=self.ocr_bridge.on_raw,
                                net=self.net)
            self.ocr.start(snap_only=True)
            util.log("屏幕识别（C 链）就绪（单帧模式，不轮询）", "info", "ocr")
        except Exception as e:                      # noqa: BLE001
            self.ocr = None
            util.log(f"C 链起不来：{e!r}", "err", "ocr")
        return self.ocr

    def api_ocr_region(self, body):
        body = body or {}
        if "region" in body:
            r = [int(x) for x in (body.get("region") or [0, 0, 0, 0])][:4]
            while len(r) < 4:
                r.append(0)
            self.api_cfg({"ocr_region": r})
        self._ensure_ocr()
        crop = ""
        if self.ocr is not None:
            try:
                crop = self.ocr.capture() or ""
                self.last_crop = crop or None
            except Exception as e:                      # noqa: BLE001
                util.log(f"截图失败：{e!r}", "warn", "ocr")
        return {"ok": True, "region": self.cfg.get("ocr_region"), "crop": crop}

    def _shot_bg(self):
        try:
            r = self.api_ocr_once({})
            util.log("单帧识别：%s" % (("识别到 %d 行" % int(r.get("lines") or 0))
                                       if r.get("ok") else ("失败 %s" % r.get("error"))),
                     "info", "ocr")
        except Exception as e:                      # noqa: BLE001
            util.log(f"单帧识别异常：{e!r}", "warn", "ocr")

    def _pick_bg(self):
        try:
            r = self.api_region_pick({})
            if r.get("ok"):
                util.log("框选完成：%s" % (r.get("region"),), "info", "ocr")
            else:
                util.log("框选取消", "info", "ocr")
        except Exception as e:                      # noqa: BLE001
            util.log(f"框选异常：{e!r}", "warn", "ocr")

    def api_ocr_once(self, body):
        """只识别这一帧（快捷键 F6 / 控制台按钮）。"""
        if self.cfg.get("ocr_sealed"):
            return {"ok": False, "error": "C 链已封存（ocr_sealed=true）", "lines": 0}
        body = body or {}
        if self._ensure_ocr() is None:
            return {"ok": False, "error": "ocr_not_ready"}
        region = body.get("region")
        if not region:
            region = self.cfg.get("ocr_region") or None
        if not region or len([v for v in region if int(v or 0) > 0]) < 4:
            return {"ok": False, "error": "no_region"}
        t0 = time.perf_counter()
        try:
            lines = self.ocr.once(region=region) or []
        except Exception as e:                      # noqa: BLE001
            util.log(f"单帧识别失败：{e!r}", "warn", "ocr")
            return {"ok": False, "error": repr(e)}
        ms = (time.perf_counter() - t0) * 1000.0
        items = [{"src": l.get("text", ""), "dst": l.get("zh", ""),
                  "box": list(l.get("box") or [0, 0, 0, 0]), "lang": l.get("lang", "")}
                 for l in lines]
        return {"ok": True, "ms": round(ms, 1), "lines": len(items), "items": items}

    def api_region_pick(self, body):
        """起选区器（vrdub/ui/picker.py），用户拖好按回车后写回 cfg.ocr_region。

        选区器给的是**逻辑像素**（Qt 坐标系），cfg 里存的是**物理像素**（抓屏坐标系），
        这里按 DPI 缩放换算，否则 150% 缩放下选区会偏到右下角。
        """
        if not childmod.exists("region_picker"):
            return {"ok": False, "error": "picker_missing"}
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        out_fp = os.path.join(cfgmod.OUT, "region_pick.json")
        try:
            if os.path.exists(out_fp):
                os.remove(out_fp)
        except Exception:                       # noqa: BLE001
            pass
        try:
            pr = subprocess.run(childmod.argv("region_picker", ["--out", out_fp]),
                                capture_output=True, timeout=180,
                                cwd=ROOT, env=env)
        except Exception as e:                      # noqa: BLE001
            util.log(f"选区器起不来：{e!r}", "warn", "ocr")
            return {"ok": False, "error": repr(e)}
        out = (pr.stdout or b"").decode("utf-8", "replace").strip()
        try:
            if os.path.exists(out_fp):
                with open(out_fp, "r", encoding="utf-8") as fh:
                    out = fh.read().strip() or out
        except Exception:                       # noqa: BLE001
            pass
        line = ""
        for ln in out.splitlines():
            if ln.strip().startswith("{"):
                line = ln.strip()
        if not line:
            return {"ok": False, "cancel": True}
        try:
            region_logical = [int(round(float(v))) for v in json.loads(line).get("region", [])][:4]
        except Exception as e:                      # noqa: BLE001
            return {"ok": False, "error": f"bad_json {e!r}"}
        if len(region_logical) < 4 or region_logical[2] < 8 or region_logical[3] < 8:
            return {"ok": False, "cancel": True}
        dpr = self._dpr()
        phys = [int(round(region_logical[0] * dpr)), int(round(region_logical[1] * dpr)),
                int(round(region_logical[2] * dpr)), int(round(region_logical[3] * dpr))]
        self.api_cfg({"ocr_region": phys})
        try:
            if self.ocr is not None:
                self.ocr.set_region(*phys)
        except Exception:                           # noqa: BLE001
            pass
        util.log("C 链识别范围 → 物理 %s（逻辑 %s，dpr=%.2f）"
                 % (phys, region_logical, dpr), "info", "ocr")
        return {"ok": True, "region": phys, "logical": region_logical, "dpr": dpr}

    def api_ocr_test(self, body):
        if self.cfg.get("ocr_sealed"):
            return {"ok": False, "err": "C 链已封存（ocr_sealed=true）"}
        if self.ocr is None:
            self.apply_ocr()
        if self.ocr is None:
            return {"ok": False, "err": "C 链没起来（看日志）"}
        try:
            r = self.ocr.test() or {}
        except Exception as e:                          # noqa: BLE001
            return {"ok": False, "err": repr(e)}
        r["ok"] = True
        return r

    def api_hud(self, body):
        body = body or {}
        patch = {k: body[k] for k in ("hud_on", "hud_alpha", "hud_scale", "hud_rows",
                                      "hud_click", "hud_x", "hud_y") if k in body}
        if patch:
            self.api_cfg(patch)
        if body.get("shot"):
            self.hud_send({"op": "shot", "path": os.path.join(cfgmod.OUT, "hud.png")})
            time.sleep(0.6)
            return {"ok": True, "shot": "/shot/hud.png"}
        return {"ok": True, "hud": True}

    # ================================================================ 退出
    def quit(self):
        util.log("退出中…", "info", "boot")
        self.stopping = True
        try:
            self.hud_send({"op": "quit"})
            self.danmaku_send({"op": "quit"})
            self.overlay_send({"op": "quit"})
        except Exception:
            pass
        self.ui_stop("ball")
        self.ui_stop("spkui")
        self.hud_stop()
        self.danmaku_stop()
        self.overlay_stop()
        self.stop_mic()
        self.stop_loop()
        self.stop_player()
        if self.ocr is not None:
            try:
                self.ocr.stop()
            except Exception:
                pass
        if self.server is not None:
            self.server.stop()
        self._stop.set()
        time.sleep(0.2)
        os._exit(0)

    # ================================================================ 自检
    def run_selftest(self):
        """不起链路，把「能不能用」一次性验干净，报告写到 out/selftest.md。"""
        rows = []
        ok_all = True

        def add(name, ok, detail):
            nonlocal ok_all
            ok_all = ok_all and bool(ok)
            rows.append((name, "OK" if ok else "FAIL", detail))
            util.log(f"自检 {name}: {'OK' if ok else 'FAIL'} {detail}", "info" if ok else "err", "check")

        import platform
        import numpy as _np
        add("python", sys.version_info >= (3, 10), platform.python_version())
        add("numpy", True, _np.__version__)
        add("key", bool(self.cfg.key), ("…" + self.cfg.key[-6:]) if self.cfg.key else "缺 .env.local")
        try:
            self.asr.local.ready()
            add("local-asr", self.asr.local.ready(), self.asr.local.note)
        except Exception as e:                          # noqa: BLE001
            add("local-asr", False, repr(e))
        try:
            devs = self.devices()
            add("devices", bool(devs["input"] and devs["output"]),
                f"in {len(devs['input'])} / out {len(devs['output'])} / loop {len(devs['loop'])}")
            for k, key in (("mic", "mic_dev"), ("out", "out_dev"), ("loop", "loop_dev")):
                kd = "in" if k == "mic" else ("out" if k == "out" else "loop")
                raw = int(self.cfg.get(key) if self.cfg.get(key) is not None else -1)
                i = self._dev(kd, key, kd)
                # 自动模式（-1）只要求能解析出人在的设备；写死号码才要求号码还活着
                add("dev-" + k, i >= 0 and (raw < 0 or audio.resolve(kd, i) == i),
                    f"#{i}" + ("（自动）" if raw < 0 else ""))
        except Exception as e:                          # noqa: BLE001
            add("devices", False, repr(e))
        # 合成 → 识别 回环（同一段话，验证两端都活着）
        try:
            pcm, first, total = self.synth.synth("今日は少し遅れちゃった、ごめんね。", self.cfg.get("voice"),
                                                 "ja")
            add("tts", len(pcm) > 4000, f"首包 {first:.0f}ms / 共 {total:.0f}ms / "
                                        f"{len(pcm)/48000:.2f}s 音频")
            p = os.path.join(cfgmod.OUT, "selftest_tts.wav")
            import wave
            with wave.open(p, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(24000)
                w.writeframes(pcm)
            x = util.pcm16_to_float(pcm)
            x16 = asr_mod.as_i16(util.resample(x, 24000, 16000))
            t0 = time.time()
            r = self.asr.cloud.transcribe(x16)
            add("cloud-asr", bool(r["text"]), f"{r['ms']:.0f}ms · {r['text'][:40]}")
            if self.asr.local.ready():
                lt = self.asr.local.transcribe(x16, "ja")
                add("local-asr-run", bool(lt), f"{lt[:40]}")
        except Exception as e:                          # noqa: BLE001
            add("tts", False, repr(e))
        try:
            t0 = time.time()
            r = self.mt.translate("我今天可能要迟到十分钟，你们先开吧。", src="zh", dst="ja",
                                  card=self.cfg.get("card"),
                                  custom=str(self.cfg.get("persona_custom") or ""))
            add("mt", bool(r["text"]), f"{r['ms']:.0f}ms · {r['text'][:44]}")
        except Exception as e:                          # noqa: BLE001
            add("mt", False, repr(e))
        # 报告
        lines = ["# 自检报告 " + time.strftime("%Y-%m-%d %H:%M:%S"), "",
                 "| 项 | 结果 | 细节 |", "|---|---|---|"]
        lines += [f"| {n} | {s} | {d} |" for n, s, d in rows]
        fp = os.path.join(cfgmod.OUT, "selftest.md")
        with open(fp, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        util.log(("自检全部通过 " if ok_all else "自检有失败项 ") + fp, "info" if ok_all else "err", "check")
        print("\n".join(lines))
        return ok_all

    def run_forever(self):
        self.start()
        try:
            while True:
                line = ""
                try:
                    line = sys.stdin.readline()
                except Exception:
                    line = ""
                if not line:
                    time.sleep(0.5)
                    continue
                cmd = line.strip().lower()
                if cmd in ("q", "quit", "exit"):
                    break
                if cmd in ("m", "mic"):
                    self.set_mic(not self.cfg.get("mic_on", True))
                elif cmd in ("t", "test"):
                    self.api_tts_test({})
                elif cmd in ("c", "clear"):
                    self.bus.clear()
        except KeyboardInterrupt:
            pass
        self.quit()


_LOCK_FH = None


def _single_instance():
    """拿一把独占文件锁：拿不到 = 已经有一个 vrdub 在跑，本进程直接安静退出。

    用 HTTP 探活不够可靠——上一个进程刚被杀的瞬间端口还在 listen，
    新建的进程会误以为「已有实例」而直接退出（结果一个后端都没有）。
    """
    global _LOCK_FH
    try:
        import msvcrt
        fp = os.path.join(util.OUT, "vrdub.lock")
        fh = open(fp, "a+")
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        _LOCK_FH = fh
        return True
    except Exception:                       # noqa: BLE001
        return False


def main(argv):
    rc_child = childmod.run_if_child(argv)
    if rc_child is not None:
        return rc_child
    if os.environ.get("VRDUB_PARENT_WATCH") == "1":
        childmod.watch_parent()
    use_hud = "--no-hud" not in argv
    use_web = "--no-web" not in argv
    if "--force" not in argv and not _single_instance():
        url = "http://127.0.0.1:%d/" % srvmod.PORT
        print("已经有一个 vrdub 在跑了：%s （日志 %s）" % (url, util.OUT))
        try:
            webbrowser.open(url)
        except Exception:                   # noqa: BLE001
            pass
        return 0
    app = App(use_hud=use_hud, use_web=use_web)
    if "--selftest" in argv:
        app.run_selftest()
        return 0
    try:
        app.run_forever()
    except MemoryError:
        util.log("内存不够（MemoryError）→ 退出，交给 run.bat 的循环重启", "err", "mem")
        return 9
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
