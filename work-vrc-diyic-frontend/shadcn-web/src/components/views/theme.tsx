"use client";

// 这个文件是“更换主题”页：展示 shadcn/ui 官方基础色，并管理图片/视频背景主题。
// 图片/视频本身存在后端 SQLite，浏览器只保存当前主题 id，避免 localStorage 被大文件撑爆。
import * as React from "react";
import { useTheme } from "next-themes";
import { Check, ImageIcon, Loader2, Palette, Trash2, Upload, Video } from "lucide-react";
import { cn } from "cn";
import { useBackend } from "@/components/backend-provider";
import { notifyThemeMediaChanged } from "@/components/theme-media-backdrop";
import { PageHeader } from "@/components/ui-bits";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useUiTheme } from "@/components/ui-theme";
import { deleteThemeMedia, getThemeMedia, themeMediaSrc, uploadThemeMedia } from "@/lib/api";
import { COLOR_THEMES, MEDIA_THEMES, THEMES, type ThemeMediaKind } from "@/lib/themes";
import type { ThemeMediaItem } from "@/lib/types";

const MEDIA_LIMIT: Record<ThemeMediaKind, number> = {
  image: 1024 * 1024 * 1024,
  video: 1024 * 1024 * 1024,
};

const MEDIA_ACCEPT: Record<ThemeMediaKind, string> = {
  image: "image/png,image/jpeg,image/webp,image/gif,image/avif",
  video: "video/mp4,video/webm,video/ogg",
};

function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024 * 1024)).toFixed(1)} GB`;
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function ThemeView() {
  const { theme, setTheme } = useUiTheme();
  const { resolvedTheme } = useTheme();
  const { notify } = useBackend();
  const isDark = resolvedTheme === "dark";

  const [media, setMedia] = React.useState<Partial<Record<ThemeMediaKind, ThemeMediaItem>>>({});
  const [busyKind, setBusyKind] = React.useState<ThemeMediaKind | null>(null);
  const inputRefs = React.useRef<Record<ThemeMediaKind, HTMLInputElement | null>>({
    image: null,
    video: null,
  });

  const loadMedia = React.useCallback(async () => {
    try {
      const result = await getThemeMedia();
      if (result.ok) setMedia(result.items || {});
      else notify(result.err || "背景文件信息读取失败", "error");
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : "背景文件信息读取失败", "error");
    }
  }, [notify]);

  React.useEffect(() => {
    // 放到下一拍再请求，避免在 effect 同步阶段 setState 触发额外一轮渲染。
    const timer = window.setTimeout(() => void loadMedia(), 0);
    const reload = () => void loadMedia();
    window.addEventListener("vrdub:theme-media-change", reload);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("vrdub:theme-media-change", reload);
    };
  }, [loadMedia]);

  async function handleUpload(kind: ThemeMediaKind, file: File | undefined) {
    if (!file) return;
    if (file.size > MEDIA_LIMIT[kind]) {
      notify(`文件不能超过 ${formatSize(MEDIA_LIMIT[kind])}`, "error");
      return;
    }
    setBusyKind(kind);
    try {
      const result = await uploadThemeMedia(kind, file);
      if (!result.ok || !result.item) {
        throw new Error(result.err || "上传失败");
      }
      setMedia((current) => ({ ...current, [kind]: result.item || undefined }));
      setTheme(kind);
      notifyThemeMediaChanged();
      notify(kind === "image" ? "图片背景已保存" : "视频背景已保存", "success");
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : "上传失败", "error");
    } finally {
      setBusyKind(null);
    }
  }

  async function handleDelete(kind: ThemeMediaKind) {
    setBusyKind(kind);
    try {
      const result = await deleteThemeMedia(kind);
      if (!result.ok) throw new Error(result.err || "删除失败");
      setMedia((current) => ({ ...current, [kind]: undefined }));
      if (theme === kind) setTheme("neutral");
      notifyThemeMediaChanged();
      notify(kind === "image" ? "图片背景已删除" : "视频背景已删除", "success");
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : "删除失败", "error");
    } finally {
      setBusyKind(null);
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="更换主题"
        title="换一套您看着舒服的界面"
        description="基础色来自 shadcn/ui 官方主题；图片和视频会存进后端 SQLite，换设备也能继续使用。明暗模式仍由右上角的太阳/月亮按钮控制。"
        actions={
          <Badge variant="outline" className="gap-1.5 font-normal">
            <Palette className="size-3.5" />
            {THEMES.find((item) => item.id === theme)?.label || "中灰"}
          </Badge>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {COLOR_THEMES.map((item) => {
          const active = item.id === theme;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTheme(item.id)}
              aria-pressed={active}
              className={cn(
                "group overflow-hidden rounded-xl border bg-card text-left transition-all hover:-translate-y-0.5 hover:shadow-md",
                active ? "border-primary ring-2 ring-primary/15" : "border-border",
              )}
            >
              <div
                data-theme={item.id}
                className={cn("theme-preview relative h-36 overflow-hidden border-b bg-background p-4", isDark && "dark")}
              >
                <div className="flex h-full overflow-hidden rounded-lg border border-border bg-card shadow-sm">
                  <div className="flex w-12 flex-col gap-2 border-r border-border bg-sidebar p-2">
                    <span className="size-4 rounded bg-primary" />
                    <span className="h-1.5 w-full rounded bg-muted-foreground/35" />
                    <span className="h-1.5 w-3/4 rounded bg-muted-foreground/25" />
                  </div>
                  <div className="flex flex-1 flex-col gap-2 p-3">
                    <span className="h-2 w-2/3 rounded bg-foreground/70" />
                    <div className="grid grid-cols-2 gap-2">
                      <span className="h-8 rounded bg-muted" />
                      <span className="h-8 rounded bg-muted" />
                    </div>
                    <span className="mt-auto h-1.5 w-1/2 rounded bg-muted-foreground/25" />
                  </div>
                </div>
                {active ? (
                  <span className="absolute top-2 right-2 flex size-6 items-center justify-center rounded-full bg-primary text-primary-foreground shadow">
                    <Check className="size-3.5" />
                  </span>
                ) : null}
              </div>
              <div className="space-y-1.5 p-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{item.label}</span>
                  <span className="font-mono text-[10px] tracking-wide text-muted-foreground uppercase">{item.name}</span>
                </div>
                <p className="text-xs leading-5 text-muted-foreground">{item.description}</p>
              </div>
            </button>
          );
        })}

        {MEDIA_THEMES.map((item) => {
          const kind = item.id as ThemeMediaKind;
          const active = theme === kind;
          const stored = media[kind];
          const busy = busyKind === kind;
          const src = stored ? themeMediaSrc(kind, stored.updated_at) : "";
          return (
            <div
              key={item.id}
              className={cn(
                "overflow-hidden rounded-xl border bg-card transition-all",
                active ? "border-primary ring-2 ring-primary/15" : "border-border",
              )}
            >
              <button
                type="button"
                onClick={() => (stored ? setTheme(kind) : inputRefs.current[kind]?.click())}
                aria-pressed={active}
                className="relative block h-36 w-full overflow-hidden border-b bg-muted text-left"
              >
                {stored && kind === "image" ? (
                  // 主题预览是用户刚上传的本机文件，直接展示原图更符合“所见即所得”。
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={src} alt="" className="size-full object-cover" />
                ) : stored && kind === "video" ? (
                  <video src={src} muted loop playsInline preload="metadata" className="size-full object-cover" />
                ) : (
                  <span className="flex size-full flex-col items-center justify-center gap-2 text-muted-foreground">
                    {kind === "image" ? <ImageIcon className="size-8" /> : <Video className="size-8" />}
                    <span className="text-xs">{kind === "image" ? "上传一张图片作为背景" : "上传一段视频作为背景"}</span>
                  </span>
                )}
                {active ? (
                  <span className="absolute top-2 right-2 flex size-6 items-center justify-center rounded-full bg-primary text-primary-foreground shadow">
                    <Check className="size-3.5" />
                  </span>
                ) : null}
                {busy ? (
                  <span className="absolute inset-0 flex items-center justify-center bg-background/70">
                    <Loader2 className="size-6 animate-spin text-primary" />
                  </span>
                ) : null}
              </button>
              <div className="space-y-3 p-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{item.label}</span>
                  <span className="font-mono text-[10px] tracking-wide text-muted-foreground uppercase">{item.name}</span>
                </div>
                <p className="text-xs leading-5 text-muted-foreground">
                  {stored ? `${stored.filename} · ${formatSize(stored.size)}` : item.description}
                </p>
                <div className="flex flex-wrap gap-2">
                  <input
                    ref={(node) => {
                      inputRefs.current[kind] = node;
                    }}
                    type="file"
                    accept={MEDIA_ACCEPT[kind]}
                    className="hidden"
                    onChange={(event) => {
                      void handleUpload(kind, event.target.files?.[0]);
                      event.target.value = "";
                    }}
                  />
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={() => inputRefs.current[kind]?.click()}
                  >
                    <Upload className="size-3.5" />
                    {stored ? "更换" : "上传"}
                  </Button>
                  {stored ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={busy}
                      onClick={() => void handleDelete(kind)}
                    >
                      <Trash2 className="size-3.5" />
                      删除
                    </Button>
                  ) : null}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
