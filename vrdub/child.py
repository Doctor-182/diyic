# -*- coding: utf-8 -*-
"""子进程调度：源码运行时是「python + 脚本」，冻结成 exe 之后是「VRDub.exe --child NAME」。

为什么要有这一层：
- hud / danmaku / ocr_overlay / region_picker / ball / spkui 原先都是 `python.exe vrdub/xxx.py` 起的；
- PyInstaller 打包后 sys.executable 变成 VRDub.exe，再拿脚本路径去启动，等于让 exe 去
  "执行某个 .py"，必然起不来（不报错、不闪窗，静默失败）；
- 所以统一走一个入口：入口里先看 --child NAME，命中就直接跑那个子程序，否则才走主程序。
  这样源码一套、安装版一套，行为一致。

对外：
    exists(name) -> bool         子程序在不在（源码看文件，冻结看白名单）
    argv(name, extra) -> list    启动参数，可直接丢给 subprocess.Popen
    run_if_child(argv) -> int|None   非 None 表示本进程被子程序接管，调用方立刻返回该退出码
"""
from __future__ import annotations

import importlib
import os
import sys
import threading

from . import paths
from . import version

CREATE_NO_WINDOW = 0x08000000

_JOB = None
_JOB_TRIED = False
_K32 = None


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
    "ocr_overlay": "vrdub.ui.overlay",
    "region_picker": "vrdub.ui.picker",
    "ball": "vrdub.ui.ball",       # 桌面悬浮球：点开改 A 链语言/设备、打一句中文发聊天框
    "spkui": "vrdub.ui.spkui",     # 说话人名单：改名字、删人、全清、门限
}

_RUNNERS = {
    "hud": lambda mod, rest: mod.main(),
    "danmaku": lambda mod, rest: mod.main(),
    "ocr_overlay": lambda mod, rest: mod.Overlay({}).run(),
    "region_picker": lambda mod, rest: mod.main(rest),
    "ball": lambda mod, rest: mod.main(rest),
    "spkui": lambda mod, rest: mod.main(rest),
}


def script_path(name: str) -> str:
    """子程序源文件路径（冻结后为空串）。按模块名反查，模块搬进子包也不用改这里。"""
    mod = CHILDREN.get(name)
    if not mod:
        return ""
    try:
        import importlib.util
        spec = importlib.util.find_spec(mod)
    except Exception:                           # noqa: BLE001
        return ""
    if spec is None or not spec.origin:
        return ""
    return spec.origin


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
        return [sys.executable, "--child", name] + extra
    # 源码模式用 -m 起子模块：包上下文由解释器给，子程序里不用再手写 __package__，模块搬家也不会失效。
    # 调用方必须给 cwd=paths.ROOT，否则 -m 找不到 vrdub 包（app.py / overlay.py 里都传了）。
    return [python(), "-m", CHILDREN[name]] + extra


def one(tag: str) -> bool:
    """同一台机器上只允许一个小窗口活着（ball / spkui 各一个）。

    为什么需要：后端重启时，老窗口其实还活着（它只是轮询 HTTP，端口没变就能自己缓过来），
    而后端内存里记的 pid 已经丢了，于是又起一个 —— 实测重启八次桌面上摞了八个悬浮球，
    互相叠加还都以为自己是对的。这里用 Windows 命名互斥体做单实例：
    第二个进程 CreateMutexW 会拿到 ERROR_ALREADY_EXISTS，直接安静退出。
    非 Windows 或建不出互斥体时一律放行（宁可多一个窗口，也不要窗口起不来）。
    """
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        h = k32.CreateMutexW(None, False, "Local\\VRDub-win-" + str(tag))
        if not h:
            return True
        if ctypes.get_last_error() == 183:      # ERROR_ALREADY_EXISTS
            return False
        globals().setdefault("_MUTEX", []).append(h)   # 留着不释放：进程活着锁就在
        return True
    except Exception:                           # noqa: BLE001
        return True


def pid_path(tag: str) -> str:
    return os.path.join(paths.CONFIG_DIR, "win-%s.pid" % str(tag))


def write_pid(tag: str) -> None:
    """窗口起来之后留一张 pid 纸片。

    为什么不能只靠 HTTP 心跳：悬浮球收起来时它根本不轮询 /api/state（那是 300 ms 的重活），
    于是后端以为它没开、每 5 秒再起一个（互斥体把新的挡住，日志里就是一片
    "another ball is already running"）。纸片是文件，窗口活着就在，和界面状态无关。
    """
    try:
        os.makedirs(paths.CONFIG_DIR, exist_ok=True)
        tmp = pid_path(tag) + ".tmp"
        with open(tmp, "w", encoding="ascii") as fh:
            fh.write(str(os.getpid()))
        os.replace(tmp, pid_path(tag))
    except Exception:                               # noqa: BLE001
        pass


def clear_pid(tag: str) -> None:
    """正常退出时把自己的纸片撕掉；别人的纸片不许动（互斥体挡住的那些进程）。"""
    try:
        with open(pid_path(tag), "r", encoding="ascii") as fh:
            if fh.read().strip() != str(os.getpid()):
                return
        os.remove(pid_path(tag))
    except Exception:                               # noqa: BLE001
        pass


def _alive(pid: int) -> bool:
    """那个 pid 现在还在不在。Windows 上不能用 os.kill(pid, 0)——它等价 TerminateProcess。"""
    pid = int(pid or 0)
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except Exception:                           # noqa: BLE001
            return False
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                   wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        h = k32.OpenProcess(0x1000, False, pid)          # SYNCHRONIZE
        if not h:
            return False
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = wintypes.DWORD(1024)
            name = ""
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                name = buf.value.lower()
            # pid 会被复用：只认 python/pythonw/VRDub，别被一个无关进程骗了
            if name and not (os.path.basename(name).startswith("python")
                             or "vrdub" in name):
                return False
            return True
        finally:
            k32.CloseHandle(h)
    except Exception:                               # noqa: BLE001
        return False


def alive_pid(tag: str) -> int:
    """窗口留下的纸片 + 进程真的在 → 返回 pid，否则 0。"""
    try:
        with open(pid_path(tag), "r", encoding="ascii") as fh:
            pid = int(fh.read().strip() or 0)
    except Exception:                               # noqa: BLE001
        return 0
    return pid if _alive(pid) else 0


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


def run_if_child(argv) -> "int | None":
    if "--child" not in list(argv):
        return None
    argv = list(argv)
    i = argv.index("--child")
    name = argv[i + 1] if len(argv) > i + 1 else ""
    rest = argv[i + 2:]
    _ensure_streams()
    watch_parent()
    # 子程序自己的 argparse 会去读 sys.argv（比如 danmaku 的 --style/--scale），
    # 不把 --child NAME 摘掉就会报 "unrecognized arguments: --child danmaku"。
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
