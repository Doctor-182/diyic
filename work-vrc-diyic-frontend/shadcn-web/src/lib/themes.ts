// 这个文件定义新版控制台可选的官方 shadcn/ui 基础色主题，以及主题选择的本地存储键。
export const UI_THEME_STORAGE_KEY = "vrdub.ui-theme";
export const UI_THEME_EVENT = "vrdub:themechange";

export const THEMES = [
  {
    id: "neutral",
    name: "Neutral",
    label: "中灰",
    description: "最克制的黑白灰，适合长时间盯着字幕和日志",
    kind: "color",
  },
  {
    id: "stone",
    name: "Stone",
    label: "石灰",
    description: "带一点暖意的灰，接近纸张和石材",
    kind: "color",
  },
  {
    id: "zinc",
    name: "Zinc",
    label: "锌灰",
    description: "偏冷的工业灰，边界清晰，信息密度高",
    kind: "color",
  },
  {
    id: "mauve",
    name: "Mauve",
    label: "淡紫",
    description: "非常轻的紫灰，给长时间使用增加一点柔和感",
    kind: "color",
  },
  {
    id: "olive",
    name: "Olive",
    label: "橄榄",
    description: "低调的绿灰，和音频、波形类界面很协调",
    kind: "color",
  },
  {
    id: "mist",
    name: "Mist",
    label: "薄雾",
    description: "带蓝调的冷灰，像清晨的雾，适合深色模式",
    kind: "color",
  },
  {
    id: "image",
    name: "Image",
    label: "图片",
    description: "上传一张图片作为整个控制台的背景，支持 PNG、JPEG、WebP、GIF、AVIF",
    kind: "media",
  },
  {
    id: "video",
    name: "Video",
    label: "视频",
    description: "上传一段视频作为动态背景，支持 MP4、WebM、OGG，静音循环播放",
    kind: "media",
  },
] as const;

export type ThemeId = (typeof THEMES)[number]["id"];
export type ThemeMediaKind = Extract<ThemeId, "image" | "video">;
export const DEFAULT_THEME: ThemeId = "neutral";
export const THEME_IDS = THEMES.map((item) => item.id);
export const COLOR_THEMES = THEMES.filter((item) => item.kind === "color");
export const MEDIA_THEMES = THEMES.filter((item) => item.kind === "media");
export const UI_THEME_MEDIA_EVENT = "vrdub:theme-media-change";

export function isMediaTheme(value: unknown): value is ThemeMediaKind {
  return value === "image" || value === "video";
}

export function isThemeId(value: unknown): value is ThemeId {
  return typeof value === "string" && THEME_IDS.includes(value as ThemeId);
}

export function buildThemeInitScript() {
  return `(function(){try{var value=localStorage.getItem(${JSON.stringify(UI_THEME_STORAGE_KEY)});var ids=${JSON.stringify(THEME_IDS)};if(ids.indexOf(value)!==-1){document.documentElement.dataset.theme=value;}}catch(e){}})();`;
}
