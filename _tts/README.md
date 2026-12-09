# _tts 试验目录

本目录是 TTS 引擎的独立试验场，不参与 `vrdub` 主程序启动。

## 目录

| 路径 | 内容 |
| --- | --- |
| `lab/` | 四引擎测试台（入库） |
| `src/Qwen3-TTS-GGUF-main/` | HaujetZhao 特调版源码（codeload 下载，不入库） |
| `official/Qwen3-TTS-12Hz-1.7B-Base/` | 官方权重（hf-mirror 下载，3.6 GB + 分词器 中 650 MB，不入库） |
| `model-base/` | 导出产物：talker q5_k 959.6 MB / predictor q8_0 144.1 MB / decoder fp16 219.3 MB / codec 编码器 108.8 MB / 声纹 23.3 MB / embeddings（不入库） |
| `venv/` | 导出与推理用的虚拟环境（Python 3.12.14 + torch 2.10.0 + onnxruntime-directml 1.24.4，不入库） |
| `out/` | 合成出来的 wav |

## 启动测试台

```powershell
# 方式一：脚本（会顺带打开浏览器）
.\_tts\lab\start.ps1

# 方式二：手工
$env:PYTHONPATH = "D:\vrc无言势;D:\vrc无言势\.pylibs"
$env:PYTHONIOENCODING = "utf-8"
python _tts\lab\lab_server.py
```

- 页面：http://127.0.0.1:8901/
- 特调版常驻服务：http://127.0.0.1:8902/synth（由 `lab_server.py` 首次调用时自动拉起，用的是 `_tts\venv\Scripts\python.exe`）
- 配置副本：`_tts\lab\settings_lab.json`（避免写回主程序的配置）

## 接口

```
GET  /                 页面
GET  /api/meta         引擎、音色、语言清单
POST /api/synth        {engine, text, lang, voice, mode, instruct}  → {ok, url, first_ms, total_ms, audio_s}
GET  /out/<name>.wav   合成结果
```

`engine` 取值：`cloud` / `local` / `fork` / `piper`。
