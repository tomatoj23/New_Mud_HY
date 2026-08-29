import { defineStore } from "pinia";

import {
  GameSocketError,
  createGameSocket,
  type ConnectionPhase,
  type GameSocket,
  type SessionSummary,
} from "../api/game-socket";

/**
 * 连接与会话状态只存在于内存 store。
 *
 * access token 只作为参数穿过请求边界，永不写入 store；协议终结结果也只取
 * 其中的脱敏摘要，不整体留存。
 */
export function createSessionStore(socketFactory: () => GameSocket = createGameSocket) {
  // socket 实例保存在闭包中：它既不是可序列化状态，也不应被持久化。
  let socket: GameSocket | null = null;

  return defineStore("session", {
    state: () => ({
      phase: "disconnected" as ConnectionPhase,
      authSessionId: null as string | null,
      gameAccountId: null as string | null,
      lastErrorCode: null as string | null,
    }),
    getters: {
      isConnected: (state) => state.phase === "connected" || state.phase === "authenticated",
      isAuthenticated: (state) => state.phase === "authenticated",
    },
    actions: {
      async open() {
        if (socket !== null) {
          return;
        }
        this.phase = "connecting";
        const opened = socketFactory();
        // 序号缺口或远端关闭都让连接失去绑定资格，必须重新建立并重新认证。
        opened.onClose = (reason) => {
          socket = null;
          this.phase = "disconnected";
          this.authSessionId = null;
          this.gameAccountId = null;
          if (reason === "sequence_gap") {
            this.lastErrorCode = "SEQUENCE_GAP";
          }
        };
        await opened.connect();
        socket = opened;
        this.phase = "connected";
        this.lastErrorCode = null;
      },
      async authenticate(accessToken: string): Promise<SessionSummary> {
        if (socket === null) {
          await this.open();
        }
        const opened = socket;
        if (opened === null) {
          throw new GameSocketError("SOCKET_NOT_CONNECTED");
        }
        try {
          const summary = await opened.authenticate(accessToken);
          this.authSessionId = summary.auth_session_id;
          this.gameAccountId = summary.game_account_id;
          this.lastErrorCode = null;
          this.phase = "authenticated";
          return summary;
        } catch (error) {
          // 失败只保留稳定错误码，不保留 token 或终结 payload。
          this.lastErrorCode =
            error instanceof GameSocketError ? error.code : "REQUEST_FAILED";
          this.authSessionId = null;
          this.gameAccountId = null;
          this.phase = "connected";
          throw error;
        }
      },
      close() {
        const opened = socket;
        socket = null;
        opened?.close();
        this.phase = "disconnected";
        this.authSessionId = null;
        this.gameAccountId = null;
      },
    },
  });
}

export const useSessionStore = createSessionStore();
