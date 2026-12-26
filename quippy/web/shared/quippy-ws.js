/**
 * Reconnecting, versioned WebSocket client with heartbeat & acks (Phase 2 & 5).
 */
export class QuippySocket {
  constructor(roomCode, token, { onState, onStatus, onAck, onError } = {}) {
    this.roomCode = roomCode;
    this.token = token;
    this.onState = onState || (() => {});
    this.onStatus = onStatus || (() => {});
    this.onAck = onAck || (() => {});
    this.onError = onError || (() => {});
    this.ws = null;
    this.reqSeq = 1;
    this.backoffMs = 500;
    this.closedByUser = false;
    this.pingTimer = null;
  }

  connect() {
    this.closedByUser = false;
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${proto}//${location.host}/ws/${encodeURIComponent(this.roomCode)}?token=${encodeURIComponent(this.token)}`;
    this.onStatus("connecting");
    this.ws = new WebSocket(url);

    this.ws.onopen = () => {
      this.backoffMs = 500;
      this.onStatus("connected");
      this._startPing();
    };

    this.ws.onmessage = (ev) => {
      let msg;
      try { msg = JSON.parse(ev.data); } catch { return; }
      if (msg.type === "react") {
        this.onReact?.(msg);
      } else if (msg.type === "state") {
        this.onState(msg.data);
      } else if (msg.type === "ack") {
        this.onAck(msg);
      } else if (msg.type === "error") {
        this.onError(msg);
      }
    };

    this.ws.onclose = () => {
      this._stopPing();
      if (this.closedByUser) {
        this.onStatus("disconnected");
        return;
      }
      this.onStatus("reconnecting");
      const delay = this.backoffMs;
      this.backoffMs = Math.min(8000, this.backoffMs * 1.6);
      setTimeout(() => this.connect(), delay);
    };
  }

  send(type, payload = {}) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return null;
    const req_id = `r_${this.reqSeq++}`;
    this.ws.send(JSON.stringify({ v: 1, req_id, type, payload }));
    return req_id;
  }

  close() {
    this.closedByUser = true;
    this._stopPing();
    if (this.ws) this.ws.close();
  }

  _startPing() {
    this._stopPing();
    this.pingTimer = setInterval(() => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(JSON.stringify({ v: 1, type: "ping" }));
      }
    }, 3500);
  }

  _stopPing() {
    if (this.pingTimer) {
      clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
  }
}
