"use client";

// 这个文件是数据概览页，用一张仪表盘回答“现在能不能用、三条链是否在跑、延迟怎么样”。
import * as React from "react";
import {
  ArrowRight,
  AudioLines,
  CircleHelp,
  Gauge,
  Languages,
  Radio,
  ShieldCheck,
  Sparkles,
  Volume2,
} from "lucide-react";
import { cn } from "cn";
import { useBackend } from "@/components/backend-provider";
import {
  ChainBadge,
  EmptyState,
  MetricTile,
  PageHeader,
  Panel,
  SentenceList,
  StatusPill,
} from "@/components/ui-bits";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { QuickSendPanel, SpeakerPanel } from "@/components/quick-panels";
import {
  CHAIN_LABELS,
  formatNumber,
  formatRelative,
  langName,
  shortVersion,
} from "@/lib/format";
import type { ChainMetrics } from "@/lib/types";

function chainMetrics(
  metrics: ReturnType<typeof useBackend>["metrics"],
  chain: "A" | "B" | "C",
): ChainMetrics {
  return metrics?.[chain] || {};
}

function chainSummary(
  chain: "A" | "B" | "C",
  metrics: ReturnType<typeof useBackend>["metrics"],
): string {
  const value = chainMetrics(metrics, chain);
  if (chain === "C") {
    return value.asr_p50 ? `识别 ${formatNumber(value.asr_p50, " ms")}` : "等待第一帧屏幕文字";
  }
  const parts = [
    value.asr_p50 ? `识别 ${formatNumber(value.asr_p50)} ms` : null,
    value.mt_p50 ? `翻译 ${formatNumber(value.mt_p50)} ms` : null,
    value.tts_p50 ? `合成 ${formatNumber(value.tts_p50)} ms` : null,
  ].filter(Boolean);
  return parts.length ? parts.join(" · ") : "等待第一句真实语音";
}

export function OverviewView({
  onNavigate,
}: {
  onNavigate: (page: string) => void;
}) {
  const { state, metrics, connected, lastSync, updateChains, notify } = useBackend();
  const cfg = state?.cfg || {};
  const last = state?.last || [];
  const activeChains = [cfg.out_on, cfg.in_on, cfg.ocr_on].filter(Boolean).length;
  const anyRunning = activeChains > 0;

  const setChain = async (patch: Record<string, boolean>, on: boolean) => {
    await updateChains({
      asr_on: on || Boolean(cfg.asr_on),
      mt_on: on || Boolean(cfg.mt_on),
      ...patch,
    });
  };

  const startAll = async () => {
    const ok = await updateChains({
      out_on: true,
      in_on: true,
      asr_on: true,
      mt_on: true,
    });
    if (ok) notify("转译已开始，第一次使用建议先看“实时转译”里的状态", "success");
  };

  const stopAll = async () => {
    const ok = await updateChains({
      out_on: false,
      in_on: false,
      ocr_on: false,
    });
    if (ok) notify("三条链都已停止", "info");
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="实时语音同传"
        title={anyRunning ? "同传正在进行" : "准备好了，开始一次对话"}
        description="把您说的中文变成日语送进 VRChat，把 VRChat 里的日语变成中文字幕。所有开关都可以随时调整。"
        actions={
          <>
            <Button variant="outline" onClick={() => onNavigate("settings")}>
              <CircleHelp />
              首次设置
            </Button>
            <Button
              onClick={() => void (anyRunning ? stopAll() : startAll())}
              disabled={!connected}
              className={cn(anyRunning && "bg-red-600 hover:bg-red-700")}
            >
              <Radio className={cn(anyRunning && "animate-pulse")} />
              {anyRunning ? "停止全部转译" : "开始转译"}
            </Button>
          </>
        }
      />

      <div className="grid gap-4 lg:grid-cols-[1.55fr_1fr]">
        <Card className="overflow-hidden shadow-sm">
          <CardContent className="relative space-y-6 p-6 sm:p-7">
            <div className="relative flex items-start justify-between gap-3">
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusPill tone={connected ? "success" : "danger"} pulse={!connected}>
                    {connected ? "后端已连接" : "等待后端"}
                  </StatusPill>
                  <span className="text-xs text-muted-foreground">
                    {lastSync ? formatRelative(lastSync) : "首次同步中"}
                  </span>
                </div>
                <h2 className="text-xl font-semibold tracking-tight">
                  {anyRunning ? "声音正在穿过三条链路" : "一场跨语言对话，从按下开始键开始"}
                </h2>
                <p className="max-w-xl text-sm leading-6 text-muted-foreground">
                  {anyRunning
                    ? "保持 VRChat 和本页面打开即可。需要临时闭麦时按 CapsLock，停止时点右上角。"
                    : "不需要重启 VRChat。先在“声音设备”里选好设备，再打开需要的链路。"}
                </p>
              </div>
              <div className="hidden size-12 shrink-0 items-center justify-center rounded-2xl bg-muted text-foreground sm:flex">
                <AudioLines className="size-6" />
              </div>
            </div>
            <div className="relative grid gap-3 sm:grid-cols-3">
              <div className="rounded-xl border bg-muted/40 p-3">
                <p className="text-[11px] text-muted-foreground">当前链路</p>
                <p className="mt-1 text-lg font-semibold">{activeChains} / 3</p>
                <p className="mt-0.5 text-[11px] text-muted-foreground">
                  {activeChains ? "正在工作" : "都处于关闭状态"}
                </p>
              </div>
              <div className="rounded-xl border bg-muted/40 p-3">
                <p className="text-[11px] text-muted-foreground">A 链端到端</p>
                <p className="mt-1 text-lg font-semibold">
                  {formatNumber(chainMetrics(metrics, "A").e2e_p50, " ms")}
                </p>
                <p className="mt-0.5 text-[11px] text-muted-foreground">中文开口到日语出声</p>
              </div>
              <div className="rounded-xl border bg-muted/40 p-3">
                <p className="text-[11px] text-muted-foreground">B 链端到端</p>
                <p className="mt-1 text-lg font-semibold">
                  {formatNumber(chainMetrics(metrics, "B").e2e_p50, " ms")}
                </p>
                <p className="mt-0.5 text-[11px] text-muted-foreground">听到日语到中文字幕</p>
              </div>
            </div>
            <div className="relative flex flex-wrap gap-2 text-xs text-muted-foreground">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-muted px-2.5 py-1">
                <ShieldCheck className="size-3.5" />
                本地优先
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-muted px-2.5 py-1">
                <Gauge className="size-3.5" />
                低延迟模式
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-muted px-2.5 py-1">
                <Languages className="size-3.5" />
                中文 ↔ 日语
              </span>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="space-y-4 p-5">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium">快速开始</p>
                <p className="text-xs text-muted-foreground">按顺序检查这三项即可</p>
              </div>
              <Badge variant="secondary">约 2 分钟</Badge>
            </div>
            <div className="space-y-2">
              {[
                {
                  icon: Volume2,
                  title: "确认声音设备",
                  desc: "麦克风与 VRChat 回环都能看到电平",
                  page: "audio",
                },
                {
                  icon: Languages,
                  title: "选择语言与人设",
                  desc: `当前 ${langName(cfg.src_lang)} → ${langName(cfg.dst_lang)}`,
                  page: "voice",
                },
                {
                  icon: Radio,
                  title: "打开需要的声音链路",
                  desc: "A 链说话，B 链听别人，C 链读屏幕",
                  page: "live",
                },
              ].map((item) => (
                <button
                  key={item.title}
                  type="button"
                  onClick={() => onNavigate(item.page)}
                  className="group flex w-full items-center gap-3 rounded-xl border bg-card px-3 py-3 text-left transition-colors hover:bg-muted/40"
                >
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground">
                    <item.icon className="size-4" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-medium">{item.title}</span>
                    <span className="mt-0.5 block truncate text-xs text-muted-foreground">
                      {item.desc}
                    </span>
                  </span>
                  <ArrowRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
                </button>
              ))}
            </div>
            <div className="rounded-lg bg-muted/60 p-3 text-xs leading-5 text-muted-foreground">
              {connected
                ? "提示：第一次启动后请到“设置”填写云端密钥；只用本地模型时可以不填。"
                : "还没有连上后端。请先在项目根目录启动 Python 服务，端口默认 8899。"}
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricTile
          label="A 链：对话延迟"
          value={formatNumber(chainMetrics(metrics, "A").e2e_p50, " ms")}
          hint="从说完到日语开始播放"
          accent="blue"
        />
        <MetricTile
          label="B 链：字幕延迟"
          value={formatNumber(chainMetrics(metrics, "B").e2e_p50, " ms")}
          hint="从听到日语到中文字幕"
          accent="green"
        />
        <MetricTile
          label="本次已处理"
          value={last.length}
          unit="句"
          hint="本页面打开后收到的句子"
          accent="amber"
        />
        <MetricTile
          label="丢段"
          value={state?.drop ?? 0}
          unit="段"
          hint="持续增加时建议检查设备"
          accent={state?.drop ? "amber" : "neutral"}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.3fr_1fr]">
        <Panel
          title="三条链"
          description="每条链路都可以独立开关，不必全部打开"
          action={
            <Button variant="ghost" size="sm" onClick={() => onNavigate("live")}>
              查看实时
              <ArrowRight />
            </Button>
          }
        >
          <div className="space-y-2.5">
            {(["A", "B", "C"] as const).map((chain) => {
              const info = CHAIN_LABELS[chain];
              const enabled = Boolean(cfg[`${chain === "A" ? "out" : chain === "B" ? "in" : "ocr"}_on`]);
              const toggleKey =
                chain === "A" ? "out_on" : chain === "B" ? "in_on" : "ocr_on";
              const latest = last.find((segment) => segment.chain === chain);
              return (
                <div key={chain} className="rounded-xl border bg-card p-3.5">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex min-w-0 items-start gap-3">
                      <ChainBadge chain={chain} />
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="text-sm font-medium">{info.name}</p>
                          <span className="text-[11px] text-muted-foreground">
                            {info.description}
                          </span>
                        </div>
                        <p className="mt-1 line-clamp-1 text-xs text-muted-foreground">
                          {latest?.src || chainSummary(chain, metrics)}
                        </p>
                      </div>
                    </div>
                    <Switch
                      checked={enabled}
                      onCheckedChange={(checked) =>
                        void setChain({ [toggleKey]: checked }, checked)
                      }
                      aria-label={`${info.name}开关`}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </Panel>

        <div className="grid gap-4">
          <Panel title="运行状态" description="所有信息都来自本机后端">
            <div className="space-y-3">
              <div className="flex items-center justify-between text-sm">
                <span className="text-muted-foreground">后端</span>
                <StatusPill tone={connected ? "success" : "danger"}>
                  {connected ? "在线" : "离线"}
                </StatusPill>
              </div>
              <div className="flex items-center justify-between text-sm">
                <span className="text-muted-foreground">麦克风</span>
                <StatusPill
                  tone={state?.mic?.live ? "success" : state?.mic?.on ? "warning" : "neutral"}
                >
                  {state?.mic?.live ? "正在采集" : state?.mic?.on ? "已打开，等待声音" : "未打开"}
                </StatusPill>
              </div>
              <div className="flex items-center justify-between text-sm">
                <span className="text-muted-foreground">已认出的说话人</span>
                <span className="font-medium tabular-nums">
                  {state?.spk?.count ?? Object.keys(state?.spk?.names || {}).length} 人
                </span>
              </div>
              <div className="flex items-center justify-between text-sm">
                <span className="text-muted-foreground">本地合成</span>
                <span className="font-medium">
                  {state?.tts?.ok ? "可用" : state?.tts?.fits === false ? "显存不足" : "按需加载"}
                </span>
              </div>
              <div className="flex items-center justify-between border-t pt-3 text-xs text-muted-foreground">
                <span>版本 {shortVersion(state?.ver)}</span>
                <span>PID {state?.pid || "—"}</span>
              </div>
            </div>
          </Panel>
          <Panel title="最近一句话" description="刚结束的识别与翻译">
            {last.length ? (
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <ChainBadge chain={last[last.length - 1].chain} />
                  <span className="text-xs text-muted-foreground">
                    {langName(last[last.length - 1].src_lang)} → {langName(last[last.length - 1].dst_lang)}
                  </span>
                </div>
                <p className="text-sm leading-6">{last[last.length - 1].src || "—"}</p>
                <p className="text-sm leading-6 text-muted-foreground">
                  {last[last.length - 1].dst || "翻译还在路上…"}
                </p>
              </div>
            ) : (
              <EmptyState
                title="还没有产生句子"
                description="打开链路后，这里会显示最近一次翻译结果"
                icon={<Sparkles className="size-5" />}
              />
            )}
          </Panel>
          <QuickSendPanel />
          <SpeakerPanel />
        </div>
      </div>

      <Panel
        title="实时句子"
        description="最近 8 句，完整记录在“实时转译”里"
        action={
          <Button variant="outline" size="sm" onClick={() => onNavigate("live")}>
            全部记录
            <ArrowRight />
          </Button>
        }
      >
        <SentenceList
          segments={last}
          limit={8}
          emptyDescription="打开 A 链或 B 链后，说话或让 VRChat 里有人说话，稍等片刻就会出现在这里。"
        />
      </Panel>
    </div>
  );
}
