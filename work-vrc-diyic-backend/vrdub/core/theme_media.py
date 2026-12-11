# -*- coding: utf-8 -*-
"""图片/视频背景主题的 SQLite 存储层。

为什么单独放一个模块：
- 主题背景和聊天笔记是两类数据，分库后互不影响，清理笔记时不会误删用户上传的背景；
- SQLite 单文件部署，不要求用户额外安装 MySQL/Redis 之类的服务；
- 图片/视频都以 BLOB 形式落库，换电脑时只需要复制 `theme_media.db` 就能带走主题。

约束：
- 每种类型只保留一份（`image` / `video` 各一行），重复上传就是覆盖；
- 图片和视频最大 1 GiB；超过上限直接拒绝，避免把超大文件写进用户目录；
- 媒体只服务本机 `127.0.0.1`，不做公开文件服务器的目录扫描。
"""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime
from typing import Any

from vrdub.core import util


IMAGE_MAX_BYTES = 1024 * 1024 * 1024
VIDEO_MAX_BYTES = 1024 * 1024 * 1024

IMAGE_MIMES = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "image/avif",
}
VIDEO_MIMES = {
    "video/mp4",
    "video/webm",
    "video/ogg",
}
MEDIA_KINDS = {"image": IMAGE_MIMES, "video": VIDEO_MIMES}


def _now() -> str:
    """带毫秒的本地时间，用作前端媒体 URL 的 cache bust 参数。"""
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


class ThemeMediaStore:
    """管理 `theme_media.db` 里的图片/视频 BLOB。"""

    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._lk = threading.Lock()
        with self._connect() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS theme_media (
                    kind TEXT PRIMARY KEY,
                    mime TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    size INTEGER NOT NULL,
                    data BLOB NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        """每次操作独立连接；SQLite 的连接不能跨线程共享。"""
        db = sqlite3.connect(self.path, timeout=10.0)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        return db

    def _row(self, kind: str) -> tuple[Any, ...] | None:
        with self._connect() as db:
            return db.execute(
                "SELECT kind, mime, filename, size, updated_at FROM theme_media WHERE kind = ?",
                (kind,),
            ).fetchone()

    @staticmethod
    def _item(row: tuple[Any, ...]) -> dict[str, Any]:
        return {
            "kind": str(row[0]),
            "mime": str(row[1]),
            "filename": str(row[2]),
            "size": int(row[3]),
            "updated_at": str(row[4]),
        }

    def info(self) -> dict[str, dict[str, Any]]:
        """返回两类媒体的元数据，不含 BLOB 本身。"""
        with self._connect() as db:
            rows = db.execute(
                "SELECT kind, mime, filename, size, updated_at FROM theme_media"
            ).fetchall()
        return {str(row[0]): self._item(row) for row in rows}

    def read(self, kind: str) -> tuple[bytes, str, str] | None:
        """读取 BLOB，返回 `(bytes, mime, filename)`；没有上传过就返回 None。"""
        with self._connect() as db:
            row = db.execute(
                "SELECT data, mime, filename FROM theme_media WHERE kind = ?",
                (kind,),
            ).fetchone()
        if row is None:
            return None
        return bytes(row[0]), str(row[1]), str(row[2])

    def meta(self, kind: str) -> tuple[str, str, int] | None:
        """只查 MIME、文件名、大小，不把大视频 BLOB 读进内存。"""
        with self._connect() as db:
            row = db.execute(
                "SELECT mime, filename, size FROM theme_media WHERE kind = ?",
                (kind,),
            ).fetchone()
        if row is None:
            return None
        return str(row[0]), str(row[1]), int(row[2])

    def read_range(self, kind: str, start: int, length: int) -> bytes | None:
        """读取 BLOB 的一段，供浏览器 `<video>` 的 HTTP Range 请求使用。"""
        if start < 0 or length <= 0:
            return None
        with self._connect() as db:
            row = db.execute(
                "SELECT substr(data, ?, ?) FROM theme_media WHERE kind = ?",
                (start + 1, length, kind),
            ).fetchone()
        if row is None or row[0] is None:
            return None
        return bytes(row[0])

    def save(self, kind: str, mime: str, filename: str, data: bytes) -> dict[str, Any]:
        """覆盖保存一份媒体；失败时返回 `{ok:false, err}`，不抛给 HTTP 层。"""
        kind = str(kind or "").strip().lower()
        mime = str(mime or "").split(";", 1)[0].strip().lower()
        if kind not in MEDIA_KINDS:
            return {"ok": False, "err": "kind 只能是 image 或 video"}
        if mime not in MEDIA_KINDS[kind]:
            return {"ok": False, "err": f"{kind} 不支持该文件类型：{mime or 'unknown'}"}
        limit = IMAGE_MAX_BYTES if kind == "image" else VIDEO_MAX_BYTES
        if not data:
            return {"ok": False, "err": "文件内容为空"}
        if len(data) > limit:
            return {"ok": False, "err": "文件超过 1 GB 上限"}
        clean_name = os.path.basename(str(filename or ""))[:180] or f"{kind}-background"
        updated = _now()
        try:
            with self._lk, self._connect() as db:
                db.execute(
                    """
                    INSERT INTO theme_media (kind, mime, filename, size, data, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(kind) DO UPDATE SET
                        mime = excluded.mime,
                        filename = excluded.filename,
                        size = excluded.size,
                        data = excluded.data,
                        updated_at = excluded.updated_at
                    """,
                    (kind, mime, clean_name, len(data), sqlite3.Binary(data), updated),
                )
        except Exception as e:  # noqa: BLE001
            util.log(f"保存主题媒体失败：{e!r}", "err", "theme")
            return {"ok": False, "err": f"保存失败：{e!r}"}
        return {"ok": True, "item": self.info().get(kind)}

    def delete(self, kind: str) -> dict[str, Any]:
        """删除某一类背景；主题本身仍留在 localStorage，由前端决定回退到哪个基础色。"""
        kind = str(kind or "").strip().lower()
        if kind not in MEDIA_KINDS:
            return {"ok": False, "err": "kind 只能是 image 或 video"}
        with self._lk, self._connect() as db:
            db.execute("DELETE FROM theme_media WHERE kind = ?", (kind,))
        return {"ok": True}
