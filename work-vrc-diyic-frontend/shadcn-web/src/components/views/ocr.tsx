"use client";

/* eslint-disable @next/next/no-img-element -- 区域预览来自本地后端的动态截图，不能用 Next 图片优化器。 */
// 这个文件是屏幕识别页，负责框选区域、抓一帧、查看 OCR 结果和设置轮询方式。
import * as React from "react";
import {
  Crosshair,
  Image as ImageIcon,
  Languages,
  RefreshCw,
  ScanLine,
} from "lucide-react";
import { useBackend } from "@/components/backend-provider";
import {
  EmptyState,
  Field,
  PageHeader,
  Panel,
  StatusPill,
  ToggleRow,
} from "@/components/ui-bits";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { getOcrCrop, ocrRegion, pickRegion } from "@/lib/api";

const LANGS = [
  { value: "auto", label: "自动判断" },
  { value: "ja", label: "日语" },
  { value: "en", label: "英语" },
  { value: "zh", label: "中文" },
  { value: "ko", label: "韩语" },
  { value: "ru", label: "俄语" },
];

export function OcrView() {
  const { state, updateCfg, run, busy, notify } = useBackend();
  const cfg = state?.cfg || {};
  const region = (cfg.ocr_region as number[] | undefined) || [0, 0, 0, 0];
  const [preview, setPreview] = React.useState<string | null>(null);

  const refreshPreview = React.useCallback(async () => {
    try {
      const blob = await getOcrCrop();
      const url = URL.createObjectURL(blob);
      setPreview((old) => {
        if (old) URL.revokeObjectURL(old);
        return url;
      });
    } catch {
      setPreview(null);
    }
  }, []);

  React.useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 首屏需要立即拉一次区域预览。
    void refreshPreview();
    return () => {
      setPreview((old) => {
        if (old) URL.revokeObjectURL(old);
        return null;
      });
    };
  }, [refreshPreview]);

  const setRegionAt = (index: number, value: number) => {
    const next = [...region];
    next[index] = value;
    void updateCfg({ ocr_region: next });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="屏幕识别"
        title="只读您框选的那一块，不偷看整个桌面"
        description="C 链适合读告示牌、聊天框和游戏 UI。默认按需抓一帧，不会持续占用 CPU。"
        actions={
          <Button
            variant="outline"
            onClick={() =>
              void run(
                "pick",
                async () => {
                  await pickRegion();
                  await refreshPreview();
                  notify("区域已更新，正在刷新预览", "success");
                },
              )
            }
            disabled={busy.pick}
          >
            <Crosshair />
            重新框选
          </Button>
        }
      />

      <div className="grid gap-4 xl:grid-cols-[1.4fr_1fr]">
        <Panel
          title="当前区域"
          description="框选范围会保存，下次启动继续使用"
          action={
            <StatusPill tone={state?.ocr?.ok ? "success" : "neutral"}>
              {state?.ocr?.ok ? "最近一次识别成功" : "尚未识别"}
            </StatusPill>
          }
        >
          <div className="relative overflow-hidden rounded-xl border bg-muted/40">
            {preview ? (
              // 这是后端返回的本地截图，使用原生 img 避免 Next 图片优化器访问内网地址。
              <img src={preview} alt="当前框选区域预览" className="max-h-[360px] w-full object-contain" />
            ) : (
              <div className="flex min-h-56 flex-col items-center justify-center gap-2 p-6 text-center">
                <ImageIcon className="size-8 text-muted-foreground/60" />
                <p className="text-sm font-medium">还没有区域预览</p>
                <p className="text-xs text-muted-foreground">点“重新框选”在屏幕上拖一个矩形。</p>
              </div>
            )}
          </div>
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {(["X", "Y", "宽", "高"] as const).map((label, index) => (
              <Field key={label} label={label}>
                <input
                  type="number"
                  value={Number(region[index] || 0)}
                  onChange={(event) => setRegionAt(index, Number(event.target.value))}
                  className="h-9 w-full rounded-lg border bg-background px-2.5 text-sm tabular-nums"
                />
              </Field>
            ))}
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button
              onClick={() =>
                void run(
                  "once",
                  async () => {
                    await ocrRegion([...region]);
                    await refreshPreview();
                    notify("已抓取并识别一帧", "success");
                  },
                )
              }
              disabled={busy.once}
            >
              <ScanLine />
              识别一帧
            </Button>
            <Button variant="outline" onClick={() => void refreshPreview()}>
              <RefreshCw />
              刷新预览
            </Button>
          </div>
        </Panel>

        <div className="grid gap-4">
          <Panel title="识别设置">
            <div className="space-y-4">
              <ToggleRow
                title="启用 C 链"
                description="开启后才会把识别结果翻译并显示"
                checked={Boolean(cfg.ocr_on)}
                onCheckedChange={(checked) => void updateCfg({ ocr_on: checked })}
              />
              <Field label="工作方式">
                <Select
                  value={String(cfg.ocr_mode || "hotkey")}
                  onValueChange={(value) => void updateCfg({ ocr_mode: value })}
                >
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="hotkey">按需抓帧（按 F6）</SelectItem>
                    <SelectItem value="poll">持续轮询（较耗 CPU）</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <Field label="屏幕语言" hint="自动会逐行判断">
                <Select
                  value={String(cfg.ocr_src || "auto")}
                  onValueChange={(value) => void updateCfg({ ocr_src: value })}
                >
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {LANGS.map((lang) => (
                      <SelectItem key={lang.value} value={lang.value}>
                        {lang.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Field>
              <Field label="轮询间隔" hint={`${Number(cfg.ocr_poll ?? 0.35).toFixed(2)} 秒`}>
                <input
                  type="range"
                  min={0.15}
                  max={2}
                  step={0.05}
                  value={Number(cfg.ocr_poll ?? 0.35)}
                  onChange={(event) => void updateCfg({ ocr_poll: Number(event.target.value) })}
                  className="h-9 w-full accent-emerald-600"
                  disabled={cfg.ocr_mode !== "poll"}
                />
              </Field>
              <ToggleRow
                title="允许视觉抄字"
                description="本地词表认不出时，调用多模态模型补一次"
                checked={Boolean(cfg.ocr_vl)}
                onCheckedChange={(checked) => void updateCfg({ ocr_vl: checked })}
              />
            </div>
          </Panel>
          <Panel title="最近一次结果">
            {state?.ocr?.items?.length ? (
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs text-muted-foreground">
                  <Badge variant="outline">{state.ocr.items.length} 行</Badge>
                  <span>{state.ocr.last_ms ? `${Math.round(state.ocr.last_ms)} ms` : ""}</span>
                </div>
                {state.ocr.items.map((item, index) => (
                  <div key={`${item.src}-${index}`} className="rounded-lg border bg-muted/20 p-2.5">
                    <p className="text-xs text-muted-foreground">{item.src}</p>
                    <p className="mt-1 text-sm">{item.dst}</p>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState
                title="还没有识别结果"
                description="把框选区域对准告示牌或聊天框，再点“识别一帧”。"
                icon={<Languages className="size-5" />}
              />
            )}
          </Panel>
        </div>
      </div>

      <Panel title="使用提示">
        <div className="grid gap-3 sm:grid-cols-3 text-xs leading-5 text-muted-foreground">
          <p className="rounded-lg border p-3">框选时只框文字区域，减少背景干扰。</p>
          <p className="rounded-lg border p-3">持续轮询适合固定 UI；看告示牌用按需抓帧。</p>
          <p className="rounded-lg border p-3">识别结果会走与语音相同的翻译模型，速度受网络影响。</p>
        </div>
      </Panel>
    </div>
  );
}
