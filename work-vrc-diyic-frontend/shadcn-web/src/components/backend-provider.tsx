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
    try {
      const next = await getState();
      setState(next);
      setConnected(true);
      setError("");
      setLastSync(Date.now());
      if (next.devices) setDevices(next.devices);
    } catch (reason) {
      setConnected(false);
      setError(messageOf(reason));
    } finally {
      setLoading(false);
    }
  }, []);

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
      setState((current) =>
        current ? { ...current, cfg: { ...current.cfg, ...patch } } : current,
      );
      setBusy((current) => ({ ...current, cfg: true }));
      try {
        const result = await saveCfg(patch);
        if (result.cfg) {
          setState((current) =>
            current ? { ...current, cfg: result.cfg as AppConfig } : current,
          );
        }
        void refresh();
        return true;
      } catch (reason) {
        notify(messageOf(reason), "error");
        void refresh();
        return false;
      } finally {
        setBusy((current) => ({ ...current, cfg: false }));
      }
    },
    [notify, refresh],
  );

  const updateChains = React.useCallback(
    async (patch: Partial<AppConfig>) => {
      setBusy((current) => ({ ...current, chains: true }));
      try {
        await saveChains(patch);
        void refresh();
        return true;
      } catch (reason) {
        notify(messageOf(reason), "error");
        void refresh();
        return false;
      } finally {
        setBusy((current) => ({ ...current, chains: false }));
      }
    },
    [notify, refresh],
  );

  const updateMic = React.useCallback(
    async (on: boolean) => {
      setBusy((current) => ({ ...current, mic: true }));
      try {
        await setMic(on);
        void refresh();
        return true;
      } catch (reason) {
        notify(messageOf(reason), "error");
        return false;
      } finally {
        setBusy((current) => ({ ...current, mic: false }));
      }
    },
    [notify, refresh],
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
