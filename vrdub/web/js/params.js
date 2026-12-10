/* 设置页数据定义（批次 4 架构重做）：声明式行规格，渲染器据此生成结构。
   丰富度对齐原前端：MAIN/LAT/HUD/DK 四组滑条 + 设备/引擎/音色/人设/密钥等。
   改配置只需改这里，不动渲染逻辑。 */

export const ENGINES = [
  ["hybrid", "混合（本地先出+云端校）"], ["local", "本地"], ["cloud", "云端"],
  ["sv", "SenseVoice（本地·0显存）"], ["qwen17", "GGUF 1.7B"], ["qwen06", "GGUF 0.6B"], ["fun", "Fun-ASR"],
];
export const TTS = [["cloud", "云端"], ["local", "本地 llama-tts"], ["piper", "本地 Piper"]];
export const CARDS = [["natural", "自然口语"], ["teto", "活泼"], ["polite", "敬语"]];
export const STYLES = [["card", "卡片"], ["plain", "纯描边"], ["bar", "色条"], ["neon", "发光"]];

/* 滑条组（与原前端逐项对齐） */
export const PARAMS = {
  main: [
    { k: "mic_db", label: "麦克风门限", min: -70, max: -10, step: 0.5, unit: "dBFS", dec: 1 },
    { k: "loop_db", label: "对面声音门限", min: -70, max: -10, step: 0.5, unit: "dBFS", dec: 1 },
    { k: "min_speech", label: "最短有效语音", min: 0.05, max: 1.5, step: 0.01, unit: "s", dec: 2 },
    { k: "max_speech", label: "最长一句", min: 2, max: 30, step: 0.5, unit: "s", dec: 1 },
    { k: "end_silence", label: "句尾停顿确认", min: 0.1, max: 2, step: 0.01, unit: "s", dec: 2 },
    { k: "pre_roll", label: "开口前预录", min: 0, max: 1, step: 0.01, unit: "s", dec: 2 },
    { k: "duck", label: "说话时压低原声", min: 0, max: 1, step: 0.02, unit: "×", dec: 2 },
    { k: "gain", label: "播放音量", min: 0, max: 2, step: 0.02, unit: "×", dec: 2 },
    { k: "rate_min", label: "播放语速下限", min: 0.5, max: 1.5, step: 0.01, unit: "×", dec: 2 },
    { k: "rate_max", label: "播放语速上限", min: 0.5, max: 2.0, step: 0.01, unit: "×", dec: 2 },
  ],
  lat: [
    { k: "speak_q_max", label: "播放队列上限", min: 1, max: 8, step: 1, unit: "句", dec: 0 },
    { k: "valley_win", label: "谷切回看窗口", min: 0.8, max: 8, step: 0.1, unit: "s", dec: 1 },
    { k: "valley_gap", label: "谷要低多少 dB 才算谷", min: 2, max: 20, step: 0.5, unit: "dB", dec: 1 },
    { k: "active_ms", label: "有效发声至少", min: 40, max: 1500, step: 10, unit: "ms", dec: 0 },
    { k: "speech_ratio", label: "占空比至少（挡咔哒）", min: 0.02, max: 0.9, step: 0.01, unit: "", dec: 2 },
    { k: "spk_th", label: "分人：同一人门限（余弦）", min: 0.4, max: 0.98, step: 0.01, unit: "", dec: 2 },
    { k: "spk_max", label: "分人：最多记几个人", min: 2, max: 24, step: 1, unit: "人", dec: 0 },
    { k: "spk_secs", label: "分人：每段取前几秒", min: 0.6, max: 6, step: 0.1, unit: "s", dec: 1 },
  ],
  hud: [
    { k: "hud_alpha", label: "不透明度", min: 10, max: 100, step: 1, unit: "%", dec: 0 },
    { k: "hud_scale", label: "大小", min: 60, max: 200, step: 5, unit: "%", dec: 0 },
    { k: "hud_rows", label: "行数", min: 1, max: 16, step: 1, unit: "行", dec: 0 },
  ],
  dk: [
    { k: "danmaku_scale", label: "弹幕大小", min: 60, max: 200, step: 5, unit: "%", dec: 0 },
    { k: "danmaku_alpha", label: "不透明度", min: 40, max: 100, step: 1, unit: "%", dec: 0 },
    { k: "danmaku_speed", label: "横穿整屏时间", min: 2.5, max: 20, step: 0.5, unit: "s", dec: 1 },
    { k: "danmaku_lanes", label: "泳道数", min: 2, max: 6, step: 1, unit: "道", dec: 0 },
    { k: "danmaku_max", label: "同屏最多", min: 1, max: 10, step: 1, unit: "条", dec: 0 },
    { k: "danmaku_top", label: "起点高度（屏高比例）", min: 0, max: 0.5, step: 0.01, unit: "", dec: 2 },
  ],
};

/* 标签页：每个是行规格数组。行类型：
   title | note | select | check | range | text | textarea | dev | button | custom */
const P = (list) => list.map((p) => ({ t: "range", ...p }));
const pickMain = (ks) => P(PARAMS.main.filter((p) => ks.includes(p.k)));
const pickLat = (ks) => P(PARAMS.lat.filter((p) => ks.includes(p.k)));

export const TABS = [
  { id: "dev", label: "设备", rows: [
    { t: "title", text: "输入 / 输出" },
    { t: "dev", k: "mic_dev", label: "麦克风", kind: "input" },
    { t: "dev", k: "out_dev", label: "输出（给 VRChat）", kind: "output" },
    { t: "dev", k: "mon_dev", label: "我的监听", kind: "output" },
    { t: "title", text: "B 链来源" },
    { t: "select", k: "loop_src", label: "来源", options: [["process", "进程回环（只听 VRChat）"], ["device", "设备回环"]] },
    { t: "text", k: "loop_proc", label: "进程名" },
    { t: "dev", k: "loop_dev", label: "回环设备", kind: "loop" },
    { t: "button", id: "btnRescan", label: "刷新设备" },
  ] },
  { id: "eng", label: "引擎", rows: [
    { t: "title", text: "识别引擎" },
    { t: "select", k: "asr_engine_a", label: "A 链（我说）", options: ENGINES },
    { t: "select", k: "asr_engine_b", label: "B 链（对方）", options: ENGINES },
    { t: "title", text: "合成引擎" },
    { t: "select", k: "tts_engine", label: "TTS", options: TTS },
    { t: "note", text: "切档即时生效；GGUF 换模型时显存看门会先判断装不装得下。" },
  ] },
  { id: "vad", label: "断句", rows: [
    { t: "title", text: "门限与断句" },
    ...pickMain(["mic_db", "loop_db", "min_speech", "max_speech", "end_silence", "pre_roll"]),
    { t: "title", text: "延迟与防误触" },
    ...pickLat(["speak_q_max", "valley_win", "valley_gap", "active_ms", "speech_ratio"]),
  ] },
  { id: "play", label: "播放", rows: [
    { t: "title", text: "音量与语速" },
    ...pickMain(["duck", "gain", "rate_min", "rate_max"]),
    { t: "range", k: "speed", label: "主观语速", min: 0.6, max: 1.6, step: 0.05, unit: "×", dec: 2 },
    { t: "title", text: "回声与漏音" },
    { t: "check", k: "echo_guard", label: "回声拦截" },
    { t: "range", k: "echo_corr", label: "波形相关阈值", min: 0.05, max: 0.6, step: 0.01, unit: "", dec: 2 },
    { t: "title", text: "chatbox" },
    { t: "check", k: "chatbox_on", label: "OSC chatbox（只发 A 链译文）" },
  ] },
  { id: "hud", label: "浮窗", rows: [
    { t: "title", text: "字幕浮窗" },
    { t: "check", k: "hud_on", label: "字幕浮窗" },
    ...P(PARAMS.hud),
    { t: "title", text: "弹幕" },
    { t: "check", k: "danmaku", label: "弹幕浮窗" },
    { t: "select", k: "danmaku_style", label: "样式", options: STYLES },
    ...P(PARAMS.dk),
    { t: "check", k: "danmaku_src", label: "副行显示原文" },
    { t: "title", text: "桌面窗口" },
    { t: "check", k: "ball_on", label: "悬浮球" },
    { t: "check", k: "spkui_on", label: "说话人窗口" },
  ] },
  { id: "spk", label: "分人", rows: [
    { t: "check", k: "spk_on", label: "说话人分离（只 B 链）" },
    ...pickLat(["spk_th", "spk_max", "spk_secs"]),
    { t: "check", k: "spk_tta", label: "双窗平均（更稳）" },
    { t: "range", k: "spk_merge", label: "碎簇合并门限", min: 0, max: 0.98, step: 0.01, unit: "", dec: 2 },
    { t: "title", text: "名单（起名 / 删除）" },
    { t: "custom", id: "spk" },
  ] },
  { id: "voice", label: "音色", rows: [
    { t: "select", k: "voice", label: "音色", optionsFrom: "voices" },
    { t: "button", id: "btnTtsTest", label: "试听一句" },
    { t: "note", text: "音色克隆目前是占位，暂不移植。" },
  ] },
  { id: "persona", label: "人设", rows: [
    { t: "select", k: "card", label: "人设卡", options: CARDS },
    { t: "title", text: "自定义口吻（只影响 A 链）" },
    { t: "textarea", k: "persona_custom", rows: 5 },
  ] },
  { id: "key", label: "密钥", rows: [
    { t: "custom", id: "key" },
  ] },
  { id: "send", label: "发送", rows: [
    { t: "title", text: "打一句 → 翻成对方语言发 VRChat 聊天框" },
    { t: "custom", id: "send" },
  ] },
  { id: "logs", label: "日志", rows: [
    { t: "custom", id: "logs" },
  ] },
  { id: "sys", label: "系统", rows: [
    { t: "custom", id: "sys" },
  ] },
];
