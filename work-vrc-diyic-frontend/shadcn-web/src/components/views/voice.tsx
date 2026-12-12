"use client";

// 这个文件是定制人设页，负责选择音色、录制样本、复刻音色和设置翻译口吻。
import * as React from "react";
import {
  Check,
  Loader2,
  Mic2,
  Play,
  Plus,
  Sparkles,
  Trash2,
  Wand2,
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
import { Textarea } from "@/components/ui/textarea";
import {
  cloneVoice,
  deleteVoice,
  getVoiceClone,
  testTts,
  useVoice as applyVoice,
  voiceAction,
} from "@/lib/api";
import type { PersonaCard, Voice } from "@/lib/types";

const FALLBACK_VOICES: Voice[] = [
  { id: "qwen-audio-3.0-tts-plus-t3-52873432237b464a9cb3f9439c5a80b6", name: "t3 · 最像（默认）" },
  { id: "qwen-audio-3.0-tts-plus-t1-1428a6a4dbce42749749a4bce4536e0a", name: "t1 · 自然连贯" },
  { id: "qwen-audio-3.0-tts-plus-t2-1e83ca4b929847e7a930218c270f6afa", name: "t2 · 干净" },
  { id: "qwen-audio-3.0-tts-plus-t4-514d483a0bc148009f5105c107061e83", name: "t4 · 偏亮" },
];

const FALLBACK_CARDS: PersonaCard[] = [
  { id: "natural", name: "自然口语", desc: "朋友聊天，忠实不润色" },
  { id: "teto", name: "テト · 活泼", desc: "短句、语气跳，但一句不漏" },
  { id: "polite", name: "敬语 · 正式", desc: "对外人、正式场合" },
];

const TEST_LANGS = [
  { value: "ja", label: "日语" },
  { value: "zh", label: "中文" },
  { value: "en", label: "英语" },
  { value: "ko", label: "韩语" },
];

export function VoiceView({ embedded = false }: { embedded?: boolean }) {
  const { state, updateCfg, run, busy, notify } = useBackend();
  const cfg = state?.cfg || {};
  const voices = state?.voices?.length ? state.voices : FALLBACK_VOICES;
  const cards = state?.persona?.cards?.length ? state.persona.cards : FALLBACK_CARDS;
  const [cloneName, setCloneName] = React.useState("我的声音");
  const [cloneSecs, setCloneSecs] = React.useState("10");
  const [job, setJob] = React.useState<Awaited<ReturnType<typeof getVoiceClone>>["job"]>(undefined);
  const [testText, setTestText] = React.useState("これは音声のテストです。");
  const [testLang, setTestLang] = React.useState("ja");
  const [custom, setCustom] = React.useState(String(cfg.persona_custom || ""));

  React.useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 后端回填人设后同步到编辑框。
    setCustom(String(cfg.persona_custom || ""));
  }, [cfg.persona_custom]);

  React.useEffect(() => {
    let timer: ReturnType<typeof setInterval> | null = null;
    const load = async () => {
      try {
        const result = await getVoiceClone();
        setJob(result.job);
        if (result.job?.on) {
          if (!timer) timer = setInterval(() => void load(), 2200);
        } else if (timer) {
          clearInterval(timer);
          timer = null;
        }
      } catch {
        // 后端不在时保持当前状态，页面其他部分仍可使用。
      }
    };
    void load();
    return () => {
      if (timer) clearInterval(timer);
    };
  }, []);

  const currentVoice = voices.find((voice) => voice.id === cfg.voice);

  const engineStatus = (
    <StatusPill tone={cfg.tts_engine === "local" ? "warning" : "success"}>
      {cfg.tts_engine === "local" ? "本地合成" : "云端合成"}
    </StatusPill>
  );

  return (
    <div className="space-y-4">
      {embedded ? (
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-sm font-semibold">音色与人设</p>
            <p className="mt-1 max-w-2xl text-xs leading-5 text-muted-foreground">
              音色决定“像谁在说”，人设决定“用什么口吻说”，两者可以分别调整。
            </p>
          </div>
          {engineStatus}
        </div>
      ) : (
        <PageHeader
          eyebrow="定制人设"
          title="让翻出来的目标语，听起来像您自己"
          description="音色决定“像谁在说”，人设决定“用什么口吻说”。两者互不影响，可以分别调整。"
          actions={engineStatus}
        />
      )}

      <div className="grid gap-4 xl:grid-cols-[1.3fr_1fr]">
        <Panel title="选择音色" description="前四个是内置音色，后面的克隆音色会出现在同一列表">
          <div className="grid gap-2 sm:grid-cols-2">
            {voices.map((voice) => {
              const selected = voice.id === cfg.voice;
              return (
                <button
                  key={voice.id}
                  type="button"
                  onClick={() =>
                    void run(
                      "voice",
                      async () => {
                        await applyVoice(voice.id);
                        notify(`已切换到 ${voice.name || voice.label || "音色"}`, "success");
                      },
                    )
                  }
                  className={cn(
                    "flex items-start justify-between gap-3 rounded-xl border p-3 text-left transition-colors hover:bg-muted/50",
                    selected &&
                      "border-emerald-300 bg-emerald-50/60 dark:border-emerald-700 dark:bg-emerald-950/40",
                  )}
                >
                  <div>
                    <p className="text-sm font-medium">{voice.name || voice.label || voice.id}</p>
                    <p className="mt-1 text-[11px] text-muted-foreground">
                      {voice.clone ? "克隆音色" : "内置音色"}
                      {voice.lang ? ` · ${voice.lang}` : ""}
                    </p>
                  </div>
                  {selected ? (
                    <span className="flex size-5 items-center justify-center rounded-full bg-emerald-600 text-white">
                      <Check className="size-3" />
                    </span>
                  ) : null}
                </button>
              );
            })}
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-2 rounded-xl border bg-muted/30 p-3">
            <span className="text-xs text-muted-foreground">当前音色</span>
            <Badge variant="outline">{currentVoice?.name || cfg.voice || "未选择"}</Badge>
            <Button
              variant="outline"
              size="sm"
              onClick={() =>
                void run(
                  "preview",
                  async () => {
                    await testTts({ text: testText, lang: testLang, play: true, voice: String(cfg.voice || ""), speed: Number(cfg.speed || 1) });
                    notify("已发送试听", "success");
                  },
                )
              }
              disabled={busy.preview}
            >
              <Play />
              试听
            </Button>
          </div>
          <div className="mt-4 border-t pt-4">
            <Field label="快捷发声音色" hint="只影响“快捷发声”，不改实时说话音色">
              <Select
                value={String(cfg.quick_voice || "__follow__")}
                onValueChange={(value) =>
                  void updateCfg({ quick_voice: value === "__follow__" ? "" : String(value) })
                }
              >
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__follow__">跟随全局音色</SelectItem>
                  {voices.map((voice) => (
                    <SelectItem key={voice.id} value={voice.id}>
                      {voice.name || voice.label || voice.id}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
          </div>
        </Panel>

        <Panel
          title="克隆自己的声音"
          description="录一段干净人声，后端会生成一个新的音色"
          action={
            job?.on ? (
              <StatusPill tone="warning" pulse>
                生成中
              </StatusPill>
            ) : null
          }
        >
          <div className="space-y-4">
            <Field label="音色名称" hint="以后在列表里辨认">
              <Input value={cloneName} onChange={(event) => setCloneName(event.target.value)} placeholder="例如：我的声音" />
            </Field>
            <Field label="录制时长" hint="建议 8–15 秒">
              <Select value={cloneSecs} onValueChange={(value) => setCloneSecs(String(value))}>
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="6">6 秒 · 快速</SelectItem>
                  <SelectItem value="10">10 秒 · 推荐</SelectItem>
                  <SelectItem value="15">15 秒 · 更稳</SelectItem>
                </SelectContent>
              </Select>
            </Field>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="outline"
                onClick={() => void run("record", () => voiceAction("record", Number(cloneSecs)), "开始录音，请对着麦克风自然说话")}
                disabled={busy.record}
              >
                <Mic2 />
                录一段
              </Button>
              <Button
                variant="outline"
                onClick={() => void run("play-sample", () => voiceAction("play"), "正在播放样本")}
              >
                <Play />
                试听样本
              </Button>
              <Button
                onClick={() =>
                  void run(
                    "clone",
                    async () => {
                      const result = await cloneVoice(cloneName, Number(cloneSecs));
                      setJob((result as { job?: { on?: boolean } }).job);
                      notify("克隆任务已提交，生成期间可以继续使用其他页面", "success");
                    },
                  )
                }
                disabled={busy.clone || Boolean(job?.on)}
              >
                {job?.on ? <Loader2 className="animate-spin" /> : <Wand2 />}
                {job?.on ? "正在生成…" : "开始克隆"}
              </Button>
            </div>
            {job ? (
              <div className="rounded-lg border bg-muted/30 p-3 text-xs leading-5">
                <div className="flex items-center justify-between">
                  <span>阶段：{job.phase || "等待中"}</span>
                  <span className="text-muted-foreground">
                    {job.tries || 0} / {job.tries_max || 0}
                  </span>
                </div>
                {job.msg ? <p className="mt-1 text-muted-foreground">{job.msg}</p> : null}
                {job.err ? <p className="mt-1 text-red-600">{job.err}</p> : null}
              </div>
            ) : (
              <p className="text-xs leading-5 text-muted-foreground">
                需要先在“设置”里配置百炼套餐 Key。克隆会消耗一次训练额度，生成成功后可随时删除。
              </p>
            )}
            {voices.some((voice) => voice.clone) ? (
              <div className="space-y-2">
                <p className="text-xs font-medium text-muted-foreground">我的克隆音色</p>
                {voices
                  .filter((voice) => voice.clone)
                  .map((voice) => (
                    <div key={voice.id} className="flex items-center justify-between gap-2 rounded-lg border px-3 py-2">
                      <span className="truncate text-sm">{voice.name || voice.label || voice.id}</span>
                      <Button
                        variant="ghost"
                        size="xs"
                        className="text-red-600 hover:text-red-700 dark:text-red-400 dark:hover:text-red-300"
                        onClick={() =>
                          void run("delete-voice", async () => {
                            await deleteVoice(voice.id);
                            notify("已删除克隆音色", "success");
                          })
                        }
                      >
                        <Trash2 />
                        删除
                      </Button>
                    </div>
                  ))}
              </div>
            ) : null}
          </div>
        </Panel>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="翻译口吻" description="只改变语气，不改变内容；漏译比翻得平淡更严重">
          <div className="grid gap-2">
            {cards.map((card) => {
              const selected = card.id === cfg.card;
              return (
                <button
                  key={card.id}
                  type="button"
                  onClick={() => void updateCfg({ card: card.id })}
                  className={cn(
                    "rounded-xl border p-3 text-left transition-colors hover:bg-muted/40",
                    selected &&
                      "border-blue-300 bg-blue-50/60 dark:border-blue-700 dark:bg-blue-950/40",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium">{card.name}</span>
                    {selected ? <Check className="size-4 text-blue-600" /> : null}
                  </div>
                  {card.desc ? <p className="mt-1 text-xs text-muted-foreground">{card.desc}</p> : null}
                </button>
              );
            })}
          </div>
          <div className="mt-4 space-y-2">
            <Field label="自定义人设" hint="只影响 A 链口吻，最多 1200 字">
              <Textarea
                value={custom}
                onChange={(event) => setCustom(event.target.value)}
                placeholder="例如：说话像熟悉的朋友，简短、自然，不要过度解释。"
                className="min-h-24"
              />
            </Field>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void updateCfg({ persona_custom: custom })}
            >
              <Sparkles />
              保存人设
            </Button>
          </div>
        </Panel>

        <Panel title="合成与试听" description="先用一句目标语（默认日语）检查音色、语速和播放设备">
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="合成引擎" hint="云端首包更快">
                <Select
                  value={String(cfg.tts_engine || "cloud")}
                  onValueChange={(value) => void updateCfg({ tts_engine: value })}
                >
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="cloud">云端 · qwen-tts-plus</SelectItem>
                    <SelectItem value="local">本地 · Qwen3-TTS</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <Field label="语速" hint={`${Number(cfg.speed || 1).toFixed(2)} ×`}>
                <input
                  type="range"
                  min={0.6}
                  max={1.6}
                  step={0.05}
                  value={Number(cfg.speed || 1)}
                  onChange={(event) => void updateCfg({ speed: Number(event.target.value) })}
                  className="h-9 w-full accent-emerald-600"
                />
              </Field>
            </div>
            <Field label="试听文本">
              <Textarea
                value={testText}
                onChange={(event) => setTestText(event.target.value)}
                className="min-h-20"
              />
            </Field>
            <div className="flex flex-wrap items-center gap-2">
              <Select items={TEST_LANGS} value={testLang} onValueChange={(value) => setTestLang(String(value))}>
                <SelectTrigger className="w-28">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="ja">日语</SelectItem>
                  <SelectItem value="zh">中文</SelectItem>
                  <SelectItem value="en">英语</SelectItem>
                  <SelectItem value="ko">韩语</SelectItem>
                </SelectContent>
              </Select>
              <Button
                onClick={() =>
                  void run(
                    "test-tts",
                    async () => {
                      await testTts({ text: testText, lang: testLang, play: true, voice: String(cfg.voice || ""), speed: Number(cfg.speed || 1) });
                      notify("试听已发送，请留意耳机或输出设备", "success");
                    },
                  )
                }
                disabled={busy["test-tts"]}
              >
                <Play />
                试听
              </Button>
              <Button
                variant="outline"
                onClick={() =>
                  void run(
                    "local-tts",
                    async () => {
                      await testTts({ text: testText, lang: testLang, play: false, voice: "local" });
                      notify("本地合成任务已提交", "success");
                    },
                  )
                }
              >
                <Plus />
                只生成不播放
              </Button>
            </div>
            <ToggleRow
              title="预合成"
              description="在翻译定稿前先合成，缩短开口延迟"
              checked={Boolean(cfg.presynth)}
              onCheckedChange={(checked) => void updateCfg({ presynth: checked })}
            />
          </div>
        </Panel>
      </div>
    </div>
  );
}
