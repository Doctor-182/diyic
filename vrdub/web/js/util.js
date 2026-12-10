/* VRDUB 控制台 · 纯工具函数（批次 4.1 抽离）。
   无状态、无 DOM 依赖（$ / $$ / setTx 仅在调用时触碰 document）。
   由 app.js 以 ES module 导入——原生模块、无构建、离线可用。 */

/* ------------------------------ DOM / 数值 ------------------------------ */
export function $(s, r) { return (r || document).querySelector(s); }
export function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
export function clamp(v, a, b) { return v < a ? a : (v > b ? b : v); }
export function rnd(n) { return Math.random() * n; }
export function pick(a) { return a[Math.floor(Math.random() * a.length)]; }

/* ------------------------------ 格式化 ------------------------------ */
export function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
export function pad2(n) { return n < 10 ? "0" + n : "" + n; }
export function fmtClock(ts) {
  if (!ts) return "–";
  var n = Number(ts);
  if (!isFinite(n) || n <= 0) return "–";
  // 协议写的是 epoch 秒，后端实际推的是毫秒；两种都吃（批次 4.6 契约钉死单位后可简化）
  var d = new Date(n > 1e11 ? n : n * 1000);
  if (isNaN(d.getTime())) return "–";
  return pad2(d.getHours()) + ":" + pad2(d.getMinutes()) + ":" + pad2(d.getSeconds());
}
export function fmtInt(v) { return (v === null || v === undefined || isNaN(v)) ? "–" : String(Math.round(v)); }
export function fmtSec(ms) { return (ms === null || ms === undefined || isNaN(ms) || ms <= 0) ? "–" : (ms / 1000).toFixed(2); }
export function fmtRtf(v) { return (v === null || v === undefined || isNaN(v) || v <= 0) ? "–" : Number(v).toFixed(2); }
export function setTx(el, v) { if (el && el.textContent !== v) el.textContent = v; }
export function fmtUp(sec) {
  sec = Math.max(0, Math.floor(sec));
  var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return (h ? h + "h " : "") + (h || m ? m + "m " : "") + s + "s";
}
export function langName(l) {
  return ({ zh: "中文", ja: "日语", en: "英语", auto: "自动" })[l] || (l ? String(l) : "?");
}