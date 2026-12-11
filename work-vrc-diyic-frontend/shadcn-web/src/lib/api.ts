// 这个文件封装与 VRChat 同传后端的全部 HTTP 交互，页面只依赖这里的函数，避免到处拼地址和处理异常。
import type {
  ApiResult,
  AppConfig,
  BackendState,
  ConfigValue,
  Devices,
  EnvResponse,
  HealthResponse,
  Metrics,
  NoteDetail,
  NotesListResponse,
  NotesSettingsResponse,
  ThemeMediaResponse,
  VoiceCloneResponse,
} from "@/lib/types";
import type { OpenApiDocument } from "@/lib/endpoints";
import type { ThemeMediaKind } from "@/lib/themes";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "/api/backend";

export function apiUrl(path: string): string {
  return `${API_BASE}${path.startsWith("/") ? path : `/${path}`}`;
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(
  path: string,
  init?: RequestInit & { parse?: "json" | "blob" },
): Promise<T> {
  const response = await fetch(apiUrl(path), {
    ...init,
    cache: "no-store",
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { err?: string; detail?: string };
      detail = body.err || body.detail || detail;
    } catch {
      // 后端错误时不一定返回 JSON，保留状态码即可。
    }
    throw new ApiError(detail, response.status);
  }

  if (init?.parse === "blob") {
    return (await response.blob()) as T;
  }
  return (await response.json()) as T;
}

export function getState(): Promise<BackendState> {
  return request<BackendState>("/state");
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/health");
}

export function getDevices(): Promise<Devices> {
  return request<Devices>("/devices");
}

export function getMetrics(): Promise<Metrics> {
  return request<Metrics>("/metrics");
}

export function getOpenApi(): Promise<OpenApiDocument> {
  return request<OpenApiDocument>("/openapi.json");
}

export function getVoiceClone(): Promise<VoiceCloneResponse> {
  return request<VoiceCloneResponse>("/voice_clone");
}

export function getEnv(): Promise<EnvResponse> {
  return request<EnvResponse>("/env");
}

export function getOcrCrop(): Promise<Blob> {
  return request<Blob>("/ocr/crop", { parse: "blob" });
}

export function getThemeMedia(): Promise<ThemeMediaResponse> {
  return request<ThemeMediaResponse>("/theme-media");
}

export function uploadThemeMedia(kind: ThemeMediaKind, file: File): Promise<ThemeMediaResponse> {
  return request<ThemeMediaResponse>(`/theme-media?kind=${kind}`, {
    method: "POST",
    body: file,
    headers: {
      // 后端按 raw body 接文件，所以不能走默认的 application/json。
      "Content-Type": file.type || "application/octet-stream",
      "X-Filename": encodeURIComponent(file.name),
    },
  });
}

export function deleteThemeMedia(kind: ThemeMediaKind): Promise<ApiResult> {
  return request<ApiResult>(`/theme-media/${kind}`, { method: "DELETE" });
}

export function themeMediaSrc(kind: ThemeMediaKind, updatedAt: string): string {
  return apiUrl(`/theme-media/${kind}?v=${encodeURIComponent(updatedAt)}`);
}

export function saveCfg(patch: Record<string, ConfigValue>): Promise<ApiResult> {
  return request<ApiResult>("/cfg", {
    method: "POST",
    body: JSON.stringify(patch),
  });
}

export function saveChains(patch: Partial<AppConfig>): Promise<ApiResult> {
  return request<ApiResult>("/chains", {
    method: "POST",
    body: JSON.stringify(patch),
  });
}

export function setMic(on: boolean): Promise<ApiResult> {
  return request<ApiResult>("/mic", {
    method: "POST",
    body: JSON.stringify({ on }),
  });
}

export function injectTest(text?: string): Promise<ApiResult> {
  return request<ApiResult>("/inject", {
    method: "POST",
    body: JSON.stringify(text ? { text, lang: "zh" } : {}),
  });
}

export function saveEnv(key: string, host: string): Promise<EnvResponse> {
  return request<EnvResponse>("/env", {
    method: "POST",
    body: JSON.stringify({ key, host }),
  });
}

export function testTts(body: {
  text: string;
  lang: string;
  play?: boolean;
  voice?: string;
  speed?: number;
}): Promise<ApiResult> {
  return request<ApiResult>("/tts_test", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function voiceAction(
  action: "record" | "play",
  seconds?: number,
): Promise<ApiResult> {
  return request<ApiResult>("/voice_sample", {
    method: "POST",
    body: JSON.stringify({ action, seconds }),
  });
}

export function cloneVoice(name: string, secs: number): Promise<ApiResult> {
  return request<ApiResult>("/voice_clone", {
    method: "POST",
    body: JSON.stringify({ name, secs }),
  });
}

export function useVoice(id: string): Promise<ApiResult> {
  return request<ApiResult>("/voice_use", {
    method: "POST",
    body: JSON.stringify({ id }),
  });
}

export function deleteVoice(id: string): Promise<ApiResult> {
  return request<ApiResult>("/voice_del", {
    method: "POST",
    body: JSON.stringify({ id }),
  });
}

export function speakerAction(
  action: "name" | "forget" | "reset",
  id?: string,
  name?: string,
): Promise<ApiResult> {
  return request<ApiResult>("/spk", {
    method: "POST",
    body: JSON.stringify({ action, id, name }),
  });
}

export function ocrOnce(): Promise<ApiResult> {
  return request<ApiResult>("/ocr/once", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function ocrRegion(region: number[]): Promise<ApiResult> {
  return request<ApiResult>("/ocr/region", {
    method: "POST",
    body: JSON.stringify({ region, capture: true }),
  });
}

export function clearHistory(): Promise<ApiResult> {
  return request<ApiResult>("/clear", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export interface NoteQuery {
  q?: string;
  from?: string;
  to?: string;
  tag?: string;
  trash?: boolean;
  limit?: number;
}

export function getNotes(query: NoteQuery = {}): Promise<NotesListResponse> {
  const params = new URLSearchParams();
  if (query.q) params.set("q", query.q);
  if (query.from) params.set("from", query.from);
  if (query.to) params.set("to", query.to);
  if (query.tag) params.set("tag", query.tag);
  if (query.trash) params.set("trash", "1");
  if (query.limit) params.set("limit", String(query.limit));
  const suffix = params.size ? `?${params.toString()}` : "";
  return request<NotesListResponse>(`/notes${suffix}`);
}

export function getNote(id: number): Promise<{ ok?: boolean; note: NoteDetail }> {
  return request<{ ok?: boolean; note: NoteDetail }>(`/notes/${id}`);
}

export function getNotesSettings(): Promise<NotesSettingsResponse> {
  return request<NotesSettingsResponse>("/notes/settings");
}

export function saveNotesSettings(auto: boolean): Promise<NotesSettingsResponse> {
  return request<NotesSettingsResponse>("/notes/settings", {
    method: "POST",
    body: JSON.stringify({ auto }),
  });
}

export function updateNote(
  id: number,
  patch: { title?: string; remark?: string; tags?: string[] },
): Promise<{ ok?: boolean; note: NoteDetail }> {
  return request<{ ok?: boolean; note: NoteDetail }>("/notes/update", {
    method: "POST",
    body: JSON.stringify({ id, ...patch }),
  });
}

export function deleteNotes(
  ids: number[],
  all = false,
): Promise<ApiResult> {
  return request<ApiResult>("/notes/delete", {
    method: "POST",
    body: JSON.stringify({ ids, all }),
  });
}

export function restoreNotes(ids: number[]): Promise<ApiResult> {
  return request<ApiResult>("/notes/restore", {
    method: "POST",
    body: JSON.stringify({ ids }),
  });
}

export function purgeNotes(ids: number[], all = false): Promise<ApiResult> {
  return request<ApiResult>("/notes/purge", {
    method: "POST",
    body: JSON.stringify({ ids, all }),
  });
}

export function addNoteImage(body: {
  id: number;
  name: string;
  mime: string;
  data: string;
}): Promise<ApiResult & { id?: number }> {
  return request<ApiResult & { id?: number }>("/notes/image", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function deleteNoteImage(id: number): Promise<ApiResult> {
  return request<ApiResult>("/notes/image_delete", {
    method: "POST",
    body: JSON.stringify({ id }),
  });
}

export function noteImageUrl(id: number): string {
  return apiUrl(`/notes/image/${id}`);
}

export interface TextSendResult extends ApiResult {
  src?: string;
  dst?: string;
  lang?: string;
  spoke?: boolean;
  sent?: boolean;
  cb_note?: string;
}

export function textSend(body: {
  text: string;
  tts?: boolean;
  chatbox?: boolean;
  lang?: string;
}): Promise<TextSendResult> {
  return request<TextSendResult>("/text_send", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function ttsLocalPreview(
  text: string,
  lang: string,
  play = false,
): Promise<ApiResult> {
  return request<ApiResult>("/tts_local", {
    method: "POST",
    body: JSON.stringify({ action: "preview", text, lang, play }),
  });
}

export function quitBackend(): Promise<ApiResult> {
  return request<ApiResult>("/quit", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function openApiDoc(): string {
  const base = API_BASE.replace(/\/$/, "");
  return base.startsWith("http") ? `${base}/api/openapi.json` : apiUrl("/openapi.json");
}
