"use client";

// 这个文件是数据概览页，用一张仪表盘回答“现在能不能用、三条链是否在跑、延迟怎么样”。
import * as React from "react";
import {
  AudioLines,
  CircleHelp,
  Gauge,
  Languages,
  Radio,
  ShieldCheck,
} from "lucide-react";
import { cn } from "cn";
import { useBackend } from "@/components/backend-provider";
import {
  MetricTile,
  PageHeader,
  Panel,
  StatusPill,
} from "@/components/ui-bits";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  formatNumber,
  formatRelative,
  shortVersion,
} from "@/lib/format";
import type { ChainMetrics } from "@/lib/types";

function chainMetrics(
  metrics: ReturnType<typeof useBackend>["metrics"],
  chain: "A" | "B" | "C",
): ChainMetrics {
  return metrics?.[chain] || {};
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

    </div>
  );
}
