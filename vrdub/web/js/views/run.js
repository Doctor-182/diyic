/* 运行层（批次 4）：正面主屏 —— A/B 开关、语向、电平、大字幕。
   C 链（OCR）按约定不做。 */
import { api } from "../api.js";
import { $, setTx, clamp } from "../util.js";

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
  if (cur != null && el.value !== String(cur)) el.value = String(cur);
}

function levelToPct(db) {
  // -90dB → 0%，0dB → 100%
  return clamp(((Number(db) + 90) / 90) * 100, 0, 100);
}

export function initRun(store) {
  const latest = { A: null, B: null };

  // ---- 语向下拉 ----
  const srcLang = $("#srcLang"), dstLang = $("#dstLang"), inLang = $("#inLang"), subLang = $("#subLang");
  srcLang.addEventListener("change", () => api.cfg({ src_lang: srcLang.value }));
  dstLang.addEventListener("change", () => api.cfg({ dst_lang: dstLang.value }));
  inLang.addEventListener("change", () => api.cfg({ in_lang: inLang.value }));
  subLang.addEventListener("change", () => api.cfg({ sub_lang: subLang.value }));

  // ---- 开关 ----
  $("#outOn").addEventListener("change", (e) => api.chains({ out_on: e.target.checked }));
  $("#inOn").addEventListener("change", (e) => api.chains({ in_on: e.target.checked }));
  $("#btnMic").addEventListener("click", () => {
    const on = !store.get().cfg.mic_on;
    api.mic(on);
  });
  $("#btnMaster").addEventListener("click", () => {
    const c = store.get().cfg;
    const anyOn = c.out_on || c.in_on;
    api.chains({ out_on: !anyOn, in_on: !anyOn });
  });

  function renderSub(chain) {
    const box = $("#sub" + chain);
    if (!box) return;
    const seg = latest[chain];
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

  function pickLatest(list) {
    for (const s of list || []) {
      if (s.chain === "A" && !latest.A) latest.A = s;
      if (s.chain === "B" && !latest.B) latest.B = s;
    }
  }

  function update(s) {
    const c = s.cfg || {};
    fillSelect(srcLang, SRC_A, c.src_lang);
    fillSelect(dstLang, DST_A, c.dst_lang);
    fillSelect(inLang, IN_B, c.in_lang);
    fillSelect(subLang, SUB_B, c.sub_lang);

    const outOn = $("#outOn"), inOn = $("#inOn");
    if (outOn) outOn.checked = !!c.out_on;
    if (inOn) inOn.checked = !!c.in_on;

    const micBtn = $("#btnMic");
    micBtn.className = "chip " + (c.mic_on ? "on" : "off");
    setTx(micBtn, c.mic_on ? "麦克风 开" : "麦克风 闭");

    const master = $("#btnMaster");
    const anyOn = c.out_on || c.in_on;
    master.className = "chip primary" + (anyOn ? " stop" : "");
    setTx(master, anyOn ? "全部停止" : "开始转译");

    setTx($("#engA"), (s.asr && s.asr.a) || "");
    setTx($("#engB"), (s.asr && s.asr.b) || "");

    // 延迟（metrics）
    const m = s.metrics || {};
    setTx($("#latA"), m.A && m.A.e2e_p50 != null ? Math.round(m.A.e2e_p50) : "–");
    setTx($("#latB"), m.B && m.B.e2e_p50 != null ? Math.round(m.B.e2e_p50) : "–");

    renderSub("A"); renderSub("B");
  }

  // 首次用 /api/state 的 last 回填
  function seed(s) {
    if (!latest.A && !latest.B) pickLatest(s.last);
  }

  return { update, seed, onSeg(seg) {
    if (seg && (seg.chain === "A" || seg.chain === "B")) { latest[seg.chain] = seg; renderSub(seg.chain); }
  }, onLevel(lv) {
    const mic = lv.mic, loop = lv.loop;
    const fm = $("#fillMic"), fl = $("#fillLoop");
    if (fm) fm.style.width = levelToPct(mic) + "%";
    if (fl) fl.style.width = levelToPct(loop) + "%";
    setTx($("#dbMic"), Number(mic) <= -89 ? "–∞ dB" : Math.round(mic) + " dB");
    setTx($("#dbLoop"), Number(loop) <= -89 ? "–∞ dB" : Math.round(loop) + " dB");
  } };
}
