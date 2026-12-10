/* 控制台 API 封装（批次 4）：同源 fetch；写操作走 POST JSON。
   后端已有 Host/Origin 守卫，同源请求自动带 Origin 放行。 */
async function get(path) {
  const r = await fetch(path, { headers: {} });
  if (!r.ok) throw new Error(path + " → HTTP " + r.status);
  return r.json();
}
async function post(path, body) {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  return r.json();
}

export const api = {
  state: () => get("/api/state"),
  health: () => get("/api/health"),
  devices: () => get("/api/devices"),
  metrics: () => get("/api/metrics"),
  env: () => get("/api/env"),
  cfg: (patch) => post("/api/cfg", patch),
  mic: (on) => post("/api/mic", { on: !!on }),
  chains: (patch) => post("/api/chains", patch),
  setEnv: (patch) => post("/api/env", patch),
  clear: () => post("/api/clear", {}),
  quit: () => post("/api/quit", {}),
  ttsTest: () => post("/api/tts_test", {}),
  textSend: (body) => post("/api/text_send", body),
  ptt: (body) => post("/api/ptt", body || {}),
  spk: (body) => post("/api/spk", body || {}),
  win: (body) => post("/api/win", body || {}),
};
