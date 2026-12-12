// 这个文件把后端返回的机器字段翻译成普通用户看得懂的中文，避免页面里散落大量映射表。
import type { Segment } from "@/lib/types";

export const LANG_LABELS: Record<string, string> = {
  zh: "中文",
  ja: "日语",
  en: "英语",
  ko: "韩语",
  auto: "自动识别",
};

export const LANG_OPTIONS = ["zh", "ja", "en", "ko"];

export const ASR_ENGINE_LABELS: Record<string, string> = {
  local: "本地识别",
  cloud: "云端识别",
  qwen17: "本地通义千问 1.7B",
  qwen06: "本地通义千问 0.6B",
  fun: "本地通义语音轻量版",
};

export const ASR_ENGINE_OPTIONS = [
  { value: "local", label: "只用本地模型" },
  { value: "cloud", label: "只用云端识别" },
  { value: "qwen17", label: "本地通义千问 1.7B" },
  { value: "qwen06", label: "本地通义千问 0.6B" },
  { value: "fun", label: "本地通义语音轻量版" },
];

export const STATE_LABELS: Record<string, string> = {
  asr: "识别中",
  mt: "翻译中",
  tts: "合成中",
  play: "播放中",
  done: "已完成",
  refined: "已精修",
  drop: "已丢弃",
  err: "出错",
};

export const CHAIN_LABELS: Record<string, { name: string; description: string }> = {
  A: { name: "我说的话", description: "中文/多语 → 目标语语音" },
  B: { name: "别人说的话", description: "VRChat 多语 → 中文字幕" },
  C: { name: "屏幕上的字", description: "屏幕多语 → 中文结果" },
};

export function langName(code?: string): string {
  if (!code) return "未知语言";
  return LANG_LABELS[code] || code;
}

export function chainName(chain?: string): string {
  return CHAIN_LABELS[chain || "A"]?.name || "未知链路";
}

export function stateLabel(state?: string): string {
  return STATE_LABELS[state || "asr"] || state || "处理中";
}

export function formatNumber(value?: number, suffix = ""): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "—";
  return `${Math.round(value)}${suffix}`;
}

export function formatSeconds(value?: number): string {
  if (!value || value < 0) return "—";
  if (value < 60) return `${Math.round(value)} 秒`;
  const minutes = Math.floor(value / 60);
  const seconds = Math.round(value % 60);
  return `${minutes} 分 ${seconds} 秒`;
}

export function formatClock(ts?: number): string {
  if (!ts) return "—";
  const date = new Date(ts > 10_000_000_000 ? ts : ts * 1000);
  return date.toLocaleTimeString("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function formatRelative(ts?: number | null): string {
  if (!ts) return "尚未同步";
  const delta = Math.max(0, Math.round((Date.now() - ts) / 1000));
  if (delta < 2) return "刚刚同步";
  if (delta < 60) return `${delta} 秒前同步`;
  return `${Math.round(delta / 60)} 分钟前同步`;
}

export function shortVersion(version?: string): string {
  if (!version) return "未知版本";
  return version.replace(/^v/i, "");
}

export function segmentLatency(segment: Segment): number | null {
  return segment.e2e_ms || segment.open_ms || null;
}

export function cnNumber(value: unknown): number {
  const number = Number(value);
  return Number.isFinite(number) ? number : 0;
}
