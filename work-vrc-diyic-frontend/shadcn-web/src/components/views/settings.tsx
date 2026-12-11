"use client";

// 这个文件是设置页，负责语言、识别引擎、云端密钥、运行参数和后端进程控制。
import * as React from "react";
import {
  AudioLines,
  BookOpen,
  CheckCircle2,
  ExternalLink,
  KeyRound,
  Power,
  RotateCcw,
  Save,
  Server,
  Settings2,
  ShieldCheck,
  UserRound,
} from "lucide-react";
import { cn } from "cn";
import { useBackend } from "@/components/backend-provider";
import {
  Field,
  PageHeader,
  Panel,
  StatusPill,
  ToggleRow,
} from "@/components/ui-bits";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { getEnv, openApiDoc, quitBackend, saveEnv } from "@/lib/api";
import { AudioView } from "@/components/views/audio";
import { VoiceView } from "@/components/views/voice";

type SettingsTab = "system" | "audio" | "voice";

const SETTINGS_TABS: Array<{
  value: SettingsTab;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { value: "system", label: "系统设置", icon: Settings2 },
  { value: "audio", label: "声音设置", icon: AudioLines },
  { value: "voice", label: "人设设置", icon: UserRound },
];

const LANGS = [
  { value: "auto", label: "自动判断" },
  { value: "zh", label: "中文" },
  { value: "ja", label: "日语" },
  { value: "en", label: "英语" },
  { value: "ko", label: "韩语" },
];

const ASR_ENGINES = [
  { value: "hybrid", label: "混合 · 本地 + 云端校正" },
  { value: "cloud", label: "云端 · 阿里百炼" },
  { value: "local", label: "本地 · SenseVoice" },
  { value: "qwen17", label: "本地 · Qwen3-ASR 1.7B" },
  { value: "qwen06", label: "本地 · Qwen3-ASR 0.6B" },
  { value: "fun", label: "本地 · Fun-ASR Nano" },
];

export function SettingsView({ onNavigate }: { onNavigate?: (view: string) => void }) {
  const { state, updateCfg, run, busy, notify, connected, refresh } = useBackend();
  const cfg = state?.cfg || {};
  const [tab, setTab] = React.useState<SettingsTab>("system");
  const [key, setKey] = React.useState("");
  const [host, setHost] = React.useState("");
  const [env, setEnv] = React.useState<Awaited<ReturnType<typeof getEnv>> | null>(null);
  const [showKey, setShowKey] = React.useState(false);

  const loadEnv = React.useCallback(async () => {
    try {
      const result = await getEnv();
      setEnv(result);
      setHost(result.host || "");
    } catch {
      setEnv(null);
    }
  }, []);

  React.useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 首屏读取一次当前密钥尾号和端点。
    void loadEnv();
  }, [loadEnv]);

  const saveKey = () =>
    void run(
      "env",
      async () => {
        const result = await saveEnv(key, host);
        setEnv(result);
        setKey("");
        notify("云端配置已保存", "success");
      },
    );

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="配置中心"
        title="系统、声音、人设统一在这里配置"
        description="大部分设置会热更新；密钥只写入本机的 .env.local，不会上传到前端代码里。"
        actions={
          <StatusPill tone={connected ? "success" : "danger"} pulse={!connected}>
            {connected ? "后端已连接" : "后端未连接"}
          </StatusPill>
        }
      />

      <div
        role="tablist"
        aria-label="配置中心分类"
        className="flex w-full flex-wrap gap-1 rounded-xl border bg-muted/30 p-1.5 sm:w-fit"
      >
        {SETTINGS_TABS.map((item) => {
          const Icon = item.icon;
          const selected = tab === item.value;
          return (
            <button
              key={item.value}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => setTab(item.value)}
              className={cn(
                "inline-flex h-9 flex-1 items-center justify-center gap-2 rounded-lg px-4 text-sm font-medium transition-colors sm:flex-none",
                selected
                  ? "bg-background text-foreground shadow-sm"
                  : "text-muted-foreground hover:bg-background/60 hover:text-foreground",
              )}
            >
              <Icon className="size-4" />
              {item.label}
            </button>
          );
        })}
      </div>

      {tab === "system" ? (
        <>
      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="语言方向" description="A 链是您说，B 链是别人说，C 链是屏幕">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="A 链识别语言" hint="您说的语言">
              <Select
                value={String(cfg.src_lang || "auto")}
                onValueChange={(value) => void updateCfg({ src_lang: value })}
              >
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {LANGS.map((item) => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
                </SelectContent>
              </Select>
            </Field>
            <Field label="A 链翻译成" hint="您要说的语言">
              <Select
                value={String(cfg.dst_lang || "ja")}
                onValueChange={(value) => void updateCfg({ dst_lang: value })}
              >
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {LANGS.filter((item) => item.value !== "auto").map((item) => (
                    <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label="B 链识别语言" hint="对方说的语言">
              <Select
                value={String(cfg.in_lang || "auto")}
                onValueChange={(value) => void updateCfg({ in_lang: value })}
              >
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {LANGS.map((item) => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
                </SelectContent>
              </Select>
            </Field>
            <Field label="B/C 链译文" hint="字幕显示语言">
              <Select
                value={String(cfg.sub_lang || "zh")}
                onValueChange={(value) => void updateCfg({ sub_lang: value })}
              >
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {LANGS.filter((item) => item.value !== "auto").map((item) => (
                    <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
          </div>
          <div className="mt-4 rounded-lg bg-muted/40 p-3 text-xs leading-5 text-muted-foreground">
            自动判断适合混合语言；固定语言可以避免短句被识别成错误语种。
          </div>
        </Panel>

        <Panel title="识别引擎" description="A 链优先低延迟，B 链优先准确率">
          <div className="space-y-4">
            <Field label="A 链引擎">
              <Select
                value={String(cfg.asr_engine_a || cfg.asr_engine || "hybrid")}
                onValueChange={(value) => void updateCfg({ asr_engine_a: value })}
              >
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {ASR_ENGINES.map((item) => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
                </SelectContent>
              </Select>
            </Field>
            <Field label="B 链引擎">
              <Select
                value={String(cfg.asr_engine_b || cfg.asr_engine || "hybrid")}
                onValueChange={(value) => void updateCfg({ asr_engine_b: value })}
              >
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {ASR_ENGINES.map((item) => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
                </SelectContent>
              </Select>
            </Field>
            <ToggleRow
              title="定稿精修"
              description="后台用更准的模型重跑，不增加首字延迟"
              checked={Boolean(cfg.refine)}
              onCheckedChange={(checked) => void updateCfg({ refine: checked })}
            />
            <ToggleRow
              title="边说边出字"
              description="不等整句结束，先显示部分结果"
              checked={Boolean(cfg.live)}
              onCheckedChange={(checked) => void updateCfg({ live: checked })}
            />
            <ToggleRow
              title="回声保护"
              description="避免把自己的目标语重新识别一遍"
              checked={Boolean(cfg.echo_guard)}
              onCheckedChange={(checked) => void updateCfg({ echo_guard: checked })}
            />
          </div>
        </Panel>
      </div>

      <Panel
        title="云端密钥"
        description="百炼套餐 Key 用于云端识别和合成；不填也能用本地模型"
        action={
          <Badge variant="outline">
            <ShieldCheck />
            {env?.has_key ? "已配置" : "未配置"}
          </Badge>
        }
      >
        <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr]">
          <div className="space-y-4">
            <Field label="百炼 API Key" hint={env?.has_key ? `当前：…${env.tail || ""}` : "只在本地保存"}>
              <div className="flex gap-2">
                <div className="relative flex-1">
                  <KeyRound className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    type={showKey ? "text" : "password"}
                    value={key}
                    onChange={(event) => setKey(event.target.value)}
                    placeholder={env?.has_key ? "输入新 Key 可覆盖，留空不修改" : "sk-..."}
                    className="pl-8 font-mono"
                    autoComplete="off"
                  />
                </div>
                <Button variant="outline" size="sm" onClick={() => setShowKey((value) => !value)}>
                  {showKey ? "隐藏" : "显示"}
                </Button>
              </div>
            </Field>
            <Field label="接口地址" hint="留空用默认">
              <Input value={host} onChange={(event) => setHost(event.target.value)} placeholder="https://dashscope.aliyuncs.com" />
            </Field>
            <div className="flex flex-wrap gap-2">
              <Button onClick={saveKey} disabled={busy.env || (!key && !host)}>
                <Save />
                保存密钥
              </Button>
              <Button variant="outline" onClick={() => void loadEnv()}>
                <RotateCcw />
                重新读取
              </Button>
            </div>
            {env?.err ? <p className="text-xs text-red-600">{env.err}</p> : null}
          </div>
          <div className="rounded-xl border bg-muted/30 p-4 text-xs leading-6 text-muted-foreground">
            <p className="mb-2 flex items-center gap-2 font-medium text-foreground">
              <KeyRound className="size-4" />
              关于密钥
            </p>
            <p>密钥写入后端本机的 .env.local，前端只传一次，不会保存在浏览器里。</p>
            <p className="mt-2">没有 Key 时，语音识别和合成会退到本地模型；音色克隆不可用。</p>
            <p className="mt-2">如果提示 401/403，先检查套餐是否到期、Key 是否复制完整。</p>
          </div>
        </div>
      </Panel>

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="高级行为">
          <div className="space-y-3">
            <ToggleRow
              title="VRChat 声音直通"
              description="对方的声音原样放回耳机，避免改线后听不见"
              checked={Boolean(cfg.pass_on)}
              onCheckedChange={(checked) => void updateCfg({ pass_on: checked })}
            />
            <ToggleRow
              title="自动噪声门限"
              description="根据环境噪声自动调整麦克风门限"
              checked={Boolean(cfg.auto_noise)}
              onCheckedChange={(checked) => void updateCfg({ auto_noise: checked })}
            />
            <ToggleRow
              title="能量谷切句"
              description="长句到上限时在停顿处切，不硬切"
              checked={Boolean(cfg.valley_cut)}
              onCheckedChange={(checked) => void updateCfg({ valley_cut: checked })}
            />
            <ToggleRow
              title="直通麦克风"
              description="对方同时听到您的原声和翻译"
              checked={Boolean(cfg.passthru)}
              onCheckedChange={(checked) => void updateCfg({ passthru: checked })}
            />
          </div>
        </Panel>
        <Panel title="运行信息" description="排查问题时先看这里">
          <div className="space-y-3 text-sm">
            <div className="flex items-center justify-between rounded-lg border px-3 py-2">
              <span className="text-muted-foreground">后端地址</span>
              <span className="font-mono text-xs">127.0.0.1:8899</span>
            </div>
            <div className="flex items-center justify-between rounded-lg border px-3 py-2">
              <span className="text-muted-foreground">版本</span>
              <span className="font-mono text-xs">{state?.ver || "—"}</span>
            </div>
            <div className="flex items-center justify-between rounded-lg border px-3 py-2">
              <span className="text-muted-foreground">已运行</span>
              <span className="tabular-nums">{state?.uptime_s ? `${Math.floor(state.uptime_s / 60)} 分钟` : "—"}</span>
            </div>
            <div className="flex flex-wrap gap-2 pt-1">
              <Button variant="outline" size="sm" onClick={() => void refresh()}>
                <CheckCircle2 />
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
              {onNavigate ? (
                <Button variant="ghost" size="sm" onClick={() => onNavigate("api")}>
                  <Server />
                  前往接口调试
                </Button>
              ) : null}
            </div>
          </div>
        </Panel>
      </div>

      <Panel title="危险操作" description="会真的停止后端；关闭后网页将无法读取状态" className="border-red-200">
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
          <div>
            <p className="text-sm font-medium">停止同传后端</p>
            <p className="mt-1 text-xs text-muted-foreground">
              VRChat 会立刻听不到翻译。需要重新运行启动脚本才能恢复。
            </p>
          </div>
          <Button
            variant="destructive"
            onClick={() => {
              if (!window.confirm("确定要停止后端吗？VRChat 会立刻失去翻译。")) return;
              void run("quit", async () => {
                await quitBackend();
                notify("后端已停止", "info");
              });
            }}
            disabled={busy.quit || !connected}
          >
            <Power />
            停止后端
          </Button>
        </div>
      </Panel>
        </>
      ) : tab === "audio" ? (
        <AudioView embedded />
      ) : (
        <VoiceView embedded />
      )}
    </div>
  );
}
