"use client";

/* eslint-disable @next/next/no-img-element -- 本地接口返回的裁图是动态 Blob 或内网 URL，不能用 Next 图片优化器。 */
// 这个文件是接口调试页，提供全部后端 HTTP 接口的浏览、搜索、请求体编辑和在线发送。
import * as React from "react";
import {
  Braces,
  ExternalLink,
  Loader2,
  Play,
  Radio,
  Search,
  TerminalSquare,
  Trash2,
} from "lucide-react";
import { cn } from "cn";
import {
  CopyButton,
  Field,
  PageHeader,
  Panel,
  StatusPill,
} from "@/components/ui-bits";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { ENDPOINTS, mergeOpenApiEndpoints, type Endpoint } from "@/lib/endpoints";
import { apiUrl, getOpenApi, openApiDoc } from "@/lib/api";

interface ResultState {
  status: number;
  ms: number;
  body: string;
  image?: string;
}

const GROUPS = ["全部", "状态", "链路", "声音", "音色", "屏幕", "笔记", "运维"] as const;

export function ApiConsoleView() {
  const [group, setGroup] = React.useState<(typeof GROUPS)[number]>("全部");
  const [query, setQuery] = React.useState("");
  const [library, setLibrary] = React.useState<Endpoint[]>(ENDPOINTS);
  const [syncError, setSyncError] = React.useState("");
  const [selected, setSelected] = React.useState<Endpoint>(ENDPOINTS[0]);
  const [body, setBody] = React.useState(ENDPOINTS[0].sample || "{}");
  const [result, setResult] = React.useState<ResultState | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [sseRows, setSseRows] = React.useState<string[]>([]);
  const [error, setError] = React.useState("");

  React.useEffect(() => {
    let alive = true;
    void getOpenApi()
      .then((document) => {
        if (alive) setLibrary(mergeOpenApiEndpoints(document));
      })
      .catch(() => {
        // OpenAPI 不可用时继续用人工清单；不要让接口调试页整体打不开。
        if (alive) setSyncError("未能读取后端 OpenAPI，当前显示的是内置接口清单");
      });
    return () => {
      alive = false;
    };
  }, []);

  const endpoints = React.useMemo(
    () =>
      library.filter((endpoint) => {
        const inGroup = group === "全部" || endpoint.group === group;
        const keyword = query.trim().toLowerCase();
        const inSearch =
          !keyword ||
          endpoint.path.toLowerCase().includes(keyword) ||
          endpoint.label.toLowerCase().includes(keyword) ||
          endpoint.description.toLowerCase().includes(keyword);
        return inGroup && inSearch;
      }),
    [group, library, query],
  );

  const choose = (endpoint: Endpoint) => {
    setSelected(endpoint);
    setBody(endpoint.sample || "{}");
    setResult(null);
    setSseRows([]);
    setError("");
  };

  const targetPath = selected.requestPath || selected.path;
  // api.ts 的 API_BASE 已经指到 `/api/backend`，这里要把展示用的 `/api/...`
  // 去掉前缀再交给代理；否则会转发成后端不存在的 `/api/api/...`。
  const backendPath = targetPath.replace(/^\/api(?=\/|$)/, "");

  const curl = React.useMemo(() => {
    const url = `http://127.0.0.1:8899${targetPath}`;
    if (selected.method === "GET" || selected.method === "HEAD") return `curl.exe -s "${url}"`;
    const compact = body.replace(/\s+/g, " ");
    return `curl.exe -s -X ${selected.method} "${url}" -H "Content-Type: application/json" -d "${compact.replaceAll('"', '\\"')}"`;
  }, [body, selected, targetPath]);

  const send = async () => {
    setLoading(true);
    setError("");
    setResult(null);
    setSseRows([]);
    const started = performance.now();
    try {
      const options: RequestInit = { method: selected.method, cache: "no-store" };
      const hasBody = ["POST", "PUT", "PATCH", "DELETE"].includes(selected.method);
      if (hasBody) {
        if (body.trim()) {
          try {
            JSON.parse(body);
          } catch {
            throw new Error("请求体不是合法 JSON");
          }
          options.body = body;
          options.headers = { "Content-Type": "application/json" };
        }
      }
      const response = await fetch(apiUrl(backendPath), options);
      const ms = Math.round(performance.now() - started);
      if (selected.path === "/api/ocr/crop" && response.ok) {
        const blob = await response.blob();
        setResult({ status: response.status, ms, body: "PNG 图片", image: URL.createObjectURL(blob) });
      } else {
        const text = await response.text();
        let pretty = text;
        try {
          pretty = JSON.stringify(JSON.parse(text), null, 2);
        } catch {
          // 非 JSON 直接显示原始文本。
        }
        setResult({ status: response.status, ms, body: pretty });
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "请求失败");
    } finally {
      setLoading(false);
    }
  };

  const listenEvents = () => {
    setSseRows([]);
    setError("");
    const source = new EventSource(apiUrl("/events"));
    let count = 0;
    source.onmessage = (event) => {
      count += 1;
      setSseRows((rows) => [
        `${new Date().toLocaleTimeString("zh-CN")}  ${event.data.slice(0, 500)}`,
        ...rows,
      ].slice(0, 20));
      if (count >= 10) source.close();
    };
    source.onerror = () => {
      setError("SSE 连接断开（后端未启动或代理中断）");
      source.close();
    };
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="接口调试"
        title="不用离开页面，就能把后端接口跑一遍"
        description={`共 ${library.length} 个接口，启动时从后端 OpenAPI 自动同步。请求由 Next.js 服务端转发到 127.0.0.1:8899，浏览器不会遇到跨域问题。`}
        actions={
          <Button variant="outline" onClick={() => window.open(openApiDoc(), "_blank", "noopener,noreferrer")}>
            <ExternalLink />
            查看 OpenAPI
          </Button>
        }
      />

      {syncError ? (
        <p className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs leading-5 text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200">
          {syncError}
        </p>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-[22rem_1fr]">
        <Panel contentClassName="p-0" className="overflow-hidden">
          <div className="space-y-3 border-b p-4">
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="搜索路径或作用"
                className="pl-8"
              />
            </div>
            <div className="flex flex-wrap gap-1">
              {GROUPS.map((item) => (
                <button
                  key={item}
                  type="button"
                  onClick={() => setGroup(item)}
                  className={cn(
                    "rounded-full border px-2.5 py-1 text-[11px] transition-colors",
                    group === item ? "border-foreground bg-foreground text-background" : "hover:bg-muted",
                  )}
                >
                  {item}
                </button>
              ))}
            </div>
          </div>
          <div className="max-h-[640px] overflow-y-auto p-2 scrollbar-thin">
            {endpoints.map((endpoint) => (
              <button
                key={`${endpoint.method}-${endpoint.path}`}
                type="button"
                onClick={() => choose(endpoint)}
                className={cn(
                  "mb-1 flex w-full items-start gap-2 rounded-lg px-2.5 py-2 text-left transition-colors",
                  selected.path === endpoint.path && selected.method === endpoint.method
                    ? "bg-muted"
                    : "hover:bg-muted/50",
                )}
              >
                <span
                  className={cn(
                    "mt-0.5 w-11 shrink-0 rounded border px-1 py-0.5 text-center font-mono text-[9px]",
                    endpoint.method === "GET"
                      ? "border-blue-200 bg-blue-50 text-blue-700 dark:border-blue-900/60 dark:bg-blue-950/40 dark:text-blue-300"
                      : "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300",
                  )}
                >
                  {endpoint.method}
                </span>
                <span className="min-w-0">
                  <span className="block truncate font-mono text-[11px]">{endpoint.path}</span>
                  <span className="mt-0.5 block truncate text-[11px] text-muted-foreground">{endpoint.label}</span>
                </span>
              </button>
            ))}
            {!endpoints.length ? (
              <p className="p-4 text-center text-xs text-muted-foreground">没有匹配的接口。</p>
            ) : null}
          </div>
        </Panel>

        <div className="space-y-4">
          <Panel
            title={selected.label}
            description={selected.description}
            action={
              <Badge variant="outline" className="font-mono">
                {selected.method} {selected.path}
              </Badge>
            }
          >
            {selected.warn ? (
              <p className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200">
                {selected.warn}
              </p>
            ) : null}
            {["POST", "PUT", "PATCH", "DELETE"].includes(selected.method) ? (
              <div className="space-y-3">
                <Field label="请求体" hint="JSON，可直接编辑">
                  <Textarea
                    value={body}
                    onChange={(event) => setBody(event.target.value)}
                    className="min-h-36 font-mono text-xs"
                    spellCheck={false}
                  />
                </Field>
                <div className="flex flex-wrap items-center gap-2">
                  <Button onClick={() => void send()} disabled={loading}>
                    {loading ? <Loader2 className="animate-spin" /> : <Play />}
                    发送请求
                  </Button>
                  <CopyButton text={curl} label="复制 CURL" />
                  {selected.path === "/api/events" ? (
                    <Button variant="outline" onClick={listenEvents}>
                      <Radio />
                      监听事件
                    </Button>
                  ) : null}
                </div>
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-2">
                <Button onClick={() => void send()} disabled={loading}>
                  {loading ? <Loader2 className="animate-spin" /> : <Play />}
                  发送请求
                </Button>
                <CopyButton text={curl} label="复制 CURL" />
                {selected.path === "/api/events" ? (
                  <Button variant="outline" onClick={listenEvents}>
                    <Radio />
                    监听事件
                  </Button>
                ) : null}
              </div>
            )}
            <div className="mt-3 flex items-center gap-2 rounded-lg bg-muted/40 px-2.5 py-2 font-mono text-[11px] text-muted-foreground">
              <TerminalSquare className="size-3.5 shrink-0" />
              <span className="truncate">{apiUrl(backendPath)}</span>
            </div>
          </Panel>

          {error ? (
            <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
              {error}
            </div>
          ) : null}

          {result ? (
            <Panel
              title="响应"
              description="由 Next.js Route Handler 转发"
              action={
                <div className="flex items-center gap-2">
                  <StatusPill tone={result.status < 400 ? "success" : "danger"}>
                    HTTP {result.status}
                  </StatusPill>
                  <Badge variant="outline">{result.ms} ms</Badge>
                </div>
              }
            >
              {result.image ? (
                <div className="space-y-3">
                  {/* 后端本地裁图，使用原生 img 避免 Next 图片优化器访问 127.0.0.1。 */}
                  <img src={result.image} alt="OCR 裁图响应" className="max-h-72 rounded-lg border object-contain" />
                  <Button variant="outline" size="sm" onClick={() => window.open(result.image, "_blank")}>
                    <ExternalLink />
                    新窗口打开
                  </Button>
                </div>
              ) : (
                <pre className="max-h-[440px] overflow-auto rounded-lg bg-[#0b1020] p-4 font-mono text-[11px] leading-5 text-slate-100">
                  {result.body}
                </pre>
              )}
            </Panel>
          ) : null}

          {sseRows.length ? (
            <Panel
              title="SSE 事件"
              description="最近 10 条，最多保留 20 条"
              action={
                <Button variant="ghost" size="sm" onClick={() => setSseRows([])}>
                  <Trash2 />
                  清空
                </Button>
              }
            >
              <div className="max-h-72 space-y-1.5 overflow-y-auto rounded-lg bg-muted/30 p-3 font-mono text-[11px] leading-5 scrollbar-thin">
                {sseRows.map((row) => (
                  <p key={row} className="break-all text-muted-foreground">
                    {row}
                  </p>
                ))}
              </div>
            </Panel>
          ) : null}
        </div>
      </div>

      <Panel title="接口统计">
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="rounded-xl border p-3">
            <p className="text-xs text-muted-foreground">接口总数</p>
            <p className="mt-1 text-2xl font-semibold">{library.length}</p>
          </div>
          <div className="rounded-xl border p-3">
            <p className="text-xs text-muted-foreground">GET</p>
            <p className="mt-1 text-2xl font-semibold">{library.filter((item) => item.method === "GET").length}</p>
          </div>
          <div className="rounded-xl border p-3">
            <p className="text-xs text-muted-foreground">POST</p>
            <p className="mt-1 text-2xl font-semibold">{library.filter((item) => item.method === "POST").length}</p>
          </div>
        </div>
        <div className="mt-4 flex items-start gap-2 rounded-lg bg-muted/40 p-3 text-xs leading-5 text-muted-foreground">
          <Braces className="mt-0.5 size-3.5 shrink-0" />
          <p>接口清单启动时从 <code>/api/openapi.json</code> 自动同步；内置的中文说明和示例仍来自 <code>src/lib/endpoints.ts</code>，后端删改接口后刷新页面即可。</p>
        </div>
      </Panel>
    </div>
  );
}
