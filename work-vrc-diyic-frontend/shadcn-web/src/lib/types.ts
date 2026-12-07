// 这个文件集中定义后端状态、配置项和接口返回值，前端所有页面都复用这里的数据结构。
export type ConfigValue = string | number | boolean | number[] | null | undefined;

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
  voice?: string;
  persona?: string;
  persona_custom?: string;
  speed?: number;
  tts_engine?: string;
  hud_on?: boolean;
  hud_click?: boolean;
  hud_alpha?: number;
  hud_scale?: number;
  hud_rows?: number;
  hud_x?: number;
  hud_y?: number;
  ball_on?: boolean;
  spkui_on?: boolean;
  danmaku?: boolean;
  danmaku_style?: string;
  danmaku_src?: string;
  ocr_mode?: string;
  ocr_src?: string;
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

export interface HudState {
  on?: boolean;
  click?: boolean;
  x?: number;
  y?: number;
}

export interface DanmakuState {
  on?: boolean;
  style?: string;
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
  hud?: HudState;
  danmaku?: DanmakuState;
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
