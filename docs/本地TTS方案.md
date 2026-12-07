# 本地 TTS 方案调研（2026-12-07）

## 1.结论先行

- **结论一**：当前默认的云端 `qwen-audio-3.0-tts-plus`（音色 `t3`）在**延迟**上仍是最优：首包 `702–890 ms`、总时长 `0.98–2.8 s`、**0 显存**
- **结论二**：本机已有一套本地 `Qwen3-TTS-1.7B`（GGUF + `llama-server`），**质量更高但延迟更差**：每句合成 `1.15–3.43 s`、首音等于整句、要 `2.6 GB` 显存 ⇒ 现在 `fits=false`（空闲 `1269 MiB`）
- **结论三**：本地方案里唯一能同时满足「日语可用 + 克隆音色 + 首音 `300 ms` + 显存 `1.8 GB`」的是 `HaujetZhao/Qwen3-TTS-GGUF` 那套**流式解码**改造，代价是重新导出模型 + 独立二进制 + 集成工作量
- **结论四**：`t3` 音色与项目里录的参考音 `ref.wav` **并不像**（声纹余弦 `0.28–0.32`），本地克隆版反而 `0.86`。若目标是「像我/像某人」，本地克隆在音色相似度上完胜云端

## 2.机器与预算

| 项目 | 真值 | 说明 |
| --- | --- | --- |
| 显卡 | `NVIDIA GeForce RTX 5060 Laptop GPU` | 驱动 `610.88` |
| 显存 | 总 `8151 MiB` / 已用 `6631` / 空闲 `1269` | 已用含 `VRChat`、`Qwen3-ASR-1.7B`、系统桌面 |
| 可腾出的显存 | 约 `1441 MiB` | 把 `ASR` 从 `qwen17` 换成 `SenseVoice`（`CPU`、`0` 显存） |
| 腾出后空闲 | 约 `2710 MiB` | 刚好够现在这套本地 `TTS`（`need_mb 2600`） |
| 系统 `Python` | `3.12`（`C:\Users\Lenovo\AppData\Local\Programs\Python\Python312\python.exe`） | 没有 `torch`，三方库在 `.pylibs` |
| `llama.cpp` | `1.1.0-dev build 12835 commit dc8e7ebf5` | `D:\tools\llama-cuda`，含 `llama-server`、`llama-tts`、`llama-mtmd-cli` |

## 3.本机已有资产

| 资产 | 路径 | 体积 | 现状 |
| --- | --- | --- | --- |
| `Qwen3-TTS-1.7B-Base` `GGUF` | `models/tts/qwen3-tts-1.7b-base/` | `988 MB` + `425.7 MB` `mmproj` | 已接入 `vrdub/engines/tts/local.py`，可克隆，**非流式** |
| `llama.cpp` 工具链 | `D:\tools\llama-cuda` | — | `llama-server` 的 `POST /tts` 支持 `speaker_ref_b64`、`stream:true` |
| `Kokoro` 多语 | `D:\asr-lab\tts\kokoro-multi-lang-v1_1` | `310.5 MB` | 中文可用，**日语崩**（实测假名全错） |
| `Piper` 日语 | `D:\asr-lab\tts\piper\ja.onnx` | `73.2 MB` | 可用，热态 `RTF 0.29–0.69`、`CER 2–6%`、`2` 个音色、无克隆 |
| `Piper` 中文 | `D:\asr-lab\tts\piper\zh.onnx` | `60.3 MB` | 可用，热态 `RTF 0.038–0.053`（`0.11–0.15 s` 出整句） |
| `sherpa-onnx supertonic-3` | `D:\asr-lab\tts\sherpa-onnx-supertonic-3-tts-int8-2026-05-11` | `139 MB` | 日语 `RTF 1.18`、中文崩（`CER 0.92`） |
| `sherpa-onnx zipvoice-distill` | `D:\asr-lab\tts\sherpa-onnx-zipvoice-distill-int8-zh-en-emilia` | `158 MB` | 只有中英，无日语 |
| `sherpa_onnx` 运行库 | `D:\asr-lab\pylibs_tts` | — | `2.0.3` |
| `piper_tts` 运行库 | `D:\asr-lab\pylibs_piper` | — | `1.8.0` + `pyopenjtalk_plus` + `sudachi` |

## 4.实测数据

### 4.1本地 `Qwen3-TTS-1.7B`（本项目）

| 指标 | 实测 | 备注 |
| --- | --- | --- |
| 每句耗时 | `1.15–3.43 s` | `vrdub/engines/tts/local.py` 记录 |
| 首音延迟 | 约等于整句 | `vocoder` 句末才跑，`stream:true` 只是接口留着 |
| 跨语种克隆 | `CER 0%` | 日语发音正确 |
| 音色余弦 | `0.86` | 对 `ref.wav` |
| `CLI` 单句 | `4.6 s` 载入开销 | 服务常驻可免 |
| 显存 | 需 `2600 MB` | 现空闲 `1269` ⇒ 载不进来 |

### 4.2本地其它引擎（`D:\asr-lab\runs\tts`）

| 引擎 | 语种 | `RTF` | 首音 | `CER` | 克隆 | 评价 |
| --- | --- | --- | --- | --- | --- | --- |
| `Piper` | 日语 | `0.29–0.69`（热态） | 整句 `0.69–1.56 s` | `2–6%` | 否 | 冷启 `1.07–9.7 s`，机械音 |
| `Piper` | 中文 | `0.038–0.053`（热态） | 整句 `0.11–0.15 s` | `0–10%` | 否 | 极快，多音字偶错 |
| `Kokoro` | 中文 | `0.9–1.1` | 一句一段 | `0` | 否 | 慢但准 |
| `Kokoro` | 日语 | — | — | 崩 | 否 | 不可用 |
| `Supertonic-3` | 日语 | `1.18` | 一句一段 | `4.8%` | 否 | 慢 |
| `Supertonic-3` | 中文 | — | — | `0.92` | 否 | 不可用 |

### 4.3云端对照（`t3`）

| 文本 | 首包 | 总时长 | 音色余弦 | `CER` |
| --- | --- | --- | --- | --- |
| 日语 `28` 字 | `627 ms` | `1127 ms` | `0.771` | `0` |
| 中文 `13` 字 | `406 ms` | `476 ms` | `0.766` | `0` |

`2026-12-08` 用 `models/spk/voxceleb.onnx` 复测（同一把 `ref.wav`、同一套 `Speaker.embed`）：`t3` 与参考音的余弦是 `0.77`，不是早期记录的 `0.28–0.32`。早期那组读数本次无法复现，以本表为准

## 5.候选方案对照

| 方案 | 语种含日语 | 克隆 | 首音 | `RTF` | 显存 | 依赖 | 集成成本 | 判断 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 云端 `qwen3-tts-plus` `t3` | 是 | 固定音色 | `0.7–0.9 s` | 实时 | `0` | 网络 | 已完成 | 延迟最优，音色不像参考 |
| 本机 `Qwen3-TTS` `GGUF` | 是 | 是 | 整句 | `2.5` | `2600 MB` | 已有 | 已完成 | 质量好、太慢 |
| `Qwen3-TTS-GGUF` 流式版 | 是 | 是 | `≤300 ms` | `0.35` | `1800 MB` | 需重导出 | 中（1–2 天） | 唯一能满足本地的路线 |
| `Qwen3-TTS-0.6B` | 是 | 是 | 同上 | 略快 | `1300 MB` | 同上 | 中 | 省显存，速度瓶颈不在参数量 |
| `Piper` | 是 | 否 | 整句（中文 `0.11 s`） | `0.04` 中文 / `0.3–0.7` 日语 | `0` | 已有 | 低 | 超低延迟兜底，音色机械 |
| `Style-Bert-VITS2` | 是（模型多） | 需微调 | 一句 | `0.12` | `1000 MB` | `torch` | 高 | 日语自然度最高，不能零样本克隆 |
| `AivisSpeech` | 是 | 需微调 | 一句 | `0.3–0.5`（`CPU`） | `0` | 引擎安装 | 中 | `VOICEVOX` 兼容，音色固定 |
| `CosyVoice3-0.5B` | 是 | 是 | 流式 | `0.3` 级 | `2500 MB` | `torch` | 高 | 多方言，工程重 |
| `GPT-SoVITS` | 是 | 是（需 `1 min` 语料） | 整句 | `0.2` 级 | `2000 MB` | `torch` | 高 | 音色复刻强，延迟差 |
| `Fish` `S1` | 是 | 是 | 整句 | — | 大 | 重 | 高 | 质量好，不适合实时 |
| `IndexTTS` `2.5` | 是（`42K` 小时） | 是 | 整句 | — | 大 | 重 | 高 | 论文级，工程最重 |
| `VoxCPM2` | 是 | 是 | 流式 | `0.30@4090` | `8000 MB` | 重 | 高 | 本机显存不够 |
| `VibeVoice-Realtime-0.5B` | 是（`9` 语种） | 否 | `300 ms` | — | `2000 MB` 级 | `torch` | 高 | 英文为主 |
| `MeloTTS` | 是 | 否 | 一句 | `0.3` 级 | `0` | 轻 | 低 | 音质一般 |
| `Chatterbox` | — | — | — | — | — | — | — | `2026-08` 停止维护，不考虑 |
| `ZipVoice` `GGUF` | 否（中英） | 是 | — | — | `158 MB` | 轻 | 低 | 日语不支持 |

## 6.三条落地路线

### 6.1路线 `A`：云端继续主力（零改动）

- 保持现状：`tts_engine=cloud` + `t3`
- 代价：音色接近参考音（余弦 `0.77`，略低于本地克隆的 `0.82`），离线不可用，按量计费
- 收益：首包 `0.7–0.9 s`，显存 `0`

### 6.2路线 `B`：本地流式 `Qwen3-TTS`（推荐给「要音色像」的目标）

- 做三件事：下载官方 `Qwen3-TTS-12Hz-1.7B-Base` 完整权重（约 `3.6 GB`）→ 用 `HaujetZhao/Qwen3-TTS-GGUF` 的导出脚本拆出 `Encoder`、`Talker`、`Predictor`、`Decoder` 四个组件 → 换该项目的流式服务端，把 `vrdub/engines/tts/local.py` 的 `server_speak` 改成真流式接收
- 显存：`1800 MB`（`0.6B` 版 `1300 MB`），必须同时把 `ASR` 固定在 `SenseVoice`（`CPU`）
- 收益：首音 `≤300 ms`、`RTF 0.35`、音色余弦 `0.86`
- 风险：导出链路要 `torch`（需装到独立 `.pylibs_tts`）、`b10621` 二进制与我们现有 `12835` 不同源

### 6.3路线 `C`：本地极速兜底（`Piper`）

- 直接复用 `D:\asr-lab\tts\piper\ja.onnx` + `pylibs_piper`
- 收益：中文 `RTF 0.04–0.05`（`0.11–0.15 s` 出整句）、日语 `0.29–0.69`、`63–74 MB`、`CPU`、断网可用、按句切块即「准流式」
- 代价：音色固定且偏机械，无克隆

## 7.音色克隆怎么选

| 目标 | 推荐做法 | 数据量 | 效果 |
| --- | --- | --- | --- |
| 复刻某个真人音色 | `Qwen3-TTS` `Base` 零样本克隆 | `3–10 s` | 余弦 `0.86`，`CER 0` |
| 要更稳的音色锁定 | `CosyVoice3` / `GPT-SoVITS` 微调 | `1 min` 以上 | 高，但工程重、延迟差 |
| 只要像自己、能接受延迟 | 本项目现有 `local` | `6.25 s` `ref.wav` | 已可用，慢 |

- **关键事实**：`t3` 是云端内置音色，但账上挂的参考样本确实生效了 —— 与 `ref.wav` 余弦 `0.77`，本地零样本克隆 `0.82`，两者差得不多；早期「`0.28–0.32`」的读法已作废

## 8.建议

1. 短期不变：`A` 链继续保持云端 `t3`（延迟换音色）
2. 想听「像自己」的声音：走路线 `B`，把 `ASR` 切 `SenseVoice` 腾显存，先跑一次真基准再决定
3. 想断网可用 + 秒回：走路线 `C`，把 `Piper` 做成 `tts_engine=local_fast` 的第三档
4. 要人声自然度接近真人：只能上 `Style-Bert-VITS2` 日语模型（训练/微调），零样本克隆做不到这个音质

## 9.待办记录

- 已记：`HaujetZhao/Qwen3-TTS-GGUF` 流式路线（首音 `≤300 ms`、`RTF 0.35`、显存 `1800 MB`），等排期再动，本轮不实现
- 已记：`Piper` 中文热态 `0.11–0.15 s` 出整句（`RTF 0.04–0.05`），日语 `0.69–1.56 s`，可作「断网秒回」档候选
- 待定：把 `ASR` 从 `Qwen3-ASR-1.7B` 换 `SenseVoice` 腾 `1441 MiB` 显存后，跑一次本地 `Qwen3-TTS` 真基准
- 已复测：`t3` 与 `ref.wav` 余弦 `0.77`、本地克隆 `0.82`，音色差距不足以支撑「换本地」，决定权回到延迟与显存

## 10.落地情况

- 已落地：`tts_engine=piper`（2026-12-08）。合成下拉第三项「本地 Piper（CPU·零显存）」，代码在 `vrdub/engines/tts/piper.py`，权重放 `models/tts/piper/`，缺模型或依赖时这一句自动回落云端
- 实测（本机，热态）：日语 12 字 `85–102 ms` 出 2.1–2.3 s 音频；中文 7 字 `163 ms`；长句 `RTF 0.30–0.40`；冷启载入 `0.8–2.4 s`（起后端时后台预载，用户说话时已经是热的）
- 坑：中文那档走 espeak-ng，它的 C 库只认 ANSI 路径；项目目录带中文会让它报 `Illegal byte sequence` 并直接退出进程。修法是把音素表拷到 `%LOCALAPPDATA%\VRDub\espeak-ng-data` 再传给 `PiperVoice.load(espeak_data_dir=...)`

## 11.上游实测

- 路线换了：不再需要改装二进制、不需要 `torch` 导出、不需要 123 网盘的权重。上游 `ggml-org/Qwen3-TTS-12Hz-1.7B-Base-GGUF` 与本机 `models/tts/qwen3-tts-1.7b-base/` 是同一套文件，`D:\tools\llama-cuda` 里 build `12835` 自带的 `llama-tts.exe` 与 `llama-server.exe` 直接能跑
- 一次性合成（`llama-tts.exe -m ... -mm ... -ngl 99 --mmproj-offload`）：载入 `2.1–2.3 s`；日语 `28` 字 → 音频 `3.60–4.56 s`，其中 `prompt eval 0.28 s` + 生成 `1.62–2.05 s` + `vocoder 0.31–0.48 s`；中文 `13` 字 → 音频 `2.16 s`，总计 `1.43 s`
- 中文路径可用：`PowerShell 5.1` 会把中文路径传坏（llama.cpp 报 `failed to open GGUF file`），但从 `Python` 的 `subprocess` 走 `UTF-16` 建进程完全正常，产物直接写到 `D:\vrc无言势\out\`
- 常驻服务（`POST /tts`，`stream:true`，`response_format:pcm`，`-np 1`）：载入 `2.1–2.3 s`；日语 `8` 字 `0.98 s`、`28` 字 `2.36 s`、`33` 字 `2.20 s`；中文 `13` 字 `1.36 s`
- 流式真相：解码器每批固定 `n_frames = hparams.wav_tfm_swa`（源码 `tools/mtmd/models/qwen3tts-gen.cpp` 第 `822` 行），Qwen3-TTS 实测每批 `72` 帧 = `5.76 s` 音频。长句按 `5.76 s` 一块到达（`4.39 s / 7.41 s / 8.85 s` 三块），短句只够一块 ⇒ 首音等于总耗时，`stream:true` 对我们这种按子句合成的短句没有收益
- 音色：同一把 `ref.wav` 下，本地克隆余弦 `0.822`、云端 `t3` `0.771`、不带参考 `0.366`；两两矩阵看聚类正常（本地与云端互相 `0.66–0.82`，不带参考的样本独立在 `0.29–0.46`）
- 我们引擎里已有 `local` 档（`vrdub/engines/tts/local.py`，走常驻 `llama-server` + `POST /tts`，参考样本自动取 `%LOCALAPPDATA%\VRDub\config\voice\ref.wav` 与 `ref.txt`）：实测每句 `1.36–2.37 s`、`ttfa_s` 恒等于总耗时、`need_mb 2600`、`fits` 在空闲 `4.2 GB` 以上时为真
- 结论：要「首音 `300 ms`」仍然只有改装版那条路；上游路线省掉了权重与二进制，但拿不到流式收益。按子句合成时本地 `0.9–2.4 s` 对云端 `0.41–0.63 s`，音色差距只有 `0.05`，所以云端继续当默认，本地当断网/超额度的备用档

