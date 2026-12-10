/* 极简响应式 store（批次 4.2）：一个状态对象 + 订阅，替代旧的 20 个手动 render。 */
export function createStore(initial) {
  let state = initial;
  const subs = new Set();
  function get() { return state; }
  function set(patch) {
    state = (typeof patch === "function") ? patch(state) : { ...state, ...patch };
    subs.forEach((fn) => { try { fn(state); } catch (e) { console.error("[store]", e); } });
  }
  function subscribe(fn) { subs.add(fn); return () => subs.delete(fn); }
  return { get, set, subscribe };
}
