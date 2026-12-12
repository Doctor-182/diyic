// 这个文件集中定义后端状态、配置项和接口返回值，前端所有页面都复用这里的数据结构。
import type { ThemeMediaKind } from "@/lib/themes";

export type ConfigValue = string | number | boolean | number[] | null | undefined;

export interface ThemeMediaItem {
  kind: ThemeMediaKind;
  mime: string;
  filename: string;
  size: number;
  updated_at: string;
}

export interface ThemeMediaResponse {
  ok: boolean;
  items?: Partial<Record<ThemeMediaKind, ThemeMediaItem>>;
  item?: ThemeMediaItem | null;
  err?: string;
}

export interface AppConfig {
  [key: string]: ConfigValue;
  src_lang?: string;
  dst_lang?: string;
  in_lang?: string;
  sub_lang?: string;
  audio_out_lang?: string;
  asr_engine?: string;
  asr_engine_a?: string;
  asr_engine_b?: string;
  asr_refine?: boolean | number;
  asr_gguf_lid?: boolean | number;
  asr_gguf_vocab?: string;
  out_on?: boolean;
  in_on?: boolean;
  ocr_on?: boolean;
  asr_on?: boolean;
  mt_on?: boolean;
  mic_on?: boolean;
  mic_dev?: string | number;
  out_dev?: string | number;
  loop_dev?: string | number;
  mon_dev?: string | number;
  mon_on?: boolean;
  mon_sys?: boolean;
  voice?: string;
  quick_voice?: string;
  persona?: string;
  persona_custom?: string;
  speed?: number;
  tts_engine?: string;
  ocr_mode?: string;
  ocr_src?: string;
  ocr_dst?: string;
  ocr_region?: number[];
  ocr_poll?: number;
  presynth?: boolean;
  asr_race?: boolean;
  refine?: boolean;
  valley_cut?: boolean;
  echo_guard?: boolean;
  mode?: string;
}

export interface Device {
  i: number;
  name: string;
  loop?: boolean;
  ch?: number;
  sr?: number;
}

export interface Devices {
  input: Device[];
  output: Device[];
  loop: Device[];
}

export interface Voice {
  id: string;
  name?: string;
  label?: string;
  lang?: string;
  clone?: boolean;
}

export interface PersonaCard {
  id: string;
  name: string;
  desc?: string;
  text?: string;
}

export interface Segment {
  id: string;
  chain: "A" | "B" | "C" | string;
  ts?: number;
  state?: string;
  src?: string;
  dst?: string;
  src_lang?: string;
  dst_lang?: string;
  asr_ms?: number;
  mt_ms?: number;
  tts_ms?: number;
  audio_ms?: number;
  e2e_ms?: number;
  open_ms?: number;
  rtf?: number;
  engine?: string;
  note?: string;
  echo?: boolean;
  speaker?: string;
}

export interface ChainMetrics {
  asr_p50?: number;
  asr_p90?: number;
  mt_p50?: number;
  mt_p90?: number;
  tts_p50?: number;
  tts_p90?: number;
  e2e_p50?: number;
  e2e_p90?: number;
  n?: number;
}

export interface Metrics {
  A?: ChainMetrics;
  B?: ChainMetrics;
  C?: ChainMetrics;
  rows?: Segment[];
}

export interface MicState {
  on?: boolean;
  live?: boolean;
  dev?: number;
  reason?: string;
}

export interface SpeakerState {
  enrolled?: Record<string, string>;
  names?: Record<string, string>;
  count?: number;
}

export interface OcrState {
  ok?: boolean;
  last_ms?: number;
  region?: number[];
  items?: Array<{ src: string; dst: string }>;
}

export interface TtsLocalState {
  ok?: boolean;
  fits?: boolean;
  why?: string;
  vram_mb?: number;
  port?: number;
  loaded?: boolean;
  reqs?: number;
}

export interface BackendState {
  url?: string;
  cfg: AppConfig;
  devices?: Devices;
  voices?: Voice[];
  persona?: { cards?: PersonaCard[]; custom?: string };
  metrics?: Metrics;
  spk?: SpeakerState;
  mic?: MicState;
  ocr?: OcrState;
  asr?: Record<string, ConfigValue>;
  tts?: TtsLocalState & Record<string, ConfigValue>;
  pid?: number;
  ver?: string;
  uptime_s?: number;
  last?: Segment[];
  drop?: number;
  demo?: boolean;
  openTxt?: string;
}

export interface VoiceCloneResponse {
  voices?: Voice[];
  cur?: string;
  job?: {
    on?: boolean;
    phase?: string;
    tries?: number;
    tries_max?: number;
    endpoint?: string;
    msg?: string;
    secs?: number;
    err?: string;
  };
}

export interface EnvResponse {
  has_key?: boolean;
  tail?: string;
  host?: string;
  path?: string;
  probe?: string;
  ok?: boolean;
  err?: string;
}

export interface HealthResponse {
  ok?: boolean;
  pid?: number;
  ver?: string;
  uptime_s?: number;
}

export interface ApiResult<T = unknown> {
  ok?: boolean;
  err?: string;
  msg?: string;
  cfg?: AppConfig;
  data?: T;
}

export interface NoteMessage {
  id?: number;
  ts: string;
  src: string;
  dst: string;
  chain?: string;
}

export interface NoteImage {
  id: number;
  name: string;
  mime: string;
  created_at: string;
}

export interface NoteSummary {
  id: number;
  day: string;
  title: string;
  auto: boolean;
  remark: string;
  tags: string[];
  created_at: string;
  updated_at: string;
  deleted_at?: string | null;
  message_count: number;
  match_count: number;
  image_count: number;
  cover_image_id?: number | null;
  preview: NoteMessage[];
}

export interface NoteDetail extends NoteSummary {
  messages: NoteMessage[];
  images: NoteImage[];
}

export interface NotesListResponse {
  ok?: boolean;
  notes: NoteSummary[];
  total: number;
  counts?: { active: number; trash: number };
  auto: boolean;
  today: string;
}

export interface NotesSettingsResponse {
  ok?: boolean;
  auto: boolean;
  today: string;
}
