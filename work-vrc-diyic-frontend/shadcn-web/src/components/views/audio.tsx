"use client";

// 这个文件是声音设备页，负责麦克风、输出设备、VRChat 回环和试听自测。
import * as React from "react";
import {
  Cable,
  Ear,
  Headphones,
  Info,
  Play,
  RefreshCw,
  Volume2,
} from "lucide-react";
import { cn } from "cn";
import { useBackend } from "@/components/backend-provider";
import {
  Field,
  LevelMeter,
  PageHeader,
  Panel,
  StatusPill,
  ToggleRow,
} from "@/components/ui-bits";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { injectTest } from "@/lib/api";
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
  return (
    <Select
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

function useLevels() {
  const [levels, setLevels] = React.useState({ mic: -60, loop: -60 });

  React.useEffect(() => {
    let source: EventSource | null = null;
    let retry: ReturnType<typeof setTimeout> | null = null;
    let closed = false;

    const connect = () => {
      source = new EventSource("/api/backend/events");
      source.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as { k?: string; mic?: number; loop?: number };
          if (data.k === "level") {
            setLevels({
              mic: Number(data.mic ?? -60),
              loop: Number(data.loop ?? -60),
            });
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

export function AudioView() {
  const { state, devices, updateCfg, updateMic, run, busy, notify } = useBackend();
  const cfg = state?.cfg || {};
  const levels = useLevels();
  const [testText, setTestText] = React.useState("你好，这是一次声音测试。");

  const micDevices = devices.input?.length ? devices.input : devices.loop || [];
  const outputDevices = devices.output?.length ? devices.output : devices.input || [];
  const loopDevices = devices.loop?.length ? devices.loop : devices.output || [];

  const setDevice = (key: "mic_dev" | "out_dev" | "loop_dev" | "mon_dev", value: string) => {
    const numeric = Number(value);
    void updateCfg({ [key]: Number.isFinite(numeric) ? numeric : value });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="声音设备"
        title="先让声音进得来，再谈翻译得好不好"
        description="第一次使用时，按“麦克风 → 输出设备 → VRChat 回环”的顺序检查。选错设备是最常见的“没有声音”原因。"
        actions={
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
        }
      />

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="麦克风" description="您的声音从这里进入 A 链" action={
          <StatusPill tone={state?.mic?.live ? "success" : cfg.mic_on ? "warning" : "neutral"} pulse={Boolean(state?.mic?.live)}>
            {state?.mic?.live ? "有声音" : cfg.mic_on ? "等待声音" : "已关闭"}
          </StatusPill>
        }>
          <div className="space-y-5">
            <LevelMeter label="麦克风电平" db={levels.mic} threshold={Number(cfg.mic_db ?? -40)} active={Boolean(cfg.mic_on)} />
            <Field label="输入设备" hint="选您的真实麦克风">
              <DeviceSelect
                value={cfg.mic_dev}
                devices={micDevices}
                onChange={(value) => setDevice("mic_dev", value)}
                placeholder="选择麦克风"
              />
            </Field>
            <ToggleRow
              title="打开麦克风"
              description="与 CapsLock 等效；关闭后 A 链不会收音"
              checked={Boolean(cfg.mic_on)}
              onCheckedChange={(checked) => void updateMic(checked)}
              disabled={busy.mic}
            />
            {state?.mic?.reason ? (
              <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
                麦克风状态：{state.mic.reason}
              </p>
            ) : null}
            <div className="rounded-lg bg-muted/50 p-3 text-xs leading-5 text-muted-foreground">
              <Info className="mr-1.5 inline size-3.5" />
              如果电平一直是 <span className="tabular-nums">-60 dB</span>，先检查 Windows 隐私设置里是否允许应用使用麦克风。
            </div>
          </div>
        </Panel>

        <Panel title="输出与回环" description="A 链的日语要送进 VRChat，B 链要听到 VRChat 的声音">
          <div className="space-y-5">
            <Field label="播放设备" hint="通常是 CABLE Input">
              <DeviceSelect
                value={cfg.out_dev}
                devices={outputDevices}
                onChange={(value) => setDevice("out_dev", value)}
                placeholder="选择输出设备"
              />
            </Field>
            <Field label="VRChat 回环设备" hint="听 VRChat 正在播放的声音">
              <DeviceSelect
                value={cfg.loop_dev}
                devices={loopDevices}
                onChange={(value) => setDevice("loop_dev", value)}
                placeholder="选择回环设备"
              />
            </Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-xl border bg-muted/25 p-3">
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Headphones className="size-3.5" />
                  回环电平
                </div>
                <LevelMeter label="VRChat 声音" db={levels.loop} active={Boolean(cfg.in_on)} />
              </div>
              <div className="rounded-xl border bg-muted/25 p-3">
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Volume2 className="size-3.5" />
                  试听
                </div>
                <ToggleRow
                  title="自己也能听到"
                  description="把翻译后的声音也放给耳机"
                  checked={Boolean(cfg.mon_on)}
                  onCheckedChange={(checked) => void updateCfg({ mon_on: checked })}
                />
              </div>
            </div>
            <Field label="监听设备" hint="仅开启“自己也能听到”时生效">
              <DeviceSelect
                value={cfg.mon_dev}
                devices={outputDevices}
                onChange={(value) => setDevice("mon_dev", value)}
                placeholder="选择耳机"
              />
            </Field>
          </div>
        </Panel>
      </div>

      <Panel title="自测工具" description="不用进入 VRChat，也能确认声音链路是否通">
        <div className="grid gap-5 lg:grid-cols-[1.2fr_1fr]">
          <div className="space-y-3">
            <Field label="测试文本" hint="会用当前音色合成一句日语">
              <Input
                value={testText}
                onChange={(event) => setTestText(event.target.value)}
                placeholder="输入一句测试文本"
              />
            </Field>
            <div className="flex flex-wrap gap-2">
              <Button
                onClick={() =>
                  void run(
                    "inject",
                    () => injectTest(testText),
                    "测试音频已送到输出设备",
                  )
                }
                disabled={busy.inject}
              >
                <Play />
                试听并送到 VRChat
              </Button>
              <Button
                variant="outline"
                onClick={() => void updateCfg({ echo_guard: !cfg.echo_guard })}
              >
                <Ear />
                {cfg.echo_guard ? "关闭回声保护" : "打开回声保护"}
              </Button>
            </div>
          </div>
          <div className="rounded-xl border bg-muted/30 p-4 text-xs leading-6 text-muted-foreground">
            <div className="mb-2 flex items-center gap-2 font-medium text-foreground">
              <Cable className="size-4" />
              推荐接线方式
            </div>
            <p>1. 安装 VB-CABLE，把 CABLE Input 设为 VRChat 麦克风。</p>
            <p>2. 本页“播放设备”选 CABLE Input。</p>
            <p>3. 本页“VRChat 回环”选 VRChat 实际输出到的设备。</p>
            <p>4. 用上面的测试按钮确认 VRChat 里能听到日语。</p>
          </div>
        </div>
      </Panel>

      <Panel title="没有声音时先看这里">
        <div className="grid gap-3 sm:grid-cols-3">
          {[
            ["麦克风电平不动", "换一个输入设备，或检查 Windows 麦克风权限。"],
            ["VRChat 回环不动", "确认 VRChat 正在响；有些声卡要选“立体声混音”。"],
            ["测试有声但 VRChat 没声", "VRChat 的麦克风设备没有选 CABLE Output。"],
          ].map(([title, desc]) => (
            <div key={title} className="rounded-xl border p-3">
              <p className="text-sm font-medium">{title}</p>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">{desc}</p>
            </div>
          ))}
        </div>
      </Panel>
    </div>
  );
}
