export const GAME_SOCKET_PATH = "/ws/v1/game";

export const PROTOCOL_VERSION = "1";

export type ConnectionPhase =
  | "disconnected"
  | "connecting"
  | "connected"
  | "authenticated";

/** 连接结束的原因；序号缺口必须触发重建，不能继续复用该连接。 */
export type SocketCloseReason = "sequence_gap" | "remote" | "local";

export interface SessionSummary {
  auth_session_id: string;
  game_account_id: string;
}

interface ServerEnvelope {
  version: string;
  seq: number;
  ts: string;
  type: string;
  request_id?: string;
  payload: {
    request_type?: string;
    result?: unknown;
    error?: { code: string; message: string; retryable: boolean };
  };
}

export class GameSocketError extends Error {
  constructor(
    readonly code: string,
    readonly retryable = false,
  ) {
    super(code);
    this.name = "GameSocketError";
  }
}

export interface GameSocket {
  /** 连接被关闭时触发；序号缺口要求客户端重建连接并重新认证。 */
  onClose?: (reason: SocketCloseReason) => void;
  connect(): Promise<void>;
  authenticate(accessToken: string): Promise<SessionSummary>;
  close(): void;
}

export interface GameSocketOptions {
  url?: string;
  socketFactory?: (url: string) => WebSocket;
  requestIdFactory?: () => string;
}

interface PendingRequest {
  resolve: (value: unknown) => void;
  reject: (error: Error) => void;
}

export function gameSocketUrl(): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}${GAME_SOCKET_PATH}`;
}

function defaultRequestId(): string {
  return `req-${crypto.randomUUID()}`;
}

export function createGameSocket(options: GameSocketOptions = {}): GameSocket {
  const url = options.url ?? gameSocketUrl();
  const socketFactory = options.socketFactory ?? ((target: string) => new WebSocket(target));
  const requestIdFactory = options.requestIdFactory ?? defaultRequestId;
  const pending = new Map<string, PendingRequest>();
  let socket: WebSocket | null = null;
  let sequence = 0;
  // 同一连接上重试 authenticate 必须复用原 request id；新连接重新生成。
  let authenticateRequestId: string | null = null;

  function failPending(error: Error): void {
    for (const [, entry] of pending) {
      entry.reject(error);
    }
    pending.clear();
  }

  function teardown(reason: SocketCloseReason): void {
    const opened = socket;
    socket = null;
    failPending(new GameSocketError("SOCKET_CLOSED"));
    opened?.close();
    api.onClose?.(reason);
  }

  function handleEnvelope(raw: unknown): void {
    const envelope = raw as ServerEnvelope;
    if (typeof envelope?.seq !== "number" || typeof envelope?.type !== "string") {
      return;
    }
    // seq 在每个 ConnectionSession 上从 1 开始并严格递增。
    if (envelope.seq !== sequence + 1) {
      // 绑定阶段的序号缺口不能靠补算修复：关闭连接并重新认证。
      failPending(new GameSocketError("SEQUENCE_GAP"));
      teardown("sequence_gap");
      return;
    }
    sequence = envelope.seq;

    const requestId = envelope.request_id;
    if (requestId === undefined) {
      // 领域事件不承担请求终结，也不携带 request_id。
      return;
    }
    const entry = pending.get(requestId);
    if (entry === undefined) {
      return;
    }
    pending.delete(requestId);
    if (envelope.type === "request.succeeded") {
      entry.resolve(envelope.payload.result);
      return;
    }
    const error = envelope.payload.error;
    entry.reject(new GameSocketError(error?.code ?? "REQUEST_FAILED", error?.retryable));
  }

  function request<T>(
    type: string,
    payload: Record<string, unknown>,
    requestId: string,
  ): Promise<T> {
    if (socket === null || socket.readyState !== WebSocket.OPEN) {
      return Promise.reject(new GameSocketError("SOCKET_NOT_CONNECTED"));
    }
    return new Promise<T>((resolve, reject) => {
      pending.set(requestId, { resolve: resolve as (value: unknown) => void, reject });
      socket?.send(
        JSON.stringify({ version: PROTOCOL_VERSION, request_id: requestId, type, payload }),
      );
    });
  }

  const api: GameSocket = {
    connect() {
      return new Promise<void>((resolve, reject) => {
        const opened = socketFactory(url);
        opened.onopen = () => {
          socket = opened;
          sequence = 0;
          authenticateRequestId = null;
          resolve();
        };
        opened.onmessage = (event: MessageEvent) => {
          try {
            handleEnvelope(JSON.parse(String(event.data)));
          } catch {
            // 忽略无法解析的应用信封；协议错误由服务端关闭码终结。
          }
        };
        opened.onerror = () => reject(new GameSocketError("SOCKET_UNAVAILABLE"));
        opened.onclose = () => {
          const wasOpen = socket !== null;
          socket = null;
          failPending(new GameSocketError("SOCKET_CLOSED"));
          if (wasOpen) {
            api.onClose?.("remote");
          }
        };
      });
    },
    async authenticate(accessToken: string) {
      if (authenticateRequestId === null) {
        authenticateRequestId = requestIdFactory();
      }
      return request<SessionSummary>(
        "session.authenticate",
        { access_token: accessToken },
        authenticateRequestId,
      );
    },
    close() {
      teardown("local");
    },
  };

  return api;
}
