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

// 从背景画面取一个主色，让电平条能跟着图片/视频的色调变化。
function mediaAccent(node: HTMLImageElement | HTMLVideoElement): string | null {
  try {
    const size = 32;
    const canvas = document.createElement("canvas");
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) return null;
    ctx.drawImage(node, 0, 0, size, size);
    const { data } = ctx.getImageData(0, 0, size, size);
    // 按色相分桶，取权重最高的桶；直接平均容易把多彩画面混成灰色。
    const bins = Array.from({ length: 12 }, () => ({
      weight: 0,
      hue: 0,
      saturation: 0,
      light: 0,
    }));
    for (let index = 0; index < data.length; index += 4) {
      if (data[index + 3] < 128) continue;
      const rr = data[index];
      const gg = data[index + 1];
      const bb = data[index + 2];
      const sum = rr + gg + bb;
      // 跳过接近纯黑、纯白的像素，避免把背景边框算成主题色。
      if (sum < 60 || sum > 690) continue;

      const rn = rr / 255;
      const gn = gg / 255;
      const bn = bb / 255;
      const max = Math.max(rn, gn, bn);
      const min = Math.min(rn, gn, bn);
      const light = (max + min) / 2;
      const delta = max - min;
      const saturation = delta === 0 ? 0 : delta / (1 - Math.abs(2 * light - 1));
      if (saturation < 0.18) continue;

      let hue = 0;
      if (max === rn) hue = ((gn - bn) / delta) % 6;
      else if (max === gn) hue = (bn - rn) / delta + 2;
      else hue = (rn - gn) / delta + 4;
      hue *= 60;
      if (hue < 0) hue += 360;

      const weight = saturation * (1 - Math.abs(light - 0.5));
      const bin = bins[Math.min(11, Math.floor(hue / 30))];
      bin.weight += weight;
      bin.hue += hue * weight;
      bin.saturation += saturation * weight;
      bin.light += light * weight;
    }

    const best = bins.reduce((left, right) => (right.weight > left.weight ? right : left));
    if (best.weight <= 0) return null;

    const h = Math.round(best.hue / best.weight);
    const s = Math.round(Math.min(80, Math.max(45, (best.saturation / best.weight) * 100)));
    const l = Math.round(Math.min(62, Math.max(40, (best.light / best.weight) * 100)));
    return `hsl(${h} ${s}% ${l}%)`;
  } catch {
    return null;
  }
}

export function ThemeMediaBackdrop() {
  const { theme } = useUiTheme();
  const [items, setItems] = React.useState<Partial<Record<ThemeMediaKind, ThemeMediaItem>>>({});
  const hostRef = React.useRef<HTMLDivElement | null>(null);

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

  React.useEffect(() => {
    const root = document.documentElement;
    const clear = () => root.style.removeProperty("--theme-media-accent");
    if (!isMediaTheme(theme) || !items[theme]) {
      clear();
      return;
    }
    const host = hostRef.current;
    const node = host?.querySelector<HTMLImageElement | HTMLVideoElement>("img, video");
    if (!node) {
      clear();
      return;
    }

    let cancelled = false;
    const apply = () => {
      if (cancelled) return;
      const accent = mediaAccent(node);
      if (accent) root.style.setProperty("--theme-media-accent", accent);
      else clear();
    };

    if (node instanceof HTMLImageElement) {
      if (node.complete && node.naturalWidth > 0) {
        void node.decode().then(apply).catch(apply);
      }
      node.addEventListener("load", apply);
      return () => {
        cancelled = true;
        node.removeEventListener("load", apply);
        clear();
      };
    }

    if (node.readyState >= 2) apply();
    node.addEventListener("loadeddata", apply);
    return () => {
      cancelled = true;
      node.removeEventListener("loadeddata", apply);
      clear();
    };
  }, [theme, items]);

  if (!isMediaTheme(theme)) return null;
  const media = items[theme];
  if (!media) return null;

  const src = themeMediaSrc(theme, media.updated_at);
  return (
    <div ref={hostRef} className="theme-media-backdrop" aria-hidden="true">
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
