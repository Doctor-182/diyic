"use client";

// 订阅后端 SSE 里的 level 事件；A 链看麦克风，B 链看 VRChat 回环。
import * as React from "react";

export type Levels = {
  mic: number;
  tts: number;
  loop: number;
  micHistory: number[];
  ttsHistory: number[];
  loopHistory: number[];
};

const HISTORY_POINTS = 48;

function idleHistory() {
  return Array.from({ length: HISTORY_POINTS }, () => -60);
}

export function useLevels(): Levels {
  const [levels, setLevels] = React.useState<Levels>({
    mic: -60,
    tts: -60,
    loop: -60,
    micHistory: idleHistory(),
    ttsHistory: idleHistory(),
    loopHistory: idleHistory(),
  });

  React.useEffect(() => {
    let source: EventSource | null = null;
    let retry: ReturnType<typeof setTimeout> | null = null;
    let closed = false;

    const connect = () => {
      source = new EventSource("/api/backend/events");
      source.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as {
            k?: string;
            mic?: number;
            tts?: number;
            loop?: number;
          };
          if (data.k === "level") {
            const mic = Number(data.mic ?? -60);
            const tts = Number(data.tts ?? -60);
            const loop = Number(data.loop ?? -60);
            setLevels((current) => ({
              mic,
              tts,
              loop,
              micHistory: [...current.micHistory.slice(1), mic],
              ttsHistory: [...current.ttsHistory.slice(1), tts],
              loopHistory: [...current.loopHistory.slice(1), loop],
            }));
          }
        } catch {
          // SSE 偶尔会有非 JSON 心跳，忽略即可。
        }
      };
      source.onerror = () => {
        source?.close();
        if (!closed) retry = setTimeout(connect, 3500);
      };
    };

    connect();
    return () => {
      closed = true;
      if (retry) clearTimeout(retry);
      source?.close();
    };
  }, []);

  return levels;
}
