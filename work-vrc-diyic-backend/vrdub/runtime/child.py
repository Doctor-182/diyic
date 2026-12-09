# -*- coding: utf-8 -*-
"""子进程调度：源码运行时是「python + 脚本」，冻结成 exe 之后用环境变量标记子程序名。

为什么要有这一层：
- hud / danmaku / ocr_overlay / region_picker / ball / spkui 原先都是 `python.exe vrdub/xxx.py` 起的；
- 现在分别落在 `vrdub/ui/`、`vrdub/vision/` 下，由下面的 `_SCRIPTS` 映射到真实文件；
- PyInstaller 打包后 sys.executable 变成 VRDub.exe，再拿脚本路径去启动，等于让 exe 去
  "执行某个 .py"，必然起不来（不报错、不闪窗，静默失败）；
- 所以统一走一个入口：入口里先看 `VRDUB_CHILD` 环境变量，命中就直接跑那个子程序，
  否则才走主程序；这样父进程和子进程都不需要解析命令行参数，源码一套、安装版一套，行为一致。

对外：
    exists(name) -> bool         子程序在不在（源码看文件，冻结看白名单）
    argv(name, extra) -> list    启动参数，可直接丢给 subprocess.Popen
    env(name, extra) -> dict     子进程环境变量（冻结态写角色，源码态清理）
    run_if_child() -> int|None      非 None 表示本进程被子程序接管，调用方立刻返回该退出码
"""
from __future__ import annotations

import importlib
import json
import os
import sys
import threading

from vrdub.core import paths
from vrdub.core import version

CREATE_NO_WINDOW = 0x08000000

_JOB = None
_JOB_TRIED = False
_K32 = None
_CHILD_ENV = "VRDUB_CHILD"
_ARGS_ENV = "VRDUB_CHILD_ARGS"


def _kernel32():
    """延迟拿 kernel32，避免非 Windows 环境 import 就失败。"""
    global _K32
    if _K32 is not None:
        return _K32
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k32.AssignProcessToJobObject.restype = wintypes.BOOL
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.WaitForSingleObject.restype = wintypes.DWORD
    _K32 = k32
    return k32


def _job():
    """建一个「句柄关闭就杀光成员」的 Windows Job Object，父进程被强杀也能带走子窗口。"""
    global _JOB, _JOB_TRIED
    if os.name != "nt" or _JOB_TRIED:
        return _JOB
    _JOB_TRIED = True
    try:
        import ctypes
        from ctypes import wintypes

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_ulonglong),
                ("WriteOperationCount", ctypes.c_ulonglong),
                ("OtherOperationCount", ctypes.c_ulonglong),
                ("ReadTransferCount", ctypes.c_ulonglong),
                ("WriteTransferCount", ctypes.c_ulonglong),
                ("OtherTransferCount", ctypes.c_ulonglong),
            ]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", ctypes.c_uint32),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", ctypes.c_uint32),
                ("SchedulingClass", ctypes.c_uint32),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        k32 = _kernel32()
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.SetInformationJobObject.restype = wintypes.BOOL

        h = k32.CreateJobObjectW(None, None)
        if not h:
            return None
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = 0x00002000  # KILL_ON_JOB_CLOSE
        if not k32.SetInformationJobObject(
                h, 9, ctypes.byref(info), ctypes.sizeof(info)):
            k32.CloseHandle(h)
            return None
        _JOB = h
        return _JOB
    except Exception:
        _JOB = None
        return None


def attach(p) -> bool:
    """把刚 Popen 出来的子进程放进 Job；失败就靠子进程自己的父进程看门狗。"""
    job = _job()
    if not job:
        return False
    try:
        k32 = _kernel32()
        h = k32.OpenProcess(0x0100 | 0x0001, False, int(p.pid))
        if not h:
            return False
        try:
            return bool(k32.AssignProcessToJobObject(job, h))
        finally:
            k32.CloseHandle(h)
    except Exception:
        return False


def watch_parent() -> None:
    """父进程一退出就立即结束自己；用进程句柄等待，避免 PID 复用误判。"""
    if os.name != "nt":
        return
    try:
        k32 = _kernel32()
        h = k32.OpenProcess(0x00100000, False, os.getppid())  # SYNCHRONIZE
        if not h:
            return

        def _wait():
            try:
                k32.WaitForSingleObject(h, 0xFFFFFFFF)
            finally:
                os._exit(0)

        threading.Thread(target=_wait, name="parent-watch", daemon=True).start()
    except Exception:
        return

# 名字 -> 模块名（导入后调 _RUNNERS 里对应入口）
CHILDREN = {
    "hud": "vrdub.ui.hud",
    "danmaku": "vrdub.ui.danmaku",
    "ocr_overlay": "vrdub.vision.ocr_overlay",
    "region_picker": "vrdub.vision.region_picker",
    "ball": "vrdub.ui.ball",       # 桌面悬浮球：点开改 A 链语言/设备、打一句中文发聊天框
    "spkui": "vrdub.ui.spkui",     # 说话人名单：改名字、删人、全清、门限
}

_SCRIPTS = {
    "hud": ("ui", "hud.py"),
    "danmaku": ("ui", "danmaku.py"),
    "ocr_overlay": ("vision", "ocr_overlay.py"),
    "region_picker": ("vision", "region_picker.py"),
    "ball": ("ui", "ball.py"),
    "spkui": ("ui", "spkui.py"),
}

_RUNNERS = {
    "hud": lambda mod, rest: mod.main(),
    "danmaku": lambda mod, rest: mod.main(),
    "ocr_overlay": lambda mod, rest: mod.Overlay({}).run(),
    "region_picker": lambda mod, rest: mod.main(rest),
    "ball": lambda mod, rest: mod.main(),
    "spkui": lambda mod, rest: mod.main(),
}


def script_path(name: str) -> str:
    parts = _SCRIPTS.get(name)
    if not parts:
        return ""
    return os.path.join(paths.ROOT, "vrdub", *parts)


def python() -> str:
    """源码模式优先 pythonw.exe——Qt 子进程不该占控制台、更不该闪黑框。"""
    exe = sys.executable
    if os.name == "nt" and exe.lower().endswith("python.exe"):
        cand = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.isfile(cand):
            return cand
    return exe


def exists(name: str) -> bool:
    if name not in CHILDREN:
        return False
    if version.frozen():
        return True
    return os.path.isfile(script_path(name))


def argv(name: str, extra=None) -> list:
    if name not in CHILDREN:
        raise KeyError(name)
    extra = [str(x) for x in (extra or [])]
    if version.frozen():
        # 冻结态不再把子程序名放在命令行里：只启动同一个 exe，
        # 由下面的 env() 把角色和额外参数塞进环境变量。
        return [sys.executable]
    return [python(), script_path(name)] + extra


def env(name: str, extra=None, base=None) -> dict:
    """给子进程准备环境变量：冻结态写角色/参数，源码态清理掉旧的同名字段。"""
    out = dict(os.environ if base is None else base)
    if version.frozen():
        out[_CHILD_ENV] = str(name)
        vals = [str(x) for x in (extra or [])]
        if vals:
            out[_ARGS_ENV] = json.dumps(vals, ensure_ascii=False)
        else:
            out.pop(_ARGS_ENV, None)
    else:
        out.pop(_CHILD_ENV, None)
        out.pop(_ARGS_ENV, None)
    return out


def _ensure_streams():
    """windowed 打包后 sys.stdout/stderr 是 None，print 直接 AttributeError，兜成日志文件。"""
    for name in ("stdout", "stderr"):
        if getattr(sys, name, None) is not None:
            continue
        try:
            os.makedirs(paths.LOG_DIR, exist_ok=True)
            fh = open(os.path.join(paths.LOG_DIR, "child-%s.log" % name),
                      "a", encoding="utf-8", buffering=1)
        except Exception:                       # noqa: BLE001
            fh = open(os.devnull, "w", encoding="utf-8")
        setattr(sys, name, fh)


def run_if_child() -> "int | None":
    """如果当前进程是父进程启动的 Qt 子进程，就接管它；否则返回 `None`。"""

    # 父进程启动子进程时，会把子程序名写进环境变量 _CHILD_ENV，这里读不到就说明不是子进程，直接返回 None，调用方继续走父流程
    name = os.environ.get(_CHILD_ENV, "") # 这里第二个参数是键不存在时返回的默认值
    if not name:
        return None

    # 如果走到这里说明就是子进程了
    try:
        rest = json.loads(os.environ.get(_ARGS_ENV) or "[]")
        if not isinstance(rest, list):
            rest = []
    except Exception:
        rest = []


    _ensure_streams()
    watch_parent()
    # 子程序自己的 argparse 仍从 sys.argv 读参数（如 region_picker 的 --out）；
    # 环境变量只负责“我是谁”，业务参数还原成 argv 形态，子程序无需改动。
    sys.argv = [sys.argv[0]] + rest
    if name not in CHILDREN:
        print("未知子程序：%r，可选 %s" % (name, sorted(CHILDREN)))
        return 2
    mod = importlib.import_module(CHILDREN[name])
    try:
        rc = _RUNNERS[name](mod, rest)
    except SystemExit as e:                     # 子程序自己 sys.exit()
        rc = e.code or 0
    return int(rc or 0)
