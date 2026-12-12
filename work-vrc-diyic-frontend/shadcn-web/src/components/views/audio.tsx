"use client";

// 这个文件是声音设备页，负责麦克风、输出设备、VRChat 回环和试听自测。
import * as React from "react";
import { RefreshCw } from "lucide-react";
import { cn } from "cn";
import { useBackend } from "@/components/backend-provider";
import { useLevels } from "@/lib/use-levels";
import {
  Field,
  LevelMeter,
  PageHeader,
  Panel,
  StatusPill,
} from "@/components/ui-bits";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { Device } from "@/lib/types";

function DeviceSelect({
  value,
  devices,
  onChange,
  placeholder,
}: {
  value?: string | number;
  devices: Device[];
  onChange: (value: string) => void;
  placeholder: string;
}) {
  // Base UI 的 Select.Value 默认回显原始 value（这里就是设备索引），
  // 只有把 value 到显示文案的映射交给 Select 才知道该显示设备名。
  const items = React.useMemo(
    () =>
      Object.fromEntries(
        devices.map((device) => [
          String(device.i),
          `${device.name || `设备 ${device.i}`}${device.loop ? " · 回环" : ""}`,
        ]),
      ),
    [devices],
  );
  return (
    <Select
      items={items}
      value={value == null ? null : String(value)}
      onValueChange={(next) => {
        if (next != null) onChange(String(next))
      }}
    >
      <SelectTrigger className="w-full">
        <SelectValue placeholder={placeholder} />
      </SelectTrigger>
      <SelectContent>
        {devices.map((device) => (
          <SelectItem key={device.i} value={String(device.i)}>
            {device.name}
            {device.loop ? " · 回环" : ""}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export function AudioView({ embedded = false }: { embedded?: boolean }) {
  const { state, devices, updateCfg, run, busy, notify } = useBackend();
  const cfg = state?.cfg || {};
  const levels = useLevels();

  const micDevices = devices.input?.length ? devices.input : devices.loop || [];
  const outputDevices = devices.output?.length ? devices.output : devices.input || [];
  const loopDevices = devices.loop?.length ? devices.loop : devices.output || [];

  const setDevice = (key: "mic_dev" | "out_dev" | "loop_dev" | "mon_dev", value: string) => {
    const numeric = Number(value);
    void updateCfg({ [key]: Number.isFinite(numeric) ? numeric : value });
  };

  const refreshButton = (
    <Button
      variant="outline"
      onClick={() =>
        void run("refresh", async () => {
          await updateCfg({});
          notify("设备列表已重新读取", "success");
        })
      }
    >
      <RefreshCw className={cn(busy.refresh && "animate-spin")} />
      刷新状态
    </Button>
  );

  return (
    <div className="space-y-4">
      {embedded ? (
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-sm font-semibold">声音设备</p>
            <p className="mt-1 max-w-2xl text-xs leading-5 text-muted-foreground">
              按“麦克风 → 输出设备 → VRChat 回环”的顺序检查，选错设备是最常见的“没有声音”原因。
            </p>
          </div>
          {refreshButton}
        </div>
      ) : (
        <PageHeader
          eyebrow="声音设备"
          title="先让声音进得来，再谈翻译得好不好"
          description="第一次使用时，按“麦克风 → 输出设备 → VRChat 回环”的顺序检查。选错设备是最常见的“没有声音”原因。"
          actions={refreshButton}
        />
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="输入设备" description="录制设备收您的声音，合成设备把目标语送回 VRChat 的麦克风" action={
          <StatusPill tone={state?.mic?.live ? "success" : cfg.mic_on ? "warning" : "neutral"} pulse={Boolean(state?.mic?.live)}>
            {state?.mic?.live ? "有声音" : cfg.mic_on ? "等待声音" : "已关闭"}
          </StatusPill>
        }>
          <div className="space-y-6">
            <Field label="录制设备" hint="选您的真实麦克风，才能转化您的声音为多语语音" className="space-y-2.5">
              <DeviceSelect
                value={cfg.mic_dev}
                devices={micDevices}
                onChange={(value) => setDevice("mic_dev", value)}
                placeholder="选择麦克风"
              />
              <LevelMeter
                label="录制输入"
                db={levels.mic}
                history={levels.micHistory}
                threshold={Number(cfg.mic_db ?? -40)}
                active={Boolean(cfg.mic_on)}
              />
            </Field>
            <Field label="合成设备" hint="合成的语音将送到 VRChat 中选择的麦克风设备" className="space-y-2.5">
              <DeviceSelect
                value={cfg.out_dev}
                devices={outputDevices}
                onChange={(value) => setDevice("out_dev", value)}
                placeholder="选择输出设备"
              />
              <LevelMeter
                label="合成输出"
                db={levels.tts}
                history={levels.ttsHistory}
                active={Boolean(cfg.out_dev)}
              />
            </Field>
            {state?.mic?.reason ? (
              <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
                麦克风状态：{state.mic.reason}
              </p>
            ) : null}
          </div>
        </Panel>

        <Panel title="输出设备" description="B 链从 VRChat 抓声音，您从监听设备听到合成音">
          <div className="space-y-6">
            <Field label="回环设备" hint="从 VRChat 进程树抓取声音，用来识别和翻译他人的语音" className="space-y-2.5">
              <DeviceSelect
                value={cfg.loop_dev}
                devices={loopDevices}
                onChange={(value) => setDevice("loop_dev", value)}
                placeholder="选择回环设备"
              />
              <LevelMeter
                label="VRChat 回环"
                db={levels.loop}
                history={levels.loopHistory}
                threshold={Number(cfg.loop_db ?? -24)}
                active={Boolean(cfg.in_on)}
              />
            </Field>
            <Field label="监听设备" hint="合成音和 B 链直通的声音会送到这个设备" className="space-y-2.5">
              <DeviceSelect
                value={cfg.mon_dev}
                devices={outputDevices}
                onChange={(value) => setDevice("mon_dev", value)}
                placeholder="选择耳机"
              />
              <LevelMeter
                label="监听输出"
                db={levels.tts}
                history={levels.ttsHistory}
                active={Boolean(cfg.mon_dev)}
              />
              <div className="flex items-start justify-between gap-3 rounded-lg border bg-muted/20 px-3 py-2.5">
                <div className="space-y-0.5">
                  <p className="text-sm font-medium">电脑声音</p>
                  <p className="text-xs leading-5 text-muted-foreground">
                    把系统里的其他声音也送进监听设备，方便确认耳机是否正常
                  </p>
                </div>
                <Switch
                  checked={Boolean(cfg.mon_sys ?? true)}
                  onCheckedChange={(checked) => void updateCfg({ mon_sys: Boolean(checked) })}
                  aria-label="监听电脑声音"
                />
              </div>
            </Field>
          </div>
        </Panel>
      </div>

    </div>
  );
}
