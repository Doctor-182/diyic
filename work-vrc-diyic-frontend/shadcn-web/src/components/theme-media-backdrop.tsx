"use client";

// 这个文件把用户上传的图片/视频铺在整个控制台后面；背景数据来自后端 SQLite，
// 前端只保存“当前选中的主题 id”，不把大文件塞进 localStorage。
import * as React from "react";
import { getThemeMedia, themeMediaSrc } from "@/lib/api";
import { isMediaTheme, UI_THEME_MEDIA_EVENT, type ThemeMediaKind } from "@/lib/themes";
import type { ThemeMediaItem } from "@/lib/types";
import { useUiTheme } from "@/components/ui-theme";

export function notifyThemeMediaChanged() {
  window.dispatchEvent(new Event(UI_THEME_MEDIA_EVENT));
}

export function ThemeMediaBackdrop() {
  const { theme } = useUiTheme();
  const [items, setItems] = React.useState<Partial<Record<ThemeMediaKind, ThemeMediaItem>>>({});

  React.useEffect(() => {
    let alive = true;
    const load = () => {
      void getThemeMedia()
        .then((response) => {
          if (alive && response.ok) setItems(response.items || {});
        })
        .catch(() => {
          // 后端没起来时主题仍然可用，只是不显示背景；错误由页面自己的 Toast 处理。
        });
    };
    load();
    window.addEventListener(UI_THEME_MEDIA_EVENT, load);
    return () => {
      alive = false;
      window.removeEventListener(UI_THEME_MEDIA_EVENT, load);
    };
  }, []);

  if (!isMediaTheme(theme)) return null;
  const media = items[theme];
  if (!media) return null;

  const src = themeMediaSrc(theme, media.updated_at);
  return (
    <div className="theme-media-backdrop" aria-hidden="true">
      {theme === "video" ? (
        <video
          className="size-full object-cover"
          src={src}
          autoPlay
          muted
          loop
          playsInline
          preload="metadata"
        />
      ) : (
        // 背景图来自本机 SQLite 的运行时接口，不需要 next/image 的远程优化。
        // eslint-disable-next-line @next/next/no-img-element
        <img className="size-full object-cover" src={src} alt="" />
      )}
      <div className="absolute inset-0 bg-black/50" />
    </div>
  );
}
