// 这个文件定义新版控制台可选的官方 shadcn/ui 基础色主题，以及主题选择的本地存储键。
export const UI_THEME_STORAGE_KEY = "vrdub.ui-theme";
export const UI_THEME_EVENT = "vrdub:themechange";

export const THEMES = [
  {
    id: "neutral",
    name: "Neutral",
    label: "中性灰",
    description: "最克制的黑白灰，适合长时间盯着字幕和日志",
    swatches: ["oklch(98.5% 0 0)", "oklch(70.8% 0 0)", "oklch(20.5% 0 0)"],
  },
  {
    id: "stone",
    name: "Stone",
    label: "石灰",
    description: "带一点暖意的灰，接近纸张和石材",
    swatches: ["oklch(98.5% 0.001 106.423)", "oklch(70.9% 0.01 56.259)", "oklch(21.6% 0.006 56.043)"],
  },
  {
    id: "zinc",
    name: "Zinc",
    label: "锌灰",
    description: "偏冷的工业灰，边界清晰，信息密度高",
    swatches: ["oklch(98.5% 0 0)", "oklch(70.5% 0.015 286.067)", "oklch(21% 0.006 285.885)"],
  },
  {
    id: "mauve",
    name: "Mauve",
    label: "淡紫",
    description: "非常轻的紫灰，给长时间使用增加一点柔和感",
    swatches: ["oklch(98.5% 0 0)", "oklch(71.1% 0.019 323.02)", "oklch(21.2% 0.019 322.12)"],
  },
  {
    id: "olive",
    name: "Olive",
    label: "橄榄",
    description: "低调的绿灰，和音频、波形类界面很协调",
    swatches: ["oklch(98.8% 0.003 106.5)", "oklch(73.7% 0.021 106.9)", "oklch(22.8% 0.013 107.4)"],
  },
  {
    id: "mist",
    name: "Mist",
    label: "薄雾",
    description: "带蓝调的冷灰，像清晨的雾，适合深色模式",
    swatches: ["oklch(98.7% 0.002 197.1)", "oklch(72.3% 0.014 214.4)", "oklch(21.8% 0.008 223.9)"],
  },
  {
    id: "taupe",
    name: "Taupe",
    label: "灰褐",
    description: "偏暖的褐灰，柔和但不失对比度",
    swatches: ["oklch(98.6% 0.002 67.8)", "oklch(71.4% 0.014 41.2)", "oklch(21.4% 0.009 43.1)"],
  },
] as const;

export type ThemeId = (typeof THEMES)[number]["id"];
export const DEFAULT_THEME: ThemeId = "neutral";
export const THEME_IDS = THEMES.map((item) => item.id);

export function isThemeId(value: unknown): value is ThemeId {
  return typeof value === "string" && THEME_IDS.includes(value as ThemeId);
}

export function buildThemeInitScript() {
  return `(function(){try{var value=localStorage.getItem(${JSON.stringify(UI_THEME_STORAGE_KEY)});var ids=${JSON.stringify(THEME_IDS)};if(ids.indexOf(value)!==-1){document.documentElement.dataset.theme=value;}}catch(e){}})();`;
}
