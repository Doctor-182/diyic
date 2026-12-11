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
  // 浏览器/命令行在带较大请求体时会加 Expect: 100-continue，Node 的 fetch
  // 明确不支持转发这个头，会直接抛 NotSupportedError: expect header not supported。
  // 把它去掉后由 fetch 自己按实际 body 长度发送即可。
  headers.delete("expect");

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
    // fetch 的 TypeError 只给出 “fetch failed”，真正原因在 cause 里（如
    // ECONNREFUSED / UND_ERR_SOCKET），把 cause 一起打出来，便于定位是网络
    // 不通、连接被重置还是请求头/请求体不合法。
    const cause = error instanceof Error ? (error as Error & { cause?: unknown }).cause : undefined;
    console.error("[api/backend] proxy failed", target, {
      cause: cause || error,
      method: request.method,
      contentType: headers.get("content-type"),
      bodyBytes: body?.byteLength,
    });
    return Response.json(
      {
        err: "连不上同传后端",
        hint: `请先启动 work-vrc-diyic 后端`,
      },
      { status: 502 },
    );
  }

  const responseHeaders = new Headers(response.headers);
  responseHeaders.delete("content-encoding");
  // 视频的 206 分段响应必须保留 Content-Length；否则浏览器拿不到准确分片长度，
  // 大文件会一直停在缓冲状态。普通 200 仍交给 fetch 重新计算长度。
  if (response.status !== 206) responseHeaders.delete("content-length");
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
