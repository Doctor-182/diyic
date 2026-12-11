import type { Metadata } from "next";
import "./globals.css";
import { ThemeProvider } from "@/components/theme-provider";
import { ThemeMediaBackdrop } from "@/components/theme-media-backdrop";
import { buildThemeInitScript } from "@/lib/themes";

export const metadata: Metadata = {
  title: {
    default: "VRC 同传 · 实时语音控制台",
    template: "%s · VRC 同传",
  },
  description:
    "在 VRChat 里把多语实时变成中文，也把您说的话变成目标语。本地优先，密钥不出本机。",
  other: {
    "darkreader-lock": "true",
  },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: buildThemeInitScript() }} />
      </head>
      <body className="antialiased">
        <ThemeProvider attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
          <ThemeMediaBackdrop />
          {children}
        </ThemeProvider>
      </body>
    </html>
  );
}
