// 这个文件是接口调试页的数据源：既保留人工写的中文说明和示例，也能读取
// 后端 FastAPI 自动生成的 OpenAPI 描述，把新增或删除的接口同步进来。
export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE" | "HEAD" | "OPTIONS";
export type EndpointGroup = "状态" | "链路" | "声音" | "音色" | "屏幕" | "笔记" | "运维";

export interface Endpoint {
  method: HttpMethod;
  path: string;
  /** 路径里有 `{note_id}` 这类占位符时，发请求前替换成示例值。 */
  requestPath?: string;
  label: string;
  group: EndpointGroup;
  description: string;
  sample?: string;
  warn?: string;
}

export const ENDPOINTS: Endpoint[] = [
  {
    method: "GET",
    path: "/api/health",
    label: "健康检查",
    group: "状态",
    description: "返回进程号、版本、SSE 连接数和识别引擎状态。",
  },
  {
    method: "GET",
    path: "/api/state",
    label: "完整状态",
    group: "状态",
    description: "读取链路、设备、识别、合成、屏幕和统计的完整快照。",
  },
  {
    method: "GET",
    path: "/api/metrics",
    label: "延迟统计",
    group: "状态",
    description: "读取各阶段延迟 p50、p90 与耗时统计。",
  },
  {
    method: "GET",
    path: "/api/devices",
    label: "音频设备",
    group: "声音",
    description: "枚举音频输入、输出、回环设备与当前绑定。",
  },
  {
    method: "GET",
    path: "/api/events",
    label: "事件流",
    group: "状态",
    description: "SSE 长连接，推送状态、日志、句子与热键事件。",
  },
  {
    method: "GET",
    path: "/api/stacks",
    label: "线程栈",
    group: "状态",
    description: "读取后端线程调用栈，用于排查卡死。",
  },
  {
    method: "GET",
    path: "/api/env",
    label: "密钥状态",
    group: "状态",
    description: "读取密钥是否已配置、端点与掩码。",
  },
  {
    method: "GET",
    path: "/api/voice_clone",
    label: "克隆进度",
    group: "音色",
    description: "读取音色克隆任务进度、结果与错误。",
  },
  {
    method: "GET",
    path: "/api/tts_local",
    label: "本地合成状态",
    group: "音色",
    description: "读取本地合成模型、进程和显存状态。",
  },
  {
    method: "GET",
    path: "/api/spk",
    label: "说话人聚类",
    group: "状态",
    description: "读取说话人聚类簇、名字与样本数。",
  },
  {
    method: "GET",
    path: "/api/ocr/crop",
    label: "识别裁图",
    group: "屏幕",
    description: "返回最近一次屏幕识别使用的 PNG 裁图。",
  },
  {
    method: "POST",
    path: "/api/cfg",
    label: "保存配置",
    group: "链路",
    description: "合并写入配置并触发热更新。",
    sample: JSON.stringify({ asr_refine: "auto" }, null, 2),
  },
  {
    method: "POST",
    path: "/api/chains",
    label: "链路开关",
    group: "链路",
    description: "启停 A、B、C 链，切换识别引擎与精修档。",
    sample: JSON.stringify({ out_on: true, in_on: true, asr_on: true, mt_on: true }, null, 2),
  },
  {
    method: "POST",
    path: "/api/mic",
    label: "麦克风开关",
    group: "声音",
    description: "开麦、闭麦或切换采集设备。",
    sample: JSON.stringify({ on: true }, null, 2),
  },
  {
    method: "POST",
    path: "/api/inject",
    label: "注入文本",
    group: "声音",
    description: "把测试文本注入链路，不经过麦克风。",
    sample: JSON.stringify({ text: "你好，这是测试。" }, null, 2),
  },
  {
    method: "POST",
    path: "/api/text_send",
    label: "发送文本",
    group: "链路",
    description: "模拟一次文本输入并触发翻译、合成或字幕。",
    sample: JSON.stringify({ text: "你好，这是测试。" }, null, 2),
  },
  {
    method: "POST",
    path: "/api/tts_test",
    label: "试听合成",
    group: "音色",
    description: "用指定文本和音色试听云端合成。",
    sample: JSON.stringify({ text: "こんにちは", lang: "ja", play: false, speed: 1 }, null, 2),
  },
  {
    method: "POST",
    path: "/api/tts_local",
    label: "本地合成",
    group: "音色",
    description: "启停本地合成或切换本地音色。",
    sample: JSON.stringify({ action: "status" }, null, 2),
  },
  {
    method: "POST",
    path: "/api/voice_sample",
    label: "录制样本",
    group: "音色",
    description: "录制指定时长的克隆样本并检查电平。",
    sample: JSON.stringify({ action: "record", seconds: 10 }, null, 2),
  },
  {
    method: "POST",
    path: "/api/voice_clone",
    label: "提交克隆",
    group: "音色",
    description: "提交样本与名称，创建音色复刻任务。",
    sample: JSON.stringify({ name: "demo", secs: 10 }, null, 2),
  },
  {
    method: "POST",
    path: "/api/voice_use",
    label: "切换音色",
    group: "音色",
    description: "把指定音色设为后续合成音色。",
    sample: JSON.stringify({ id: "voice-id" }, null, 2),
  },
  {
    method: "POST",
    path: "/api/voice_del",
    label: "删除音色",
    group: "音色",
    description: "删除本地音色记录并尝试删除云端克隆。",
    sample: JSON.stringify({ id: "voice-id" }, null, 2),
    warn: "会删除本机音色索引；云端删除是否成功取决于套餐权限。",
  },
  {
    method: "POST",
    path: "/api/spk",
    label: "说话人操作",
    group: "链路",
    description: "启停分人、改名、合并或删除聚类簇。",
    sample: JSON.stringify({ action: "reset" }, null, 2),
  },
  {
    method: "POST",
    path: "/api/ocr/region",
    label: "保存区域",
    group: "屏幕",
    description: "保存框选区域、语种和轮询间隔。",
    sample: JSON.stringify({ region: [0, 0, 800, 300] }, null, 2),
  },
  {
    method: "POST",
    path: "/api/ocr/test",
    label: "测试识别",
    group: "屏幕",
    description: "对指定区域执行一次 OCR 并返回文本。",
    sample: JSON.stringify({}, null, 2),
  },
  {
    method: "POST",
    path: "/api/ocr/once",
    label: "识别一帧",
    group: "屏幕",
    description: "立即抓取并识别一帧，不改变轮询状态。",
    sample: JSON.stringify({}, null, 2),
  },
  {
    method: "GET",
    path: "/api/notes",
    label: "笔记列表",
    group: "笔记",
    description: "按关键词、日期、标签或回收站筛选聊天笔记。",
  },
  {
    method: "GET",
    path: "/api/notes/settings",
    label: "笔记开关",
    group: "笔记",
    description: "读取自动归档开关和今天日期。",
  },
  {
    method: "GET",
    path: "/api/notes/{note_id}",
    requestPath: "/api/notes/1",
    label: "笔记详情",
    group: "笔记",
    description: "读取指定笔记的消息、图片元数据、标签和备注；路径参数示例值为 1。",
  },
  {
    method: "GET",
    path: "/api/notes/image/{image_id}",
    requestPath: "/api/notes/image/1",
    label: "笔记图片",
    group: "笔记",
    description: "读取指定图片的原始字节；路径参数示例值为 1。",
  },
  {
    method: "POST",
    path: "/api/notes/update",
    label: "保存笔记",
    group: "笔记",
    description: "保存标题、备注、标签。",
    sample: JSON.stringify({ id: 1, title: "朋友聊天", remark: "", tags: ["朋友"] }, null, 2),
  },
  {
    method: "POST",
    path: "/api/notes/delete",
    label: "移入回收站",
    group: "笔记",
    description: "把笔记移入回收站；all=true 清空全部活动笔记。",
    sample: JSON.stringify({ ids: [1] }, null, 2),
  },
  {
    method: "POST",
    path: "/api/notes/restore",
    label: "恢复笔记",
    group: "笔记",
    description: "从回收站恢复指定笔记。",
    sample: JSON.stringify({ ids: [1] }, null, 2),
  },
  {
    method: "POST",
    path: "/api/notes/purge",
    label: "彻底删除",
    group: "笔记",
    description: "彻底删除回收站笔记；all=true 清空回收站。",
    sample: JSON.stringify({ ids: [1] }, null, 2),
    warn: "彻底删除后无法恢复，消息和图片一起删除。",
  },
  {
    method: "POST",
    path: "/api/notes/settings",
    label: "自动归档",
    group: "笔记",
    description: "打开或关闭自动生成聊天笔记。",
    sample: JSON.stringify({ auto: true }, null, 2),
  },
  {
    method: "POST",
    path: "/api/notes/image",
    label: "添加图片",
    group: "笔记",
    description: "把图片的 base64 写入笔记。",
    sample: JSON.stringify({ id: 1, name: "a.png", mime: "image/png", data: "..." }, null, 2),
  },
  {
    method: "POST",
    path: "/api/notes/image_delete",
    label: "删除图片",
    group: "笔记",
    description: "删除单张笔记图片。",
    sample: JSON.stringify({ id: 1 }, null, 2),
  },
  {
    method: "POST",
    path: "/api/clear",
    label: "清空记录",
    group: "运维",
    description: "清空句子、日志、字幕或统计缓存。",
    sample: JSON.stringify({}, null, 2),
  },
  {
    method: "POST",
    path: "/api/clientlog",
    label: "前端日志",
    group: "运维",
    description: "接收网页控制台的错误与调试日志。",
    sample: JSON.stringify({ msg: "test", extra: "" }, null, 2),
  },
  {
    method: "POST",
    path: "/api/env",
    label: "保存密钥",
    group: "运维",
    description: "保存套餐密钥与端点，只返回掩码状态。",
    sample: JSON.stringify({ key: "sk-...", host: "" }, null, 2),
    warn: "会覆盖本机 .env.local 中的套餐密钥。",
  },
  {
    method: "POST",
    path: "/api/quit",
    label: "停止后端",
    group: "运维",
    description: "请求后端停止全部子进程并退出。",
    sample: "{}",
    warn: "会真的退出后端，VRChat 会立刻失去翻译。",
  },
];

interface OpenApiOperation {
  summary?: string;
  description?: string;
  requestBody?: {
    content?: Record<string, { schema?: unknown }>;
  };
}

export interface OpenApiDocument {
  paths?: Record<string, Record<string, OpenApiOperation>>;
}

const OPENAPI_METHODS: HttpMethod[] = [
  "GET",
  "POST",
  "PUT",
  "PATCH",
  "DELETE",
  "HEAD",
  "OPTIONS",
];

// 把 `/api/notes/{note_id}` 和手写的 `/api/notes/1` 归一成同一个键，
// 这样动态接口不会和已有的人工说明重复出现。
function normalizePath(path: string): string {
  return path
    .replace(/\{[^}]+\}/g, "1")
    .replace(/\/\d+(?=\/|$)/g, "/1");
}

function endpointKey(method: string, path: string): string {
  return `${method.toUpperCase()} ${normalizePath(path)}`;
}

export function inferEndpointGroup(path: string): EndpointGroup {
  if (path.includes("/notes")) return "笔记";
  if (path.includes("/ocr")) return "屏幕";
  if (path.includes("/voice") || path.includes("/tts")) return "音色";
  if (path.includes("/mic") || path.includes("/audio") || path.includes("/device")) return "声音";
  if (path.includes("/chain") || path.includes("/inject") || path.includes("/text_send")
      || path.includes("/clear")) return "链路";
  if (path.includes("/stack") || path.includes("/env") || path.includes("/quit")
      || path.includes("/clientlog") || path.includes("/openapi")) return "运维";
  return "状态";
}

// 从 JSON Schema 递归取一个能直接填进请求框的示例；FastAPI 没声明 body
// 时返回空对象，页面仍然可以让用户手动补 JSON。
function schemaExample(schema: unknown): unknown {
  if (!schema || typeof schema !== "object") return "...";
  const row = schema as Record<string, unknown>;
  if (row.example !== undefined) return row.example;
  if (row.default !== undefined) return row.default;
  if (Array.isArray(row.enum) && row.enum.length) return row.enum[0];
  const type = String(row.type || "");
  if (type === "object") {
    const properties = (row.properties || {}) as Record<string, unknown>;
    return Object.fromEntries(
      Object.entries(properties).map(([key, value]) => [key, schemaExample(value)]),
    );
  }
  if (type === "array") return [schemaExample(row.items)];
  if (type === "integer" || type === "number") return 0;
  if (type === "boolean") return false;
  return "...";
}

function sampleFromOperation(operation: OpenApiOperation): string | undefined {
  const content = operation.requestBody?.content;
  const body = content?.["application/json"]?.schema;
  if (!body) return undefined;
  return JSON.stringify(schemaExample(body), null, 2);
}

/**
 * 把 OpenAPI 的 paths 合并进人工维护的 ENDPOINTS。
 *
 * - 已有接口保留中文 label、描述、示例和警告，避免自动生成把可读性拉低；
 * - OpenAPI 里新出现、人工清单里没有的接口自动追加；
 * - 人工清单里已经被后端删掉的接口会被移除；
 * - 后端不可达时调用方可继续使用 ENDPOINTS 作为离线兜底。
 */
export function mergeOpenApiEndpoints(document: OpenApiDocument): Endpoint[] {
  const schemaPaths = document.paths || {};
  const schemaKeys = new Set<string>();
  const discovered: Endpoint[] = [];

  for (const [path, operations] of Object.entries(schemaPaths)) {
    for (const method of OPENAPI_METHODS) {
      const operation = operations[method.toLowerCase() as keyof typeof operations];
      if (!operation) continue;
      const key = endpointKey(method, path);
      schemaKeys.add(key);
      if (ENDPOINTS.some((item) => endpointKey(item.method, item.path) === key)) continue;

      const parts = path.split("/").filter(Boolean);
      const tail = parts[parts.length - 1] || path;
      const requestPath = path.replace(/\{[^}]+\}/g, "1");
      discovered.push({
        method,
        path,
        requestPath: requestPath !== path ? requestPath : undefined,
        label: operation.summary?.trim() || `${method} ${tail}`,
        group: inferEndpointGroup(path),
        description: operation.description?.trim() || operation.summary?.trim()
          || "后端 OpenAPI 自动发现的新接口，请按需填写请求体。",
        sample: sampleFromOperation(operation),
      });
    }
  }

  // 只有拿到有效 paths 才裁剪旧清单；否则保留完整静态兜底。
  if (!schemaKeys.size) return ENDPOINTS;
  const curated = ENDPOINTS.filter((item) => schemaKeys.has(endpointKey(item.method, item.path)));
  discovered.sort((a, b) => a.path.localeCompare(b.path) || a.method.localeCompare(b.method));
  return [...curated, ...discovered];
}
