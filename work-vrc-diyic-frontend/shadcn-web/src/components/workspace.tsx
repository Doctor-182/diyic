"use client";

// 这个文件是新前端的整体外壳，负责侧栏导航、顶部快捷操作、页面切换和全局提示。
import * as React from "react";
import {
  AudioLines,
  BookOpen,
  CheckCircle2,
  Clapperboard,
  CircleAlert,
  Gauge,
  Languages,
  MessageSquare,
  Mic,
  MonitorPlay,
  Palette,
  PanelLeftClose,
  PanelLeftOpen,
  Radio,
  ScanLine,
  Scissors,
  Settings,
  Sparkles,
  SpellCheck2,
  UserRound,
  X,
} from "lucide-react";
import { cn } from "cn";
import { useBackend } from "@/components/backend-provider";
import { LiveView } from "@/components/views/live";
import { AudioView } from "@/components/views/audio";
import { VoiceView } from "@/components/views/voice";
import { OverlayView } from "@/components/views/overlay";
import { OcrView } from "@/components/views/ocr";
import { SettingsView } from "@/components/views/settings";
import { ApiConsoleView } from "@/components/views/api-console";
import { OverviewView } from "@/components/views/overview";
import { ThemeView } from "@/components/views/theme";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ThemeToggle } from "@/components/theme-toggle";

type ViewId = "overview" | "live" | "audio" | "voice" | "overlay" | "ocr" | "settings" | "theme" | "api";

type NavItem = {
  key: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  view?: ViewId;
};

const NAV_GROUPS: Array<{ title: string; items: NavItem[] }> = [
  {
    title: "同声传译",
    items: [
      { key: "overview", label: "数据概览", icon: Gauge, view: "overview" },
      { key: "live", label: "实时转译", icon: Radio, view: "live" },
      { key: "audio", label: "声音设备", icon: AudioLines, view: "audio" },
      { key: "voice", label: "定制人设", icon: UserRound, view: "voice" },
      { key: "overlay", label: "浮窗弹幕", icon: MonitorPlay, view: "overlay" },
      { key: "ocr", label: "屏幕识别", icon: ScanLine, view: "ocr" },
    ],
  },
  {
    title: "语言学习",
    items: [
      { key: "chat-history", label: "聊天记录", icon: MessageSquare },
      { key: "vocab-quiz", label: "词汇抽查", icon: SpellCheck2 },
    ],
  },
  {
    title: "素材切片",
    items: [
      { key: "recordings", label: "游玩录播", icon: Clapperboard },
      { key: "quick-cut", label: "快速剪辑", icon: Scissors },
    ],
  },
  {
    title: "系统设置",
    items: [
      { key: "settings", label: "配置中心", icon: Settings, view: "settings" },
      { key: "theme", label: "更换主题", icon: Palette, view: "theme" },
      { key: "api", label: "接口调试", icon: BookOpen, view: "api" },
    ],
  },
];

const NAV = NAV_GROUPS.flatMap((group) => group.items);
const VALID_VIEWS = new Set<string>(
  NAV.flatMap((item) => (item.view ? [item.view] : [])),
);
const SIDEBAR_STORAGE_KEY = "vrdub.sidebar-collapsed";

function readHash(): ViewId {
  if (typeof window === "undefined") return "overview";
  const value = window.location.hash.replace(/^#\/?/, "");
  return VALID_VIEWS.has(value) ? (value as ViewId) : "overview";
}

function Toaster() {
  const { toast, clearToast } = useBackend();
  if (!toast) return null;
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "fixed right-4 bottom-4 z-50 flex max-w-sm items-start gap-3 rounded-xl border bg-popover px-4 py-3 text-sm shadow-xl shadow-black/10 dark:shadow-black/40",
        toast.tone === "error"
          ? "border-red-200 dark:border-red-900/60"
          : toast.tone === "success"
            ? "border-emerald-200 dark:border-emerald-900/60"
            : "border-border",
      )}
    >
      {toast.tone === "error" ? (
        <CircleAlert className="mt-0.5 size-4 shrink-0 text-red-600 dark:text-red-400" />
      ) : toast.tone === "success" ? (
        <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
      ) : (
        <Sparkles className="mt-0.5 size-4 shrink-0 text-blue-600 dark:text-blue-400" />
      )}
      <p className="flex-1 leading-5">{toast.message}</p>
      <button
        type="button"
        onClick={clearToast}
        aria-label="关闭提示"
        className="rounded p-0.5 text-muted-foreground hover:bg-muted"
      >
        <X className="size-3.5" />
      </button>
    </div>
  );
}

function ConnectionBanner() {
  const { connected, error, refresh } = useBackend();
  if (connected) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200">
      <div className="flex items-center gap-2">
        <CircleAlert className="size-4 shrink-0" />
        <span>
          连不上同传后端{error ? `：${error}` : ""}。请先在后台执行 python -m vrdub.app，再刷新本页。
        </span>
      </div>
      <Button variant="outline" size="xs" onClick={() => void refresh()}>
        重新连接
      </Button>
    </div>
  );
}

export function Workspace() {
  const { state, connected, updateChains, updateMic, busy, notify } = useBackend();
  const [view, setView] = React.useState<ViewId>("overview");
  const [sidebarCollapsed, setSidebarCollapsed] = React.useState(false);
  const cfg = state?.cfg || {};
  const anyRunning = Boolean(cfg.out_on || cfg.in_on || cfg.ocr_on);

  React.useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 首屏读取 hash 并订阅浏览器前进后退。
    setView(readHash());
    const onHash = () => setView(readHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  React.useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 侧栏状态只在挂载后读取，避免服务端与浏览器首屏不一致。
    setSidebarCollapsed(window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1");
  }, []);

  const toggleSidebar = () => {
    const next = !sidebarCollapsed;
    setSidebarCollapsed(next);
    window.localStorage.setItem(SIDEBAR_STORAGE_KEY, next ? "1" : "0");
  };

  const navigate = (next: string) => {
    const target = (VALID_VIEWS.has(next) ? next : "overview") as ViewId;
    setView(target);
    window.location.hash = `/${target}`;
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const toggleAll = async () => {
    if (anyRunning) {
      await updateChains({ out_on: false, in_on: false, ocr_on: false });
      notify("已停止所有链路", "info");
    } else {
      await updateChains({ out_on: true, in_on: true, asr_on: true, mt_on: true });
      notify("已开始 A 链与 B 链", "success");
    }
  };

  const page = (() => {
    switch (view) {
      case "live":
        return <LiveView />;
      case "audio":
        return <AudioView />;
      case "voice":
        return <VoiceView />;
      case "overlay":
        return <OverlayView />;
      case "ocr":
        return <OcrView />;
      case "settings":
        return <SettingsView onNavigate={navigate} />;
      case "theme":
        return <ThemeView />;
      case "api":
        return <ApiConsoleView />;
      default:
        return <OverviewView onNavigate={navigate} />;
    }
  })();

  return (
    <div
      className={cn(
        "min-h-svh bg-muted/30 text-foreground lg:grid lg:transition-[grid-template-columns] lg:duration-200",
        sidebarCollapsed ? "lg:grid-cols-[4.75rem_1fr]" : "lg:grid-cols-[16.5rem_1fr]",
      )}
    >
      <aside
        id="primary-sidebar"
        aria-label="主导航"
        className="hidden border-r border-sidebar-border bg-sidebar/90 lg:sticky lg:top-0 lg:flex lg:max-h-svh lg:flex-col"
      >
        <button
          type="button"
          onClick={() => navigate("overview")}
          className={cn(
            "flex items-center border-b text-left",
            sidebarCollapsed ? "justify-center px-3 py-4" : "gap-3 px-5 py-5",
          )}
          title="返回数据概览"
        >
          <span className="flex size-10 items-center justify-center rounded-xl bg-primary text-primary-foreground">
            <Languages className="size-5" />
          </span>
          {!sidebarCollapsed ? (
            <span>
              <span className="block text-sm font-semibold tracking-tight">VRC 同传</span>
              <span className="mt-0.5 block text-[11px] text-muted-foreground">实时语音控制台</span>
            </span>
          ) : null}
        </button>
        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4 scrollbar-thin">
          {NAV_GROUPS.map((group, groupIndex) => (
            <React.Fragment key={group.title}>
              <p
                className={cn(
                  "px-2 pb-1.5 text-[10px] font-medium tracking-[0.18em] text-muted-foreground uppercase",
                  groupIndex > 0 && "pt-4",
                  sidebarCollapsed && "sr-only",
                )}
              >
                {group.title}
              </p>
              {group.items.map((item) => {
                const Icon = item.icon;
                const target = item.view;
                const unavailable = !target;
                return (
                  <button
                    key={item.key}
                    type="button"
                    disabled={unavailable}
                    onClick={() => {
                      if (target) navigate(target);
                    }}
                    aria-current={target === view ? "page" : undefined}
                    aria-label={unavailable ? `${item.label}，功能建设中` : item.label}
                    title={unavailable ? `${item.label}（建设中）` : item.label}
                    className={cn(
                      "relative flex w-full items-center rounded-lg py-2 text-sm transition-colors",
                      sidebarCollapsed ? "justify-center px-0" : "gap-2.5 px-2.5",
                      target === view
                        ? "bg-sidebar-accent text-sidebar-accent-foreground"
                        : "text-muted-foreground hover:bg-muted hover:text-foreground",
                      unavailable && "cursor-not-allowed opacity-55 hover:bg-transparent hover:text-muted-foreground",
                    )}
                  >
                    <Icon className="size-4" />
                    {!sidebarCollapsed ? item.label : null}
                    {!sidebarCollapsed && unavailable ? (
                      <span className="ml-auto rounded-full bg-muted px-1.5 py-0.5 text-[9px] leading-none text-muted-foreground">
                        待上线
                      </span>
                    ) : null}
                    {!unavailable && item.key === "live" && anyRunning ? (
                      <span
                        className={cn(
                          "size-1.5 animate-pulse rounded-full bg-emerald-400",
                          sidebarCollapsed ? "absolute top-1.5 right-1.5" : "ml-auto",
                        )}
                        aria-hidden="true"
                      />
                    ) : null}
                  </button>
                );
              })}
            </React.Fragment>
          ))}
        </nav>
        <div
          className={cn(
            "border-t text-[11px] leading-5 text-muted-foreground",
            sidebarCollapsed ? "flex flex-col items-center gap-2 px-2 py-4" : "px-4 py-4",
          )}
        >
          <div
            className={cn("flex items-center gap-1.5", sidebarCollapsed && "justify-center")}
            title={connected ? "后端已连接" : "后端未连接"}
            aria-label={connected ? "后端已连接" : "后端未连接"}
          >
            <span className={cn("size-1.5 rounded-full", connected ? "bg-emerald-500" : "bg-red-500")} />
            {!sidebarCollapsed ? <span>{connected ? "后端已连接" : "后端未连接"}</span> : null}
          </div>
          {!sidebarCollapsed ? <p className="mt-1 font-mono">{state?.ver || "等待版本信息"}</p> : null}
        </div>
      </aside>

      <div className="flex min-w-0 flex-col">
        <ConnectionBanner />
        <header className="sticky top-0 z-30 flex flex-wrap items-center gap-3 border-b bg-background/85 px-4 py-3 backdrop-blur-md sm:px-6">
          <div className="flex items-center gap-2 lg:hidden">
            <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
              <Languages className="size-4" />
            </span>
            <span className="text-sm font-semibold">VRC 同传</span>
          </div>
          <div className="hidden items-center gap-2 lg:flex">
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={toggleSidebar}
              aria-label={sidebarCollapsed ? "展开侧栏" : "收起侧栏"}
              aria-expanded={!sidebarCollapsed}
              aria-controls="primary-sidebar"
              title={sidebarCollapsed ? "展开侧栏" : "收起侧栏"}
            >
              {sidebarCollapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
            </Button>
            <Badge variant="outline" className="gap-1.5 font-normal">
              <span className={cn("size-1.5 rounded-full", connected ? "bg-emerald-500" : "bg-red-500")} />
              {connected ? "实时连接" : "离线快照"}
            </Badge>
            {cfg.mic_on ? (
              <Badge
                variant="outline"
                className="gap-1.5 border-emerald-200 bg-emerald-50 font-normal text-emerald-700 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300"
              >
                <Mic className="size-3" />
                麦克风开
              </Badge>
            ) : null}
          </div>
          <div className="ml-auto flex items-center gap-2">
            <ThemeToggle />
            <Button
              variant="outline"
              size="sm"
              onClick={() => void updateMic(!cfg.mic_on)}
              disabled={!connected || busy.mic}
              className="gap-1.5"
            >
              <Mic className={cn(cfg.mic_on && "text-emerald-600")} />
              <span className="hidden sm:inline">{cfg.mic_on ? "闭麦" : "开麦"}</span>
            </Button>
            <Button
              size="sm"
              onClick={() => void toggleAll()}
              disabled={!connected}
              className={cn(anyRunning && "bg-red-600 hover:bg-red-700")}
            >
              <Radio className={cn(anyRunning && "animate-pulse")} />
              {anyRunning ? "停止" : "开始"}
            </Button>
          </div>
        </header>

        <div className="flex gap-1 overflow-x-auto border-b bg-background px-3 py-2 lg:hidden scrollbar-none">
          {NAV.map((item) => {
            const target = item.view;
            return (
              <button
                key={item.key}
                type="button"
                disabled={!target}
                onClick={() => {
                  if (target) navigate(target);
                }}
                title={target ? item.label : `${item.label}（建设中）`}
                className={cn(
                  "shrink-0 rounded-full px-3 py-1.5 text-xs transition-colors",
                  target === view ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted",
                  !target && "cursor-not-allowed opacity-45 hover:bg-transparent",
                )}
              >
                {item.label}
              </button>
            );
          })}
        </div>

        <main className="mx-auto w-full max-w-[1600px] flex-1 px-4 py-6 sm:px-6 lg:px-8">{page}</main>
        <footer className="border-t px-4 py-4 text-center text-[11px] text-muted-foreground sm:px-6">
          VRC 同传 · 本机运行 · 语音与密钥不会离开您的电脑
        </footer>
      </div>
      <Toaster />
    </div>
  );
}
