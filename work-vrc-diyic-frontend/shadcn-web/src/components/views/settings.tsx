"use client";

// 这个文件是设置页，负责语言、识别引擎和云端密钥。
import * as React from "react";
import {
  ArrowRight,
  AudioLines,
  KeyRound,
  RotateCcw,
  Save,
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
import { getEnv, saveEnv } from "@/lib/api";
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
  { value: "auto", label: "自动" },
  { value: "zh", label: "中文" },
  { value: "ja", label: "日语" },
  { value: "en", label: "英语" },
  { value: "ko", label: "韩语" },
];

// B/C 链的字幕目标支持中文、日语、英语、韩语；必须和 cfg.clamp_cfg 的白名单一致。
const SUB_LANGS = LANGS.filter((item) => item.value !== "auto");

// C 链只让用户选译文；识别固定 auto，由后端按行判断原文语种。
const TRANS_LANGS = SUB_LANGS;

const ASR_ENGINES = [
  { value: "cloud", label: "Cloud-DashScope" },
  { value: "local", label: "Local-SenseVoice-Model-Int8-Onnx" },
  { value: "qwen17", label: "Local-Qwen3-ASR-1.7B" },
  { value: "qwen06", label: "Local-Qwen3-ASR-0.6B" },
  { value: "fun", label: "Local-Fun-ASR-Nano" },
];

const OCR_ENGINES = [
  { value: "local", label: "Local-OCR" },
];

export function SettingsView() {
  const { state, updateCfg, run, busy, notify } = useBackend();
  const cfg = state?.cfg || {};
  const [tab, setTab] = React.useState<SettingsTab>("system");
  const [key, setKey] = React.useState("");
  const [host, setHost] = React.useState("");
  const [env, setEnv] = React.useState<Awaited<ReturnType<typeof getEnv>> | null>(null);
  const [showKey, setShowKey] = React.useState(false);
  const [keyTouched, setKeyTouched] = React.useState(false);

  const loadEnv = React.useCallback(async () => {
    try {
      const result = await getEnv();
      setEnv(result);
      setHost(result.host || "");
      setKey("");
      setKeyTouched(false);
    } catch {
      setEnv(null);
    }
  }, []);

  const updateEngine = async (
    chain: "A" | "B" | "C",
    key: "asr_engine_a" | "asr_engine_b" | "ocr_engine",
    value: string,
    items: { value: string; label: string }[],
  ) => {
    const ok = await updateCfg({ [key]: value });
    if (!ok) return;
    const label = items.find((item) => item.value === value)?.label || value;
    notify(`${chain} 链模型已更新：${label}`, "success");
  };

  React.useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 首屏读取一次当前密钥尾号和端点。
    void loadEnv();
  }, [loadEnv]);

  const saveKey = () =>
    void run(
      "env",
      async () => {
        const result = await saveEnv(keyTouched ? key.trim() : "", host);
        setEnv(result);
        setKey("");
        setKeyTouched(false);
        setShowKey(false);
        notify("云端配置已保存", "success");
      },
    );
  const maskedKey = env?.has_key ? `••••••••${env.tail || ""}` : "";
  const keyChanged = keyTouched && key.trim().length > 0;
  const hostChanged = host.trim() !== (env?.host || "");

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="配置中心"
        title="系统、声音、人设统一在这里配置"
        description="大部分设置会热更新；密钥只写入本机的 .env.local，不会上传到前端代码里。"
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
      <div className="grid items-start gap-4 xl:grid-cols-[1.4fr_1fr]">
        <Panel
          title="语言方向"
          description="精确您的语言偏好，降低识别错误"
          className="order-1 xl:col-start-1 xl:row-start-1"
        >
          <div className="flex flex-col gap-5">
            <div className="grid items-center gap-3 sm:grid-cols-[minmax(0,0.9fr)_minmax(0,1fr)_auto_minmax(0,1fr)]">
              <div className="text-sm font-medium">A 链 - 母语语音 → 多语语言（自己说话）</div>
              <Select
                items={LANGS}
                value={String(cfg.src_lang || "auto")}
                onValueChange={(value) => void updateCfg({ src_lang: value })}
              >
                <SelectTrigger aria-label="A 链 - 母语语音 → 多语语言（自己说话）" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {LANGS.map((item) => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
                </SelectContent>
              </Select>
              <ArrowRight className="hidden size-4 text-muted-foreground/50 sm:block" />
              <Select
                items={LANGS}
                value={String(cfg.dst_lang || "ja")}
                onValueChange={(value) => void updateCfg({ dst_lang: value })}
              >
                <SelectTrigger aria-label="A 链 - 多语语音 → 母语字幕（自己说话）" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {LANGS.filter((item) => item.value !== "auto").map((item) => (
                    <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="grid items-center gap-3 sm:grid-cols-[minmax(0,0.9fr)_minmax(0,1fr)_auto_minmax(0,1fr)]">
              <div className="text-sm font-medium">B 链 - 多语语音 → 母语字幕（他人说话）</div>
              <Select
                items={LANGS}
                value={String(cfg.in_lang || "auto")}
                onValueChange={(value) => void updateCfg({ in_lang: value })}
              >
                <SelectTrigger aria-label="B 链 - 多语语音 → 母语字幕（他人说话）" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {LANGS.map((item) => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
                </SelectContent>
              </Select>
              <ArrowRight className="hidden size-4 text-muted-foreground/50 sm:block" />
              <Select
                items={SUB_LANGS}
                value={String(cfg.sub_lang || "zh")}
                onValueChange={(value) => void updateCfg({ sub_lang: value })}
              >
                <SelectTrigger aria-label="B 链 - 多语语音 → 母语字幕（他人说话）" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {SUB_LANGS.map((item) => (
                    <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="grid items-center gap-3 sm:grid-cols-[minmax(0,0.9fr)_minmax(0,1fr)_auto_minmax(0,1fr)]">
              <div className="sm:col-span-3">
                <div className="text-sm font-medium">C 链 - 屏幕语言 → 识别翻译（屏幕内容）</div>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">文字识别较准，因此固定自动逐行判断</p>
              </div>
              <Select
                items={TRANS_LANGS}
                value={String(cfg.ocr_dst || "zh")}
                onValueChange={(value) => void updateCfg({ ocr_dst: value })}
              >
                <SelectTrigger aria-label="C 链 - 屏幕语言 → 识别翻译（屏幕内容）" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {TRANS_LANGS.map((item) => (
                    <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

          </div>
        </Panel>

        <Panel
          title="识别引擎"
          description="在这里切换不同链路的识别引擎"
          className="order-2 xl:col-start-2 xl:row-span-2 xl:row-start-1 xl:self-stretch"
          contentClassName="flex flex-1 flex-col"
        >
          <div className="flex flex-1 flex-col gap-4">
            <Field label="A 链引擎">
              <Select
                items={ASR_ENGINES}
                value={String(cfg.asr_engine_a || cfg.asr_engine || "cloud")}
                onValueChange={(value) => {
                  if (value) void updateEngine("A", "asr_engine_a", value, ASR_ENGINES);
                }}
              >
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {ASR_ENGINES.map((item) => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
                </SelectContent>
              </Select>
            </Field>
            <Field label="B 链引擎">
              <Select
                items={ASR_ENGINES}
                value={String(cfg.asr_engine_b || cfg.asr_engine || "cloud")}
                onValueChange={(value) => {
                  if (value) void updateEngine("B", "asr_engine_b", value, ASR_ENGINES);
                }}
              >
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {ASR_ENGINES.map((item) => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
                </SelectContent>
              </Select>
            </Field>
            <Field label="C 链引擎">
              <Select
                items={OCR_ENGINES}
                value={String(cfg.ocr_engine || "local")}
                onValueChange={(value) => {
                  if (value) void updateEngine("C", "ocr_engine", value, OCR_ENGINES);
                }}
              >
                <SelectTrigger className="w-full"><SelectValue className="truncate" /></SelectTrigger>
                <SelectContent>
                  {OCR_ENGINES.map((item) => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
                </SelectContent>
              </Select>
            </Field>

            <div className="mt-auto rounded-lg border border-dashed bg-muted/30 px-3 py-2.5 text-xs leading-5 text-muted-foreground">
              <p className="mb-1 font-medium text-foreground">引擎选择提示</p>
              <p>cloud 走百炼套餐，local 使用 .model 权重（需要您单独下载）。A、B、C 三条链分别保存，互不影响。</p>
            </div>
          </div>
        </Panel>

      <Panel
        title="云端密钥"
        description="百炼套餐 Key 用于云端识别和合成；不填也能用本地模型"
        className="order-3 xl:col-start-1 xl:row-start-2"
        action={
          <Badge variant="outline">
            <ShieldCheck />
            {env?.has_key ? "已配置" : "未配置"}
          </Badge>
        }
      >
        <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr]">
          <div className="space-y-4">
            <Field label="服务地址" hint="留空用默认">
              <Input
                value={host}
                onChange={(event) => setHost(event.target.value)}
                placeholder="https://dashscope.aliyuncs.com"
              />
            </Field>
            <Field
              label="接口密钥"
              hint={env?.has_key ? "点击输入框可填新密钥" : "保存到后端 .config/.env.local"}
            >
              <div className="flex gap-2">
                <div className="relative flex-1">
                  <KeyRound className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    type={keyTouched && !showKey ? "password" : "text"}
                    value={keyTouched ? key : maskedKey}
                    onChange={(event) => {
                      setKeyTouched(true);
                      setKey(event.target.value);
                    }}
                    onFocus={() => {
                      if (!keyTouched) {
                        setKeyTouched(true);
                        setKey("");
                      }
                    }}
                    onBlur={() => {
                      if (!key.trim()) {
                        setKeyTouched(false);
                        setKey("");
                      }
                    }}
                    placeholder={env?.has_key ? "输入新密钥可覆盖" : "sk-..."}
                    className="pl-8 font-mono"
                    autoComplete="off"
                  />
                </div>
                <Button variant="outline" size="sm" onClick={() => setShowKey((value) => !value)}>
                  {showKey ? "隐藏" : "显示"}
                </Button>
              </div>
            </Field>
            <div className="flex flex-wrap gap-2">
              <Button onClick={saveKey} disabled={busy.env || (!keyChanged && !hostChanged)}>
                <Save />
                保存配置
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
            <p>服务地址和密钥读取自后端 .config/.env.local；密钥只显示尾部掩码，前端不会保存完整值。</p>
            <p className="mt-2">没有 Key 时，语音识别和合成会退到本地模型；音色克隆不可用。</p>
            <p className="mt-2">如果提示 401/403，先检查套餐是否到期、Key 是否复制完整。</p>
          </div>
        </div>
      </Panel>
      </div>

      <div className="grid gap-4">
        <Panel title="高级行为">
          <div className="space-y-3">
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
      </div>
        </>
      ) : tab === "audio" ? (
        <AudioView embedded />
      ) : (
        <VoiceView embedded />
      )}
    </div>
  );
}
