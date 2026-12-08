"use client";

// 这个文件是实时转译页，负责查看句子流、切换三条链、观察延迟和最近事件。
import * as React from "react";
import {
  AudioLines,
  Clock3,
  Eraser,
  Mic,
  Radio,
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
  ToggleRow,
} from "@/components/ui-bits";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { clearHistory } from "@/lib/api";
import {
  CHAIN_LABELS,
  formatClock,
  formatNumber,
  langName,
} from "@/lib/format";

interface LogItem {
  id: number;
  time: string;
  text: string;
  tone: "info" | "success" | "error";
}

export function LiveView() {
  const {
    state,
    metrics,
    connected,
    updateChains,
    updateMic,
    run,
    notify,
    busy,
  } = useBackend();
  const cfg = state?.cfg || {};
  const [filter, setFilter] = React.useState("all");
  const [logs, setLogs] = React.useState<LogItem[]>([]);
  const lastId = React.useRef<string | null>(null);

  React.useEffect(() => {
    const newest = state?.last?.[state.last.length - 1];
    if (!newest || newest.id === lastId.current) return;
    lastId.current = newest.id;
    setLogs((current) =>
      [
        {
          id: Date.now(),
          time: formatClock(newest.ts) || new Date().toLocaleTimeString("zh-CN"),
          text: `${CHAIN_LABELS[newest.chain || "A"]?.name || "句子"}：${newest.dst || newest.src || "已更新"}`,
          tone: newest.state === "err" ? ("error" as const) : ("success" as const),
        },
        ...current,
      ].slice(0, 30),
    );
  }, [state?.last]);

  const displayLogs = React.useMemo<LogItem[]>(() => {
    if (connected || logs[0]?.text === "与后端的连接断开") return logs;
    return [
      {
        id: -1,
        time: "刚刚",
        text: "与后端的连接断开",
        tone: "error" as const,
      },
      ...logs,
    ].slice(0, 30);
  }, [connected, logs]);

  const segments = React.useMemo(() => {
    const list = state?.last || [];
    return filter === "all" ? list : list.filter((segment) => segment.chain === filter);
  }, [filter, state?.last]);

  const latest = segments[segments.length - 1];
  const anyRunning = Boolean(cfg.out_on || cfg.in_on || cfg.ocr_on);

  const toggleAll = async () => {
    if (anyRunning) {
      await updateChains({ out_on: false, in_on: false, ocr_on: false });
      notify("已停止所有链路", "info");
    } else {
      await updateChains({ out_on: true, in_on: true, asr_on: true, mt_on: true });
      notify("已开始 A 链与 B 链", "success");
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="实时转译"
        title="每一句话，都能看见它走到了哪里"
        description="这里显示当前正在处理的句子、三条链的状态，以及最近的延迟表现。数据每 1.5 秒同步一次。"
        actions={
          <>
            <Button
              variant="outline"
              onClick={() => void updateMic(!cfg.mic_on)}
              disabled={!connected || busy.mic}
            >
              <Mic className={cn(cfg.mic_on && "text-emerald-600")} />
              {cfg.mic_on ? "关闭麦克风" : "打开麦克风"}
            </Button>
            <Button
              onClick={() => void toggleAll()}
              className={cn(anyRunning && "bg-red-600 hover:bg-red-700")}
              disabled={!connected}
            >
              <Radio className={cn(anyRunning && "animate-pulse")} />
              {anyRunning ? "停止全部" : "开始转译"}
            </Button>
          </>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricTile
          label="当前链路"
          value={[cfg.out_on, cfg.in_on, cfg.ocr_on].filter(Boolean).length}
          unit="/ 3"
          hint="A 说 / B 听 / C 看"
          accent="blue"
        />
        <MetricTile
          label="识别 P50"
          value={formatNumber(metrics?.A?.asr_p50 || metrics?.B?.asr_p50, " ms")}
          hint="从检测到人声到出文字"
          accent="green"
        />
        <MetricTile
          label="翻译 P50"
          value={formatNumber(metrics?.A?.mt_p50 || metrics?.B?.mt_p50, " ms")}
          hint="本地模型或云端模型"
          accent="amber"
        />
        <MetricTile
          label="已收到句子"
          value={state?.last?.length || 0}
          unit="句"
          hint="本次页面打开后"
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.4fr_1fr]">
        <Panel
          title="正在发生"
          description={connected ? "最新一句话与当前麦克风状态" : "后端未连接，显示的是最后一次快照"}
          action={
            <StatusPill tone={state?.mic?.live ? "success" : cfg.mic_on ? "warning" : "neutral"} pulse={Boolean(state?.mic?.live)}>
              {state?.mic?.live ? "正在收音" : cfg.mic_on ? "麦克风已开" : "麦克风关闭"}
            </StatusPill>
          }
        >
          {latest ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-xl border bg-muted/25 p-4">
                <div className="flex items-center gap-2">
                  <ChainBadge chain={latest.chain} />
                  <span className="text-xs text-muted-foreground">
                    {langName(latest.src_lang)} · {formatClock(latest.ts)}
                  </span>
                </div>
                <p className="mt-3 text-sm leading-6">{latest.src || "正在听…"}</p>
              </div>
              <div className="rounded-xl border border-emerald-200/70 bg-emerald-50/50 p-4 dark:border-emerald-900/60 dark:bg-emerald-950/30">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs text-emerald-700 dark:text-emerald-300">翻译结果</span>
                  <span className="text-[11px] text-emerald-700 dark:text-emerald-300">
                    {langName(latest.dst_lang)}
                  </span>
                </div>
                <p className="mt-3 text-sm leading-6">{latest.dst || "正在生成…"}</p>
              </div>
            </div>
          ) : (
            <EmptyState
              title="还没有听到声音"
              description="打开麦克风或 B 链，然后说一句话。第一次识别可能需要几秒钟加载模型。"
              icon={<AudioLines className="size-5" />}
            />
          )}
        </Panel>

        <Panel title="三条链开关" description="可以只打开需要的方向">
          <div className="space-y-2">
            <ToggleRow
              title="A 链 · 我说的话"
              description="中文语音 → 日语语音，送进 VRChat 麦克风"
              checked={Boolean(cfg.out_on)}
              onCheckedChange={(checked) =>
                void updateChains({
                  out_on: checked,
                  asr_on: checked || Boolean(cfg.asr_on),
                  mt_on: checked || Boolean(cfg.mt_on),
                })
              }
            />
            <ToggleRow
              title="B 链 · 别人说的话"
              description="VRChat 声音 → 中文字幕，不打扰原声"
              checked={Boolean(cfg.in_on)}
              onCheckedChange={(checked) =>
                void updateChains({
                  in_on: checked,
                  asr_on: checked || Boolean(cfg.asr_on),
                  mt_on: checked || Boolean(cfg.mt_on),
                })
              }
            />
            <ToggleRow
              title="C 链 · 屏幕上的字"
              description="框选区域 OCR → 中文浮窗，适合看告示牌"
              checked={Boolean(cfg.ocr_on)}
              onCheckedChange={(checked) => void updateChains({ ocr_on: checked })}
            />
          </div>
        </Panel>
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.6fr_1fr]">
        <Panel
          title="句子流"
          description="原文、译文、延迟和状态都在这里"
          action={
            <div className="flex items-center gap-2">
              <Badge variant="outline">{segments.length} 句</Badge>
              <Button
                variant="ghost"
                size="sm"
                onClick={() =>
                  void run(
                    "clear",
                    async () => {
                      await clearHistory();
                      notify("已清空本次会话记录", "success");
                    },
                  )
                }
                disabled={busy.clear}
              >
                <Eraser />
                清空
              </Button>
            </div>
          }
        >
          <Tabs value={filter} onValueChange={(value) => setFilter(String(value))}>
            <TabsList>
              <TabsTrigger value="all">全部</TabsTrigger>
              <TabsTrigger value="A">A 链</TabsTrigger>
              <TabsTrigger value="B">B 链</TabsTrigger>
              <TabsTrigger value="C">C 链</TabsTrigger>
            </TabsList>
          </Tabs>
          <div className="mt-4 max-h-[min(58vh,40rem)] overflow-y-auto overscroll-contain pr-2 scrollbar-thin">
            <SentenceList
              segments={segments}
              limit={30}
              emptyDescription={
                filter === "all"
                  ? "打开开关后，识别和翻译结果会按时间倒序出现。"
                  : `当前没有 ${filter} 链的句子，切回“全部”或打开对应链路。`
              }
            />
          </div>
        </Panel>

        <div className="grid gap-4">
          <Panel title="最近事件" description="只保留当前页面的最近 30 条">
            <div className="max-h-72 space-y-2 overflow-y-auto pr-1 scrollbar-thin">
              {displayLogs.length ? (
                displayLogs.map((log) => (
                  <div
                    key={log.id}
                    className="flex items-start gap-2.5 rounded-lg border bg-card px-2.5 py-2"
                  >
                    <span
                      className={cn(
                        "mt-1.5 size-1.5 shrink-0 rounded-full",
                        log.tone === "error"
                          ? "bg-red-500"
                          : log.tone === "success"
                            ? "bg-emerald-500"
                            : "bg-muted-foreground/50",
                      )}
                    />
                    <div className="min-w-0">
                      <p className="text-xs leading-5">{log.text}</p>
                      <p className="mt-0.5 text-[10px] tabular-nums text-muted-foreground">
                        {log.time}
                      </p>
                    </div>
                  </div>
                ))
              ) : (
                <p className="rounded-lg border border-dashed p-4 text-xs text-muted-foreground">
                  新句子、连接变化和错误会记录在这里。
                </p>
              )}
            </div>
          </Panel>
          <Panel title="小提示">
            <div className="space-y-3 text-xs leading-5 text-muted-foreground">
              <div className="flex gap-2">
                <Mic className="mt-0.5 size-3.5 shrink-0" />
                <p>CapsLock 可以随时闭麦。闭麦时不会删除已经排队的句子。</p>
              </div>
              <div className="flex gap-2">
                <Volume2 className="mt-0.5 size-3.5 shrink-0" />
                <p>如果 B 链听不到声音，先确认 VRChat 正在输出声音，再到“声音设备”做回环自测。</p>
              </div>
              <div className="flex gap-2">
                <Clock3 className="mt-0.5 size-3.5 shrink-0" />
                <p>延迟突然变高时，先关闭“精修”或减少同时打开的链路。</p>
              </div>
              <div className="flex gap-2">
                <Sparkles className="mt-0.5 size-3.5 shrink-0" />
                <p>识别状态为“已丢弃”通常表示声音太短或检测为回声，不一定是故障。</p>
              </div>
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}
