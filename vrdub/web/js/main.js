/* 引导（批次 4）：装配 store / 运行层 / 设置抽屉 / 事件通道。 */
import { api } from "./api.js";
import { connect } from "./sse.js";
import { createStore } from "./store.js";
import { $, setTx } from "./util.js";
import { initRun } from "./views/run.js";
import { initSettings } from "./views/settings.js";

const store = createStore({
  cfg: {}, devices: { input: [], output: [], loop: [] }, voices: [],
  metrics: {}, asr: {}, mic: {}, last: [], logs: [], ver: "", pid: 0, uptime_s: 0,
});

const run = initRun(store);
const settings = initSettings(store);

store.subscribe((s) => { run.update(s); settings.update(); });

function setConn(state, text) {
  const dot = $("#connDot");
  dot.className = "dot " + (state === "on" ? "on" : state === "retry" ? "" : "off");
  setTx($("#connText"), text || (state === "on" ? "在线" : state === "retry" ? "重连中…" : "未连接"));
}

async function pullState() {
  const s = await api.state();
  store.set({
    cfg: s.cfg || {}, devices: s.devices || { input: [], output: [], loop: [] },
    voices: s.voices || [], metrics: s.metrics || {}, asr: s.asr || {}, mic: s.mic || {},
    last: s.last || [], ver: s.ver, pid: s.pid, uptime_s: s.uptime_s,
  });
  run.seed(s);
  settings.seedLogs(s.logs);
}

function onEvent(ev) {
  if (!ev || !ev.k) return;
  switch (ev.k) {
    case "level": run.onLevel(ev); break;
    case "seg": run.onSeg(ev.seg); break;
    case "st": store.set({ cfg: ev.cfg || {}, metrics: ev.metrics || {} }); break;
    case "mic": store.set({ mic: ev }); break;
    case "log": settings.pushLog(ev); break;
    default: break;
  }
}

(async function boot() {
  try {
    await pullState();
    setConn("on", "在线 · pid " + store.get().pid);
  } catch (e) {
    setConn("off", "后端未连接");
  }
  connect(onEvent, (st) => {
    if (st === "on") setConn("on", "在线 · pid " + store.get().pid);
    else setConn("retry", "重连中…");
  });
  // 延迟指标不在 SSE 里，单独轻轮询
  setInterval(async () => {
    try { const m = await api.metrics(); store.set({ metrics: { A: m.A, B: m.B, C: m.C } }); } catch (_) {}
  }, 3000);
  // 密钥状态（设置抽屉用）
  api.env().then((e) => settings.setEnv(e)).catch(() => {});
})();
