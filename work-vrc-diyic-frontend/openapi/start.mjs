// 启动本地接口文档：先确认后端在线并生成规范，再起 3334 规范服务，最后用 api2doc 在 3333 打开调试页面
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import "./generate.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SPEC_PORT = Number(process.env.VRDUB_OPENAPI_PORT || 3334);
const DOC_PORT = Number(process.env.VRDUB_DOC_PORT || 3333);
const API = process.env.VRDUB_API || "http://127.0.0.1:8899";
const SPEC = path.join(HERE, "openapi.json");

async function ensureBackend() {
  try {
    const r = await fetch(`${API}/api/health`, { signal: AbortSignal.timeout(2500) });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    console.log(`后端在线：${API}`);
  } catch (e) {
    console.error(`无法连接后端 ${API}/api/health：${e.message}`);
    console.error("请先在 work-vrc-diyic-backend 启动 run.bat，再执行 npm start");
    process.exit(1);
  }
}

function serveSpec() {
  const server = http.createServer((req, res) => {
    res.setHeader("Access-Control-Allow-Origin", "*");
    res.setHeader("Access-Control-Allow-Headers", "*");
    if (req.method === "OPTIONS") {
      res.writeHead(204);
      return res.end();
    }
    if (req.url === "/health") {
      res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
      return res.end(JSON.stringify({ ok: true }));
    }
    if (req.url === "/openapi.json") {
      res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
      return res.end(fs.readFileSync(SPEC));
    }
    res.writeHead(404, { "Content-Type": "application/json; charset=utf-8" });
    res.end(JSON.stringify({ ok: false, err: "not found" }));
  });
  server.listen(SPEC_PORT, "127.0.0.1", () => {
    console.log(`OpenAPI 规范：http://127.0.0.1:${SPEC_PORT}/openapi.json`);
  });
  return server;
}

function startDoc() {
  const cli = path.join(HERE, "node_modules", "api2doc", "cli", "index.js");
  if (!fs.existsSync(cli)) {
    console.error("未找到 api2doc，请先在当前目录执行 npm install");
    process.exit(1);
  }
  const child = spawn(process.execPath, [cli, "--port", String(DOC_PORT)], {
    cwd: HERE,
    stdio: "inherit",
    env: { ...process.env }
  });
  child.on("exit", (code) => {
    console.log(`api2doc 已退出，代码 ${code}`);
    process.exit(code ?? 0);
  });
  console.log(`在线文档：http://127.0.0.1:${DOC_PORT}`);
  console.log(`首次打开后添加服务，地址填：http://127.0.0.1:${SPEC_PORT}/openapi.json`);
  return child;
}

await ensureBackend();
serveSpec();
const doc = startDoc();
for (const sig of ["SIGINT", "SIGTERM"]) {
  process.on(sig, () => {
    doc.kill();
    process.exit(0);
  });
}
