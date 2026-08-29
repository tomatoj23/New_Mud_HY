import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it } from "vitest";

import {
  GameSocketError,
  type GameSocket,
  type SessionSummary,
  type SocketCloseReason,
} from "../src/api/game-socket";
import { createSessionStore } from "../src/stores/session";

interface FakeSocket extends GameSocket {
  connectCalls: number;
  closeCalls: number;
  closeReasons: SocketCloseReason[];
  seenAccessTokens: string[];
  errorCode: string | null;
  summary: SessionSummary;
}

function createFakeSocket(): FakeSocket {
  return {
    connectCalls: 0,
    closeCalls: 0,
    closeReasons: [],
    seenAccessTokens: [],
    errorCode: null,
    summary: { auth_session_id: "session-1", game_account_id: "account-1" },
    async connect() {
      this.connectCalls += 1;
    },
    async authenticate(accessToken: string) {
      this.seenAccessTokens.push(accessToken);
      if (this.errorCode !== null) {
        throw new GameSocketError(this.errorCode);
      }
      return this.summary;
    },
    close() {
      this.closeCalls += 1;
      this.closeReasons.push("local");
    },
  };
}

describe("sessionStore", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("keeps only the sanitized session summary in memory after authentication", async () => {
    const socket = createFakeSocket();
    const store = createSessionStore(() => socket)();

    await store.open();
    await store.authenticate("access-token-value");

    expect(store.phase).toBe("authenticated");
    expect(store.authSessionId).toBe("session-1");
    expect(store.gameAccountId).toBe("account-1");
    expect(store.lastErrorCode).toBeNull();
  });

  it("never stores the access token or the protocol terminal payload", async () => {
    const socket = createFakeSocket();
    const store = createSessionStore(() => socket)();

    await store.open();
    await store.authenticate("access-token-value");

    // 访问凭据只经过请求参数，不进入任何持久化状态。
    expect(Object.keys(store.$state)).not.toContain("accessToken");
    expect(JSON.stringify(store.$state)).not.toContain("access-token-value");
    expect(socket.seenAccessTokens).toEqual(["access-token-value"]);
  });

  it("records a stable error code without leaking session internals", async () => {
    const socket = createFakeSocket();
    socket.errorCode = "TOKEN_INVALID";
    const store = createSessionStore(() => socket)();

    await store.open();
    await expect(store.authenticate("access-token-value")).rejects.toThrow(GameSocketError);

    expect(store.phase).toBe("connected");
    expect(store.authSessionId).toBeNull();
    expect(store.lastErrorCode).toBe("TOKEN_INVALID");
    expect(JSON.stringify(store.$state)).not.toContain("access-token-value");
  });

  it("clears the authenticated summary when the connection closes", async () => {
    const socket = createFakeSocket();
    const store = createSessionStore(() => socket)();

    await store.open();
    await store.authenticate("access-token-value");
    store.close();

    expect(socket.closeCalls).toBe(1);
    expect(store.phase).toBe("disconnected");
    expect(store.authSessionId).toBeNull();
    expect(store.gameAccountId).toBeNull();
  });

  it("drops the binding when the socket reports a sequence gap", async () => {
    const socket = createFakeSocket();
    const store = createSessionStore(() => socket)();

    await store.open();
    await store.authenticate("access-token-value");
    // 序号缺口要求客户端重建连接并重新认证，不能继续沿用旧绑定。
    socket.onClose?.("sequence_gap");

    expect(store.phase).toBe("disconnected");
    expect(store.authSessionId).toBeNull();
    expect(store.lastErrorCode).toBe("SEQUENCE_GAP");
  });
});
