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

  const init: RequestInit & { duplex?: "half" } = {
    method: request.method,
    headers,
    body:
      request.method === "GET" || request.method === "HEAD"
        ? undefined
        : request.body,
    cache: "no-store",
    redirect: "manual",
  };
  if (init.body) {
    init.duplex = "half";
  }

  let response: Response;
  try {
    response = await fetch(target, init);
  } catch {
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
