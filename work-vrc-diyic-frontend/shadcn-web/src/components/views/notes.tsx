"use client";

// 这个文件是“聊天笔记”页面：按天归档 B 链聊天，支持检索、标签、备注、图片和回收站。
import * as React from "react";
import { createPortal } from "react-dom";
import {
  ArchiveRestore,
  CalendarDays,
  Check,
  ChevronRight,
  Clock3,
  ImageOff,
  ImagePlus,
  MessageSquare,
  PencilLine,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
  Tags,
  Trash2,
  X,
} from "lucide-react";
import { cn } from "cn";
import { useBackend } from "@/components/backend-provider";
import {
  EmptyState,
  MetricTile,
  PageHeader,
  Panel,
  StatusPill,
} from "@/components/ui-bits";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import {
  addNoteImage,
  deleteNoteImage,
  deleteNotes,
  getNote,
  getNotes,
  noteImageUrl,
  purgeNotes,
  restoreNotes,
  saveNotesSettings,
  updateNote,
} from "@/lib/api";
import type { NoteDetail, NoteSummary } from "@/lib/types";

type Filters = {
  q: string;
  from: string;
  to: string;
  tag: string;
};

type PreviewImage = {
  id: number;
  name?: string;
};

const EMPTY_FILTERS: Filters = { q: "", from: "", to: "", tag: "" };
const WEEKDAYS = ["星期日", "星期一", "星期二", "星期三", "星期四", "星期五", "星期六"];

const TAG_TONES = [
  "border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-900/60 dark:bg-sky-950/40 dark:text-sky-300",
  "border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-900/60 dark:bg-violet-950/40 dark:text-violet-300",
  "border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-300",
  "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300",
  "border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-300",
];

function tagTone(tag: string): string {
  let hash = 0;
  for (const char of tag) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return TAG_TONES[hash % TAG_TONES.length];
}

function dayParts(day: string) {
  const [year, month, date] = (day || "").split("-").map(Number);
  if (!year || !month || !date) {
    return { monthDay: day || "未知日期", weekday: "", year: "" };
  }
  const dt = new Date(year, month - 1, date);
  return {
    monthDay: `${month} 月 ${date} 日`,
    weekday: WEEKDAYS[dt.getDay()] || "",
    year: String(year),
  };
}

function clockOf(ts: string): string {
  const date = new Date(ts);
  if (Number.isNaN(date.getTime())) return ts;
  return date.toLocaleTimeString("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

function fileToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error || new Error("读取图片失败"));
    reader.readAsDataURL(file);
  });
}

function assertOk(result: { ok?: boolean; err?: string } | null | undefined, fallback: string) {
  // 后端统一用 HTTP 200 + {ok:false} 表示业务失败；不检查会被前端误报成成功。
  if (!result || result.ok === false) {
    throw new Error(result?.err || fallback);
  }
  return result;
}

function ImageLightbox({ image, onClose }: { image: PreviewImage; onClose: () => void }) {
  // 用固定层而不是再套一层 Dialog：笔记详情本身已经是弹窗，嵌套弹窗在关闭时会抢焦点和滚动锁。
  React.useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      // 捕获阶段拦住 Esc，避免同时把下面的笔记详情一起关掉。
      event.preventDefault();
      event.stopPropagation();
      onClose();
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [onClose]);

  if (typeof document === "undefined") return null;

  // 必须挂到 body：笔记详情是 Base UI 的 Portal 弹窗，若把预览层留在页面容器里，
  // 会被详情弹窗所在的层叠上下文压住，出现“弹窗盖住大图”的情况。
  return createPortal(
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/85 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="查看笔记图片"
      onClick={onClose}
    >
      <div
        className="relative flex max-h-[92vh] max-w-[96vw] flex-col items-center gap-3"
        onClick={(event) => event.stopPropagation()}
      >
        {/* 笔记图片走本地 SQLite 二进制接口，不需要 Next 图片优化器。 */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={noteImageUrl(image.id)}
          alt={image.name || "笔记图片"}
          className="max-h-[84vh] max-w-[94vw] rounded-xl bg-black/20 object-contain shadow-2xl"
          decoding="async"
        />
        <div className="flex max-w-[90vw] items-center gap-2 text-xs text-white/80">
          <span className="truncate">{image.name || "笔记图片"}</span>
          <span className="shrink-0 text-white/50">点击背景或按 Esc 关闭</span>
        </div>
        <Button
          type="button"
          variant="secondary"
          size="icon-sm"
          className="absolute top-3 right-3 rounded-full shadow-lg"
          onClick={onClose}
          aria-label="关闭图片"
          autoFocus
        >
          <X className="size-4" />
        </Button>
      </div>
    </div>,
    document.body,
  );
}

export function NotesView() {
  const { notify } = useBackend();
  const [notes, setNotes] = React.useState<NoteSummary[]>([]);
  const [total, setTotal] = React.useState(0);
  const [counts, setCounts] = React.useState({ active: 0, trash: 0 });
  const [auto, setAuto] = React.useState(false);
  const [today, setToday] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [trash, setTrash] = React.useState(false);
  const [filters, setFilters] = React.useState<Filters>(EMPTY_FILTERS);
  const [draft, setDraft] = React.useState<Filters>(EMPTY_FILTERS);
  const [selected, setSelected] = React.useState<number[]>([]);

  const [detailOpen, setDetailOpen] = React.useState(false);
  const [detail, setDetail] = React.useState<NoteDetail | null>(null);
  const [detailLoading, setDetailLoading] = React.useState(false);
  const [previewImage, setPreviewImage] = React.useState<PreviewImage | null>(null);
  const [editTitle, setEditTitle] = React.useState("");
  const [editRemark, setEditRemark] = React.useState("");
  const [editTags, setEditTags] = React.useState<string[]>([]);
  const [tagDraft, setTagDraft] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  const [uploading, setUploading] = React.useState(false);
  const fileRef = React.useRef<HTMLInputElement | null>(null);
  const loadSeq = React.useRef(0);

  const load = React.useCallback(
    async (keepSelection = false, silent = false) => {
      const seq = loadSeq.current + 1;
      loadSeq.current = seq;
      if (!silent) setLoading(true);
      try {
        const result = await getNotes({
          q: filters.q,
          from: filters.from,
          to: filters.to,
          tag: filters.tag,
          trash,
          limit: 365,
        });
        // 筛选条件切换后旧请求可能后到；只接受最后一次请求的结果。
        if (seq !== loadSeq.current) return;
        setNotes(result.notes || []);
        setTotal(result.total || 0);
        setCounts((current) => result.counts ?? {
          active: trash ? current.active : result.total || 0,
          trash: trash ? result.total || 0 : current.trash,
        });
        setAuto(Boolean(result.auto));
        setToday(result.today || "");
        if (!keepSelection) setSelected([]);
      } catch (reason) {
        if (seq === loadSeq.current && !silent) {
          notify(reason instanceof Error ? reason.message : "聊天笔记加载失败", "error");
        }
      } finally {
        if (seq === loadSeq.current) setLoading(false);
      }
    },
    [filters, trash, notify],
  );

  React.useEffect(() => {
    // 首屏请求放到下一个宏任务里，避免在 effect 同步 setState 触发级联渲染；
    // 组件卸载时取消这次请求，防止旧筛选条件把新结果覆盖掉。
    let cancelled = false;
    const timer = window.setTimeout(() => {
      if (!cancelled) void load();
    }, 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [load]);

  React.useEffect(() => {
    // 笔记是持续写入 SQLite 的：页面打开期间每 4 秒静默拉一次最新列表，
    // 这样 B 链新句子完成后，卡片句数和顶部“句子数量”不需要手动刷新。
    // 使用 silent=true 避免每次轮询都把整页切到 loading 状态。
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void load(true, true);
    }, 4000);
    return () => window.clearInterval(timer);
  }, [load]);

  const applyFilters = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFilters({ ...draft });
  };

  const resetFilters = () => {
    setDraft(EMPTY_FILTERS);
    setFilters(EMPTY_FILTERS);
  };

  const toggleAuto = async (enabled: boolean) => {
    const previous = auto;
    setAuto(enabled);
    try {
      const result = await saveNotesSettings(enabled);
      assertOk(result, "自动记录开关保存失败");
      setAuto(Boolean(result.auto));
      notify(
        enabled ? "已开启自动记录：每天的 B 链聊天会自动归档" : "已关闭自动记录，已有笔记不会删除",
        "success",
      );
    } catch (reason) {
      setAuto(previous);
      notify(reason instanceof Error ? reason.message : "自动记录开关保存失败", "error");
    }
  };

  const openNote = async (id: number) => {
    setDetailOpen(true);
    setDetail(null);
    setPreviewImage(null);
    setDetailLoading(true);
    try {
      const result = await getNote(id);
      if (result.ok && result.note) {
        setDetail(result.note);
        setEditTitle(result.note.title || "");
        setEditRemark(result.note.remark || "");
        setEditTags([...result.note.tags]);
        setTagDraft("");
      } else {
        notify("这篇笔记不存在或已被清理", "error");
        setDetailOpen(false);
      }
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : "笔记详情加载失败", "error");
      setDetailOpen(false);
    } finally {
      setDetailLoading(false);
    }
  };

  const toggleSelected = (id: number) => {
    setSelected((current) =>
      current.includes(id) ? current.filter((item) => item !== id) : [...current, id],
    );
  };

  const allSelected = notes.length > 0 && notes.every((note) => selected.includes(note.id));

  const toggleSelectAll = () => {
    setSelected(allSelected ? [] : notes.map((note) => note.id));
  };

  const deleteSelected = async () => {
    if (!selected.length) return;
    if (trash) {
      if (!window.confirm(`彻底删除选中的 ${selected.length} 篇笔记？此操作不可恢复。`)) return;
      try {
        assertOk(await purgeNotes(selected), "删除失败");
        notify("已彻底删除选中的笔记", "success");
        await load();
      } catch (reason) {
        notify(reason instanceof Error ? reason.message : "删除失败", "error");
      }
      return;
    }
    if (!window.confirm(`把选中的 ${selected.length} 篇笔记移入回收站？`)) return;
    try {
      assertOk(await deleteNotes(selected), "删除失败");
      notify("已移入回收站，可在回收站恢复", "success");
      await load();
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : "删除失败", "error");
    }
  };

  const deleteAll = async () => {
    if (!notes.length) return;
    // 有筛选条件时只能删当前列表；旧实现无条件 all=true 会越过筛选清空全库。
    const filtered = Boolean(filters.q || filters.from || filters.to || filters.tag);
    const ids = notes.map((note) => note.id);
    if (trash) {
      const tip = filtered
        ? `彻底删除当前筛选项下的 ${ids.length} 篇笔记？此操作不可恢复。`
        : "清空回收站？其中的聊天笔记将无法恢复。";
      if (!window.confirm(tip)) return;
      try {
        assertOk(await (filtered ? purgeNotes(ids) : purgeNotes([], true)), "清空失败");
        notify(filtered ? "已彻底删除当前筛选项下的笔记" : "回收站已清空", "success");
        await load();
      } catch (reason) {
        notify(reason instanceof Error ? reason.message : "清空失败", "error");
      }
      return;
    }
    const tip = filtered
      ? `把当前筛选项下的 ${ids.length} 篇聊天笔记移入回收站？`
      : "把当前列表里的全部聊天笔记移入回收站？";
    if (!window.confirm(tip)) return;
    try {
      assertOk(await (filtered ? deleteNotes(ids) : deleteNotes([], true)), "清空失败");
      notify(filtered ? "当前筛选项下的笔记已移入回收站" : "全部聊天笔记已移入回收站", "success");
      await load();
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : "清空失败", "error");
    }
  };

  const restoreSelected = async () => {
    if (!selected.length) return;
    try {
      assertOk(await restoreNotes(selected), "恢复失败");
      notify("已恢复选中的笔记", "success");
      await load();
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : "恢复失败", "error");
    }
  };

  const saveMeta = async () => {
    if (!detail) return;
    setSaving(true);
    try {
      // 把输入框里还没回车的草稿也一起保存，避免用户打完字直接点保存时丢掉最后一个标签。
      const tags = Array.from(new Set([...editTags, tagDraft.trim()].filter(Boolean)));
      const result = await updateNote(detail.id, {
        title: editTitle.trim(),
        remark: editRemark,
        tags,
      });
      assertOk(result, "保存失败");
      if (result.note) {
        setDetail(result.note);
        setEditTitle(result.note.title || "");
        setEditRemark(result.note.remark || "");
        setEditTags([...result.note.tags]);
        setTagDraft("");
      }
      notify("笔记信息已保存", "success");
      await load(true);
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : "保存失败", "error");
    } finally {
      setSaving(false);
    }
  };

  const addTag = (raw?: string) => {
    const value = (raw ?? tagDraft).trim().replace(/^#/, "");
    if (!value) return;
    setEditTags((current) => (current.includes(value) ? current : [...current, value]));
    setTagDraft("");
  };

  const onTagKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    // 中文输入法选词时也会触发 Enter，这时不能把候选词当成“提交标签”。
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Enter" || event.key === "," || event.key === "，") {
      event.preventDefault();
      addTag();
      return;
    }
    if (event.key === "Backspace" && !tagDraft && editTags.length) {
      setEditTags((current) => current.slice(0, -1));
    }
  };

  const uploadImages = async (event: React.ChangeEvent<HTMLInputElement>) => {
    if (!detail) return;
    const files = Array.from(event.target.files || []);
    event.target.value = "";
    if (!files.length) return;
    setUploading(true);
    try {
      for (const file of files) {
        if (!file.type.startsWith("image/")) {
          notify(`${file.name} 不是图片文件`, "error");
          continue;
        }
        if (file.size >= 1024 * 1024 * 1024) {
          notify(`${file.name} 不小于 1 GB，已跳过`, "error");
          continue;
        }
        const data = await fileToDataUrl(file);
        assertOk(await addNoteImage({
          id: detail.id,
          name: file.name,
          mime: file.type,
          data,
        }), "图片上传失败");
      }
      const refreshed = await getNote(detail.id);
      if (refreshed.note) setDetail(refreshed.note);
      notify("图片已添加到笔记", "success");
      await load(true);
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : "图片上传失败", "error");
    } finally {
      setUploading(false);
    }
  };

  const removeImage = async (imageId: number) => {
    if (!detail) return;
    try {
      assertOk(await deleteNoteImage(imageId), "移除图片失败");
      if (previewImage?.id === imageId) setPreviewImage(null);
      const refreshed = await getNote(detail.id);
      if (refreshed.note) setDetail(refreshed.note);
      notify("图片已移除", "success");
      await load(true);
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : "移除图片失败", "error");
    }
  };

  const deleteDetail = async () => {
    if (!detail) return;
    if (!window.confirm("把这篇聊天笔记移入回收站？")) return;
    try {
      assertOk(await deleteNotes([detail.id]), "删除失败");
      setDetailOpen(false);
      notify("已移入回收站", "success");
      await load();
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : "删除失败", "error");
    }
  };

  const restoreDetail = async () => {
    if (!detail) return;
    try {
      assertOk(await restoreNotes([detail.id]), "恢复失败");
      setDetailOpen(false);
      notify("笔记已恢复", "success");
      await load();
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : "恢复失败", "error");
    }
  };

  const uniqueTags = new Set(notes.flatMap((note) => note.tags));
  const totalMessages = notes.reduce((sum, note) => sum + note.message_count, 0);

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="语言学习"
        title="聊天笔记"
        description="把 VRChat 里 B 链识别到的聊天按天留档，日后再回来看原话、译文、标签和截图。"
        actions={
          <Button variant="outline" onClick={() => void load(true)} disabled={loading}>
            <RefreshCw className={cn("size-4", loading && "animate-spin")} />
            刷新
          </Button>
        }
      />

      <Panel
        title="自动归档"
        description="只记录 B 链（别人说的话）的最终字幕；默认关闭，开启后按自然日自动生成一篇笔记。"
        action={
          <Switch
            checked={auto}
            onCheckedChange={(checked) => void toggleAuto(Boolean(checked))}
            aria-label="自动生成聊天笔记"
          />
        }
      >
        <div className="flex flex-wrap items-center gap-3">
          <StatusPill tone={auto ? "success" : "neutral"} pulse={auto}>
            {auto ? "自动记录中" : "仅保留已有笔记"}
          </StatusPill>
          <p className="text-xs leading-5 text-muted-foreground">
            {auto
              ? `今天的日期是 ${today || "—"}；B 链每收尾一句，就追加到当天的笔记里。`
              : "打开后，之后识别到的 B 链聊天才会进笔记；关闭不会删除已经生成的笔记。"}
          </p>
        </div>
      </Panel>

      <div className="grid gap-4 sm:grid-cols-3">
        <MetricTile label="笔记数量" value={total} hint="当前筛选范围" accent="blue" />
        <MetricTile label="句子数量" value={totalMessages} hint="按 B 链逐句累计" accent="green" />
        <MetricTile label="使用标签" value={uniqueTags.size} hint="当前列表里的标签" accent="amber" />
      </div>

      <Panel title="筛选与检索" description="按内容、日期区间、标签查找某一天的聊天；清空条件后点“搜索”即可看全部。">
        <form onSubmit={applyFilters} className="space-y-3">
          <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,10rem)_minmax(0,10rem)_minmax(0,10rem)_auto]">
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={draft.q}
                onChange={(event) => setDraft((current) => ({ ...current, q: event.target.value }))}
                placeholder="搜索原文、译文、备注或标签"
                className="pl-9"
              />
            </div>
            <label className="relative">
              <span className="sr-only">开始日期</span>
              <CalendarDays className="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground" />
              <Input
                type="date"
                value={draft.from}
                onChange={(event) => setDraft((current) => ({ ...current, from: event.target.value }))}
                className="pl-8"
                aria-label="开始日期"
              />
            </label>
            <label className="relative">
              <span className="sr-only">结束日期</span>
              <CalendarDays className="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground" />
              <Input
                type="date"
                value={draft.to}
                onChange={(event) => setDraft((current) => ({ ...current, to: event.target.value }))}
                className="pl-8"
                aria-label="结束日期"
              />
            </label>
            <div className="relative">
              <Tags className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={draft.tag}
                onChange={(event) => setDraft((current) => ({ ...current, tag: event.target.value }))}
                placeholder="标签"
                className="pl-9"
              />
            </div>
            <div className="flex gap-2">
              <Button type="submit" className="flex-1">
                搜索
              </Button>
              <Button type="button" variant="outline" onClick={resetFilters}>
                重置
              </Button>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <span>快捷标签：</span>
            {Array.from(uniqueTags).slice(0, 8).map((tag) => (
              <button
                key={tag}
                type="button"
                onClick={() => {
                  setDraft((current) => ({ ...current, tag }));
                  setFilters((current) => ({ ...current, tag }));
                }}
                className={cn(
                  "rounded-full border px-2 py-0.5 transition-opacity hover:opacity-75",
                  tagTone(tag),
                )}
              >
                {tag}
              </button>
            ))}
            {!uniqueTags.size ? <span>还没有标签，打开一篇笔记后可以添加</span> : null}
          </div>
        </form>
      </Panel>

      <div className="flex flex-wrap items-center gap-2 border-b pb-2">
        <button
          type="button"
          onClick={() => {
            setTrash(false);
            setSelected([]);
          }}
          className={cn(
            "inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm transition-colors",
            !trash ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted",
          )}
        >
          <MessageSquare className="size-4" />
          笔记本
          <span className={cn("rounded-full px-1.5 text-[10px]", !trash ? "bg-primary-foreground/20" : "bg-muted")}>
            {counts.active}
          </span>
        </button>
        <button
          type="button"
          onClick={() => {
            setTrash(true);
            setSelected([]);
          }}
          className={cn(
            "inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm transition-colors",
            trash ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted",
          )}
        >
          <Trash2 className="size-4" />
          回收站
          <span className={cn("rounded-full px-1.5 text-[10px]", trash ? "bg-primary-foreground/20" : "bg-muted")}>
            {counts.trash}
          </span>
        </button>
        <div className="ml-auto flex items-center gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void load(true)}
            disabled={loading}
            title="重新读取后端数据"
          >
            <RotateCcw className={cn("size-3.5", loading && "animate-spin")} />
            同步
          </Button>
        </div>
      </div>

      {notes.length ? (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border bg-card px-4 py-3">
          <label className="flex cursor-pointer items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={allSelected}
              onChange={toggleSelectAll}
              className="size-4 rounded border-input accent-primary"
            />
            全选当前列表
          </label>
          <span className="text-xs text-muted-foreground">已选 {selected.length} 篇</span>
          <div className="ml-auto flex flex-wrap gap-2">
            {trash ? (
              <Button variant="outline" size="sm" onClick={() => void restoreSelected()} disabled={!selected.length}>
                <ArchiveRestore className="size-3.5" />
                恢复
              </Button>
            ) : null}
            <Button
              variant="destructive"
              size="sm"
              onClick={() => void deleteSelected()}
              disabled={!selected.length}
            >
              <Trash2 className="size-3.5" />
              {trash ? "彻底删除" : "移入回收站"}
            </Button>
            <Button variant="outline" size="sm" onClick={() => void deleteAll()} disabled={!notes.length}>
              {trash ? "清空回收站" : "清空全部"}
            </Button>
          </div>
        </div>
      ) : null}

      {loading && !notes.length ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {[0, 1, 2].map((item) => (
            <div key={item} className="h-72 animate-pulse rounded-2xl border bg-muted/40" />
          ))}
        </div>
      ) : notes.length ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {notes.map((note) => (
            <NoteCard
              key={note.id}
              note={note}
              trash={trash}
              query={filters.q}
              selected={selected.includes(note.id)}
              onToggle={() => toggleSelected(note.id)}
              onOpen={() => void openNote(note.id)}
              onPreviewImage={setPreviewImage}
              onTag={(tag) => {
                setDraft((current) => ({ ...current, tag }));
                setFilters((current) => ({ ...current, tag }));
              }}
            />
          ))}
        </div>
      ) : (
        <EmptyState
          icon={<MessageSquare className="size-5" />}
          title={trash ? "回收站是空的" : filters.q || filters.from || filters.to || filters.tag ? "没有找到匹配的聊天笔记" : "还没有聊天笔记"}
          description={
            trash
              ? "被删除的聊天笔记会先放在这里，确认不需要后再彻底删除。"
              : "打开上方的“自动归档”，B 链聊天就会按天写进笔记；也可以先检查筛选条件。"
          }
          action={
            filters.q || filters.from || filters.to || filters.tag ? (
              <Button variant="outline" size="sm" onClick={resetFilters}>
                清空筛选
              </Button>
            ) : null
          }
        />
      )}

      {/* 大图层是独立 fixed 层；详情弹窗保持模态会禁掉外部指针事件，所以预览时暂时解除模态。 */}
      <Dialog
        open={detailOpen}
        onOpenChange={setDetailOpen}
        modal={!previewImage}
        disablePointerDismissal={Boolean(previewImage)}
      >
        <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-4xl">
          <DialogHeader>
            <DialogTitle className="flex flex-wrap items-center gap-2">
              {detail ? `${dayParts(detail.day).monthDay} · 聊天笔记` : "聊天笔记"}
              {detail?.deleted_at ? <Badge variant="destructive">回收站</Badge> : null}
            </DialogTitle>
            <DialogDescription>
              {detail
                ? `${dayParts(detail.day).year} ${dayParts(detail.day).weekday} · 共 ${detail.message_count} 条 B 链消息`
                : detailLoading
                  ? "正在读取笔记…"
                  : "这篇笔记暂时不可用"}
            </DialogDescription>
          </DialogHeader>

          {detailLoading ? (
            <div className="py-16 text-center text-sm text-muted-foreground">正在读取聊天记录…</div>
          ) : detail ? (
            <div className="space-y-4">
              <div className="space-y-4 rounded-xl border bg-muted/20 p-4">
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <label htmlFor="note-title" className="text-sm font-medium">标题</label>
                    <span className="text-[11px] tabular-nums text-muted-foreground">{editTitle.length} / 80</span>
                  </div>
                  <Input
                    id="note-title"
                    value={editTitle}
                    onChange={(event) => setEditTitle(event.target.value)}
                    placeholder="给这一天起个标题"
                    maxLength={80}
                    className="h-10 bg-background"
                  />
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium">标签</span>
                    <span className="text-[11px] tabular-nums text-muted-foreground">{editTags.length} 个标签</span>
                  </div>
                  <div className="flex min-h-10 flex-wrap items-center gap-1.5 rounded-lg border bg-background px-2 py-1">
                    {editTags.map((tag) => (
                      <span
                        key={tag}
                        className={cn(
                          "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px]",
                          tagTone(tag),
                        )}
                      >
                        {tag}
                        <button
                          type="button"
                          onClick={() => setEditTags((current) => current.filter((item) => item !== tag))}
                          className="rounded-full opacity-60 hover:opacity-100"
                          aria-label={`删除标签 ${tag}`}
                        >
                          <X className="size-3" />
                        </button>
                      </span>
                    ))}
                    <Input
                      value={tagDraft}
                      onChange={(event) => setTagDraft(event.target.value)}
                      onKeyDown={onTagKeyDown}
                      placeholder={editTags.length ? "继续输入…" : "输入标签后按回车"}
                      maxLength={24}
                      className="h-7 min-w-[8rem] flex-1 border-0 bg-transparent px-1 shadow-none focus-visible:ring-0 dark:bg-transparent"
                    />
                  </div>
                  <p className="text-[11px] text-muted-foreground">回车或逗号添加，点 × 删除；同一标签在卡片上颜色一致</p>
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <label htmlFor="note-remark" className="text-sm font-medium">备注</label>
                    <span className="text-[11px] tabular-nums text-muted-foreground">{editRemark.length} 字</span>
                  </div>
                  <Textarea
                    id="note-remark"
                    value={editRemark}
                    onChange={(event) => setEditRemark(event.target.value)}
                    placeholder="记一下这天聊了什么、后来要做什么…"
                    rows={5}
                    className="min-h-32 max-h-[40vh] resize-y bg-background leading-6"
                  />
                </div>

                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium">图片</span>
                      <span className="text-[11px] tabular-nums text-muted-foreground">{detail.images.length} 张</span>
                    </div>
                    <input
                      ref={fileRef}
                      type="file"
                      accept="image/*"
                      multiple
                      className="sr-only"
                      disabled={uploading}
                      onChange={(event) => void uploadImages(event)}
                    />
                    {/* 用按钮主动触发隐藏 input，比依赖 label 的隐式激活更稳；
                        某些浏览器/弹窗焦点环境下点击 label 不会触发 change。 */}
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="gap-1.5"
                      disabled={uploading}
                      onClick={() => fileRef.current?.click()}
                    >
                      <ImagePlus className="size-3.5" />
                      {uploading ? "上传中…" : "添加图片"}
                    </Button>
                  </div>
                  {detail.images.length ? (
                    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                      {detail.images.map((image) => (
                        <div key={image.id} className="group relative overflow-hidden rounded-lg border bg-muted">
                          <button
                            type="button"
                            className="block w-full cursor-zoom-in"
                            onClick={() => setPreviewImage({ id: image.id, name: image.name })}
                            title="点击放大"
                            aria-label={`放大查看 ${image.name || "笔记图片"}`}
                          >
                            {/* 图片来自本机 SQLite，用普通 img 即可；不经过 Next 图片优化服务。 */}
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img
                              src={noteImageUrl(image.id)}
                              alt={image.name || "笔记图片"}
                              className="block aspect-square w-full object-cover"
                            />
                          </button>
                          <button
                            type="button"
                            onClick={() => void removeImage(image.id)}
                            className="absolute top-1 right-1 z-10 rounded-full bg-black/70 p-1 text-white opacity-0 transition-opacity group-hover:opacity-100"
                            aria-label="移除图片"
                          >
                            <X className="size-3" />
                          </button>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="rounded-lg border border-dashed px-3 py-4 text-center text-xs text-muted-foreground">
                      可以把这天的截图拖进来留档；图片会直接存进本地 SQLite。
                    </p>
                  )}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button size="sm" onClick={() => void saveMeta()} disabled={saving}>
                  <Check className="size-3.5" />
                  {saving ? "保存中…" : "保存基本信息"}
                </Button>
                <span className="text-xs text-muted-foreground">标签会出现在卡片上，也可以用来筛选。</span>
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-medium">聊天记录（逐句）</h3>
                  <Badge variant="outline">{detail.messages.length} 句</Badge>
                </div>
                <div className="max-h-[42vh] space-y-2 overflow-y-auto rounded-lg border bg-muted/20 p-3 scrollbar-thin">
                  {detail.messages.map((message, index) => (
                    <div key={`${message.id || index}-${message.ts}`} className="rounded-lg border bg-background px-3 py-2">
                      <div className="flex items-center gap-2 text-[10px] text-muted-foreground">
                        <Clock3 className="size-3" />
                        <span className="tabular-nums">{clockOf(message.ts)}</span>
                        <Badge variant="outline" className="h-4 px-1 text-[9px]">B 链</Badge>
                      </div>
                      <p className="mt-1 text-sm leading-5">{message.src || "（无原文）"}</p>
                      <p className="mt-0.5 text-xs leading-5 text-muted-foreground">{message.dst || "（无译文）"}</p>
                    </div>
                  ))}
                  {!detail.messages.length ? (
                    <p className="py-6 text-center text-xs text-muted-foreground">这篇笔记还没有聊天句子。</p>
                  ) : null}
                </div>
              </div>
            </div>
          ) : null}

          <DialogFooter className="flex-wrap">
            {detail ? (
              <>
                {detail.deleted_at ? (
                  <Button variant="outline" onClick={() => void restoreDetail()}>
                    <ArchiveRestore className="size-4" />
                    恢复笔记
                  </Button>
                ) : (
                  <Button variant="destructive" onClick={() => void deleteDetail()}>
                    <Trash2 className="size-4" />
                    移入回收站
                  </Button>
                )}
                <Button variant="outline" onClick={() => setDetailOpen(false)}>
                  关闭
                </Button>
              </>
            ) : (
              <Button variant="outline" onClick={() => setDetailOpen(false)}>
                关闭
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>
      {previewImage ? (
        <ImageLightbox image={previewImage} onClose={() => setPreviewImage(null)} />
      ) : null}
    </div>
  );
}

function NoteCard({
  note,
  trash,
  query,
  selected,
  onToggle,
  onOpen,
  onPreviewImage,
  onTag,
}: {
  note: NoteSummary;
  trash: boolean;
  query: string;
  selected: boolean;
  onToggle: () => void;
  onOpen: () => void;
  onPreviewImage: (image: PreviewImage) => void;
  onTag: (tag: string) => void;
}) {
  const parts = dayParts(note.day);
  const [fallbackCover, setFallbackCover] = React.useState<{ noteId: number; imageId: number | null }>({
    noteId: note.id,
    imageId: null,
  });

  // 兼容旧后端：老版本列表没有 cover_image_id，但详情接口一直带 images；
  // 这种情况下补一次详情请求拿首图，后端更新后则直接走列表字段，不再多发请求。
  React.useEffect(() => {
    if (note.cover_image_id || !note.image_count) return;
    let cancelled = false;
    void getNote(note.id)
      .then((result) => {
        if (!cancelled) {
          setFallbackCover({ noteId: note.id, imageId: result.note?.images?.[0]?.id ?? null });
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [note.id, note.cover_image_id, note.image_count]);

  const coverId =
    note.cover_image_id ??
    (note.image_count && fallbackCover.noteId === note.id ? fallbackCover.imageId : null);
  return (
    <article
      className={cn(
        "group relative flex cursor-pointer flex-col overflow-hidden rounded-2xl border bg-card shadow-[0_1px_2px_rgba(0,0,0,0.05),0_14px_32px_-20px_rgba(0,0,0,0.35)] transition-all hover:-translate-y-0.5 hover:border-primary/30 hover:shadow-[0_2px_4px_rgba(0,0,0,0.08),0_20px_44px_-22px_rgba(0,0,0,0.42)] dark:shadow-[0_1px_2px_rgba(0,0,0,0.4),0_14px_32px_-20px_rgba(0,0,0,0.8)]",
        selected && "ring-2 ring-primary/40",
        trash && "opacity-80",
      )}
      onClick={onOpen}
      onKeyDown={(event) => {
        // 卡片里的复选框、标签、封面按钮也接收键盘事件；只在卡片自身获得焦点时打开详情。
        if (event.target !== event.currentTarget) return;
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onOpen();
        }
      }}
      tabIndex={0}
      role="button"
      aria-label={`打开 ${parts.monthDay} 的聊天笔记`}
    >
      <div className="flex items-start gap-3 p-5 pb-3">
        <input
          type="checkbox"
          checked={selected}
          onClick={(event) => event.stopPropagation()}
          onChange={onToggle}
          className="mt-1 size-4 shrink-0 rounded border-input accent-primary"
          aria-label={`选择 ${parts.monthDay} 的聊天笔记`}
        />
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="text-xs font-medium tracking-[0.12em] text-muted-foreground uppercase">
                {parts.year} · {parts.weekday}
              </p>
              <h3 className="mt-1 text-xl font-semibold tracking-tight">{parts.monthDay}</h3>
            </div>
            <Badge variant="outline" className="shrink-0 gap-1 font-normal">
              {note.auto ? <Sparkles className="size-3" /> : <PencilLine className="size-3" />}
              {note.auto ? "自动" : "手记"}
            </Badge>
          </div>
          <p className="mt-1 truncate text-sm text-muted-foreground">
            {note.title || "这一天还没有标题"}
          </p>
        </div>
      </div>

      <div className="flex flex-wrap gap-1.5 px-5 pb-3">
        {note.tags.length ? (
          note.tags.map((tag) => (
            <button
              key={tag}
              type="button"
              onClick={(event) => {
                event.stopPropagation();
                onTag(tag);
              }}
              className={cn("rounded-full border px-2 py-0.5 text-[10px]", tagTone(tag))}
            >
              {tag}
            </button>
          ))
        ) : (
          <span className="text-[11px] text-muted-foreground">暂无标签</span>
        )}
      </div>

      <div className="mx-5 mb-3 overflow-hidden rounded-xl border bg-muted/20">
        <div className="relative aspect-[16/9]">
          {coverId ? (
            <>
              <button
                type="button"
                className="block h-full w-full cursor-zoom-in"
                onClick={(event) => {
                  event.stopPropagation();
                  onPreviewImage({ id: coverId, name: `${parts.monthDay} 的笔记图片` });
                }}
                title="点击放大"
                aria-label="放大查看笔记封面"
              >
                {/* 图片来自本地 SQLite 的二进制接口，不是静态资源，因此不使用 next/image 的远程加载器。 */}
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={noteImageUrl(coverId)}
                  alt={`${parts.monthDay} 的笔记图片`}
                  className="block h-full w-full object-cover"
                  loading="lazy"
                  decoding="async"
                />
              </button>
              {note.image_count > 1 ? (
                <span className="absolute right-2 bottom-2 rounded-full bg-black/65 px-2 py-0.5 text-[10px] text-white">
                  +{note.image_count - 1}
                </span>
              ) : null}
            </>
          ) : (
            <div className="flex h-full flex-col items-center justify-center gap-1 text-muted-foreground">
              <ImageOff className="size-5" />
              <span className="text-[11px]">暂无图片</span>
            </div>
          )}
        </div>
      </div>

      <div className="mx-5 mb-4 space-y-2 rounded-xl border bg-muted/25 p-3">
        {note.preview.length ? (
          note.preview.map((message, index) => (
            <div key={`${message.ts}-${index}`} className="space-y-0.5">
              <div className="flex items-center gap-2 text-[10px] tabular-nums text-muted-foreground">
                <Clock3 className="size-2.5" />
                {clockOf(message.ts)}
              </div>
              <p className="truncate text-xs leading-5">{message.src || "（无原文）"}</p>
              <p className="truncate text-[11px] leading-4 text-muted-foreground">{message.dst || "（无译文）"}</p>
            </div>
          ))
        ) : (
          <p className="py-2 text-center text-xs text-muted-foreground">还没有聊天内容</p>
        )}
      </div>

      <div className="mt-auto flex items-center gap-2 border-t px-5 py-3 text-[11px] text-muted-foreground">
        <span className="inline-flex items-center gap-1">
          <MessageSquare className="size-3" />
          {note.message_count} 句
        </span>
        {note.image_count ? (
          <span className="inline-flex items-center gap-1">
            <ImagePlus className="size-3" />
            {note.image_count}
          </span>
        ) : null}
        {query && note.match_count ? (
          <span className="rounded-full bg-primary/10 px-1.5 py-0.5 text-primary">
            命中 {note.match_count}
          </span>
        ) : null}
        <span className="ml-auto inline-flex items-center gap-1">
          {note.updated_at.slice(0, 10)}
          <ChevronRight className="size-3 transition-transform group-hover:translate-x-0.5" />
        </span>
      </div>
    </article>
  );
}
