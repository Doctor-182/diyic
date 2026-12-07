# 更新记录

格式：日期 · 版本 · 一句话。详细取舍见 docs/。

## 0.9.0-dev（开发中，2026-11 起）

首版可用的三条链，全部走云端套餐端点（识别 / 翻译 / 合成），本地只做兜底。

### 功能
- **A 链** 我说中文 → 对方听到日语，音色用 t3 克隆；说话中途就开口（投机识别 + 子句流式翻译）。
- **B 链** 对方说日语 → 我这边中文字幕；输入走 Windows 进程回环（只听 VRChat.exe），译文绝不回灌 chatbox。
- **C 链** 对方打字 → OCR 后中文浮在原气泡位置；本地 PP-OCRv4 双模型路由，认不出时用视觉模型兜底。
- **弹幕** 四种样式（卡片 / 纯描边 / 色条 / 发光）、大小与透明度可调，走独立浮窗进程。
- **闭麦** CapsLock 一键静音，浮窗右上角红字提示。
- 网页控制台（SSE 实时曲线 + 全部参数热改），无需构建步骤。

### 功能（本地 TTS 档：云 or 本地）
- **一个下拉切引擎**：`tts_engine`（`cloud` 云端 tts-plus / `local` 本地 Qwen3-TTS 1.7B），控制台「试听」卡里改完热生效。按用户口径**只给引擎这一档**，不做模型/参数面板。
- **常驻服务，模型只载入一次**：`llama-server` 的启动参数没有 `--tts-speaker-file`，但 `POST /tts` 支持按请求传 `speaker_ref_b64` + `speaker_ref_text`（build 12835 实测），所以克隆音色也能常驻。切到本地档就把服务拉起来（端口 9933），启动预热一次，之后**每句 1.15 / 2.86 / 3.43 s**（音频 1.2 / 3.7 / 6.9 s，0.63–0.95× 实时），不再每句白付 4.6 s 载入；首包≈整句（vocoder 在句末跑）。
- **服务生命周期**：`tts_local_server`（默认开）/ `tts_local_port`；切回云端、关开关、退出都会收掉；后端重启后服务成孤儿也能按端口认领（netstat 找 pid）并收掉。CLI（`llama-tts.exe`）降级为兜底，服务挂了自动退回它。
- 真机数字（t3 素材装的参考样本）：`/api/text_send` 一句 2.16 s 音频 → **tts_ms 1830.6**；`/api/tts_local` 预览 2.08 s 音频 2437 ms、4.64 s 音频 4839 ms；常驻服务载入 3.3–4.7 s（热）/ 34 s（冷读 1.5 GB）；显存 **2587 MiB**；三句日/日/中回听一字不差，声纹余弦 0.75–0.80。
- **参考样本**：28.4 s 的 t3 素材按静音切 7 段，取第 3 段 6.25 s（−18 dBFS）；文本要 SenseVoice 与 Qwen3-ASR-1.7B **逐字一致**才用。装在 `%LOCALAPPDATA%\VRDub\config\voice\ref.wav` + `ref.txt`，`POST /api/tts_local {"action":"set",...}` 可换。
- **三条踩过的坑**：默认 `-c 0` 时 vocoder 要 8.8 s（整句 59 s），精简档 `-c 1024 -ub 128 -fa on` 写死在 `build_cmd()`/`server_args()`；常驻服务自己占着那 2600 MiB，`status()` 必须把自己的份额加回「剩余显存」，否则服务一开就把自己判成「装不下」；**这份 mmproj 没有 reference encoder**，每句都打 `no reference codes … cloning from the speaker embedding only`（1.8–15 s 全打，与长度无关），克隆只走说话人向量——参考 1.8 s→15 s 的余弦只从 0.685 升到 0.813，现在这条 6.25 s 够用。
- 真值表 `tests/test_tts_local.py`（10 组 33 项：含常驻合成、边到边吐块、服务挂了退回一次性进程、按端口认领孤儿、netstat 解析）。

### 功能（sv 档与显存看门）
- **`sv` 档**：两条链的「识别」下拉多了 `SenseVoice（本地·0 显存）`。选了它就不挑档、不兜云端——用户要的就是这个模型，出不来就报空；同时立刻卸掉驻留的 GGUF，显存还回 1.4 GB。它是一直在跑的那个 SenseVoice 从「隐形兜底」变成「可以主动选」。
- **显存看门**：换档是「先卸旧的再载新的」，所以新档装不下时旧档已经没了 ⇒ 两条链一起哑。现在 `Resident.acquire()` 在 `_drop()` 之前先算账（`vrdub/vram.py` 读 nvidia-smi，缓存 2 s；每档 need = 权重 + 420 MiB 运行库/上下文，再加 256 MiB 余量），不够就**一个模型都不动**，返回人话并写日志；`/api/cfg` 把原因原样返回、配置一字不改，下拉里还会直接标「显存不够」。实测各档 need：qwen17 1861 / qwen06 1225 / fun 1264 MiB。
- **显存常驻显示**：控制台「系统」卡新增一行 `已用 / 总量（空多少）`，鼠标悬停给出整机百分比、当前驻留档、以及「装不下的档会被拒绝切」。
- **启动预热**：后端启动时若配置了 GGUF 档就在后台载入。实测第一次 1.7B **52 s**（读 1.44 GB 权重 + 建 CUDA 上下文）、0.6B 30 s，同一进程内换走再换回来只要 4.5 s —— 不预热的话第一句话会卡半分钟。显存不够时预热被看门拒绝并写日志，属正常结论。
- 真值表 `tests/test_vram_guard.py`（10 组 41 项）：need_mb 数值、阈值边界（差 17 MiB 也不给过）、`free_after_switch` 把即将卸掉的旧档算进来、拒绝时「一次模型载入都没发生」、`catalog()` 带 need_mb/fits/why、`/api/cfg` 拒绝后配置不变、`sv` 不碰 GGUF。顺带修 `catalog()` 用四舍五入后的 MB 判「有没有下载」——小于 0.05 MB 的文件会被当成没下载。

### 功能（语种探测）
- **逐段判语种，只救中文**：GGUF 档解码的同时在旁路线跑 SenseVoice 的语种头（`asr_gguf_lid`，默认 `zh`），只有明确判出中文才换提示重听一遍。411 段真实社交语料里 ja 343 / zh 53 / en 1，钉 ja 会把中文段整句翻成日语（`这里有别人的声音…` → `ここに別の人たちの声が聞こえます。`）；接上探测后中文段 CER 50.0% → 3.1%，日语段 43.3% 不动，全量中位 40.0% → 34.3%。正常段落零额外等待（探测与解码并行），只有切语种时多 ~350 ms；重听结果必须过 `lang_ok` 才采用，探测失败只记一行日志、照常出字。
- 探测头实测（200 段）：zh/yue 精确率 **100%**、召回 75%；ja 99%；**en 0–6% 不可信** ⇒ 英语不靠它，只在 `any` 模式下按「探测说 en」或「钉 ja 却整句纯拉丁」补一刀。真值表 `tests/test_gguf_lid.py` 11 组。
- 面板上给这个开关留了口子：「识别参数」卡顶部「分语种」下拉（只救中文 / 连英语也照顾 / 关），热生效。生产日志实测 1131 次命中里，**假名占 30% 以上的（= 把日语误切）0 次**，重听耗时 p50 280 ms / p90 522 ms。

### 功能（专名表）
- **专名表**（`asr_gguf_vocab`，控制台「识别参数」卡最下面那行）：把游戏名/人名喂给 GGUF 档当 vocabulary，压住 1.7B 最要命的**专名替换幻觉**（`ロックマン`→`動画`、`グラセフ`→`暮らす`、`チートコード`→`シビオット行動`、`スタミナ`→`サナミ`——语法通顺、语义全偏）。实测 `prompt` 会被抄进正文、`pnc/itn/diarize` 静默无效，**vocabulary 是唯一有效且不污染正文的偏置**。
- 规矩：只放词不放整句、2–6 条（塞不相关词会把正常句带跑）、只对 qwen17/qwen06 生效；单条 ≤24 字、最多 8 条，保存热生效。模型不认这个参数时自动退回不带词表那次重跑，不会丢段。真值表 `tests/test_gguf_vocab.py` 6 组 10 项。

### 功能（说话人分离）
- **B 链字幕前标 1/2/3**：段定稿后拿同一段音频算 192 维声纹（ECAPA VoxCeleb，`models/spk/voxceleb.onnx`，80 MB），在线聚类分人，编号走原地换字补到同一行。模型内部做不了——Qwen3-ASR 的 GGUF `roles={ASR}`，`diarize_session()` 抛 `UnsupportedRole`，`diarize="on"` 输出与关掉逐字相同；transcribe.cpp 的 Sortformer 通道要 Openresearchtools 那个 fork 的 `stt.sortformer.*` 元数据，官方 GGUF 加载报 `ModelLoadError gguf load error (status 4)`。
- 实测：空闲 77–122 ms/段（2 线程最快，4 线程反而慢），VRChat + qwen17 同跑时 385–445 ms；酒吧现场 60 段聚类，同簇余弦 p50 0.774 / 异簇 0.469，阈值 0.72 时 5 簇。`spk_th` / `spk_max` / `spk_secs` 三个旋钮热生效，A 链不挂分人。
- **名单存档**：`%LOCALAPPDATA%\VRDub\config\speakers.json`，192 维中心 + 编号 + 名字 + 段数 + 最后出现；重启不丢；起过名字的人簇满时不被淘汰，没起名且最久没出现的让位给新声音。上限从 6 提到 12（可到 24）。字幕前缀优先用名字，没名字才用编号。真值表 `tests/test_speaker.py` 29 项（含存档 round-trip）。

### 功能（悬浮球与说话人窗口）
- **桌面悬浮球**（`ball_on`）：56 px 的球，点开就地改 A 链目标语言和三个设备，还能打一句中文 → 翻译 →（可选）念出来 →（可选）发进 VRChat 聊天框，全程不占麦克风。走新接口 `POST /api/text_send`：目标语言是中文就不调翻译；**翻译失败不发聊天框**（宁可不发也不发原文）并标 drop；合成失败仍发文字；两个勾都取消只本地试译不花钱。返回体带 `mt_ms/tts_ms/audio_s`。真机实测一句「我不太会说日语，请多关照」→ `日本語あんまり話せないから、よろしくね`（mt 298.5 ms / tts 首包 834.7 ms / 音频 2.96 s）。
- **说话人窗口**（`spkui_on`）：分人单独一个框，一行一个人（`#编号 / 名字 / 段数 · 上次出现 / ×`），顶栏是开关、门限、最多几人、**合并**阈值和「全清」。起名/删人/调参全部热生效，不占控制台。
- **分人提准三件套**（默认全开）：掐静音（峰值下 28 dB / 绝对 −45 dBFS 之外不要，同人余弦 p50 0.705 → 0.78）、多样板（每簇 3 个）、双窗平均（段 ≥ 2.4 s 分两半各算一次，+80 ms 换抖动减半）。另加**碎簇合并** `spk_merge` 默认 0.70——专门收「同一个人被拆成好几个号」，必须低于 `spk_th` 0.72：新簇只在「全员都低于门限」时诞生，两个碎簇彼此常在 0.6–0.7，按 0.82 永远并不掉。真值表新增 `tests/test_text_send.py`（6 组）、`tests/test_spk_tune.py`（6 组）。

### 功能（音色与人设）
- **音色克隆**：控制台里录 10–20 秒样本 → 试听 → 克隆，10–40 秒拿到自己的日语声音；样本自动转 24 kHz 单声道并归一化，近乎静音直接拒（不花冤枉钱）。端点自适应：套餐端点没有复刻模型（404 Model not exist.）就记住并转按量端点。音色表可存 24 个、可删（本地 + 云端尽力）。
- **人设（口吻）**：三张内置卡 + 最多 1200 字自定义口吻，热生效；硬约束（全译 / 不增 / 不减 / 不省略 / 人称照原文 / 只出译文 / 禁标签）永远追加在末尾，且只作用于 A 链。
- 新增真值表 `tests/test_voices.py`（12 组，含端点记忆）、`tests/test_persona.py`。

### 功能（GGUF 本地大模型档）
- 两条链的「识别」下拉多了三个**离线档**：`qwen17`（Qwen3-ASR-1.7B Q5_K_M，1447 MB / 显存 1441 MiB）、`qwen06`（0.6B Q8_0，811 MB / 805 MiB）、`fun`（Fun-ASR-Nano-2512 Q8_0，850 MB / 844 MiB）。走 [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp) 的 CUDA/Vulkan 后端，**自带标点、Qwen 系还能判语种**——SenseVoice 这两样都没有。
- 真机对照（16 段真人日语纯对话，对云端参考）：1.7B 与 SenseVoice 的 CER 同为 29.32%，但整句全对 **3 : 0**；0.6B 36.73% / 全对 2；Fun 37.04% / 全对 2 且会把日语听成中文。VRChat 里切 `qwen17` 后现场字幕 159.8–356.3 ms、无空段（`ありえない。ねえ、これねプヨプヨするね。`）。
- **换档独占**：`asr_gguf.Resident` 带锁串行，换档先卸载旧模型再载新的（日志「GGUF 切换：卸载 X → 载入 Y」）；两条链选了不同档只驻留 B 链那个并 warn。**聊天框继承 B 链**：B 链用 GGUF 档时聊天框直接用它自己的输出，不再花云端钱重听。GGUF 档自动跳过 refine（它自带标点，anime-whisper 0.968 只会擦掉好的）。
- 运维：`tools/fetch_asr_models.py --check/--download/--runtime/--all/--proxy`（HF + GitHub release，纯标准库）；`tools/build_exe.py --with-gguf` 才把运行库与模型装进安装包（默认不带，否则包从 264 MB 涨到 1.5 GB 以上）。
- 踩过的坑写进 README §2：CUDA 版 `ggml-cuda.dll` 用裸名 `LoadLibraryA` 找 cublas，**只认 PATH**；直接摊开的 wheel 没有 dist-info 就没有 entry point，必须显式设 `TRANSCRIBE_LIBRARY`。
- 新增真值表 `tests/test_gguf_engine.py`（8 组：换档卸载、同档不重载、缺文件、解码自重复、没出字回退 local(兜底)、B 链聊天框不重听、clamp 白名单）。

### 修正（语种漂移与文档）
- **语种漂移守卫**：GGUF 档（尤其 1.7B 唱歌/叠 BGM 时）会把日语吐成英文或罗马字（极端条件实测 10 段唱段里 6 段漂移），然后被当英文翻成英文腔中文。现在出字后先过 `util.lang_why`：假名/汉字/拉丁占比不达标 → 用 SenseVoice 重听一次，重听合格就用它（`engine` 记 `local(漂移)`），不合格保留原判（**绝不变空字幕**）。判据在 **194 段极端素材上拦下 107/117 段坏输出、误杀 0 段**（21 组阈值组合结果完全一致 ⇒ 阈值不敏感，本质是「假名≈0 且拉丁占多数」）。
- **`/sil` 清理**：Fun 会把静音标记当字吐出来（`/sil`、`<sil>`、`[sil]`），`asr_gguf.tidy()` 统一抹掉并压空格；`silly`/`すし` 这类正常词不误伤。
- 新增真值表 `tests/test_drift_guard.py`（7 组 18 项：英文漂移回退、正常日语不回退、两边都漂保留原文、韩文漂移、`lang=auto` 不判、中文链漂英文、tidy 边界）。
- **文档大清理**：删掉过期的与写给你个人的（`docs/UI.md` 手写说明书、`docs/SETUP.md`、`docs/软件化路线.md`、`docs/选型-小显存方案.md`、`docs/前端AB-交接.md`、`docs/proto/` 三份向导原型、`CONTRIBUTING.md`）。选型资料合并成 `docs/识别引擎.md`（三档 GGUF + 两批实测 + 守卫 + 换机器命令 + 七条坑，选型只信这份）；`docs/PROTOCOL.md` 从 14 条路由补到全部 22 条 + SSE 八种事件 + 段 schema；`docs/待修清单.md` 只留未完成项。
- **打包入口改名副实**：`scripts\打包.bat` 以前调的是「打源码 zip 发资料」的 `tools/pack.py`（还列着已删的文件），现在真跑 `tools/build_exe.py` + `tools/build_installer.py`；`tools/pack.py` 删除（发资料式分发已废）。
- **识别口径修正 + B 链主档改成 qwen06/qwen17**：01:00–01:20 的 KTV 直播窗口全量 194 段、四家模型全上。第一版脚本漏传 language 提示，1.7B 才整段吐英文（中位 CER 100%）；补传 language=ja 后同一批素材 1.7B 中位 36.4%、整句全对 34/154、英漂 97→2、p50 158 ms——**旧结论「1.7B 唱段灾难」是测量错误，已推翻**。生产口径总表：qwen06 中位 33.3% / 全对 31 / 空 2 / 125 ms / 805 MiB；qwen17 全对 34 / 轻声层 11/19 全对 / 1441 MiB；SenseVoice 45.5% / 0 英漂（继续做兜底）；fun 唱段中位 81%（四家最差）且 29 段英漂 ⇒ **不是「听歌特化」，只当低延迟兜底档**。真值表口径不变，运行态 asr_engine_b 已切 qwen06。
- **云端空返回的重试次数定死为 2**：153 段一次就出字，重试 5 次只多救回 1 段，40 段重试用尽仍空（纯伴奏/咳嗽）⇒ 第 3 次起只烧时间和额度。
### 功能（子密钥网关）
- **给别人用但不交出主密钥**：新增 `tools/relay.py` —— 主密钥留在自己机器上，对方拿 `sub-…` 子密钥打网关；校验、路径白名单、每日配额、记账、SSE 原样转发（首块不攒包）。端点支持 `http://host:port`（`vrdub/cfg.py` 的 `_host_of()` 与 `vrdub/net.py` 的 `_parse_host()`），控制台「密钥」卡可直接填网关地址。真值表 `tests/test_relay.py` 7 组 20 项全过；本机回环实测 chat 364 ms（直连 ~340 ms）、SSE 首块 292 ms。官方原生多 key（账号+地域最多 50 把、可设 IP/模型白名单）作为首选方案写进 `docs/子密钥网关.md`。

### 功能（悬浮球长按说话）
- **「🎙 按住说话（松手出字）」**：按下开录、松手把这段转成文字**填进悬浮球的输入框**，不自动发送 —— 目的是「用嘴打字」（用户不太会敲键盘）；先选中几个字再按，识别结果直接替换那一段，所以错字也用嘴改。
- 独立录音流 `audio.PttRec`（单声道 48 k，阻塞读），**不看 `mic_on` / CapsLock 闭麦**，也不看 A 链开关；正在录时自动 A 链让开，避免同一句识别两遍。识别引擎跟 A 链的档走（`asr_engine_a`），不为它单开按钮。
- 三道便宜闸：短于 `ptt_min`(0.35 s) 判误触、低于 −50 dBFS 判静音、空结果给人话 —— 三种都不送去云端（不花钱）。`ptt_max`(30 s) 后端看门狗自动停，防止按下去忘了松手；面板同时跟状态收手。
- **静音报错会指名道姓**：报错带设备名，并拿 A 链最近 4 秒电平当参照（读已有 `_env_mic` 环形，不开新流）——「只有这条路读到空数据，换个设备」与「设备整体没拾音，去查线控静音键/麦克风杆/连接」分开写。真机实测拿到的是后者（A 链同期 −133 dBFS），所以那次的锅在设备侧不在代码侧。
- 真值表 `tests/test_ptt.py`（7 组）：闭麦照录、48 k→16 k 重采样与引擎透传、四条错误人话、`ptt_on`/`ptt_dev` 覆盖、status 无副作用、静音诊断三例、小窗口报到。

### 修正
- **长按说话读出来一片数字零（通道口径和 A 链不一致）**：`audio.PttRec.start()` 早先写死单声道，而 A 链 `Capture.start()` 用 `max(1, min(2, 设备最大输入通道))` —— 同一台设备两条流参数不同，实测 `#22 麦克风` 这条流恒为 −140 dBFS。现在两边同口径，并复用同一套开流退避重试。顺带确认：Windows 侧该设备没静音（COM 只读探测 `IAudioEndpointVolume`：麦克风 mute=False / vol=59.6%，阵列 vol=93），但 PortAudio 读到的仍是数字零 ⇒ 那是物理侧（线控静音键/杆是否抬起/连接方式/被独占）的事。
- **桌面上会摞出八个悬浮球**：后端重启后 `self._ui` 是空的，而老窗口只是轮询 HTTP、端口没变就自己缓过来，于是后端又起一个，重启八次就八个球（实测一次清掉 8 个 pythonw）。两道闸：①`child.one(tag)` 用 Windows 命名互斥体做单实例（`CreateMutexW` 拿到 `ERROR_ALREADY_EXISTS` 就安静退出）；②窗口在 `config/win-<tag>.pid` 留 pid 纸片，`ui_state()` 用 `OpenProcess(SYNCHRONIZE)` + 镜像名校验判断它真活着，认领老窗口（`adopted: true`）而不是再起一个；关开关时按纸片上的 pid 把接管的老窗口也收掉。为什么不能只靠心跳：面板收起时窗口不轮询 `/api/state`，心跳会过期。实测重启前后同一个 pid=33232、球进程数恒为 1。
- **本地合成整句不出声（`ValueError('buffer size must be a multiple of element size')`）**：`llama-server` 的 `/tts` 是 HTTP 分块回来的，块长可能是奇数，等于把一个 int16 采样劈成两半，`np.frombuffer` 当场抛异常 → A 链那段记「合成失败」、一句都放不出来。**不是精简参数的锅**：服务端日志里 `truncated = 1` 一次都没出现。两头焊死——`tts_local._even_pieces()` 在源头按采样边界切（留 1 字节 carry），`util.pcm16_to_float()` 对奇数长度丢掉最后半个采样。
- **切回云端不再留着 2.6 GB 显存不放**：载入要 3–33 s，而老代码只在进程已存在时才 kill —— 用户在「载入途中」切回云端，stop 什么都找不到就返回，服务随后自己起来赖着不走。改成 `_srv["want"]` 意图标志：`server_start()` 进门置 True、轮询每圈与预热前各判一次，发现已切回就 `proc.kill()` 并抛「引擎已切回云端，服务撤掉了」；`server_stop()` 先置 False。后端启动时按引擎状态对账（云端档会主动 `server_stop()` 收孤儿），网页「试听」卡还多了一个**卸载本地服务**按钮。实测竞态场景 16 s 内进程数恒 0，日志留「已停（载入途中切回云端，显存还回去了）」。真值表 `tests/test_tts_local.py` 11 组 41 项。
- **本地合成的速度要照着 GPU 占用看**：同一句 3.5 s 音频，GPU 空闲 1.85 s、VRChat 在世界里（占用 73%）4.9–5.2 s —— 显存够不等于快。`vram.probe()` 现在顺手读 `utilization.gpu`，`status()` 在 ≥25% 时直接写「GPU 正忙（N%）：本地合成会慢 2–3 倍，云端那档反而更快」。
- **控制台整片卡死（/api/state 无响应、网页每 3 秒重连、子窗口自杀重启）**：`asr_gguf.Resident.acquire()` 载模型时一直握着锁（CUDA 首次 JIT 实测握 59 s），而 `Resident.info()` 用 `with self._lock` 报状态，于是每个 `/api/state` 都排在锁后面一起卡死。改成 `info()` 非阻塞（`acquire(blocking=False)`，拿不到就回上次快照 + `busy:true`）。取证靠新加的 `GET /api/stacks`（把所有线程调用栈写进 `%LOCALAPPDATA%\VRDub\logs\stacks.txt`）；`state()` 另加分段计时，>400 ms 写 warn「state 慢：X 花了 N ms」。
- **控制台不再「一直重连」**：`tryState` 连上后端后会调 `loadKey()` 拉密钥状态，可它当时被写在 `bind()` 里（局部函数），从外面调是 `ReferenceError`；这个异常被 `fetch` 的 `.catch` 吃掉，被当成「后端连不上」→ 每 3 秒重试一次、每次重开一条事件通道，服务端日志里就是开-关成对地涨、界面永远停在「重连中…」。修法：`renderKey`/`loadKey` 提到模块作用域；`tryState` 拿到 `/api/state` 之后的界面初始化整段套 `try/catch`，出 bug 只报错、不再回落到「连不上」重试；另加 `window.onerror` / `unhandledrejection` 上报到 `/api/clientlog`。实测：新建无头浏览器挂 20 秒只有 1 次打开、0 次关闭（此前 3 秒一次）。
- **识别没出字不再假装 done**：云端整段没出字（线上实测 `ali HTTP 400: {}`，一次能连丢十几段）先用本地兜一次；本地也没字就把段落标 `drop` 并写明原因，不再以空 `src/dst` 的 `done` 静默收尾。真值表 `tests/test_empty_asr.py` 4 组全过。
- **开关关得干净了**：新增识别总闸 `asr_on` 与翻译总闸 `mt_on`（前端「总闸」行，热生效不落盘）；A 链在采集出口加硬闸，关掉即不采集不识别；`mode=pass`（直通）终于真的直通；改开关那一刻三层队列（识别 / 待播 / 播放缓冲）里的在途全部作废并留 `drop` 原因。真值表 `tests/test_gates.py` 7 组全过。

### 交付（打包成软件）
- **安装包**：PyInstaller onedir + Inno Setup，单文件 installer 264.5 MB，装完 591 MB，内置 252.7 MB 识别模型；朋友双击装完即可运行，不需要 Python / pip / PYTHONPATH。
- **密钥面板**：网页控制台底部填 key → 写 `%LOCALAPPDATA%\VRDub\config\.env.local` 并当场自检；exe 与仓库里永远没有 key。
- **子进程调度**：hud / 弹幕 / OCR 浮窗统一走 `VRDub.exe --child <名字>`，打包后不闪黑框、不依赖外部 python。

### 工程
- 配置与日志搬到 `%LOCALAPPDATA%\VRDub\`（config / logs / cache / out / recordings），程序目录只读也能跑；老配置首次启动自动迁移。
- 依赖与模型路径全部相对程序目录，不再引用任何本机绝对路径。
- 启动脚本统一走 `scripts\_env.bat` 探测解释器（VRDUB_PYTHON → .runtime → py -3.12 → python）。
- 日志 8 MB × 1 份自动轮转；单实例文件锁；内存看门狗（900 MB 放模型 / 1500 MB 自杀重启）。

# 2026-12-07 · 空音色不再让 TTS 每句都 400
### 修正（空音色 = 每句都 400）
- **现象**：12-07 21:32 起 A 链每句话都失败，日志里是云端 TTS 回的 InvalidParameter + Request voice is invalid!；字幕照出、听起来像网络挂了，其实是 settings.json 里 voice 为空字符串
- **三道防线**：Cfg._read() 读完立刻过 clamp_cfg（空/纯空白音色回落默认 t3，且把修好的值写回磁盘）；Synth._body() 发请求前再兜一层（参数空 → 配置音色 → VOICE_T3）；/api/cfg 收到空音色补丁直接丢弃，不写进配置
- **真值表** tests/test_voice_guard.py 8 项全过（空串 / 纯空白 / 合法 id / 局部 dict 不硬塞 / 请求体三层兜底）；全量 24 个脚本 23 通，唯一失败是 test_gguf_engine 的显存环境（空 1030 MiB 装不下 qwen17）

