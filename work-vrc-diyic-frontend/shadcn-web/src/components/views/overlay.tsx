"use client";

// 这个文件是浮窗弹幕页，负责 HUD 字幕、桌面悬浮球、弹幕样式和预设效果。
import * as React from "react";
import {
  Eye,
  LayoutPanelTop,
  MonitorPlay,
  Move,
  Sparkles,
  Type,
} from "lucide-react";
import { cn } from "cn";
import { useBackend } from "@/components/backend-provider";
import {
  Field,
  PageHeader,
  Panel,
  ToggleRow,
} from "@/components/ui-bits";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { hudPreview } from "@/lib/api";

const DANMAKU_STYLES = [
  { id: "card", name: "卡片", desc: "深色卡片，最清楚" },
  { id: "plain", name: "纯描边", desc: "只留文字和描边" },
  { id: "bar", name: "色条", desc: "轻量，适合直播" },
  { id: "neon", name: "霓虹", desc: "发光，适合夜景" },
];

export function OverlayView() {
  const { state, updateCfg, run, busy, notify } = useBackend();
  const cfg = state?.cfg || {};
  const [previewText, setPreviewText] = React.useState("こんにちは、今日はいい天気ですね。");

  const setNumber = (key: "hud_alpha" | "hud_scale" | "hud_rows" | "hud_x" | "hud_y", value: number) => {
    void updateCfg({ [key]: value });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="浮窗弹幕"
        title="把翻译放在看得见、但不挡操作的地方"
        description="HUD 是覆盖在 VRChat 上方的字幕窗；弹幕是聊天框里的短句。两个都支持预览，预览不会真的进入游戏。"
        actions={
          <Badge variant="outline" className="h-8">
            <Eye className="size-3.5" />
            {cfg.hud_on ? "HUD 已开启" : "HUD 已关闭"}
          </Badge>
        }
      />

      <div className="grid gap-4 xl:grid-cols-[1.25fr_1fr]">
        <Panel
          title="桌面字幕窗"
          description="始终置顶，可设置鼠标穿透；只有识别到新句子时才刷新"
          action={
            <Button
              variant="outline"
              size="sm"
              onClick={() =>
                void run(
                  "hud-preview",
                  async () => {
                    await hudPreview(previewText);
                    notify("已发送预览，检查 VRChat 上方的浮窗", "success");
                  },
                )
              }
              disabled={busy["hud-preview"]}
            >
              <Sparkles />
              预览
            </Button>
          }
        >
          <div className="space-y-4">
            <ToggleRow
              title="显示桌面字幕"
              description="在 VRChat 窗口上方显示原文和译文"
              checked={Boolean(cfg.hud_on)}
              onCheckedChange={(checked) => void updateCfg({ hud_on: checked })}
            />
            <ToggleRow
              title="鼠标穿透"
              description="开启后点击会穿到游戏里，不会被字幕窗拦住"
              checked={Boolean(cfg.hud_click)}
              onCheckedChange={(checked) => void updateCfg({ hud_click: checked })}
            />
            <ToggleRow
              title="桌面悬浮球"
              description="一个可拖动的小球，快速开麦/停止"
              checked={Boolean(cfg.ball_on)}
              onCheckedChange={(checked) => void updateCfg({ ball_on: checked })}
            />
            <ToggleRow
              title="说话人小窗"
              description="显示当前说话人聚类结果，适合多人场景"
              checked={Boolean(cfg.spkui_on)}
              onCheckedChange={(checked) => void updateCfg({ spkui_on: checked })}
            />
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="不透明度" hint={`${Math.round(Number(cfg.hud_alpha ?? 0.82) * 100)}%`}>
                <input
                  type="range"
                  min={0.2}
                  max={1}
                  step={0.02}
                  value={Number(cfg.hud_alpha ?? 0.82)}
                  onChange={(event) => setNumber("hud_alpha", Number(event.target.value))}
                  className="h-9 w-full accent-emerald-600"
                />
              </Field>
              <Field label="缩放" hint={`${Number(cfg.hud_scale ?? 1).toFixed(2)} ×`}>
                <input
                  type="range"
                  min={0.6}
                  max={1.8}
                  step={0.05}
                  value={Number(cfg.hud_scale ?? 1)}
                  onChange={(event) => setNumber("hud_scale", Number(event.target.value))}
                  className="h-9 w-full accent-emerald-600"
                />
              </Field>
              <Field label="显示行数" hint="最近几句话">
                <Select value={String(cfg.hud_rows ?? 4)} onValueChange={(value) => setNumber("hud_rows", Number(value))}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="2">2 行</SelectItem>
                    <SelectItem value="4">4 行</SelectItem>
                    <SelectItem value="6">6 行</SelectItem>
                    <SelectItem value="10">10 行</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <Field label="位置" hint="拖动数字可微调">
                <div className="flex gap-2">
                  {(["hud_x", "hud_y"] as const).map((key) => (
                    <div key={key} className="relative flex-1">
                      <Move className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                      <input
                        type="number"
                        value={Number(cfg[key] ?? 0)}
                        onChange={(event) => setNumber(key, Number(event.target.value))}
                        className="h-9 w-full rounded-lg border bg-background pr-2 pl-8 text-sm tabular-nums"
                        aria-label={key === "hud_x" ? "横向位置" : "纵向位置"}
                      />
                    </div>
                  ))}
                </div>
              </Field>
            </div>
            <Field label="预览文本">
              <input
                value={previewText}
                onChange={(event) => setPreviewText(event.target.value)}
                className="h-9 w-full rounded-lg border bg-background px-3 text-sm"
                placeholder="输入预览句子"
              />
            </Field>
          </div>
        </Panel>

        <div className="grid gap-4">
          <Panel title="样式预览" description="这里只做近似预览，实际字体以 VRChat 叠加效果为准">
            <div className="relative overflow-hidden rounded-xl bg-[linear-gradient(135deg,#111827,#1f2937)] p-5">
              <div className="absolute inset-0 opacity-30 [background-image:radial-gradient(circle_at_20%_20%,#34d399_0,transparent_35%),radial-gradient(circle_at_80%_70%,#3b82f6_0,transparent_35%)]" />
              <div
                className="relative rounded-lg border border-white/10 bg-black/35 p-4 backdrop-blur-sm"
                style={{
                  opacity: Number(cfg.hud_alpha ?? 0.82),
                  transform: `scale(${Math.min(1, Number(cfg.hud_scale ?? 1))})`,
                  transformOrigin: "left top",
                }}
              >
                <div className="mb-2 flex items-center gap-2">
                  <span className="rounded bg-blue-500/30 px-1.5 py-0.5 text-[10px] text-blue-100">A 链</span>
                  <span className="text-[10px] text-white/60">原始字幕</span>
                </div>
                <p className="text-sm text-white/70">你好，今天天气真不错。</p>
                <p className="mt-2 text-lg font-medium leading-7 text-white">{previewText}</p>
              </div>
            </div>
          </Panel>
          <Panel title="使用建议">
            <div className="space-y-2 text-xs leading-5 text-muted-foreground">
              <p className="flex gap-2"><LayoutPanelTop className="mt-0.5 size-3.5 shrink-0" />双屏时把 HUD 拖到 VRChat 所在屏幕，避免遮挡桌面操作。</p>
              <p className="flex gap-2"><Move className="mt-0.5 size-3.5 shrink-0" />开启鼠标穿透后无法直接拖动，先调好位置再打开。</p>
              <p className="flex gap-2"><MonitorPlay className="mt-0.5 size-3.5 shrink-0" />VR 里看不到桌面 HUD，请使用游戏内聊天框或 OSC 方案。</p>
            </div>
          </Panel>
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.25fr_1fr]">
        <Panel title="弹幕 / 聊天框" description="VRChat 聊天框一次只能显示一行，短句效果最好">
          <div className="space-y-4">
            <ToggleRow
              title="发送弹幕"
              description="把翻译结果发到 VRChat 聊天框"
              checked={Boolean(cfg.danmaku)}
              onCheckedChange={(checked) => void updateCfg({ danmaku: checked })}
            />
            <Field label="弹幕样式">
              <div className="grid grid-cols-2 gap-2">
                {DANMAKU_STYLES.map((style) => (
                  <button
                    key={style.id}
                    type="button"
                    onClick={() => void updateCfg({ danmaku_style: style.id })}
                    className={cn(
                      "rounded-lg border p-2.5 text-left transition-colors hover:bg-muted/40",
                      cfg.danmaku_style === style.id &&
                        "border-emerald-300 bg-emerald-50/60 dark:border-emerald-700 dark:bg-emerald-950/40",
                    )}
                  >
                    <span className="flex items-center gap-1.5 text-sm font-medium">
                      <Type className="size-3.5" />
                      {style.name}
                    </span>
                    <span className="mt-1 block text-[11px] text-muted-foreground">{style.desc}</span>
                  </button>
                ))}
              </div>
            </Field>
            <Field label="弹幕内容">
              <Select value={String(cfg.danmaku_src || "dst")} onValueChange={(value) => void updateCfg({ danmaku_src: value })}>
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="dst">只发译文</SelectItem>
                  <SelectItem value="src">只发原文</SelectItem>
                  <SelectItem value="both">原文 + 译文</SelectItem>
                </SelectContent>
              </Select>
            </Field>
            <Button
              variant="outline"
              onClick={() =>
                void run(
                  "dk-preview",
                  async () => {
                    await hudPreview(previewText);
                    notify("已发送弹幕预览", "success");
                  },
                )
              }
            >
              <Sparkles />
              测试弹幕效果
            </Button>
          </div>
        </Panel>
        <Panel title="弹幕长度小贴士">
          <div className="rounded-xl border bg-muted/30 p-4 text-xs leading-6 text-muted-foreground">
            <p>VRChat 聊天框有字符上限，长句会被截断。</p>
            <p className="mt-2">默认“只发译文”最稳；需要学习原文时再切“原文 + 译文”。</p>
            <p className="mt-2">如果弹幕刷得太快，可以关闭 B 链的“精修”，减少更新次数。</p>
          </div>
        </Panel>
      </div>
    </div>
  );
}
