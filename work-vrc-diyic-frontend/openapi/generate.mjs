// 自动扫描后端 server.py 的路由，把路由与 routes.mjs 的元数据合并，生成 openapi.json，新增路由即使没有元数据也会出现在文档里
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { META } from "./routes.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BACKEND = path.resolve(process.env.VRDUB_BACKEND || path.join(HERE, "..", "..", "work-vrc-diyic-backend"));
const SERVER = path.join(BACKEND, "vrdub", "runtime", "server.py");
const OUT = path.join(HERE, "openapi.json");

function routeLines(src, startName, endName) {
  const start = src.indexOf(`def ${startName}`);
  const end = endName ? src.indexOf(`def ${endName}`, start + 1) : src.length;
  return src.slice(start, end < 0 ? src.length : end).split(/\r?\n/);
}

function scan(src, method, startName, endName) {
  const out = [];
  for (const line of routeLines(src, startName, endName)) {
    const m = line.match(/^\s*(?:if|elif)\s+path\s+(==|\.startswith)\s*\(?\s*"([^"]+)"(.*):/);
    if (!m) continue;
    const raw = m[2];
    let route = raw;
    if (m[1] === ".startswith") {
      if (raw === "/static/") route = "/static/{path}";
      else if (raw === "/shot/") route = "/shot/{name}";
      else route = raw;
    }
    out.push({ method, route, raw, line: line.trim() });
  }
  return out;
}

function pathParam(route) {
  const names = [...route.matchAll(/\{([^}]+)\}/g)].map((m) => m[1]);
  return names.map((name) => ({
    name,
    in: "path",
    required: true,
    schema: { type: "string" },
    description: "路径参数"
  }));
}

function queryParams(meta) {
  return (meta.params || []).map((p) => ({
    name: p.name,
    in: "query",
    required: Boolean(p.required),
    schema: { type: p.type || "string" },
    description: p.description || ""
  }));
}

function body(meta) {
  const props = {};
  for (const [name, type] of Object.entries(meta.body || {})) {
    props[name] = { type };
  }
  return {
    required: true,
    content: {
      "application/json": {
        schema: Object.keys(props).length
          ? { type: "object", properties: props, additionalProperties: true }
          : { type: "object", additionalProperties: true }
      }
    }
  };
}

function response(meta) {
  const kind = meta.response || "json";
  if (kind === "png") return { 200: { description: "PNG 图片", content: { "image/png": { schema: { type: "string", format: "binary" } } } } };
  if (kind === "html") return { 200: { description: "HTML 页面", content: { "text/html": { schema: { type: "string" } } } } };
  if (kind === "sse") return { 200: { description: "SSE 事件流", content: { "text/event-stream": { schema: { type: "string" } } } } };
  return { 200: { description: "成功", content: { "application/json": { schema: { type: "object" } } } } };
}

const src = fs.readFileSync(SERVER, "utf8");
const routes = [
  ...scan(src, "get", "do_GET", "do_POST"),
  ...scan(src, "post", "do_POST", null)
];

// startswith 分支在部分 Python 行上不会被通用正则命中，这里补齐固定前缀路由，避免漏掉静态资源和裁图
for (const item of [
  { method: "get", route: "/api/ocr/crop", raw: "/api/ocr/crop", line: 'path.startswith("/api/ocr/crop")' },
  { method: "get", route: "/static/{path}", raw: "/static/", line: 'path.startswith("/static/")' },
  { method: "get", route: "/shot/{name}", raw: "/shot/", line: 'path.startswith("/shot/")' }
]) {
  if (!routes.some((r) => r.method === item.method && r.route === item.route)) routes.push(item);
}

// do_GET 里用 in ("/", "/index.html") 写的首页不在通用正则里，这里补上；静态前缀已由 scan 转成路径参数
if (!routes.some((r) => r.method === "get" && r.route === "/")) {
  routes.unshift({ method: "get", route: "/", raw: "/", line: 'path in ("/", "/index.html")' });
}

const paths = {};
for (const item of routes) {
  const key = `${item.method.toUpperCase()} ${item.route}`;
  if (paths[item.route]?.[item.method]) continue;
  const meta = META[key] || {
    tag: "未分类",
    summary: key,
    description: `后端 server.py 中新增的接口：${item.line}`
  };
  const op = {
    tags: [meta.tag || "未分类"],
    summary: meta.summary || key,
    description: meta.description || "",
    operationId: key.replace(/[^A-Za-z0-9]+/g, "_").replace(/^_|_$/g, ""),
    responses: response(meta)
  };
  if (meta.query) op.parameters = queryParams(meta);
  if (item.method === "post") op.requestBody = body(meta);
  if (item.route.includes("{")) op.parameters = [...(op.parameters || []), ...pathParam(item.route)];
  paths[item.route] ||= {};
  paths[item.route][item.method] = op;
}

const spec = {
  openapi: "3.0.3",
  info: {
    title: "VRDub 后端接口",
    version: "1.0.0",
    description: "由 work-vrc-diyic-frontend/openapi/generate.mjs 扫描 work-vrc-diyic-backend/vrdub/runtime/server.py 生成"
  },
  servers: [{ url: "http://127.0.0.1:8899", description: "本地后端" }],
  tags: [...new Set(Object.values(paths).flatMap((p) => Object.values(p).map((o) => o.tags[0])))].map((name) => ({ name })),
  paths
};

fs.writeFileSync(OUT, JSON.stringify(spec, null, 2) + "\n", "utf8");
const count = Object.values(paths).reduce((n, p) => n + Object.keys(p).length, 0);
console.log(`已生成 ${OUT}`);
console.log(`路径 ${Object.keys(paths).length} 个，操作 ${count} 个`);
