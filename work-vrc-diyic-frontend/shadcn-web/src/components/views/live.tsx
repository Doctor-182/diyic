"use client";

// 这个文件是实时转译页，负责查看句子流、切换三条链、观察延迟和调整麦克风。
import * as React from "react";
import { useBackend } from "@/components/backend-provider";
import { PageHeader, Panel, SentenceList, ToggleRow } from "@/components/ui-bits";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { QuickSendPanel, SpeakerPanel } from "@/components/quick-panels";
import { getNote, getNotes } from "@/lib/api";
import type { Segment } from "@/lib/types";

const PAGE_SIZE = 30;

function segmentKey(segment: Segment) {
  // 笔记里的时间只到秒，实时事件精确到毫秒；按秒归一化后同一句 B 链消息才能去重。
  const second = segment.ts ? Math.floor(segment.ts / 1000) : 0;
  return [segment.chain, second, segment.src, segment.dst].join("\u0001");
}

export function LiveView() {
  const { state, updateChains } = useBackend();
  const cfg = state?.cfg || {};
  const [filter, setFilter] = React.useState("all");
  const [savedSegments, setSavedSegments] = React.useState<Segment[]>([]);
  const [savedLoading, setSavedLoading] = React.useState(true);
  const [visibleCount, setVisibleCount] = React.useState(PAGE_SIZE);
  const loadMoreRef = React.useRef<HTMLDivElement | null>(null);
  const previousLength = React.useRef(0);

  // 实时状态只保留最近几十句；这里把今天的 SQLite 笔记接进来，页面刷新或重启后仍能看到今天已完成的句子。
  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const list = await getNotes({ limit: 3 });
        const today = list.notes.find((note) => note.day === list.today);
        if (!today) return;
        const detail = await getNote(today.id);
        if (cancelled) return;
        const rows = detail.note.messages.map((message) => {
          const timestamp = Date.parse(message.ts);
          return {
            id: `note-${message.id}`,
            chain: message.chain || "B",
            ts: Number.isFinite(timestamp) ? timestamp : 0,
            state: "done",
            src: message.src,
            dst: message.dst,
          } satisfies Segment;
        });
        setSavedSegments(rows);
      } catch {
        // 笔记接口不可用时不影响实时句子流，页面会继续使用 WebSocket 状态里的最新句子。
      } finally {
        if (!cancelled) setSavedLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const segments = React.useMemo(() => {
    const merged = new Map<string, Segment>();
    for (const segment of savedSegments) merged.set(segmentKey(segment), segment);
    for (const segment of state?.last || []) merged.set(segmentKey(segment), segment);
    return [...merged.values()]
      .filter((segment) => filter === "all" || segment.chain === filter)
      .sort((a, b) => (a.ts || 0) - (b.ts || 0));
  }, [filter, savedSegments, state?.last]);

  React.useEffect(() => {
    if (previousLength.current && segments.length > previousLength.current && visibleCount > PAGE_SIZE) {
      setVisibleCount((count) => count + (segments.length - previousLength.current));
    }
    previousLength.current = segments.length;
  }, [segments.length, visibleCount]);

  const visibleSegments = segments.slice(-visibleCount);
  const hasMore = visibleCount < segments.length;

  React.useEffect(() => {
    const node = loadMoreRef.current;
    if (!node || !hasMore) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setVisibleCount((count) => Math.min(count + PAGE_SIZE, segments.length));
        }
      },
      { rootMargin: "160px" },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [hasMore, segments.length]);

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="实时转译"
        title="每一句话，都能看见它走到了哪里"
        description="这里显示当前正在处理的句子、三条链的状态，以及最近的延迟表现。数据每 1.5 秒同步一次。"
      />

      <div className="grid items-stretch gap-4 lg:h-[clamp(40rem,100vh,70rem)] lg:grid-cols-[1.6fr_1fr]">
        <Panel
          title="流式翻译"
          description="原文、译文、延迟、状态都在这里"
          className="flex h-[clamp(22rem,68vh,44rem)] min-h-0 flex-col overflow-hidden lg:h-full"
          contentClassName="flex min-h-0 flex-1 flex-col"
          action={<Badge variant="outline">{segments.length} 句</Badge>}
        >
          <Tabs
            value={filter}
            onValueChange={(value) => {
              setFilter(String(value));
              setVisibleCount(PAGE_SIZE);
              previousLength.current = 0;
            }}
          >
            <TabsList>
              <TabsTrigger value="all">全部</TabsTrigger>
              <TabsTrigger value="A">A 链</TabsTrigger>
              <TabsTrigger value="B">B 链</TabsTrigger>
              <TabsTrigger value="C">C 链</TabsTrigger>
            </TabsList>
          </Tabs>
          <div className="mt-4 min-h-0 flex-1 overflow-y-auto overscroll-contain pr-2 scrollbar-thin">
            <SentenceList
              segments={visibleSegments}
              emptyDescription={
                savedLoading
                  ? "正在读取今天的笔记记录。"
                  : filter === "all"
                    ? "打开开关后，识别和翻译结果会按时间倒序出现。"
                    : `当前没有 ${filter} 链的句子，切回“全部”或打开对应链路。`
              }
            />
            {hasMore ? (
              <div
                ref={loadMoreRef}
                className="flex h-9 items-center justify-center text-[11px] text-muted-foreground"
              >
                继续向下滚动加载更早的句子
              </div>
            ) : null}
          </div>
        </Panel>

        <div className="flex min-h-0 flex-col gap-4 lg:h-full">
          <Panel title="三链开关" description="可以只打开需要的方向" className="shrink-0">
            <div className="space-y-2">
              <ToggleRow
                title="A 链"
                description="母语语音 → 多语语音（自己说话）"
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
                title="B 链"
                description="多语语音 → 母语字幕（他人说话）"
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
                title="C 链"
                description="屏幕文字 → 识别翻译（屏幕内容）"
                checked={Boolean(cfg.ocr_on)}
                onCheckedChange={(checked) => void updateChains({ ocr_on: checked })}
              />
            </div>
          </Panel>
          <div className="shrink-0">
            <QuickSendPanel />
          </div>
          <SpeakerPanel className="min-h-0 flex-1" />
        </div>
      </div>
    </div>
  );
}
