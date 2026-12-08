"use client";

// 这个文件是“更换主题”页，提供 shadcn/ui 官方基础色的可视化预览与切换。
import * as React from "react";
import { Check, Moon, Palette, Sun } from "lucide-react";
import { cn } from "cn";
import { useTheme } from "next-themes";
import { useUiTheme } from "@/components/ui-theme";
import { PageHeader, Panel } from "@/components/ui-bits";
import { Badge } from "@/components/ui/badge";
import { THEMES } from "@/lib/themes";

export function ThemeView() {
  const { theme, setTheme } = useUiTheme();
  const { resolvedTheme } = useTheme();
  // resolvedTheme 在服务端和首次客户端渲染时都是 undefined，先按明亮模式渲染，
  // 挂载后再由 next-themes 切到实际的 dark/light，避免服务端和客户端结构不一致。
  const isDark = resolvedTheme === "dark";

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="系统设置"
        title="换一套您看着舒服的界面"
        description="这里切换的是 shadcn/ui 的官方基础色。明暗模式仍由右上角的太阳/月亮按钮控制，两套选择会分别记住。"
        actions={
          <Badge variant="outline" className="gap-1.5 font-normal">
            <Palette className="size-3.5" />
            {THEMES.find((item) => item.id === theme)?.label || "中性灰"}
          </Badge>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {THEMES.map((item) => {
          const active = item.id === theme;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTheme(item.id)}
              aria-pressed={active}
              className={cn(
                "group overflow-hidden rounded-xl border bg-card text-left transition-all hover:-translate-y-0.5 hover:shadow-md",
                active ? "border-primary ring-2 ring-primary/15" : "border-border",
              )}
            >
              {/* 每张预览卡自己就是一个主题作用域：data-theme 换掉十一级灰阶，
                  dark 类再按当前明暗模式换掉背景、卡片、侧栏等语义色。 */}
              <div
                data-theme={item.id}
                className={cn("theme-preview relative h-36 overflow-hidden border-b bg-background p-4", isDark && "dark")}
              >
                <div className="flex h-full overflow-hidden rounded-lg border border-border bg-card shadow-sm">
                  <div className="flex w-12 flex-col gap-2 border-r border-border bg-sidebar p-2">
                    <span className="size-4 rounded bg-primary" />
                    <span className="h-1.5 w-full rounded bg-muted-foreground/35" />
                    <span className="h-1.5 w-3/4 rounded bg-muted-foreground/25" />
                  </div>
                  <div className="flex flex-1 flex-col gap-2 p-3">
                    <span className="h-2 w-2/3 rounded bg-foreground/70" />
                    <div className="grid grid-cols-2 gap-2">
                      <span className="h-8 rounded bg-muted" />
                      <span className="h-8 rounded bg-muted" />
                    </div>
                    <span className="mt-auto h-1.5 w-1/2 rounded bg-muted-foreground/25" />
                  </div>
                </div>
                {active ? (
                  <span className="absolute top-2 right-2 flex size-6 items-center justify-center rounded-full bg-primary text-primary-foreground shadow">
                    <Check className="size-3.5" />
                  </span>
                ) : null}
              </div>
              <div className="space-y-1.5 p-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{item.label}</span>
                  <span className="font-mono text-[10px] tracking-wide text-muted-foreground uppercase">{item.name}</span>
                </div>
                <p className="text-xs leading-5 text-muted-foreground">{item.description}</p>
              </div>
            </button>
          );
        })}
      </div>

      <Panel title="明暗模式" description="基础色和明暗模式互不影响，可以自由组合">
        <div className="flex flex-wrap items-center gap-4 text-sm text-muted-foreground">
          <span className="flex items-center gap-2">
            <Sun className="size-4" />
            明亮模式
          </span>
          <span className="text-border">/</span>
          <span className="flex items-center gap-2">
            <Moon className="size-4" />
            黑暗模式
          </span>
          <span>右上角按钮切换，选择保存在本机浏览器</span>
        </div>
      </Panel>

      <p className="text-xs leading-5 text-muted-foreground">
        主题只影响新版控制台；旧版 8899 页面保持原样。刷新页面不会丢失选择，换浏览器或清除站点数据后会回到 Neutral。
      </p>
    </div>
  );
}
