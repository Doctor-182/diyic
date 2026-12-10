/* 引导（批次 4 架构重做）：单一 store 真相源。
   SSE/轮询/初始化都只「喂 store」，视图（run/settings）各自订阅 store 渲染，互不直接调用。 */
import { api } from "./api.js";
import { connect } from "./sse.js";
import { createStore } from "./store.js";
import { initRun } from "./views/run.js";
import { initSettings } from "./views/settings.js";

const store = createStore({
  conn: "off",
  ver: "", pid: 0, uptime_s: 0,
  cfg: {}, devices: { input: [], output: [], loop: [] }, voices: [],
  metrics: {}, asr: {}, mic: {}, env: {}, spk: {},
  segs: { A: null, B: null },          // 每条链最新段（字幕）
  feed: [],                            // 事件流：最近识别段（内容+延迟）
  levels: { mic: -90, loop: -90 },     // 电平
  logs: [],
});

initRun(store);
initSettings(store);

function pickLatest(last) {
  const segs = { A: null, B: null };
  for (const s of last || []) {
    if (s.chain === "A" && !segs.A) segs.A = s;
    if (s.chain === "B" && !segs.B) segs.B = s;
  }
  return segs;
}

async function pullState() {
  const s = await api.state();
  store.set({
    cfg: s.cfg || {}, devices: s.devices || { input: [], output: [], loop: [] },
    voices: s.voices || [], metrics: s.metrics || {}, asr: s.asr || {}, mic: s.mic || {}, spk: s.spk || {},
    segs: pickLatest(s.last), logs: (s.logs || []).slice(-200),
    feed: (s.last || []).slice(-200),
    ver: s.ver, pid: s.pid, uptime_s: s.uptime_s, conn: "on",
  });
}

function onEvent(ev) {
  if (!ev || !ev.k) return;
  switch (ev.k) {
    case "level":
      store.set((s) => ({ ...s, levels: { mic: ev.mic, loop: ev.loop } }));
      break;
    case "seg":
      if (ev.seg && (ev.seg.chain === "A" || ev.seg.chain === "B")) {
        store.set((s) => {
          const feed = s.feed.slice();
          const i = feed.findIndex((x) => x.id === ev.seg.id);
          if (i >= 0) feed[i] = ev.seg; else feed.push(ev.seg);
          if (feed.length > 200) feed.splice(0, feed.length - 200);
          return { ...s, feed, segs: { ...s.segs, [ev.seg.chain]: ev.seg } };
        });
      }
      break;
    case "st":
      store.set({ cfg: ev.cfg || {}, metrics: ev.metrics || {} });
      break;
    case "mic":
      store.set({ mic: ev });
      break;
    case "log":
      store.set((s) => ({ ...s, logs: [...s.logs.slice(-199), ev] }));
      break;
    default: break;
  }
}

(async function boot() {
  try { await pullState(); } catch (_) { store.set({ conn: "off" }); }
  connect(onEvent, (st) => store.set({ conn: st === "on" ? "on" : "retry" }));
  setInterval(async () => {
    try { const m = await api.metrics(); store.set({ metrics: { A: m.A, B: m.B, C: m.C } }); } catch (_) {}
  }, 3000);
  api.env().then((e) => store.set({ env: e })).catch(() => {});
})();
