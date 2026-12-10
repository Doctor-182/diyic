/* 事件通道（批次 4.3）：每标签页一条 EventSource，删掉旧的多标签选主/心跳/看门狗。
   事件类型：hello / level{mic,loop,gate} / hb / seg{seg} / st{cfg,metrics} / mic / clear / log。 */
export function connect(onEvent, onConn) {
  let es = null;
  let retryTimer = 0;
  let closed = false;

  function open() {
    if (closed) return;
    try {
      es = new EventSource("/api/events");
    } catch (e) {
      onConn && onConn("retry");
      retryTimer = setTimeout(open, 2000);
      return;
    }
    es.onopen = () => onConn && onConn("on");
    es.onmessage = (e) => {
      try { onEvent(JSON.parse(e.data)); } catch (_) { /* 忽略坏帧 */ }
    };
    es.onerror = () => {
      onConn && onConn("retry");
      // EventSource 只在网络错误时按 retry:3000 原生重连；服务端回非 200（重启/端口占用）
      // 时它会停在 CLOSED，需要自己再排一条。
      if (es && es.readyState === 2) {
        clearTimeout(retryTimer);
        retryTimer = setTimeout(open, 2000);
      }
    };
  }
  open();

  return {
    close() { closed = true; clearTimeout(retryTimer); if (es) es.close(); },
  };
}
