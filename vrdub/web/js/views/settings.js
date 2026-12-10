/* 设置抽屉（批次 4 架构重做）：
   核心原则——结构只渲染一次（打开/切标签），store 变更时只「就地同步值」且跳过聚焦元素，
   绝不整块 innerHTML 重建（否则打字/下拉会被每 3 秒的 metrics 轮询清空 = 不可用）。
   控件由 params.js 的行规格数据驱动。 */
import { api } from "../api.js";
import { $, $$, setTx, esc } from "../util.js";
import { TABS } from "../params.js";

export function initSettings(store) {
  const drawer = $("#drawer"), mask = $("#mask"), tabsEl = $("#tabs"), pane = $("#pane");
  let active = TABS[0].id;
  let devSig = "";
  let spkSig = "";

  tabsEl.innerHTML = TABS.map((t) => `<button class="tab" data-tab="${t.id}">${t.label}</button>`).join("");
  tabsEl.addEventListener("click", (e) => {
    const b = e.target.closest("[data-tab]");
    if (b) { active = b.dataset.tab; render(); }
  });
  $("#btnSettings").addEventListener("click", () => { drawer.classList.add("open"); mask.classList.add("on"); render(); });
  $("#btnClose").addEventListener("click", close);
  mask.addEventListener("click", close);
  function close() { drawer.classList.remove("open"); mask.classList.remove("on"); }

  // cfg 绑定控件：委托写回（只挂一次；pane 结构变化不重挂）
  pane.addEventListener("change", (e) => {
    const el = e.target.closest("[data-cfg]");
    if (!el) return;
    const k = el.dataset.cfg;
    let v;
    if (el.type === "checkbox") v = el.checked;
    else if (el.type === "range" || el.type === "number") v = Number(el.value);
    else v = el.value;
    showVal(el);
    api.cfg({ [k]: v });
  });
  // 分人名单：存/删（委托，一次挂）
  pane.addEventListener("click", (e) => {
    const save = e.target.closest("[data-spksave]");
    const del = e.target.closest("[data-spkdel]");
    if (save) {
      const id = save.dataset.spksave;
      const inp = pane.querySelector(`[data-spkname="${id}"]`);
      api.spk({ action: "name", id: Number(id), name: inp ? inp.value : "" })
        .then((r) => store.set({ spk: r.spk || {} })).catch(() => {});
    } else if (del) {
      const id = del.dataset.spkdel;
      api.spk({ action: "forget", id: Number(id) })
        .then((r) => store.set({ spk: r.spk || {} })).catch(() => {});
    }
  });

  function showVal(el) {
    const disp = pane.querySelector(`[data-val="${el.dataset.cfg}"]`);
    if (!disp) return;
    const dec = Number(el.dataset.dec || 0), unit = el.dataset.unit || "";
    setTx(disp, Number(el.value).toFixed(dec) + (unit === "%" ? "%" : (unit ? " " + unit : "")));
  }

  function rowHtml(r) {
    switch (r.t) {
      case "title": return `<div class="secTitle">${esc(r.text)}</div>`;
      case "note": return `<div class="note">${esc(r.text)}</div>`;
      case "select": return `<div class="row"><label>${esc(r.label)}</label><select data-cfg="${r.k}">${(r.options || []).map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join("")}</select></div>`;
      case "check": return `<label class="row"><label>${esc(r.label)}</label><span class="spacer"></span><label class="sw"><input type="checkbox" data-cfg="${r.k}"><i></i></label></label>`;
      case "range": return `<div class="row"><label>${esc(r.label)}</label><input type="range" data-cfg="${r.k}" min="${r.min}" max="${r.max}" step="${r.step}" data-dec="${r.dec || 0}" data-unit="${esc(r.unit || "")}"><span class="val" data-val="${r.k}"></span></div>`;
      case "text": return `<div class="row"><label>${esc(r.label)}</label><input type="text" data-cfg="${r.k}"></div>`;
      case "textarea": return `<textarea data-cfg="${r.k}" rows="${r.rows || 4}" style="width:100%;background:var(--panel2);border:1px solid var(--line);border-radius:8px;color:var(--text);padding:8px"></textarea>`;
      case "dev": return `<div class="row"><label>${esc(r.label)}</label><select data-cfg="${r.k}" data-dev="${r.kind}"></select></div>`;
      case "button": return `<div class="row"><span class="spacer"></span><button id="${r.id}">${esc(r.label)}</button></div>`;
      case "custom": return `<div data-custom="${r.id}"></div>`;
      default: return "";
    }
  }

  // 结构渲染（只在打开/切标签时；设备/音色选项在 sync 里就地填）
  function render() {
    const tab = TABS.find((t) => t.id === active) || TABS[0];
    for (const b of tabsEl.querySelectorAll(".tab")) b.classList.toggle("on", b.dataset.tab === active);
    pane.className = "pane on";          // 必须：CSS 里 .pane 默认 display:none，要 .on 才可见
    pane.innerHTML = tab.rows.map(rowHtml).join("");
    devSig = "";
    buildCustom();
    wire();
    sync(store.get(), true);
  }

  // 自定义区（结构一次，内容在 sync 里就地更新）
  function buildCustom() {
    const key = pane.querySelector('[data-custom="key"]');
    if (key) key.innerHTML = `<div class="note" data-role="keyStatus">…</div>`
      + `<div class="row"><label>Key</label><input type="text" id="inKey" placeholder="sk-..."></div>`
      + `<div class="row"><label>端点(可选)</label><input type="text" id="inHost" placeholder="留空用默认"></div>`
      + `<div class="row"><span class="spacer"></span><button id="btnSaveKey">保存并自检</button></div>`;
    const logs = pane.querySelector('[data-custom="logs"]');
    if (logs) logs.innerHTML = `<div class="logs" data-role="logs"></div>`;
    const sys = pane.querySelector('[data-custom="sys"]');
    if (sys) sys.innerHTML = `<div class="note" data-role="sysInfo"></div>`
      + `<div class="secTitle">延迟（A / B）</div><div class="note" data-role="sysLat"></div>`
      + `<div class="row"><span class="spacer"></span><button id="btnQuit">退出后端</button></div>`;
    const send = pane.querySelector('[data-custom="send"]');
    if (send) send.innerHTML =
      `<textarea id="txtInput" rows="2" placeholder="打一句中文（PTT 出的字会填这里，可先改错字再发）" style="width:100%;background:var(--panel2);border:1px solid var(--line);border-radius:8px;color:var(--text);padding:8px"></textarea>`
      + `<div class="row"><label class="mini"><input type="checkbox" id="txtTts" checked> 念出来</label>`
      + `<label class="mini"><input type="checkbox" id="txtCb" checked> 发聊天框</label>`
      + `<span class="spacer"></span><button id="btnPtt" class="chip">🎙 按住说话</button>`
      + `<button id="btnSend" class="chip primary">发送</button></div>`
      + `<div class="note" data-role="sendRes"></div>`;
    const spk = pane.querySelector('[data-custom="spk"]');
    if (spk) spk.innerHTML = `<div data-role="spkList"></div><div class="row"><span class="spacer"></span><button id="btnSpkReset">全清</button></div>`;
  }

  function wire() {
    const on = (id, fn) => { const el = $("#" + id); if (el) el.addEventListener("click", fn); };
    on("btnRescan", async () => { try { await api.devices(); } catch (e) { alert(e.message); } });
    on("btnTtsTest", async () => {
      try { const r = await api.ttsTest(); alert("首包 " + Math.round(r.first_ms || 0) + "ms / 共 " + Math.round(r.total_ms || 0) + "ms"); }
      catch (e) { alert(e.message); }
    });
    on("btnSaveKey", async () => {
      const key = ($("#inKey") || {}).value || "", host = ($("#inHost") || {}).value || "";
      if (!key && !host) { alert("填 key 或端点"); return; }
      try { store.set({ env: await api.setEnv({ key, host }) }); } catch (e) { alert(e.message); }
    });
    on("btnQuit", async () => { if (confirm("退出后端？")) await api.quit(); });
    on("btnSend", async () => {
      const el = $("#txtInput"); const text = el ? el.value.trim() : "";
      if (!text) return;
      const res = pane.querySelector('[data-role="sendRes"]');
      const tts = $("#txtTts") ? $("#txtTts").checked : true;
      const cb = $("#txtCb") ? $("#txtCb").checked : true;
      try {
        const r = await api.textSend({ text, tts, chatbox: cb });
        setTx(res, r && r.ok ? ("已发：" + (r.dst || text)) : ("失败：" + ((r && r.err) || "?")));
        if (r && r.ok && el) el.value = "";
      } catch (e) { setTx(res, "失败：" + e.message); }
    });
    const ptt = $("#btnPtt");
    if (ptt) {
      const start = async () => { ptt.dataset.hold = "1"; setTx(ptt, "● 录音中…松手出字"); try { await api.ptt({ action: "start" }); } catch (_) {} };
      const stop = async () => {
        if (ptt.dataset.hold !== "1") return; ptt.dataset.hold = "";
        setTx(ptt, "识别中…");
        const res = pane.querySelector('[data-role="sendRes"]');
        try {
          const r = await api.ptt({ action: "stop" });
          if (r && r.ok && r.text) { const el = $("#txtInput"); if (el) { el.value = r.text; el.focus(); } setTx(res, "识别到：" + r.text); }
          else setTx(res, "没识别到字");
        } catch (e) { setTx(res, "识别失败：" + e.message); }
        setTx(ptt, "🎙 按住说话");
      };
      ptt.addEventListener("mousedown", start); ptt.addEventListener("mouseup", stop);
      ptt.addEventListener("mouseleave", stop);
      ptt.addEventListener("touchstart", (e) => { e.preventDefault(); start(); });
      ptt.addEventListener("touchend", (e) => { e.preventDefault(); stop(); });
    }
    on("btnSpkReset", async () => { try { const r = await api.spk({ action: "reset" }); store.set({ spk: r.spk || {} }); } catch (_) {} });
  }

  // 就地同步：更新值，跳过聚焦元素（不打断输入/下拉）
  function sync(s, force) {
    if (!drawer.classList.contains("open")) return;
    const c = s.cfg || {};
    // 设备下拉：仅当设备表结构变化才重建选项
    const d = s.devices || {};
    const sig = JSON.stringify([d.input, d.output, d.loop]);
    const rebuildDev = sig !== devSig;
    if (rebuildDev) devSig = sig;
    for (const el of $$("[data-cfg]", pane)) {
      const k = el.dataset.cfg;
      const focused = document.activeElement === el;
      if (el.tagName === "SELECT" && el.dataset.dev && rebuildDev) {
        const list = d[el.dataset.dev] || [];
        el.innerHTML = `<option value="-1">自动</option>` + list.map((x) => `<option value="${x.i}">#${x.i} ${esc(x.name)}</option>`).join("");
      }
      if (el.tagName === "SELECT" && k === "voice") {
        const vs = s.voices || [];
        const vsig = vs.map((v) => v.id).join("|");
        if (el.dataset.sig !== vsig) {
          el.innerHTML = vs.map((v) => `<option value="${esc(v.id)}">${esc(v.name || v.id)}</option>`).join("");
          el.dataset.sig = vsig;
        }
      }
      if (focused && !force) continue;         // 关键：不动正在操作的控件
      if (!(k in c)) continue;
      const v = c[k];
      if (el.type === "checkbox") el.checked = !!v;
      else if (el.type === "range") { el.value = String(v); showVal(el); }
      else el.value = String(v);
    }
    // 自定义区就地更新
    const env = s.env || {};
    setTx(pane.querySelector('[data-role="keyStatus"]'),
      `状态：${env.has_key ? "已配置（…" + (env.tail || "") + "）" : "未配置"} · 探测 ${env.probe || "未测"} · 端点 ${env.host || ""}`);
    const logsBox = pane.querySelector('[data-role="logs"]');
    if (logsBox) logsBox.innerHTML = (s.logs || []).map((l) => `<div class="lv-${esc(l.lv)}">[${esc(l.tag || "")}] ${esc(l.msg)}</div>`).join("");
    const m = s.metrics || {};
    setTx(pane.querySelector('[data-role="sysInfo"]'),
      `版本 ${s.ver || ""} · pid ${s.pid || "-"} · 运行 ${Math.round(s.uptime_s || 0)}s`);
    setTx(pane.querySelector('[data-role="sysLat"]'),
      `A p50 ${m.A ? Math.round(m.A.e2e_p50 || 0) : "-"} / p90 ${m.A ? Math.round(m.A.e2e_p90 || 0) : "-"} ms · `
      + `B p50 ${m.B ? Math.round(m.B.e2e_p50 || 0) : "-"} / p90 ${m.B ? Math.round(m.B.e2e_p90 || 0) : "-"} ms`);

    // 分人名单：只在 id/名字变化时重建，且避开正在输入
    const spkListEl = pane.querySelector('[data-role="spkList"]');
    if (spkListEl) {
      const rows = (s.spk && s.spk.list) || [];
      const sig = rows.map((r) => r.id + ":" + (r.name || "")).join("|");
      if (sig !== spkSig && !spkListEl.contains(document.activeElement)) {
        spkSig = sig;
        spkListEl.innerHTML = rows.length ? rows.map((r) =>
          `<div class="row spkRow"><label>#${r.id}</label><span class="s">${esc((r.last || "").slice(0, 18))}</span>`
          + `<input type="text" data-spkname="${r.id}" value="${esc(r.name || "")}" placeholder="名字" style="flex:1;min-width:56px">`
          + `<button data-spksave="${r.id}">存</button><button data-spkdel="${r.id}">删</button></div>`
        ).join("") : `<div class="note">还没有识别到的说话人（B 链出字后自动编号）。</div>`;
      }
    }
  }

  store.subscribe((s) => sync(s, false));
  return {};
}
