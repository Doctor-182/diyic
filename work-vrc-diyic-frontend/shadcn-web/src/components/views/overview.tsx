"use client";

// 这个文件是数据概览页，用一张仪表盘回答“现在能不能用、三条链是否在跑、延迟怎么样”。
import { BookOpen, CircleHelp, ExternalLink, Radio, RefreshCw, Server } from "lucide-react";
import { cn } from "cn";
import { useBackend } from "@/components/backend-provider";
import {
  MetricTile,
  PageHeader,
  Panel,
  StatusPill,
} from "@/components/ui-bits";
import { Button } from "@/components/ui/button";
import { openApiDoc } from "@/lib/api";
import {
  formatNumber,
  formatRelative,
  shortVersion,
} from "@/lib/format";
import type { ChainMetrics } from "@/lib/types";
import { useLevels } from "@/lib/use-levels";

function chainMetrics(
  metrics: ReturnType<typeof useBackend>["metrics"],
  chain: "A" | "B" | "C",
): ChainMetrics {
  return metrics?.[chain] || {};
}

type HostInfo = {
  cores?: number;
  ram_gb?: number;
  ram_free_mb?: number;
};

type VramInfo = {
  ok?: boolean;
  total_mb?: number;
  used_mb?: number;
  free_mb?: number;
};

function gb(mb?: number) {
  if (mb === undefined || mb < 0) return "—";
  return `${(mb / 1024).toFixed(1)} GB`;
}

function wavePoints(history: number[], active: boolean) {
  return history
    .map((value, index) => {
      const x = 8 + (index * 944) / Math.max(1, history.length - 1);
      const level = active ? value : -60;
      const y = 160 - ((Math.max(-60, Math.min(0, level)) + 60) / 60) * 140;
      return `${x},${y}`;
    })
    .join(" ");
}

function WaveChart({
  mic,
  micHistory,
  micActive,
  tts,
  ttsHistory,
  ttsActive,
  loop,
  loopHistory,
  loopActive,
}: {
  mic: number;
  micHistory: number[];
  micActive: boolean;
  tts: number;
  ttsHistory: number[];
  ttsActive: boolean;
  loop: number;
  loopHistory: number[];
  loopActive: boolean;
}) {
  const micColor = micActive ? "#3b82f6" : "#94a3b8";
  const ttsColor = ttsActive ? "#10b981" : "#94a3b8";
  const loopColor = loopActive ? "#8b5cf6" : "#94a3b8";

  return (
    <div className="rounded-xl border bg-muted/20 p-4">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs">
        <span className="inline-flex items-center gap-2">
          <span className="size-2 rounded-full bg-blue-500" />
          <span className="font-medium">A 链 · 麦克风</span>
          <span className="tabular-nums text-muted-foreground">
            {micActive ? `${Math.round(mic)} dB` : "静音"}
          </span>
        </span>
        <span className="inline-flex items-center gap-2">
          <span className="size-2 rounded-full bg-emerald-500" />
          <span className="font-medium">A 链 · 语音输出</span>
          <span className="tabular-nums text-muted-foreground">
            {ttsActive ? `${Math.round(tts)} dB` : "静音"}
          </span>
        </span>
        <span className="inline-flex items-center gap-2">
          <span className="size-2 rounded-full bg-violet-500" />
          <span className="font-medium">B 链 · VRChat 回环</span>
          <span className="tabular-nums text-muted-foreground">
            {loopActive ? `${Math.round(loop)} dB` : "静音"}
          </span>
        </span>
        <span className="ml-auto text-[10px] text-muted-foreground">最近约 5 秒</span>
      </div>

      <svg
        viewBox="0 0 960 180"
        preserveAspectRatio="none"
        className="mt-2 h-56 w-full"
        role="img"
        aria-label="A 链麦克风、A 链语音输出与 B 链声音波形"
      >
        {[20, 55, 90, 125, 160].map((y) => (
          <line
            key={y}
            x1="8"
            x2="952"
            y1={y}
            y2={y}
            stroke="currentColor"
            strokeOpacity="0.08"
            strokeWidth="1"
          />
        ))}
        <polyline
          points={wavePoints(micHistory, micActive)}
          fill="none"
          stroke={micColor}
          strokeWidth="5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <polyline
          points={wavePoints(ttsHistory, ttsActive)}
          fill="none"
          stroke={ttsColor}
          strokeWidth="5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <polyline
          points={wavePoints(loopHistory, loopActive)}
          fill="none"
          stroke={loopColor}
          strokeWidth="5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>

      <div className="flex justify-between text-[10px] tabular-nums text-muted-foreground">
        <span>-60 dB</span>
        <span>-30 dB</span>
        <span>0 dB</span>
      </div>
    </div>
  );
}

export function OverviewView({
  onNavigate,
}: {
  onNavigate: (page: string) => void;
}) {
  const { state, metrics, connected, lastSync, updateChains, notify, refresh } = useBackend();
  const cfg = state?.cfg || {};
  const levels = useLevels();
  const activeChains = [cfg.out_on, cfg.in_on, cfg.ocr_on].filter(Boolean).length;
  const anyRunning = activeChains > 0;
  const asr = (state?.asr || {}) as { host?: HostInfo; vram?: VramInfo };
  const host = asr.host || {};
  const vram = asr.vram || {};
  const ramTotalMb = Math.max(0, (host.ram_gb || 0) * 1024);
  const ramUsedMb = Math.max(0, ramTotalMb - (host.ram_free_mb || 0));
  const gpuText = vram.ok
    ? `${gb(vram.used_mb)} / ${gb(vram.total_mb)}`
    : "未检测到";

  const startAll = async () => {
    const ok = await updateChains({
      out_on: true,
      in_on: true,
      ocr_on: true,
      asr_on: true,
      mt_on: true,
    });
    if (ok) notify("已开始 A、B、C 三链，第一次使用建议先看“实时转译”里的状态", "success");
  };

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="数据概览"
        title={anyRunning ? "同传正在进行" : "准备好了，开始一次对话"}
        description="把您说的中文变成目标语送进 VRChat，把 VRChat 里的多语变成中文字幕。所有开关都可以随时调整。"
        actions={
          <>
            <Button variant="outline" onClick={() => onNavigate("settings")}>
              <CircleHelp />
              首次设置
            </Button>
            {!anyRunning ? (
              <Button onClick={() => void startAll()} disabled={!connected}>
                <Radio />
                开始转译
              </Button>
            ) : null}
          </>
        }
      />

      <div className="grid gap-4 lg:grid-cols-[1.55fr_1fr]">
        <Panel
          title="三链状态"
          description={lastSync ? `最近同步 ${formatRelative(lastSync)}` : "首次同步中"}
          contentClassName="space-y-4"
        >
          <p className="max-w-xl text-sm leading-6 text-muted-foreground">
            {anyRunning ? "声音正在穿过三条链路" : "一场跨语言对话，从按下开始键开始"}
            {anyRunning
              ? "。保持 VRChat 和本页面打开即可，需要临时闭麦时在实时转译页关闭麦克风。"
              : "。不需要重启 VRChat，先在“声音设备”里选好设备，再打开需要的链路。"}
          </p>
          <div className="grid gap-4 sm:grid-cols-3">
            {[
              { id: "A" as const, on: !!cfg.out_on, desc: "母语语音 → 多语语音（自己说话）" },
              { id: "B" as const, on: !!cfg.in_on, desc: "多语语音 → 母语字幕（他人说话）" },
              { id: "C" as const, on: !!cfg.ocr_on, desc: "屏幕文字 → 识别翻译（屏幕内容）" },
            ].map((chain) => (
              <div key={chain.id} className="rounded-xl border bg-muted/40 p-3">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-medium">{chain.id} 链</p>
                  <StatusPill tone={chain.on ? "success" : "neutral"}>
                    {chain.on ? "运行中" : "已关闭"}
                  </StatusPill>
                </div>
                <p className="mt-1 text-xs text-muted-foreground">{chain.desc}</p>
              </div>
            ))}
          </div>
        </Panel>

        <Panel title="运行状态" description="所有信息都来自本机后端">
          <div className="space-y-3">
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">服务器状态</span>
              <StatusPill tone={connected ? "success" : "danger"}>
                {connected ? "在线" : "离线"}
              </StatusPill>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">麦克风状态</span>
              <StatusPill tone={state?.mic?.on ? "success" : "danger"}>
                {state?.mic?.live ? "采集" : state?.mic?.on ? "开麦" : "闭麦"}
              </StatusPill>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">处理器（CPU）</span>
              <span className="font-medium tabular-nums">{host.cores ? `${host.cores} 核` : "—"}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">显示卡（GPU）</span>
              <span className={cn("font-medium tabular-nums", !vram.ok && "text-muted-foreground")}>
                {gpuText}
              </span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">内存条</span>
              <span className="font-medium tabular-nums">
                {ramTotalMb ? `${gb(ramUsedMb)} / ${gb(ramTotalMb)}` : "—"}
              </span>
            </div>
            <div className="flex items-center justify-between border-t pt-3 text-xs text-muted-foreground">
              <span>版本 {shortVersion(state?.ver)}</span>
              <span>PID {state?.pid || "—"}</span>
            </div>
          </div>
        </Panel>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <MetricTile
          label="A 链延迟"
          value={formatNumber(chainMetrics(metrics, "A").e2e_p50, " ms")}
          hint="中文语音 → 多语语音"
          accent="blue"
        />
        <MetricTile
          label="B 链延迟"
          value={formatNumber(chainMetrics(metrics, "B").e2e_p50, " ms")}
          hint="多语语音 → 中文字幕"
          accent="green"
        />
        <MetricTile
          label="C 链延迟"
          value={formatNumber(chainMetrics(metrics, "C").e2e_p50, " ms")}
          hint="屏幕文字 → 识别翻译"
          accent="amber"
        />
      </div>

      <Panel title="声音波形" description="A 链麦克风、A 链语音输出与 B 链 VRChat 回环共用一张图；没有电平先检查声音设备">
        <WaveChart
          mic={levels.mic}
          micHistory={levels.micHistory}
          micActive={Boolean(cfg.out_on)}
          tts={levels.tts}
          ttsHistory={levels.ttsHistory}
          ttsActive={levels.tts > -55 || levels.ttsHistory.some((value) => value > -55)}
          loop={levels.loop}
          loopHistory={levels.loopHistory}
          loopActive={Boolean(cfg.in_on)}
        />
      </Panel>

      <Panel title="运行信息" description="后端地址、版本和运行时长；排查问题时先看这里">
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="rounded-lg border px-3 py-2">
            <p className="text-xs text-muted-foreground">后端地址</p>
            <p className="mt-1 font-mono text-sm">127.0.0.1:8899</p>
          </div>
          <div className="rounded-lg border px-3 py-2">
            <p className="text-xs text-muted-foreground">版本</p>
            <p className="mt-1 font-mono text-sm">{state?.ver || "—"}</p>
          </div>
          <div className="rounded-lg border px-3 py-2">
            <p className="text-xs text-muted-foreground">已运行</p>
            <p className="mt-1 text-sm tabular-nums">
              {state?.uptime_s ? `${Math.floor(state.uptime_s / 60)} 分钟` : "—"}
            </p>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => void refresh()}>
            <RefreshCw />
            刷新
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => window.open(openApiDoc(), "_blank", "noopener,noreferrer")}
          >
            <BookOpen />
            接口文档
            <ExternalLink />
          </Button>
          <Button variant="ghost" size="sm" onClick={() => onNavigate("api")}>
            <Server />
            前往接口调试
          </Button>
        </div>
      </Panel>

    </div>
  );
}
