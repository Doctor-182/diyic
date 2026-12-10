/* 运行层（批次 4 架构重做）：订阅 store，纯就地更新；字幕/电平/连接全从 store 读（单一真相源）。
   C 链按约定不做。 */
import { api } from "../api.js";
import { $, setTx, clamp, pad2, esc } from "../util.js";

const LANG = { zh: "中文", ja: "日语", en: "英语", ko: "韩语", auto: "自动" };
const SRC_A = ["zh", "auto", "en", "ja", "ko"];
const DST_A = ["ja", "en", "ko", "zh"];
const IN_B = ["auto", "ja", "en", "ko", "zh"];
const SUB_B = ["zh", "ja", "en"];

function fillSelect(el, keys, cur) {
  if (!el) return;
  const want = keys.join(",");
  if (el.dataset.keys !== want) {
    el.innerHTML = keys.map((k) => `<option value="${k}">${LANG[k] || k}</option>`).join("");
    el.dataset.keys = want;
  }
  if (document.activeElement === el) return;         // 不打断正在操作的下拉
  if (cur != null && el.value !== String(cur)) el.value = String(cur);
}
function levelToPct(db) { return clamp(((Number(db) + 90) / 90) * 100, 0, 100); }

export function initRun(store) {
  const srcLang = $("#srcLang"), dstLang = $("#dstLang"), inLang = $("#inLang"), subLang = $("#subLang");
  srcLang.addEventListener("change", () => api.cfg({ src_lang: srcLang.value }));
  dstLang.addEventListener("change", () => api.cfg({ dst_lang: dstLang.value }));
  inLang.addEventListener("change", () => api.cfg({ in_lang: inLang.value }));
  subLang.addEventListener("change", () => api.cfg({ sub_lang: subLang.value }));
  $("#outOn").addEventListener("change", (e) => api.chains({ out_on: e.target.checked }));
  $("#inOn").addEventListener("change", (e) => api.chains({ in_on: e.target.checked }));
  $("#btnMic").addEventListener("click", () => api.mic(!store.get().cfg.mic_on));

  // 首屏识别阈值（mic_db）：拖动显示、松手写回
  const micGate = $("#micGate");
  micGate.addEventListener("input", () => setTx($("#micGateVal"), Number(micGate.value).toFixed(1) + " dB"));
  micGate.addEventListener("change", () => api.cfg({ mic_db: Number(micGate.value) }));

  // 句子表：链过滤 + 清空
  $("#segFilter").addEventListener("click", (e) => {
    const b = e.target.closest("[data-f]");
    if (!b) return;
    segFilter = b.dataset.f;
    for (const x of $("#segFilter").querySelectorAll("[data-f]")) x.classList.toggle("on", x === b);
    segSig = "";                                   // 强制重算过滤
    renderSegs(store.get().feed || []);
  });
  $("#btnClearSegs").addEventListener("click", async () => {
    try { await api.clear(); } catch (_) {}
    segRows.clear();
    segSig = "__cleared__";
    if (segBody) segBody.innerHTML = "";
    store.set({ feed: [], segs: { A: null, B: null } });
    const empty = $("#segsEmpty"); if (empty) empty.style.display = "block";
    setTx($("#segCount"), "0 句");
  });
  $("#btnMaster").addEventListener("click", () => {
    const c = store.get().cfg || {};
    const anyOn = c.out_on || c.in_on;
    api.chains({ out_on: !anyOn, in_on: !anyOn });
  });

  function renderSub(chain, seg) {
    const box = $("#sub" + chain);
    if (!box) return;
    const src = box.querySelector(".src"), dst = box.querySelector(".dst"), meta = box.querySelector(".meta");
    if (!seg || (!seg.src && !seg.dst)) {
      box.classList.add("empty");
      setTx(src, ""); setTx(dst, chain === "A" ? "对着麦克风说话…" : "等对方说话…"); setTx(meta, "");
      return;
    }
    box.classList.remove("empty");
    setTx(src, seg.src || "");
    setTx(dst, seg.dst || seg.src || "");
    const bits = [];
    if (seg.state) bits.push(seg.state);
    if (seg.e2e_ms) bits.push(Math.round(seg.e2e_ms) + "ms");
    if (seg.engine) bits.push(seg.engine);
    setTx(meta, bits.join(" · "));
  }

  // ---------------- 实时句子表（对齐原前端规格）----------------
  const STATE_TXT = { asr: "识别中", mt: "翻译中", tts: "合成中", play: "播放中", done: "完成", refined: "已校正", drop: "已丢弃", err: "出错" };
  const NOTE_MAP = { "预合成命中": "预合成", "本地草稿": "草稿", "云端校正": "已校正", "字幕上屏": "已上屏", "出声中": "出声中", "回声": "回声" };
  const stateText = (s) => STATE_TXT[s] || s || "–";
  const noteText = (n) => (n ? (NOTE_MAP[n] || n) : "");
  const MAX_ROWS = 400;
  const segRows = new Map();     // id → {tr, cells, data}
  let segFilter = "all";
  let segSig = "";
  const segBody = $("#segBody");

  function cell(tr, cls) { const el = document.createElement("td"); if (cls) el.className = cls; tr.appendChild(el); return el; }
  function createRow(seg) {
    const tr = document.createElement("tr");
    tr.className = "c" + (seg.chain || "A");
    tr.dataset.id = seg.id;
    const c = {};
    c.t = cell(tr, "t"); c.chain = cell(tr, ""); c.src = cell(tr, "src"); c.dst = cell(tr, "dst");
    c.asr = cell(tr, "num"); c.mt = cell(tr, "num"); c.tts = cell(tr, "num");
    c.dur = cell(tr, "num"); c.rtf = cell(tr, "num"); c.note = cell(tr, "note");
    c.chain.innerHTML = '<span class="pill"></span>';
    c.note.innerHTML = '<span class="state-chip"></span><span class="ntx"></span>';
    return { tr, cells: c, data: {} };
  }
  function segClock(ts) {
    const n = Number(ts || 0);
    if (!n) return "";
    const d = new Date(n > 1e11 ? n : n * 1000);   // 后端推毫秒
    return pad2(d.getHours()) + ":" + pad2(d.getMinutes()) + ":" + pad2(d.getSeconds());
  }
  function updateRow(rec, seg, isNew) {
    for (const k in seg) if (seg[k] !== undefined) rec.data[k] = seg[k];
    const d = rec.data, c = rec.cells, tr = rec.tr;
    tr.className = "c" + (d.chain || "A") + " st-" + (d.state || "asr");
    setTx(c.t, segClock(d.ts));
    setTx(c.chain.firstChild, d.chain || "?");
    setTx(c.src, d.src || "…"); c.src.title = d.src || "";
    setTx(c.dst, d.dst || ""); c.dst.title = d.dst || "";
    setTx(c.asr, d.asr_ms ? String(Math.round(d.asr_ms)) : "–");
    setTx(c.mt, d.mt_ms ? String(Math.round(d.mt_ms)) : "–");
    setTx(c.tts, d.tts_ms ? String(Math.round(d.tts_ms)) : "–");
    setTx(c.dur, d.audio_ms ? (d.audio_ms / 1000).toFixed(2) : "–");
    setTx(c.rtf, d.rtf ? Number(d.rtf).toFixed(2) : "–");
    const chip = c.note.children[0], ntx = c.note.children[1];
    setTx(chip, stateText(d.state)); chip.className = "state-chip " + (d.state || "asr");
    const note = noteText(d.note) || (d.echo ? "回声" : "");
    ntx.textContent = note;
    ntx.className = "ntx" + ((d.echo || /回声/.test(note)) ? " echo" : "");
    const show = segFilter === "all" || d.chain === segFilter;
    if (tr.hidden === show) tr.hidden = !show;
    if (!isNew) { tr.classList.remove("flash"); void tr.offsetWidth; tr.classList.add("flash"); }
  }
  function renderSegs(feed) {
    if (!segBody) return;
    // 轻量签名：只有条目/状态/译文长度/延迟变化才动 DOM（10Hz 电平不触发）
    let sig = "";
    for (const sg of feed) sig += sg.id + ":" + (sg.state || "") + ":" + ((sg.dst || "").length) + ":" + (sg.e2e_ms ? 1 : 0) + ":" + Math.round(sg.asr_ms || 0) + ":" + Math.round(sg.mt_ms || 0) + ":" + Math.round(sg.tts_ms || 0) + ";";
    if (sig === segSig) return;
    segSig = sig;
    const seen = new Set();
    for (const sg of feed) {
      seen.add(sg.id);
      let rec = segRows.get(sg.id);
      const isNew = !rec;
      if (isNew) { rec = createRow(sg); segRows.set(sg.id, rec); segBody.insertBefore(rec.tr, segBody.firstChild); }
      updateRow(rec, sg, isNew);
    }
    for (const [id, rec] of Array.from(segRows)) if (!seen.has(id)) { rec.tr.remove(); segRows.delete(id); }
    while (segBody.childElementCount > MAX_ROWS) {
      const last = segBody.lastElementChild;
      if (last && last.dataset.id) segRows.delete(last.dataset.id);
      if (last) last.remove(); else break;
    }
    const empty = $("#segsEmpty");
    if (empty) empty.style.display = segBody.childElementCount ? "none" : "block";
    setTx($("#segCount"), segBody.childElementCount + " 句");
  }

  function update(s) {
    const c = s.cfg || {};
    fillSelect(srcLang, SRC_A, c.src_lang);
    fillSelect(dstLang, DST_A, c.dst_lang);
    fillSelect(inLang, IN_B, c.in_lang);
    fillSelect(subLang, SUB_B, c.sub_lang);

    const outOn = $("#outOn"), inOn = $("#inOn");
    if (outOn && document.activeElement !== outOn) outOn.checked = !!c.out_on;
    if (inOn && document.activeElement !== inOn) inOn.checked = !!c.in_on;

    const micBtn = $("#btnMic");
    micBtn.className = "chip " + (c.mic_on ? "on" : "off");
    setTx(micBtn, c.mic_on ? "麦克风 开" : "麦克风 闭");

    const anyOn = c.out_on || c.in_on;
    const master = $("#btnMaster");
    master.className = "chip primary" + (anyOn ? " stop" : "");
    setTx(master, anyOn ? "全部停止" : "开始转译");

    setTx($("#engA"), (s.asr && s.asr.a) || "");
    setTx($("#engB"), (s.asr && s.asr.b) || "");

    const m = s.metrics || {};
    setTx($("#latA"), m.A && m.A.e2e_p50 != null ? Math.round(m.A.e2e_p50) : "–");
    setTx($("#latB"), m.B && m.B.e2e_p50 != null ? Math.round(m.B.e2e_p50) : "–");

    // 连接状态
    const dot = $("#connDot");
    dot.className = "dot " + (s.conn === "on" ? "on" : s.conn === "retry" ? "" : "off");
    setTx($("#connText"), s.conn === "on" ? "在线 · pid " + (s.pid || "-") : s.conn === "retry" ? "重连中…" : "未连接");

    // 电平
    const lv = s.levels || { mic: -90, loop: -90 };
    const fm = $("#fillMic"), fl = $("#fillLoop");
    if (fm) fm.style.width = levelToPct(lv.mic) + "%";
    if (fl) fl.style.width = levelToPct(lv.loop) + "%";
    setTx($("#dbMic"), Number(lv.mic) <= -89 ? "–∞ dB" : Math.round(lv.mic) + " dB");
    setTx($("#dbLoop"), Number(lv.loop) <= -89 ? "–∞ dB" : Math.round(lv.loop) + " dB");

    // 麦克风失败原因可见（5.1）
    const mw = $("#micWarn");
    if (mw) {
      const reason = (s.mic && s.mic.reason) || "";
      if (reason) { mw.hidden = false; setTx(mw, "⚠ " + reason); }
      else { mw.hidden = true; }
    }

    // 字幕
    renderSub("A", (s.segs || {}).A);
    renderSub("B", (s.segs || {}).B);

    // 识别阈值
    if (document.activeElement !== micGate && c.mic_db != null) micGate.value = String(c.mic_db);
    setTx($("#micGateVal"), (c.mic_db != null ? Number(c.mic_db).toFixed(1) : "–") + " dB");

    // 事件流（实时句子表）
    renderSegs(s.feed || []);
  }

  store.subscribe(update);
  return {};
}
