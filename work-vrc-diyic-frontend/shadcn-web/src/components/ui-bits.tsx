"use client";

// 这个文件放项目级的通用展示组件，例如页头、状态标签、音量条、句子列表和空状态。
import * as React from "react";
import { Check, Copy, Inbox } from "lucide-react";
import { cn } from "cn";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import type { Segment } from "@/lib/types";
import {
  CHAIN_LABELS,
  chainName,
  cnNumber,
  formatClock,
  langName,
  segmentLatency,
  stateLabel,
} from "@/lib/format";

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="space-y-1.5">
        {eyebrow ? (
          <p className="text-xs font-medium tracking-[0.16em] text-muted-foreground uppercase">
            {eyebrow}
          </p>
        ) : null}
        <h1 className="text-balance text-2xl font-semibold tracking-tight sm:text-3xl">
          {title}
        </h1>
        {description ? (
          <p className="max-w-2xl text-sm leading-6 text-muted-foreground">
            {description}
          </p>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
    </div>
  );
}

export function Panel({
  title,
  description,
  action,
  children,
  className,
  contentClassName,
}: {
  title?: string;
  description?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  contentClassName?: string;
}) {
  return (
    <Card className={cn("gap-3", className)}>
      {title ? (
        <CardHeader>
          <CardTitle>{title}</CardTitle>
          {description ? <CardDescription>{description}</CardDescription> : null}
          {action ? <div className="col-start-2 row-span-2 row-start-1 self-start justify-self-end">{action}</div> : null}
        </CardHeader>
      ) : null}
      <CardContent className={contentClassName}>{children}</CardContent>
    </Card>
  );
}

export function Field({
  label,
  hint,
  children,
  className,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("space-y-1.5", className)}>
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm font-medium">{label}</span>
        {hint ? <span className="text-xs text-muted-foreground">{hint}</span> : null}
      </div>
      {children}
    </div>
  );
}

export function StatusPill({
  tone,
  children,
  pulse = false,
}: {
  tone: "success" | "warning" | "danger" | "neutral";
  children: React.ReactNode;
  pulse?: boolean;
}) {
  const styles = {
    success:
      "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300",
    warning:
      "border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-300",
    danger:
      "border-red-200 bg-red-50 text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300",
    neutral: "border-border bg-muted/60 text-muted-foreground",
  };
  return (
    <Badge variant="outline" className={cn("gap-1.5 font-normal", styles[tone])}>
      <span
        className={cn(
          "size-1.5 rounded-full",
          tone === "success" && "bg-emerald-500",
          tone === "warning" && "bg-amber-500",
          tone === "danger" && "bg-red-500",
          tone === "neutral" && "bg-muted-foreground/60",
          pulse && "animate-pulse",
        )}
      />
      {children}
    </Badge>
  );
}

export function MetricTile({
  label,
  value,
  unit,
  hint,
  accent = "neutral",
}: {
  label: string;
  value: string | number;
  unit?: string;
  hint?: string;
  accent?: "neutral" | "blue" | "green" | "amber";
}) {
  const accents = {
    neutral: "bg-foreground",
    blue: "bg-blue-500",
    green: "bg-emerald-500",
    amber: "bg-amber-500",
  };
  return (
    <div className="rounded-xl border bg-card p-4">
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <span className={cn("size-1.5 rounded-full", accents[accent])} />
        {label}
      </div>
      <div className="mt-2 flex items-baseline gap-1">
        <span className="text-2xl font-semibold tracking-tight">{value}</span>
        {unit ? <span className="text-xs text-muted-foreground">{unit}</span> : null}
      </div>
      {hint ? <p className="mt-1 text-xs text-muted-foreground">{hint}</p> : null}
    </div>
  );
}

export function LevelMeter({
  label,
  db,
  threshold,
  active = true,
  history,
  accent = "emerald",
}: {
  label: string;
  db: number;
  threshold?: number;
  active?: boolean;
  history?: number[];
  accent?: "emerald" | "violet";
}) {
  const value = Math.max(-60, Math.min(0, cnNumber(db)));
  const percent = ((value + 60) / 60) * 100;
  const thresholdPercent =
    threshold === undefined ? null : ((Math.max(-60, Math.min(0, threshold)) + 60) / 60) * 100;
  const points = history?.length
    ? history.slice(-48)
    : [...Array.from({ length: 47 }, () => -60), value];
  const peak = Math.max(...points);
  const hot = value > -6;
  const palette = {
    emerald: {
      bar: "from-emerald-600 via-emerald-400 to-cyan-300",
      glow: "bg-emerald-400/20",
      dot: "bg-emerald-500",
      ring: "bg-emerald-400/35",
      rail: "from-emerald-500 via-teal-400 to-cyan-300",
    },
    violet: {
      bar: "from-violet-600 via-fuchsia-400 to-cyan-300",
      glow: "bg-violet-400/20",
      dot: "bg-violet-500",
      ring: "bg-violet-400/35",
      rail: "from-violet-500 via-fuchsia-400 to-cyan-300",
    },
  }[accent];
  const status = !active ? "已关闭" : value <= -55 ? "静音" : "实时";
  return (
    <div
      className={cn(
        "relative overflow-hidden rounded-2xl border border-border/60 bg-card/70 p-4 shadow-sm",
        !active && "opacity-75",
      )}
      role="img"
      aria-label={`${label} 当前 ${Math.round(value)} dB`}
    >
      <div
        className={cn(
          "pointer-events-none absolute -right-12 -top-16 size-44 rounded-full blur-3xl transition-opacity duration-500",
          palette.glow,
          active ? "opacity-100" : "opacity-0",
        )}
      />
      <div className="relative flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="relative flex size-2.5">
              {active && value > -55 ? (
                <span className={cn("absolute inline-flex size-full animate-ping rounded-full", palette.ring)} />
              ) : null}
              <span className={cn("relative inline-flex size-2.5 rounded-full", active ? palette.dot : "bg-muted-foreground/40")} />
            </span>
            <span className="truncate text-sm font-medium">{label}</span>
          </div>
          <p className="mt-1 text-[11px] text-muted-foreground">{status}</p>
        </div>
        <div className="shrink-0 text-right">
          <span className={cn("text-2xl font-semibold leading-none tracking-tight tabular-nums", hot && "text-amber-500 dark:text-amber-400")}>
            {Math.round(value)}
          </span>
          <span className="ml-1 text-[11px] text-muted-foreground">dB</span>
        </div>
      </div>

      <div className="relative mt-4 h-20 overflow-hidden rounded-xl bg-muted/30 px-2 pb-2 pt-3">
        <span className="pointer-events-none absolute inset-x-2 top-1/3 border-t border-dashed border-border/50" />
        <span className="pointer-events-none absolute inset-x-2 top-2/3 border-t border-dashed border-border/40" />
        <div className="relative flex h-full items-end gap-[2px]">
          {points.map((point, index) => {
            const bar = Math.max(4, Math.min(100, ((Math.max(-60, Math.min(0, cnNumber(point))) + 60) / 60) * 100));
            const opacity = active ? Math.max(0.22, Math.min(1, bar / 55)) : 0.14;
            return (
              <span
                key={index}
                className={cn(
                  "min-w-[1px] flex-1 rounded-full bg-gradient-to-t transition-[height,opacity] duration-150 ease-out",
                  active ? (hot ? "from-amber-500 via-orange-400 to-yellow-300" : palette.bar) : "from-muted-foreground/40 to-muted-foreground/15",
                )}
                style={{ height: `${bar}%`, opacity }}
              />
            );
          })}
        </div>
        {thresholdPercent !== null ? (
          <span
            className="pointer-events-none absolute inset-x-0 h-px bg-foreground/30"
            style={{ bottom: `${thresholdPercent}%` }}
          />
        ) : null}
      </div>

      <div className="relative mt-3 h-1.5 overflow-hidden rounded-full bg-muted">
        <span
          className={cn(
            "absolute inset-y-0 left-0 rounded-full bg-gradient-to-r transition-[width] duration-500",
            active ? palette.rail : "from-muted-foreground/30 to-muted-foreground/20",
          )}
          style={{ width: `${Math.max(2, percent)}%` }}
        />
        {thresholdPercent !== null ? (
          <span className="absolute inset-y-0 w-px bg-foreground/50" style={{ left: `${thresholdPercent}%` }} />
        ) : null}
      </div>
      <div className="relative mt-2 flex items-center justify-between text-[10px] text-muted-foreground">
        <span>-60 dB</span>
        <span className="tabular-nums">峰值 {Math.round(peak)} dB</span>
        <span>{threshold === undefined ? "0 dB" : `门限 ${Math.round(threshold)} dB`}</span>
      </div>
    </div>
  );
}

export function ToggleRow({
  title,
  description,
  checked,
  onCheckedChange,
  disabled,
}: {
  title: string;
  description?: string;
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <div className="relative flex items-center justify-between gap-4 rounded-lg border bg-card px-3 py-2.5">
      <button
        type="button"
        className="absolute inset-0 cursor-pointer rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-ring/50 disabled:cursor-not-allowed"
        onClick={() => onCheckedChange(!checked)}
        disabled={disabled}
        aria-label={`${checked ? "关闭" : "开启"}${title}`}
      />
      <div className="pointer-events-none relative min-w-0">
        <p className="text-sm font-medium">{title}</p>
        {description ? (
          <p className="mt-0.5 text-xs leading-5 text-muted-foreground">{description}</p>
        ) : null}
      </div>
      <Switch
        className="relative z-10"
        checked={checked}
        onCheckedChange={onCheckedChange}
        disabled={disabled}
        aria-label={title}
      />
    </div>
  );
}

export function ChainBadge({ chain }: { chain?: string }) {
  const styles: Record<string, string> = {
    A: "border-blue-200 bg-blue-50 text-blue-700 dark:border-blue-900/60 dark:bg-blue-950/40 dark:text-blue-300",
    B: "border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-900/60 dark:bg-violet-950/40 dark:text-violet-300",
    C: "border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-300",
  };
  return (
    <Badge
      variant="outline"
      className={cn("h-5 min-w-5 justify-center font-mono text-[11px]", styles[chain || "A"])}
    >
      {chain || "?"}
    </Badge>
  );
}

export function EmptyState({
  title,
  description,
  action,
  icon,
  className,
}: {
  title: string;
  description?: string;
  action?: React.ReactNode;
  icon?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex min-h-44 w-full flex-col items-center justify-center gap-3 rounded-xl border border-dashed bg-muted/20 px-6 py-10 text-center",
        className,
      )}
    >
      <div className="flex size-10 items-center justify-center rounded-full border bg-background text-muted-foreground">
        {icon || <Inbox className="size-5" />}
      </div>
      <div className="space-y-1">
        <p className="text-sm font-medium">{title}</p>
        {description ? (
          <p className="max-w-full text-xs leading-5 break-words text-muted-foreground">{description}</p>
        ) : null}
      </div>
      {action}
    </div>
  );
}

export function CopyButton({ text, label = "复制" }: { text: string; label?: string }) {
  const [copied, setCopied] = React.useState(false);
  return (
    <Button
      variant="ghost"
      size="xs"
      onClick={() => {
        void navigator.clipboard.writeText(text).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        });
      }}
    >
      {copied ? <Check /> : <Copy />}
      {copied ? "已复制" : label}
    </Button>
  );
}

export function SentenceList({
  segments,
  limit,
  onClear,
  emptyDescription,
}: {
  segments: Segment[];
  limit?: number;
  onClear?: () => void;
  emptyDescription?: string;
}) {
  const rows = (limit ? segments.slice(-limit).reverse() : [...segments].reverse());
  if (!rows.length) {
    return (
      <EmptyState
        title="还没有听到新句子"
        description={emptyDescription || "打开上方的转译开关，说一句话或让 VRChat 里有人说话，这里就会出现实时结果。"}
      />
    );
  }

  return (
    <div className="space-y-3">
      <div className="hidden grid-cols-[4.5rem_1fr_1fr_5rem_4rem] gap-3 border-b pb-2 text-[11px] font-medium tracking-wide text-muted-foreground uppercase sm:grid">
        <span>时间 / 链路</span>
        <span>听到的原文</span>
        <span>翻译结果</span>
        <span>延迟</span>
        <span className="text-right">状态</span>
      </div>
      <div className="divide-y">
        {rows.map((segment) => {
          const latency = segmentLatency(segment);
          const isBusy = ["asr", "mt", "tts", "play"].includes(segment.state || "");
          return (
            <div
              key={segment.id}
              className="grid gap-2 py-3 sm:grid-cols-[4.5rem_1fr_1fr_5rem_4rem] sm:items-start sm:gap-3"
            >
              <div className="flex items-center gap-2 sm:block">
                <span className="text-xs tabular-nums text-muted-foreground">
                  {formatClock(segment.ts)}
                </span>
                <span className="mt-1 block">
                  <ChainBadge chain={segment.chain} />
                  <span className="ml-1.5 text-[11px] text-muted-foreground sm:hidden">
                    {chainName(segment.chain)}
                  </span>
                </span>
              </div>
              <div className="min-w-0">
                <p className="line-clamp-2 text-sm leading-6" title={segment.src}>
                  {segment.src || "正在听…"}
                </p>
                <p className="mt-0.5 text-[11px] text-muted-foreground">
                  {langName(segment.src_lang)} · {segment.speaker || CHAIN_LABELS[segment.chain || "A"]?.name}
                </p>
              </div>
              <div className="min-w-0">
                <p className="line-clamp-2 text-sm leading-6" title={segment.dst}>
                  {segment.dst || (isBusy ? "处理中…" : "—")}
                </p>
                {segment.note ? (
                  <p className="mt-0.5 text-[11px] text-muted-foreground">{segment.note}</p>
                ) : null}
              </div>
              <div className="text-sm tabular-nums text-muted-foreground">
                {latency ? `${Math.round(latency)} ms` : "—"}
              </div>
              <div className="sm:text-right">
                <StatusPill
                  tone={
                    segment.state === "err"
                      ? "danger"
                      : segment.state === "drop"
                        ? "warning"
                        : isBusy
                          ? "neutral"
                          : "success"
                  }
                  pulse={isBusy}
                >
                  {stateLabel(segment.state)}
                </StatusPill>
              </div>
            </div>
          );
        })}
      </div>
      {onClear ? (
        <div className="flex justify-end border-t pt-3">
          <Button variant="ghost" size="sm" onClick={onClear}>
            清空本次记录
          </Button>
        </div>
      ) : null}
    </div>
  );
}

export function InlineCode({ children }: { children: React.ReactNode }) {
  return (
    <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[0.8em] text-foreground">
      {children}
    </code>
  );
}
