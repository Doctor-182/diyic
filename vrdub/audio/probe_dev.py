# -*- coding: utf-8 -*-
"""设备探针子进程：用一次全新的 PortAudio 初始化枚举音频设备，把 JSON 打到标准输出给父进程读；父进程靠它发现热插拔的耳机、声卡、虚拟线"""
import json
import sys


def main() -> int:
    try:
        from . import io
        d = io.list_devices()
    except Exception as e:                            # noqa: BLE001
        print(json.dumps({"err": repr(e)[:300]}, ensure_ascii=False))
        return 1
    print(json.dumps(d, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
