# models/ —— 本地模型权重（不进 git）

本地识别靠下面这几份权重。onnx 合计约 250 MB，超出该进仓库的体积，所以一律不进 git
（`.gitignore` 里 `models/**/*.onnx`）。换机器、重装、别人克隆之后按这一页放好，
或者直接跑 `tools\fetch_models.py` 让它体检/下载。缺了不会崩：本地识别自动退到云端、
OCR 退到「视觉抄字」，只是延迟和准确度各掉一档。

## 需要什么

| 文件 | 字节数 | 用途 |
|---|---|---|
| `models/sensevoice/model.int8.onnx` | 239,233,841 | 本地语音识别（SenseVoice-Small int8，zh/ja/en/ko/yue 共用） |
| `models/sensevoice/tokens.txt` | 315,894 | 上面那个模型的词表（随仓库提供） |
| `models/ocr/japan_rec.onnx` | 9,753,335 | OCR 日文识别（PP-OCRv4 mobile） |
| `models/ocr/japan_dict.txt` | 17,332 | 日文字典 |
| `models/ocr/config_ch.yaml` / `config_ja.yaml` | 1.2 KB | 中日两套 OCR 参数（随仓库提供） |
| `models/ocr/ch_PP-OCRv4_det_infer.onnx` / `..._rec_infer.onnx` | 4.7 / 10.8 MB | OCR 检测与中英识别（脚本不下，见下） |
| `models/spk/voxceleb.onnx` | 84,143,213 | 说话人分离（ECAPA，缺了 B 链字幕不标 1/2/3） |

OCR 的检测模型和中英识别模型原则上不用单独下：`rapidocr-onnxruntime` 包里自带，
`vrdub/engines/ocr/engine.py` 按包内路径引用（`models/ocr/ch_PP-OCRv4_*.onnx` 存在时优先用本地的）。

## 怎么下

```powershell
python tools\fetch_models.py --check    # 只看缺什么，逐个体检（有就报 MB 数）
python tools\fetch_models.py            # 缺什么下什么（OCR 走 ModelScope）
```

`--check` 的实况（本机，全部就绪时）：

```
  [有] sensevoice/model.int8.onnx                228.2 MB
  [有] sensevoice/tokens.txt                       0.3 MB
  [有] ocr/japan_rec.onnx                          9.3 MB
  [有] ocr/japan_dict.txt                          0.0 MB
  [有] ocr/ch_PP-OCRv4_det_infer.onnx              4.5 MB
  [有] ocr/ch_PP-OCRv4_rec_infer.onnx             10.4 MB
  [有] spk/voxceleb.onnx                          80.2 MB
  [有] anime-whisper-ct2-int8/model.bin          732.0 MB  备用识别引擎（732 MB，不装可用）
资产齐全。
```

SenseVoice 那个 228 MB 的 int8 onnx 脚本下不到（要从原始权重导出），两个办法：

1. 取 sherpa-onnx 的导出版：[csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17](https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17)
   里的 `model.int8.onnx` 与 `tokens.txt`；国内把 `huggingface.co` 换成 `hf-mirror.com`，路径不变
2. 拷一台已经跑起来的机器上的 `models/sensevoice/` 整个目录（两个文件必须一起拷）

放好之后核对（PowerShell）：

```powershell
Get-FileHash models\sensevoice\model.int8.onnx -Algorithm SHA256   # c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51
Get-FileHash models\sensevoice\tokens.txt     -Algorithm SHA256   # f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc
Get-FileHash models\ocr\japan_rec.onnx        -Algorithm SHA256   # e1075a67dba758ecfc7ebc78a10ae61c95ac8fb66a9c86fab5541e33f085cb7a
```

对不上就是下坏了（或者是对不上版本的导出），别硬跑——`onnxruntime` 会给出看不懂的报错。

放好后目录长这样（缺哪个都能跑，只是相应功能降级）：

```
models/
  sensevoice/
    model.int8.onnx          本地识别主干（必须）
    tokens.txt               词表（必须）
  ocr/
    japan_rec.onnx           日文识别
    japan_dict.txt           日文字典
    ch_PP-OCRv4_det_infer.onnx   文字检测（可选，缺了用包内自带的）
    ch_PP-OCRv4_rec_infer.onnx   中英识别（同上）
    config_ch.yaml / config_ja.yaml
  spk/
    voxceleb.onnx            说话人分离（可选，缺了字幕不标 1/2/3）
  tts/
    piper/
      ja.onnx / ja.onnx.json 本地 Piper 日语（76.8 MB，22050 Hz，2 个说话人）
      zh.onnx / zh.onnx.json 本地 Piper 中文（63.2 MB，22050 Hz）
  anime-whisper-ct2-int8/    可选备用识别（见下）
    model.bin + tokenizer.json / vocabulary.json / normalizer.json
```

## 可选：本地合成 Piper（CPU）

「合成」下拉里选「本地 Piper（CPU·零显存）」才会用到。中文热态每句 0.1–1.8 s、日语 0.1–2.4 s
（RTF 约 0.3–0.4，长句按比例涨），不联网、不占显存、音色固定（不能克隆）。缺模型时这一句自动回落云端。

| 文件 | 字节数 | 说明 |
|---|---|---|
| `models/tts/piper/ja.onnx` | 76,753,841 | Piper 日语（`phoneme_type=japanese`，OpenJTalk，2 个说话人） |
| `models/tts/piper/ja.onnx.json` | 6,057 | 上面那个的配置（随仓库提供） |
| `models/tts/piper/zh.onnx` | 63,201,294 | Piper 中文（`phoneme_type=espeak`，voice=`cmn`，22050 Hz） |
| `models/tts/piper/zh.onnx.json` | 4,822 | 同上（随仓库提供） |

依赖装在 `.pylibs`：`piper-tts 1.8.0`、`pyopenjtalk-plus`、`sudachipy` + `sudachidict_core`（日语分词）、
`pydantic`、`pathvalidate`。中文那档要靠 espeak-ng 的音素表，而它的 C 库只认 ANSI 路径，
所以首次运行会把 `piper/espeak-ng-data`（19 MB）拷一份到 `%LOCALAPPDATA%\VRDub\espeak-ng-data`
（纯英文路径），代码见 `vrdub/engines/tts/piper.py` 的 `espeak_dir()`。

## 可选：日语精修模型 anime-whisper（GPU）

`asr_refine=whisper`（或 `auto` 且云端失守）时才会载入，用来「定稿后后台再听一遍」。

| 文件 | 大小 | 说明 |
|---|---|---|
| `models/anime-whisper-ct2-int8/model.bin` | ~732 MB | quantumcookie/anime-whisper-ct2-int8（CTranslate2 int8 转换版） |
| 同目录 `tokenizer.json` / `vocabulary.json` / `normalizer.json` | ~2.5 MB | 与模型配套的分词/归一化 |

运行条件（实测，这台机器 8 GB 卡 + VRChat 同跑）：

- 依赖装在 `_pylibs`（faster-whisper 1.2.1 / ctranslate2 4.9.0 / av / tokenizers）与 `_pylibs_cuda`（nvidia-cublas-cu12 12.9 + nvidia-cudnn-cu12 9.28 + cuda-nvrtc，共 1.3 GB），代码里由 `vrdub/engines/asr/whisper.py` 的 `_ensure_path()` 加 `os.add_dll_directory` 挂上。
- **必须走 GPU**：同一段 4 s 日语在 CPU 上 10.5–26.5 s（ct2 int8 在这颗 i7-14650HX 上有效算力只有 ~55 GFLOPS，8 线程也一样），显卡上稳态 0.31–0.35 s。
- 显存约 1.1 GB；`whisper_vram_min_mb=1300` 低于这个数会直接只排 CPU（等于不可用），载入成功后先用 1 s 静音热身，把首次 13.9 s 的 CUDA 上下文建立挡在用户第一句话之前。
- 缺文件不会崩：`asr_refine=auto` 退回云端，`whisper` 模式记一条 warn 后按 `off` 处理。

下载：仓库里没有这条的下载脚本（它不在 MUST 清单里，装了才有用），两个来源：

1. 从已跑通的机器整目录拷 `models/anime-whisper-ct2-int8/`（`model.bin` + `tokenizer.json`、`vocabulary.json`、`normalizer.json`，四个文件必须一起）
2. 自己转 CTranslate2 int8（要 `ctranslate2`、`transformers`）：

```powershell
ct2-transformers-converter --model litagin/anime-whisper --output_dir models\anime-whisper-ct2-int8 --quantization int8 --copy_files tokenizer.json vocabulary.json normalizer.json
```

官方 `snapshot_download` 走 xet 通道会卡在 0 B，转换前先确认模型已经落到本地缓存

## 没有模型会怎样

不会崩：`vrdub/engines/asr/transcriber.py` 里本地识别是懒加载，缺文件时记一条 warn，
自动只用云端识别（多 0.3–0.8 s 延迟）；OCR 没有日文模型时，C 链的日文会退到
「视觉抄字」（把图直接丢给多模态模型，慢 0.6–1.0 s）——不过 C 链默认封存
（`cfg["ocr_sealed"]=True`），这段要解开封存才会跑到。权重是 Git LFS 指针
（130 字节文本）时也会在日志里明说，不会静默失败。
