# -*- coding: utf-8 -*-
r"""路径策略：所有运行数据固定放在后端目录，不再读取任何 `VRDUB_*` 环境变量。

为什么这样改：
- 用户要把配置、SQLite 数据库、日志都放在仓库的后端目录里，方便随项目一起备份；
- 以前配置和日志散在 `%LOCALAPPDATA%\VRDub`，换机器或换启动方式时容易找错；
- 固定目录后，`.config`、`.data`、`.log` 三个目录可以直接写进 `.gitignore`，
  既不污染仓库，也不会把密钥、聊天记录、录屏素材误提交。

目录结构（`ROOT` 在源码运行时是 `work-vrc-diyic-backend`，打包后是 exe 所在目录）：
    <root>/.config/settings.json     界面里的所有开关（热改后立刻落盘）
    <root>/.config/.env.local        密钥与端点
    <root>/.data/notes.db            聊天笔记 SQLite
    <root>/.data/theme_media.db      图片/视频主题 SQLite
    <root>/.data/corpus/             语料、截图、bench 报告
    <root>/.data/recordings/         保留的现场录音
    <root>/.log/*.log                运行日志（8 MB × 1 份自动轮转）
"""
from __future__ import annotations

import os
import shutil
import sys


def _exe_dir() -> str:
    """冻结成 exe 时是 exe 所在目录，源码运行时是本文件上三级（项目根）。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


ROOT = _exe_dir()
# `HOME` 是旧代码里的日志展示字段，保留这个别名，但含义已经变成“后端根目录”。
HOME = ROOT

CONFIG_DIR = os.path.join(ROOT, ".config")
DATA_DIR = os.path.join(ROOT, ".data")
LOG_DIR = os.path.join(ROOT, ".log")
CACHE_DIR = os.path.join(DATA_DIR, "cache")
OUT = DATA_DIR
REC_DIR = os.path.join(DATA_DIR, "recordings")

SETTINGS = os.path.join(CONFIG_DIR, "settings.json")
ENV_FILE = os.path.join(CONFIG_DIR, ".env.local")
# 聊天笔记和主题媒体都是单文件 SQLite，不需要额外数据库服务；统一放 `.data`。
NOTES_DB = os.path.join(DATA_DIR, "notes.db")
THEME_DB = os.path.join(DATA_DIR, "theme_media.db")

# 源码目录里的老位置（只读兜底 + 首次启动的迁移来源）
LEGACY_SETTINGS = os.path.join(ROOT, "data", "settings.json")
LEGACY_ENV = os.path.join(ROOT, ".env.local")
LEGACY_OUT = os.path.join(ROOT, "out")


def _legacy_user_home() -> str:
    """旧版本把数据放在 `%LOCALAPPDATA%\\VRDub`，只用于一次性迁移。"""
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        local = os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(local, "VRDub")


def ensure() -> None:
    """创建固定目录；目录不可写时直接抛错，避免又悄悄落回旧位置。"""
    for d in (CONFIG_DIR, DATA_DIR, LOG_DIR, CACHE_DIR, OUT, REC_DIR):
        os.makedirs(d, exist_ok=True)


def _copy_if_absent(src: str, dst: str) -> bool:
    if not (src and os.path.exists(src)) or os.path.exists(dst):
        return False
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        return True
    except OSError:
        return False


def _copy_db_if_absent(src: str, dst: str) -> bool:
    """SQLite 可能还有 `-wal`/`-shm`，只拷主文件会丢最近提交。"""
    if not _copy_if_absent(src, dst):
        return False
    for suffix in ("-wal", "-shm"):
        _copy_if_absent(src + suffix, dst + suffix)
    return True


def migrate() -> list:
    """把旧位置的配置/数据库搬到后端目录。返回做了哪些迁移，用于打日志。"""
    done = []
    if _copy_if_absent(LEGACY_SETTINGS, SETTINGS):
        done.append("settings.json")
    if _copy_if_absent(LEGACY_ENV, ENV_FILE):
        done.append(".env.local")
    old = _legacy_user_home()
    for name, dst in (
        ("settings.json", SETTINGS),
        (".env.local", ENV_FILE),
        ("speakers.json", os.path.join(CONFIG_DIR, "speakers.json")),
        ("notes.db", NOTES_DB),
        ("theme_media.db", THEME_DB),
    ):
        src = os.path.join(old, "config" if name in ("settings.json", ".env.local", "speakers.json")
                          else "", name)
        copied = _copy_db_if_absent(src, dst) if name in ("notes.db", "theme_media.db") else _copy_if_absent(src, dst)
        if copied:
            done.append(name)
    # 音色克隆的参考音频也一起搬，避免设置里有音色、文件却还在旧目录。
    old_voice = os.path.join(old, "config", "voice")
    new_voice = os.path.join(CONFIG_DIR, "voice")
    if os.path.isdir(old_voice):
        try:
            os.makedirs(new_voice, exist_ok=True)
            for name in os.listdir(old_voice):
                _copy_if_absent(os.path.join(old_voice, name), os.path.join(new_voice, name))
        except OSError:
            pass
    return done


def describe() -> dict:
    return {"root": ROOT, "home": HOME, "config": CONFIG_DIR, "data": DATA_DIR,
            "logs": LOG_DIR, "cache": CACHE_DIR, "out": OUT, "settings": SETTINGS,
            "env": ENV_FILE}


def has_settings() -> bool:
    return os.path.exists(SETTINGS)
