import { describe, expect, it } from "vitest";

import {
  GameSocketError,
  createGameSocket,
  type SocketCloseReason,
} from "../src/api/game-socket";

class FakeWebSocket {
  static last: FakeWebSocket | null = null;
  readyState = 0;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: (() => void) | null = null;

  constructor(readonly url: string) {
    FakeWebSocket.last = this;
  }

  send(data: string) {
    this.sent.push(data);
  }

  accept() {
    this.readyState = 1;
    this.onopen?.();
  }

  close() {
    this.readyState = 3;
    this.onclose?.();
  }

  emit(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) } as MessageEvent);
  }

  static requestIds() {
    return (FakeWebSocket.last?.sent ?? []).map(
      (frame) => (JSON.parse(frame) as { request_id: string }).request_id,
    );
  }
}

function createHarness() {
  let counter = 0;
  const closeReasons: SocketCloseReason[] = [];
  const socket = createGameSocket({
    url: "ws://test/ws/v1/game",
    socketFactory: (url) => new FakeWebSocket(url) as unknown as WebSocket,
    requestIdFactory: () => `req-${(counter += 1)}`,
  });
  socket.onClose = (reason) => closeReasons.push(reason);
  return { socket, closeReasons };
}

function terminal(requestId: string, seq: number) {
  return {
    version: "1",
    seq,
    ts: "2026-08-29T00:00:00.000Z",
    request_id: requestId,
    type: "request.succeeded",
    payload: {
      request_type: "session.authenticate",
      result: { auth_session_id: "session-1", game_account_id: "account-1" },
    },
  };
}

describe("gameSocket", () => {
  it("reuses the authenticate request id on the same connection", async () => {
    const { socket } = createHarness();
    const connecting = socket.connect();
    FakeWebSocket.last?.accept();
    await connecting;

    const first = socket.authenticate("token");
    FakeWebSocket.last?.emit(terminal("req-1", 1));
    await first;

    const second = socket.authenticate("token");
    FakeWebSocket.last?.emit(terminal("req-1", 2));
    await second;

    // 同一连接重试必须复用原 request id，才能命中服务端连接本地幂等。
    expect(FakeWebSocket.requestIds()).toEqual(["req-1", "req-1"]);
  });

  it("closes the connection when a sequence gap appears", async () => {
    const { socket, closeReasons } = createHarness();
    const connecting = socket.connect();
    FakeWebSocket.last?.accept();
    await connecting;

    const pending = socket.authenticate("token");
    // 期望 seq 为 1，收到 5 说明中间信封丢失。
    FakeWebSocket.last?.emit(terminal("req-1", 5));

    await expect(pending).rejects.toThrow(GameSocketError);
    expect(closeReasons).toEqual(["sequence_gap"]);
  });
});
