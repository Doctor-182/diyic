# -*- coding: utf-8 -*-
"""聊天笔记的 SQLite 存储层。

这个模块只做三件事：
1. 在后端目录 `.data` 里维护一个单文件 SQLite 数据库（不需要安装 MySQL/PostgreSQL）；
2. 把 B 链最终字幕按天归档成一篇笔记，并支持标签、备注、图片、回收站和检索；
3. 给 `app.py`/`server.py` 提供同步的 `api_*` 可直接转发的数据。

设计要点：
- 一篇笔记对应一个自然日，`notes.day` 唯一；
- 一句聊天记录对应 B 链的一段最终字幕，`messages.segment_id` 唯一，避免重复入账；
- 删除只是把 `deleted_at` 写上，列表默认过滤，回收站页面能看到并恢复；
- 图片直接以 BLOB 存进 SQLite，避免再依赖图片目录，也方便整库备份；
- 自动记录开关保存在数据库的 `meta` 表，默认关闭。
"""
from __future__ import annotations

import base64
import json
import os
import queue
import re
import sqlite3
import threading
from datetime import datetime
from typing import Any

from vrdub.core import util


# 单张图片上限 1 GiB；图片会以 BLOB 存进本机 SQLite，实际可用大小还受
# 浏览器内存、Next 代理缓冲和 SQLite 单值长度限制影响，不建议真的塞满 1 GiB。
_MAX_IMAGE_BYTES = 1024 * 1024 * 1024
_ALLOWED_MIME = {"image/png", "image/jpeg", "image/webp", "image/gif"}
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _now_iso() -> str:
    """当前本地时间的 ISO 字符串，精确到秒；数据库里统一用它排序。"""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _day_of(ts_ms: Any) -> str:
    """把事件总线里的毫秒时间戳转成本地日期（YYYY-MM-DD）。"""
    try:
        ts = float(ts_ms) / 1000.0
    except (TypeError, ValueError):
        ts = datetime.now().timestamp()
    return datetime.fromtimestamp(ts).astimezone().strftime("%Y-%m-%d")


def _seconds_of(ts_ms: Any) -> str:
    """把毫秒时间戳转成「日期 + 时分秒」，用于卡片里的时间节点。"""
    try:
        ts = float(ts_ms) / 1000.0
    except (TypeError, ValueError):
        ts = datetime.now().timestamp()
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def _like(value: str) -> str:
    """转义 LIKE 里的通配符，避免用户搜索 `%` 时把整库都匹配出来。"""
    text = str(value or "").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{text}%"


def _tags_of(raw: Any) -> list[str]:
    """把数据库里的 JSON 标签恢复成字符串列表，坏数据当作空标签。"""
    try:
        items = json.loads(raw or "[]")
    except (TypeError, ValueError):
        items = []
    if not isinstance(items, list):
        return []
    out = []
    for item in items:
        text = str(item).strip()
        if text and text not in out:
            out.append(text)
    return out[:12]


class NotesStore:
    """聊天笔记数据库和后台写入线程。"""

    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._lk = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, timeout=8.0)
        self._db.row_factory = sqlite3.Row
        self._q: queue.Queue = queue.Queue(maxsize=256)
        self._stop = threading.Event()
        self._init_db()
        self._auto = bool(self._get_meta("auto_notes", "0") == "1")
        self._th = threading.Thread(target=self._writer_loop, name="notes-writer", daemon=True)
        self._th.start()

    # ------------------------------------------------------------------ 初始化
    def _init_db(self) -> None:
        """建表 + 打开 WAL；老库重复执行也安全。"""
        with self._lk:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.execute("PRAGMA journal_mode = WAL")
            self._db.execute("PRAGMA busy_timeout = 8000")
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    day TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL DEFAULT '',
                    auto INTEGER NOT NULL DEFAULT 0,
                    remark TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    deleted_at TEXT
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                    segment_id TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    src TEXT NOT NULL DEFAULT '',
                    dst TEXT NOT NULL DEFAULT '',
                    chain TEXT NOT NULL DEFAULT 'B',
                    UNIQUE(note_id, segment_id)
                );
                CREATE INDEX IF NOT EXISTS idx_messages_note ON messages(note_id, ts);
                CREATE TABLE IF NOT EXISTS images (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                    mime TEXT NOT NULL,
                    name TEXT NOT NULL DEFAULT '',
                    data BLOB NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_images_note ON images(note_id);
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            self._db.commit()

    def _get_meta(self, key: str, default: str = "") -> str:
        row = self._db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def _set_meta(self, key: str, value: str) -> None:
        with self._lk:
            self._db.execute(
                "INSERT INTO meta(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
            self._db.commit()

    # ------------------------------------------------------------------ 自动记录
    @property
    def auto(self) -> bool:
        with self._lk:
            return self._auto

    def set_auto(self, enabled: bool) -> bool:
        """打开/关闭自动记录；关闭后已有笔记不会被删除。"""
        value = bool(enabled)
        with self._lk:
            self._auto = value
            self._db.execute(
                "INSERT INTO meta(key,value) VALUES('auto_notes',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                ("1" if value else "0",),
            )
            self._db.commit()
        return value

    def capture(self, seg: dict) -> None:
        """总线收到 B 链最终段时调用；只入队，不在音频线程里写磁盘。"""
        if not self.auto:
            return
        if str(seg.get("chain") or "") != "B" or str(seg.get("state") or "") != "done":
            return
        src = str(seg.get("src") or "").strip()
        dst = str(seg.get("dst") or "").strip()
        if not src and not dst:
            return
        # 注意：这里按“B 链每一句 done”入队，不是按秒采样；`ts` 只把该句的
        # 发生时间精确到秒，所以同一秒里确实可能有两句，但不会把一秒拆成多条。
        # 段 ID 只在一次后端进程内唯一，重启后又从 B-1 开始；如果直接拿
        # `B-14` 当去重键，今天早先进程里的 B-14 会把重启后的 B-14 顶掉，
        # 表现就是“有新的 done，但笔记条数一直不涨”。把段的起始时间一起
        # 编进去，既保留同一句多次回调的去重，又不会跨进程撞车。
        try:
            stamp = int(float(seg.get("ts") or 0))
        except (TypeError, ValueError):
            stamp = 0
        sid = str(seg.get("id") or "").strip()
        item = {
            "segment_id": f"{sid}@{stamp}" if sid else str(stamp),
            "ts": _seconds_of(seg.get("ts")),
            "day": _day_of(seg.get("ts")),
            "src": src,
            "dst": dst,
        }
        try:
            self._q.put_nowait(item)
        except queue.Full:
            # 笔记是附带功能，队列满时宁可丢一条，也不能影响实时转译。
            pass

    def _writer_loop(self) -> None:
        while not self._stop.is_set():
            try:
                item = self._q.get(timeout=0.2)
            except queue.Empty:
                continue
            if item is None:
                break
            try:
                self._record(item)
            except Exception as e:  # noqa: BLE001
                util.log(f"聊天笔记写入失败：{e!r}", "warn", "notes")

    def _record(self, item: dict) -> None:
        """把一条 B 链消息追加到当天笔记；当天笔记被删进回收站时不复活。"""
        now = _now_iso()
        with self._lk:
            self._db.execute(
                "INSERT INTO notes(day,title,auto,created_at,updated_at) VALUES(?,?,1,?,?) "
                "ON CONFLICT(day) DO UPDATE SET auto=1, updated_at=excluded.updated_at",
                (item["day"], "", now, now),
            )
            row = self._db.execute(
                "SELECT id, deleted_at FROM notes WHERE day=?", (item["day"],)
            ).fetchone()
            if row is None or row["deleted_at"]:
                self._db.commit()
                return
            cur = self._db.execute(
                "INSERT OR IGNORE INTO messages(note_id,segment_id,ts,src,dst,chain) "
                "VALUES(?,?,?,?,?, 'B')",
                (row["id"], item["segment_id"] or item["ts"], item["ts"],
                 item["src"], item["dst"]),
            )
            if cur.rowcount:
                self._db.execute(
                    "UPDATE notes SET updated_at=?, auto=1 WHERE id=?", (now, row["id"])
                )
            self._db.commit()

    # ------------------------------------------------------------------ 查询
    def settings(self) -> dict:
        return {"ok": True, "auto": self.auto,
                "today": datetime.now().astimezone().strftime("%Y-%m-%d")}

    def list_notes(self, q: str = "", frm: str = "", to: str = "",
                   tag: str = "", trash: bool = False, limit: int = 180) -> dict:
        """返回卡片摘要；搜索命中时额外给出命中条数和命中预览。"""
        q = str(q or "").strip()
        tag = str(tag or "").strip()
        frm = str(frm or "").strip()
        to = str(to or "").strip()
        if frm and not _DAY_RE.match(frm):
            frm = ""
        if to and not _DAY_RE.match(to):
            to = ""
        try:
            limit = max(1, min(int(limit), 365))
        except (TypeError, ValueError):
            limit = 180
        where = ["n.deleted_at IS NOT NULL" if trash else "n.deleted_at IS NULL"]
        args: list[Any] = []
        if frm:
            where.append("n.day >= ?")
            args.append(frm)
        if to:
            where.append("n.day <= ?")
            args.append(to)
        if tag:
            where.append("n.tags LIKE ? ESCAPE '\\'")
            args.append(f'%"{tag}"%')
        if q:
            where.append(
                "(n.remark LIKE ? ESCAPE '\\' OR n.tags LIKE ? ESCAPE '\\' OR EXISTS "
                "(SELECT 1 FROM messages m WHERE m.note_id=n.id AND "
                "(m.src LIKE ? ESCAPE '\\' OR m.dst LIKE ? ESCAPE '\\')))"
            )
            args.extend([_like(q), _like(q), _like(q), _like(q)])
        sql = ("SELECT n.* FROM notes n WHERE " + " AND ".join(where) +
               " ORDER BY n.day DESC LIMIT ?")
        filter_args = list(args)
        args.append(limit)
        with self._lk:
            rows = self._db.execute(sql, args).fetchall()
            data = [self._summary(row, q) for row in rows]
            total = self._db.execute(
                "SELECT COUNT(*) AS c FROM notes n WHERE " + " AND ".join(where),
                filter_args,
            ).fetchone()["c"]
            # 两个页签的角标要显示各自的总数，不能把当前列表长度当成另一边的数量。
            counts = self._db.execute(
                "SELECT "
                "SUM(CASE WHEN deleted_at IS NULL THEN 1 ELSE 0 END) AS active, "
                "SUM(CASE WHEN deleted_at IS NOT NULL THEN 1 ELSE 0 END) AS trash "
                "FROM notes"
            ).fetchone()
        return {"ok": True, "notes": data, "total": int(total),
                "counts": {"active": int(counts["active"] or 0),
                          "trash": int(counts["trash"] or 0)},
                "auto": self.auto,
                "today": datetime.now().astimezone().strftime("%Y-%m-%d")}

    def _summary(self, row: sqlite3.Row, q: str = "") -> dict:
        note_id = int(row["id"])
        q = str(q or "").strip()
        with self._lk:
            count = self._db.execute(
                "SELECT COUNT(*) AS c FROM messages WHERE note_id=?", (note_id,)
            ).fetchone()["c"]
            if q:
                like = _like(q)
                match_count = self._db.execute(
                    "SELECT COUNT(*) AS c FROM messages WHERE note_id=? AND "
                    "(src LIKE ? ESCAPE '\\' OR dst LIKE ? ESCAPE '\\')",
                    (note_id, like, like),
                ).fetchone()["c"]
                preview = self._db.execute(
                    "SELECT ts,src,dst FROM messages WHERE note_id=? AND "
                    "(src LIKE ? ESCAPE '\\' OR dst LIKE ? ESCAPE '\\') "
                    "ORDER BY ts DESC LIMIT 3",
                    (note_id, like, like),
                ).fetchall()
            else:
                match_count = count
                preview = self._db.execute(
                    "SELECT ts,src,dst FROM messages WHERE note_id=? "
                    "ORDER BY ts DESC LIMIT 3", (note_id,)
                ).fetchall()
            image_row = self._db.execute(
                "SELECT COUNT(*) AS c, MIN(id) AS cover_id FROM images WHERE note_id=?",
                (note_id,),
            ).fetchone()
            image_count = image_row["c"]
            cover_image_id = image_row["cover_id"]
        items = [dict(item) for item in reversed(preview)]
        return {
            "id": note_id,
            "day": row["day"],
            "title": row["title"] or "",
            "auto": bool(row["auto"]),
            "remark": row["remark"] or "",
            "tags": _tags_of(row["tags"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "deleted_at": row["deleted_at"],
            "message_count": int(count),
            "match_count": int(match_count),
            "image_count": int(image_count),
            "cover_image_id": int(cover_image_id) if cover_image_id is not None else None,
            "preview": items,
        }

    def get_note(self, note_id: int) -> dict:
        with self._lk:
            row = self._db.execute("SELECT * FROM notes WHERE id=?", (int(note_id),)).fetchone()
            if row is None:
                return {"ok": False, "err": "not found"}
            messages = [dict(item) for item in self._db.execute(
                "SELECT id,ts,src,dst,chain FROM messages WHERE note_id=? ORDER BY ts ASC",
                (int(note_id),),
            ).fetchall()]
            images = [dict(item) for item in self._db.execute(
                "SELECT id,name,mime,created_at FROM images WHERE note_id=? ORDER BY id ASC",
                (int(note_id),),
            ).fetchall()]
            data = self._summary(row)
            data["messages"] = messages
            data["images"] = images
            return {"ok": True, "note": data}

    # ------------------------------------------------------------------ 修改
    def update_note(self, body: dict) -> dict:
        note_id = int(body.get("id") or 0)
        if not note_id:
            return {"ok": False, "err": "missing id"}
        fields: list[str] = []
        args: list[Any] = []
        if "title" in body:
            fields.append("title=?")
            args.append(str(body.get("title") or "").strip()[:80])
        if "remark" in body:
            fields.append("remark=?")
            args.append(str(body.get("remark") or "").strip()[:4000])
        if "tags" in body:
            tags = []
            for item in (body.get("tags") or []):
                text = str(item).strip()[:24]
                if text and text not in tags:
                    tags.append(text)
            fields.append("tags=?")
            args.append(json.dumps(tags[:12], ensure_ascii=False))
        if not fields:
            return {"ok": False, "err": "nothing to update"}
        fields.append("updated_at=?")
        args.append(_now_iso())
        args.append(note_id)
        with self._lk:
            cur = self._db.execute(
                "UPDATE notes SET " + ", ".join(fields) + " WHERE id=?", args
            )
            self._db.commit()
        if not cur.rowcount:
            return {"ok": False, "err": "not found"}
        return self.get_note(note_id)

    def delete_notes(self, ids: list, all_active: bool = False) -> dict:
        now = _now_iso()
        with self._lk:
            if all_active:
                cur = self._db.execute(
                    "UPDATE notes SET deleted_at=? WHERE deleted_at IS NULL", (now,)
                )
            else:
                clean = [int(item) for item in ids if str(item).isdigit()]
                if not clean:
                    return {"ok": False, "err": "missing ids"}
                marks = ",".join("?" for _ in clean)
                cur = self._db.execute(
                    "UPDATE notes SET deleted_at=? WHERE id IN (" + marks + ")",
                    [now] + clean,
                )
            self._db.commit()
        return {"ok": True, "count": int(cur.rowcount)}

    def restore_notes(self, ids: list) -> dict:
        clean = [int(item) for item in (ids or []) if str(item).isdigit()]
        if not clean:
            return {"ok": False, "err": "missing ids"}
        marks = ",".join("?" for _ in clean)
        with self._lk:
            cur = self._db.execute(
                "UPDATE notes SET deleted_at=NULL, updated_at=? WHERE id IN (" + marks + ")",
                [_now_iso()] + clean,
            )
            self._db.commit()
        return {"ok": True, "count": int(cur.rowcount)}

    def purge_notes(self, ids: list, all_deleted: bool = False) -> dict:
        clean = [int(item) for item in (ids or []) if str(item).isdigit()]
        if not clean and not all_deleted:
            return {"ok": False, "err": "missing ids"}
        with self._lk:
            if all_deleted:
                cur = self._db.execute("DELETE FROM notes WHERE deleted_at IS NOT NULL")
            else:
                marks = ",".join("?" for _ in clean)
                cur = self._db.execute(
                    "DELETE FROM notes WHERE deleted_at IS NOT NULL AND id IN (" + marks + ")",
                    clean,
                )
            self._db.commit()
        return {"ok": True, "count": int(cur.rowcount)}

    # ------------------------------------------------------------------ 图片
    def add_image(self, body: dict) -> dict:
        note_id = int(body.get("id") or 0)
        if not note_id:
            return {"ok": False, "err": "missing id"}
        mime = str(body.get("mime") or "image/png").lower()
        if mime == "image/jpg":
            mime = "image/jpeg"
        if mime not in _ALLOWED_MIME:
            return {"ok": False, "err": "unsupported image type"}
        raw = str(body.get("data") or "")
        if "," in raw and raw.startswith("data:"):
            raw = raw.split(",", 1)[1]
        try:
            data = base64.b64decode(raw, validate=True)
        except Exception:  # noqa: BLE001
            return {"ok": False, "err": "invalid image data"}
        if not data or len(data) > _MAX_IMAGE_BYTES:
            return {"ok": False, "err": "image too large or empty"}
        name = os.path.basename(str(body.get("name") or "image"))[:120]
        with self._lk:
            if self._db.execute("SELECT 1 FROM notes WHERE id=?", (note_id,)).fetchone() is None:
                return {"ok": False, "err": "not found"}
            cur = self._db.execute(
                "INSERT INTO images(note_id,mime,name,data,created_at) VALUES(?,?,?,?,?)",
                (note_id, mime, name, data, _now_iso()),
            )
            self._db.execute("UPDATE notes SET updated_at=? WHERE id=?", (_now_iso(), note_id))
            self._db.commit()
            image_id = int(cur.lastrowid)
        return {"ok": True, "id": image_id}

    def image_bytes(self, image_id: int) -> tuple[bytes, str, str] | None:
        with self._lk:
            row = self._db.execute(
                "SELECT mime,name,data FROM images WHERE id=?", (int(image_id),)
            ).fetchone()
        if row is None:
            return None
        return bytes(row["data"]), str(row["mime"]), str(row["name"])

    def delete_image(self, image_id: int) -> dict:
        with self._lk:
            row = self._db.execute("SELECT note_id FROM images WHERE id=?", (int(image_id),)).fetchone()
            if row is None:
                return {"ok": False, "err": "not found"}
            self._db.execute("DELETE FROM images WHERE id=?", (int(image_id),))
            self._db.execute("UPDATE notes SET updated_at=? WHERE id=?", (_now_iso(), row["note_id"]))
            self._db.commit()
        return {"ok": True}

    def close(self) -> None:
        """停止后台线程并关闭连接；App.quit 时调用，避免 WAL 文件留在半写状态。"""
        self._stop.set()
        try:
            self._q.put_nowait(None)
        except queue.Full:
            pass
        try:
            # 写线程可能正卡在一次 SQLite 提交里；至少给它留出完成时间，
            # 不能只等 1 秒就 close，否则 _record() 会拿着已关闭的连接继续执行。
            self._th.join(timeout=3.0)
        except Exception:  # noqa: BLE001
            pass
        if self._th.is_alive():
            util.log("笔记写入线程未在 3 秒内退出，跳过数据库关闭以避免半写损坏", "warn", "notes")
            return
        with self._lk:
            try:
                self._db.commit()
                self._db.close()
            except Exception:  # noqa: BLE001
                pass
