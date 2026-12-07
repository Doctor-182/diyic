"use client";

// 这个文件把 next-themes 的上下文接到 shadcn/ui 的 .dark 类主题上，让服务端布局也能安全渲染
import * as React from "react";
import { ThemeProvider as NextThemesProvider } from "next-themes";

export function ThemeProvider({
  children,
  ...props
}: React.ComponentProps<typeof NextThemesProvider>) {
  return <NextThemesProvider {...props}>{children}</NextThemesProvider>;
}
