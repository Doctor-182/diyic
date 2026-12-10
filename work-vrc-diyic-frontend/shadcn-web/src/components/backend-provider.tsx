"use client";

// 这个文件提供全局的后端连接、配置保存和提示消息，所有页面共用同一份实时状态。
import * as React from "react";
import {
  ApiError,
  getDevices,
  getMetrics,
  getState,
  saveCfg,
  saveChains,
  setMic,
} from "@/lib/api";
import type {
  AppConfig,
  BackendState,
  ConfigValue,
  Devices,
  Metrics,
} from "@/lib/types";

type Tone = "success" | "error" | "info";

interface Toast {
  id: number;
  message: string;
  tone: Tone;
}

interface BackendContextValue {
  state: BackendState | null;
  devices: Devices;
  metrics: Metrics | null;
  loading: boolean;
  connected: boolean;
  error: string;
  lastSync: number | null;
  busy: Record<string, boolean>;
  toast: Toast | null;
  refresh: () => Promise<void>;
  updateCfg: (patch: Record<string, ConfigValue>) => Promise<boolean>;
  updateChains: (patch: Partial<AppConfig>) => Promise<boolean>;
  updateMic: (on: boolean) => Promise<boolean>;
  run: <T>(key: string, task: () => Promise<T>, success?: string) => Promise<T | null>;
  notify: (message: string, tone?: Tone) => void;
  clearToast: () => void;
}

const EMPTY_DEVICES: Devices = { input: [], output: [], loop: [] };

const BackendContext = React.createContext<BackendContextValue | null>(null);

function messageOf(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "未知错误";
}

export function BackendProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = React.useState<BackendState | null>(null);
  const [devices, setDevices] = React.useState<Devices>(EMPTY_DEVICES);
  const [metrics, setMetrics] = React.useState<Metrics | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [connected, setConnected] = React.useState(false);
  const [error, setError] = React.useState("");
  const [lastSync, setLastSync] = React.useState<number | null>(null);
  const [busy, setBusy] = React.useState<Record<string, boolean>>({});
  const [toast, setToast] = React.useState<Toast | null>(null);
  const toastTimer = React.useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingCfg = React.useRef<Record<string, { value: ConfigValue; until: number }>>({});
  const refreshSeq = React.useRef(0);

  const markPending = React.useCallback((patch: Record<string, ConfigValue>) => {
    const until = Date.now() + 2500;
    for (const [key, value] of Object.entries(patch)) {
      pendingCfg.current[key] = { value, until };
    }
  }, []);

  const clearPending = React.useCallback((keys: string[]) => {
    for (const key of keys) delete pendingCfg.current[key];
  }, []);

  const withPending = React.useCallback((cfg: AppConfig): AppConfig => {
    const next = { ...cfg };
    const now = Date.now();
    for (const [key, pending] of Object.entries(pendingCfg.current)) {
      if (pending.until > now) next[key] = pending.value;
      else delete pendingCfg.current[key];
    }
    return next;
  }, []);

  const notify = React.useCallback((message: string, tone: Tone = "info") => {
    if (toastTimer.current) clearTimeout(toastTimer.current);
    setToast({ id: Date.now(), message, tone });
    toastTimer.current = setTimeout(() => setToast(null), 4200);
  }, []);

  const clearToast = React.useCallback(() => {
    if (toastTimer.current) clearTimeout(toastTimer.current);
    setToast(null);
  }, []);

  const refresh = React.useCallback(async () => {
    const seq = refreshSeq.current + 1;
    refreshSeq.current = seq;
    try {
      const next = await getState();
      // 1.5 秒轮询可能重叠：只有最后一次请求能覆盖页面状态，
      // 否则慢响应会把用户刚改的配置又拉回旧值。
      if (seq !== refreshSeq.current) return;
      setState({ ...next, cfg: withPending(next.cfg) });
      setConnected(true);
      setError("");
      setLastSync(Date.now());
      if (next.devices) setDevices(next.devices);
    } catch (reason) {
      if (seq !== refreshSeq.current) return;
      setConnected(false);
      setError(messageOf(reason));
    } finally {
      if (seq === refreshSeq.current) setLoading(false);
    }
  }, [withPending]);

  React.useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 首次挂载主动拉一次快照，后续全部走轮询。
    void refresh();
    void getDevices()
      .then((next) => setDevices(next))
      .catch(() => {
        // /state 已经带回设备时，独立接口失败不打断页面。
      });
    void getMetrics()
      .then((next) => setMetrics(next))
      .catch(() => {
        // 指标是附属信息，离线时静默。
      });
  }, [refresh]);

  React.useEffect(() => {
    const stateTimer = setInterval(() => void refresh(), 1500);
    const metricsTimer = setInterval(() => {
      void getMetrics()
        .then((next) => setMetrics(next))
        .catch(() => {
          // 指标单独轮询，失败时保留上一次的值。
        });
    }, 2800);
    return () => {
      clearInterval(stateTimer);
      clearInterval(metricsTimer);
    };
  }, [refresh]);

  const updateCfg = React.useCallback(
    async (patch: Record<string, ConfigValue>) => {
      markPending(patch);
      setState((current) =>
        current ? { ...current, cfg: { ...current.cfg, ...patch } } : current,
      );
      setBusy((current) => ({ ...current, cfg: true }));
      try {
        const result = await saveCfg(patch);
        if (result.ok === false) {
          clearPending(Object.keys(patch));
          if (result.cfg) {
            setState((current) =>
              current ? { ...current, cfg: withPending(result.cfg as AppConfig) } : current,
            );
          }
          notify(result.err || "后端拒绝了这次配置修改", "error");
          void refresh();
          return false;
        }
        if (result.cfg) {
          setState((current) =>
            current ? { ...current, cfg: withPending(result.cfg as AppConfig) } : current,
          );
        }
        void refresh();
        return true;
      } catch (reason) {
        clearPending(Object.keys(patch));
        notify(messageOf(reason), "error");
        void refresh();
        return false;
      } finally {
        setBusy((current) => ({ ...current, cfg: false }));
      }
    },
    [clearPending, markPending, notify, refresh, withPending],
  );

  const updateChains = React.useCallback(
    async (patch: Partial<AppConfig>) => {
      // 先改本地快照，开关在点击瞬间就响应；后端轮询回来后再以真实值为准。
      markPending(patch as Record<string, ConfigValue>);
      setState((current) =>
        current ? { ...current, cfg: { ...current.cfg, ...patch } } : current,
      );
      setBusy((current) => ({ ...current, chains: true }));
      try {
        const result = await saveChains(patch);
        if (result.ok === false) {
          clearPending(Object.keys(patch));
          notify(result.err || "后端拒绝了链路切换", "error");
          void refresh();
          return false;
        }
        void refresh();
        return true;
      } catch (reason) {
        clearPending(Object.keys(patch));
        notify(messageOf(reason), "error");
        void refresh();
        return false;
      } finally {
        setBusy((current) => ({ ...current, chains: false }));
      }
    },
    [clearPending, markPending, notify, refresh],
  );

  const updateMic = React.useCallback(
    async (on: boolean) => {
      // 麦克风开关同样先走乐观更新，避免受控 Switch 在 1.5 秒轮询前一直弹回旧值。
      markPending({ mic_on: on });
      setState((current) =>
        current
          ? {
              ...current,
              cfg: { ...current.cfg, mic_on: on },
              mic: current.mic ? { ...current.mic, on, live: on ? current.mic.live : false } : current.mic,
            }
          : current,
      );
      setBusy((current) => ({ ...current, mic: true }));
      try {
        const result = await setMic(on);
        if (result.ok === false) {
          clearPending(["mic_on"]);
          notify(result.err || "后端拒绝了麦克风切换", "error");
          void refresh();
          return false;
        }
        void refresh();
        return true;
      } catch (reason) {
        clearPending(["mic_on"]);
        notify(messageOf(reason), "error");
        void refresh();
        return false;
      } finally {
        setBusy((current) => ({ ...current, mic: false }));
      }
    },
    [clearPending, markPending, notify, refresh],
  );

  const run = React.useCallback(
    async <T,>(key: string, task: () => Promise<T>, success?: string) => {
      setBusy((current) => ({ ...current, [key]: true }));
      try {
        const result = await task();
        if (success) notify(success, "success");
        return result;
      } catch (reason) {
        notify(messageOf(reason), "error");
        return null;
      } finally {
        setBusy((current) => ({ ...current, [key]: false }));
      }
    },
    [notify],
  );

  const value: BackendContextValue = {
    state,
    devices,
    metrics,
    loading,
    connected,
    error,
    lastSync,
    busy,
    toast,
    refresh,
    updateCfg,
    updateChains,
    updateMic,
    run,
    notify,
    clearToast,
  };

  return (
    <BackendContext.Provider value={value}>{children}</BackendContext.Provider>
  );
}

export function useBackend(): BackendContextValue {
  const context = React.useContext(BackendContext);
  if (!context) {
    throw new Error("useBackend 必须在 BackendProvider 内使用");
  }
  return context;
}

export function useConfig(): AppConfig {
  const { state } = useBackend();
  return state?.cfg || {};
}

export type { Tone };
