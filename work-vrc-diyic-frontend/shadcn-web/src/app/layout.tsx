import type { Metadata } from "next";
import "./globals.css";
import { ThemeProvider } from "@/components/theme-provider";
import { buildThemeInitScript } from "@/lib/themes";

export const metadata: Metadata = {
  title: {
    default: "VRC 同传 · 实时语音控制台",
    template: "%s · VRC 同传",
  },
  description:
    "在 VRChat 里实时听懂对方、说出对方能听懂的日语。本地优先，密钥不出本机。",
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
          {children}
        </ThemeProvider>
      </body>
    </html>
  );
}
