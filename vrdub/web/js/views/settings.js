/* 设置抽屉（批次 4）：设备/引擎/音色/人设/浮窗/密钥/日志/系统。
   cfg 绑定控件统一用 data-cfg，由一个委托监听器写回后端，DRY。 */
import { api } from "../api.js";
import { $, setTx, esc } from "../util.js";

const TABS = [
  { id: "dev", label: "设备" }, { id: "eng", label: "引擎" }, { id: "voice", label: "音色" },
  { id: "persona", label: "人设" }, { id: "hud", label: "浮窗" }, { id: "key", label: "密钥" },
  { id: "logs", label: "日志" }, { id: "sys", label: "系统" },
];

const ENGINES = [["hybrid", "混合（本地先出+云端校）"], ["local", "本地"], ["cloud", "云端"],
  ["sv", "SenseVoice（本地·0显存）"], ["qwen17", "GGUF 1.7B"], ["qwen06", "GGUF 0.6B"], ["fun", "Fun-ASR"]];
const TTS = [["cloud", "云端"], ["local", "本地 llama-tts"], ["piper", "本地 Piper"]];
const CARDS = [["natural", "自然口语"], ["teto", "活泼"], ["polite", "敬语"]];
const STYLES = [["card", "卡片"], ["plain", "纯描边"], ["bar", "色条"], ["neon", "发光"]];

function devOptions(list, cur) {
  const opts = [`<option value="-1">自动</option>`];
  for (const d of list || []) opts.push(`<option value="${d.i}">#${d.i} ${esc(d.name)}</option>`);
  return opts.join("");
}
function sel(key, pairs, cur) {
  const o = pairs.map(([v, l]) => `<option value="${v}">${l}</option>`).join("");
  return `<select data-cfg="${key}">${o}</select>`;
}
function chk(key, label) { return `<label class="row"><label>${label}</label><span class="spacer"></span><label class="sw"><input type="checkbox" data-cfg="${key}"><i></i></label></label>`; }
function rng(key, label, min, max, step, val) {
  return `<div class="row"><label>${label}</label><input type="range" min="${min}" max="${max}" step="${step}" data-cfg="${key}" value="${val}"><span class="val" data-val="${key}">${val}</span></div>`;
}
function txt(key, label, val) { return `<div class="row"><label>${label}</label><input type="text" data-cfg="${key}" value="${esc(val || "")}"></div>`; }

export function initSettings(store) {
  const drawer = $("#drawer"), mask = $("#mask"), tabsEl = $("#tabs"), pane = $("#pane");
  let active = "dev";
  let env = null;
  let logs = [];

  tabsEl.innerHTML = TABS.map((t) => `<button class="tab" data-tab="${t.id}">${t.label}</button>`).join("");
  tabsEl.addEventListener("click", (e) => {
    const b = e.target.closest("[data-tab]");
    if (b) { active = b.dataset.tab; render(); }
  });

  function open() { drawer.classList.add("open"); mask.classList.add("on"); render(); }
  function close() { drawer.classList.remove("open"); mask.classList.remove("on"); }
  $("#btnSettings").addEventListener("click", open);
  $("#btnClose").addEventListener("click", close);
  mask.addEventListener("click", close);

  // cfg 绑定控件：委托写回
  pane.addEventListener("change", (e) => {
    const el = e.target.closest("[data-cfg]");
    if (!el) return;
    const key = el.dataset.cfg;
    let v;
    if (el.type === "checkbox") v = el.checked;
    else if (el.type === "range" || el.type === "number") v = Number(el.value);
    else v = el.value;
    api.cfg({ [key]: v });
    const disp = pane.querySelector(`[data-val="${key}"]`);
    if (disp) setTx(disp, String(v));
  });

  function render() {
    for (const b of tabsEl.querySelectorAll(".tab")) b.classList.toggle("on", b.dataset.tab === active);
    const s = store.get();
    const c = s.cfg || {};
    const d = s.devices || {};
    let h = "";
    if (active === "dev") {
      h = `<div class="secTitle">输入 / 输出</div>`
        + `<div class="row"><label>麦克风</label><select data-cfg="mic_dev">${devOptions(d.input, c.mic_dev)}</select></div>`
        + `<div class="row"><label>输出（给VRChat）</label><select data-cfg="out_dev">${devOptions(d.output, c.out_dev)}</select></div>`
        + `<div class="row"><label>我的监听</label><select data-cfg="mon_dev">${devOptions(d.output, c.mon_dev)}</select></div>`
        + `<div class="secTitle">B 链来源</div>`
        + `<div class="row"><label>来源</label>${sel("loop_src", [["process", "进程回环（只听VRChat）"], ["device", "设备回环"]], c.loop_src)}</div>`
        + txt("loop_proc", "进程名", c.loop_proc)
        + `<div class="row"><label>回环设备</label><select data-cfg="loop_dev">${devOptions(d.loop, c.loop_dev)}</select></div>`
        + `<div class="row"><span class="spacer"></span><button id="btnRescan">刷新设备</button></div>`;
    } else if (active === "eng") {
      h = `<div class="secTitle">识别引擎</div>`
        + `<div class="row"><label>A 链（我说）</label>${sel("asr_engine_a", ENGINES, c.asr_engine_a)}</div>`
        + `<div class="row"><label>B 链（对方）</label>${sel("asr_engine_b", ENGINES, c.asr_engine_b)}</div>`
        + `<div class="secTitle">合成引擎</div>`
        + `<div class="row"><label>TTS</label>${sel("tts_engine", TTS, c.tts_engine)}</div>`
        + `<div class="note">切档即时生效；GGUF 档换模型时显存看门会先判断装不装得下。</div>`;
    } else if (active === "voice") {
      const vs = (s.voices || []).map((v) => `<option value="${esc(v.id)}">${esc(v.name || v.id)}</option>`).join("");
      h = `<div class="row"><label>音色</label><select data-cfg="voice">${vs}</select></div>`
        + `<div class="row"><span class="spacer"></span><button id="btnTtsTest">试听一句</button></div>`
        + `<div class="note">克隆音色在原「音色」卡；这里先保留选择与试听。</div>`;
    } else if (active === "persona") {
      h = `<div class="row"><label>人设卡</label>${sel("card", CARDS, c.card)}</div>`
        + `<div class="secTitle">自定义口吻（只影响 A 链）</div>`
        + `<textarea data-cfg="persona_custom" rows="5" style="width:100%;background:var(--panel2);border:1px solid var(--line);border-radius:8px;color:var(--text);padding:8px">${esc(c.persona_custom || "")}</textarea>`;
    } else if (active === "hud") {
      h = chk("hud_on", "字幕浮窗") + rng("hud_alpha", "不透明度", 20, 100, 1, c.hud_alpha)
        + rng("hud_scale", "大小", 60, 200, 1, c.hud_scale) + rng("hud_rows", "行数", 1, 30, 1, c.hud_rows)
        + `<div class="secTitle">弹幕</div>` + chk("danmaku", "弹幕浮窗")
        + rng("danmaku_scale", "弹幕大小", 60, 200, 1, c.danmaku_scale)
        + rng("danmaku_alpha", "弹幕透明度", 40, 100, 1, c.danmaku_alpha)
        + `<div class="row"><label>样式</label>${sel("danmaku_style", STYLES, c.danmaku_style)}</div>`
        + chk("danmaku_src", "副行显示原文") + chk("chatbox_on", "OSC chatbox（A链）");
    } else if (active === "key") {
      const e = env || {};
      h = `<div class="note">状态：${e.has_key ? "已配置（…" + esc(e.tail || "") + "）" : "未配置"} · 探测 ${esc(e.probe || "未测")}</div>`
        + `<div class="note">端点：${esc(e.host || "")}</div>`
        + `<div class="row"><label>Key</label><input type="text" id="inKey" placeholder="sk-..."></div>`
        + `<div class="row"><label>端点(可选)</label><input type="text" id="inHost" placeholder="留空用默认"></div>`
        + `<div class="row"><span class="spacer"></span><button id="btnSaveKey">保存并自检</button></div>`;
    } else if (active === "logs") {
      h = `<div class="logs" id="logsBox">${logs.map((l) => `<div class="lv-${esc(l.lv)}">[${esc(l.tag || "")}] ${esc(l.msg)}</div>`).join("")}</div>`;
    } else if (active === "sys") {
      const m = s.metrics || {};
      h = `<div class="note">版本 ${esc(s.ver || "")} · pid ${s.pid || "-"} · 运行 ${Math.round(s.uptime_s || 0)}s</div>`
        + `<div class="secTitle">延迟（A / B）</div>`
        + `<div class="note">A p50 ${m.A ? Math.round(m.A.e2e_p50 || 0) : "-"}ms · p90 ${m.A ? Math.round(m.A.e2e_p90 || 0) : "-"}ms</div>`
        + `<div class="note">B p50 ${m.B ? Math.round(m.B.e2e_p50 || 0) : "-"}ms · p90 ${m.B ? Math.round(m.B.e2e_p90 || 0) : "-"}ms</div>`
        + `<div class="row"><span class="spacer"></span><button id="btnQuit">退出后端</button></div>`;
    }
    pane.innerHTML = h;
    pane.className = "pane on";
    // 选中当前值
    for (const el of pane.querySelectorAll("[data-cfg]")) {
      const key = el.dataset.cfg;
      if (el.type === "checkbox") el.checked = !!c[key];
      else if (c[key] != null) el.value = String(c[key]);
    }
    wireOnce();
  }

  function wireOnce() {
    const on = (id, fn) => { const el = $("#" + id); if (el) el.addEventListener("click", fn); };
    on("btnRescan", async () => { try { await api.devices(); } catch (e) { alert(e.message); } });
    on("btnTtsTest", async () => { try { const r = await api.ttsTest(); alert("首包 " + Math.round(r.first_ms || 0) + "ms / 共 " + Math.round(r.total_ms || 0) + "ms"); } catch (e) { alert(e.message); } });
    on("btnSaveKey", async () => {
      const key = ($("#inKey") || {}).value || "", host = ($("#inHost") || {}).value || "";
      if (!key && !host) { alert("填 key 或端点"); return; }
      try { env = await api.setEnv({ key, host }); render(); } catch (e) { alert(e.message); }
    });
    on("btnQuit", async () => { if (confirm("退出后端？")) { await api.quit(); } });
  }

  return {
    update() { if (drawer.classList.contains("open")) render(); },
    setEnv(e) { env = e; },
    pushLog(l) { logs.push(l); if (logs.length > 200) logs.shift(); if (active === "logs" && drawer.classList.contains("open")) render(); },
    seedLogs(list) { logs = (list || []).slice(-200); },
  };
}
