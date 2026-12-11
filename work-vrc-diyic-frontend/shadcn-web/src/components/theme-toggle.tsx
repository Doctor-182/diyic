"use client";

// 这个文件提供明亮/黑暗模式切换按钮，首次挂载前渲染中性图标以避免服务端与客户端不一致
import * as React from "react";
import { Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";

import { cn } from "cn";
import { Button } from "@/components/ui/button";

const subscribe = () => () => {};

export function ThemeToggle({ className }: { className?: string }) {
  const { resolvedTheme, setTheme } = useTheme();
  const mounted = React.useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );

  const isDark = mounted && resolvedTheme === "dark";

  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      className={cn("h-9 min-w-28 justify-center gap-1.5", className)}
      aria-label={isDark ? "切换到明亮模式" : "切换到黑暗模式"}
      title={isDark ? "切换到明亮模式" : "切换到黑暗模式"}
      aria-pressed={isDark}
      onClick={() => setTheme(isDark ? "light" : "dark")}
    >
      {isDark ? (
        <Moon className="size-4 text-sky-400" />
      ) : (
        <Sun className="size-4 text-amber-500" />
      )}
      <span>{isDark ? "黑暗模式" : "明亮模式"}</span>
    </Button>
  );
}
