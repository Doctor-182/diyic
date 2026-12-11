"use client";

// 这个文件放“原来在悬浮球/说话人小窗里，现在回到网页内”的快捷操作面板。
import * as React from "react";
import { Mic, MicOff, RotateCcw, Send, Trash2, UserRound } from "lucide-react";
import { useBackend } from "@/components/backend-provider";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { EmptyState, Field, Panel } from "@/components/ui-bits";
import { speakerAction, textSend } from "@/lib/api";

export function QuickSendPanel() {
  const { state, run, notify, updateMic } = useBackend();
  const [text, setText] = React.useState("");
  const [tts, setTts] = React.useState(true);
  const [chatbox, setChatbox] = React.useState(true);
  const micOn = Boolean(state?.cfg.mic_on);

  const send = () =>
    run(
      "text-send",
      async () => {
        const value = text.trim();
        if (!value) throw new Error("先输入一句话");
        const result = await textSend({ text: value, tts, chatbox });
        notify(
          result.ok
            ? `已发送：${result.dst || result.src || value}`
            : result.err || "发送失败",
          result.ok ? "success" : "error",
        );
        if (result.ok) setText("");
        return result;
      },
    );

  return (
    <Panel
      title="快捷说一句"
      description="不用开麦，直接输入文本；可同时合成目标语语音、发 VRChat 聊天框"
      action={
        <Button
          type="button"
          variant={micOn ? "secondary" : "outline"}
          size="sm"
          onClick={() => void updateMic(!micOn)}
        >
          {micOn ? <Mic /> : <MicOff />}
          {micOn ? "闭麦" : "开麦"}
        </Button>
      }
    >
      <div className="space-y-3">
        <Field label="文本" hint="最多 400 字">
          <div className="flex gap-2">
            <Input
              value={text}
              onChange={(event) => setText(event.target.value)}
              placeholder="例如：今天辛苦了，早点休息"
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  void send();
                }
              }}
            />
            <Button type="button" onClick={() => void send()} disabled={!text.trim()}>
              <Send />
              发送
            </Button>
          </div>
        </Field>
        <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
          <label className="flex items-center gap-2">
            <Switch checked={tts} onCheckedChange={setTts} />
            合成语音
          </label>
          <label className="flex items-center gap-2">
            <Switch checked={chatbox} onCheckedChange={setChatbox} />
            发到聊天框
          </label>
        </div>
      </div>
    </Panel>
  );
}

export function SpeakerPanel() {
  const { state, run, notify } = useBackend();
  const names = state?.spk?.names || {};
  const entries = Object.entries(names);
  const [draft, setDraft] = React.useState<Record<string, string>>({});

  const rename = (id: string) =>
    run(
      `spk-name-${id}`,
      async () => {
        const name = (draft[id] ?? names[id] ?? "").trim();
        const result = await speakerAction("name", id, name);
        if (result.ok) notify(`已命名为 ${name || id}`, "success");
        else notify(result.err || "改名失败", "error");
        return result;
      },
    );

  const forget = (id: string) =>
    run(
      `spk-forget-${id}`,
      async () => {
        const result = await speakerAction("forget", id);
        if (result.ok) notify(`已忘记 ${names[id] || id}`, "info");
        else notify(result.err || "操作失败", "error");
        return result;
      },
    );

  const reset = () =>
    run("spk-reset", async () => {
      const result = await speakerAction("reset");
      if (result.ok) notify("说话人名单已重置", "success");
      else notify(result.err || "重置失败", "error");
      return result;
    });

  return (
    <Panel
      title="说话人"
      description={`当前识别到 ${state?.spk?.count ?? entries.length} 人，可在这里起名`}
      action={
        entries.length ? (
          <Button type="button" variant="ghost" size="sm" onClick={() => void reset()}>
            <RotateCcw />
            重置
          </Button>
        ) : null
      }
    >
      {entries.length ? (
        <div className="space-y-2">
          {entries.map(([id, name]) => (
            <div key={id} className="flex items-center gap-2">
              <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-medium">
                <UserRound className="size-4" />
              </span>
              <Input
                value={draft[id] ?? name ?? ""}
                onChange={(event) =>
                  setDraft((current) => ({ ...current, [id]: event.target.value }))
                }
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.nativeEvent.isComposing) {
                    event.preventDefault();
                    void rename(id);
                  }
                }}
                className="h-8"
                aria-label={`说话人 ${id} 的名字`}
              />
              <Button type="button" variant="outline" size="sm" onClick={() => void rename(id)}>
                保存
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label={`忘记 ${name || id}`}
                onClick={() => void forget(id)}
              >
                <Trash2 />
              </Button>
            </div>
          ))}
        </div>
      ) : (
        <EmptyState
          title="还没有分出来的说话人"
          description="B 链接收到语音后会自动建号；之后可以在这里起名"
          icon={<UserRound className="size-5" />}
        />
      )}
    </Panel>
  );
}
