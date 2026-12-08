// 这个文件把浏览器发往 /api/backend 的请求转发给本机 Python 后端，顺带解决前后端分离后的同源和跨域问题。
import type { NextRequest } from "next/server";

const BACKEND_ORIGIN =
  process.env.VRDUB_BACKEND_URL?.replace(/\/$/, "") || "http://127.0.0.1:8899";

type RouteContext = { params: Promise<{ path: string[] }> };

async function proxy(request: NextRequest, context: RouteContext) {
  const { path } = await context.params;
  const target = `${BACKEND_ORIGIN}/api/${path.join("/")}${request.nextUrl.search}`;
  const headers = new Headers(request.headers);
  headers.delete("host");
  headers.delete("connection");
  headers.delete("content-length");
  headers.delete("accept-encoding");

  // 先把请求体读成 BufferSource 再转发：Next.js 的 route handler 里把
  // request.body 这个 ReadableStream 直接交给 fetch 时，带 body 的 POST
  // 会稳定走到下面的 catch，前端只会收到 502，开关看起来点了却没反应。
  // 先缓冲成 ArrayBuffer 可以绕开流式转发在 Node 运行时里的这个兼容问题。
  const rawBody =
    request.method === "GET" || request.method === "HEAD"
      ? undefined
      : await request.arrayBuffer();
  const body = rawBody?.byteLength ? rawBody : undefined;
  const init: RequestInit = {
    method: request.method,
    headers,
    body,
    cache: "no-store",
    redirect: "manual",
  };

  let response: Response;
  try {
    response = await fetch(target, init);
  } catch (error) {
    console.error("[api/backend] proxy failed", target, error);
    return Response.json(
      {
        err: "连不上同传后端",
        hint: `请先启动 Python 后端（默认 ${BACKEND_ORIGIN}），或在环境变量 VRDUB_BACKEND_URL 中指定地址`,
      },
      { status: 502 },
    );
  }

  const responseHeaders = new Headers(response.headers);
  responseHeaders.delete("content-encoding");
  responseHeaders.delete("content-length");
  responseHeaders.set("cache-control", "no-store");

  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers: responseHeaders,
  });
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const HEAD = proxy;
export const OPTIONS = proxy;
