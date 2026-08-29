from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from new_mud.contracts.generated import SessionStatesConnectionSessionStates


@dataclass(frozen=True)
class LocalTerminal:
    """连接本地终结记录。

    `session.authenticate` 只按 `(connection_session_id, request_id)` 去重，
    不写入认证后的全局终结记录。见 `11_PROTOCOL_CATALOG.md` 第 4 节。
    """

    canonical_hash: str
    auth_session_id: str
    payload: dict[str, object]


@dataclass
class ConnectionSession:
    """一条物理 WebSocket 的运行时表示。

    只存在于内存：连接关闭后销毁，不为恢复连接创建持久主表。
    它绑定零个或一个 AuthSession，绑定零个或一个当前 Presence。
    """

    connection_session_id: str
    state: SessionStatesConnectionSessionStates = SessionStatesConnectionSessionStates.OPENING
    seq: int = 0
    auth_session_id: str | None = None
    game_account_id: str | None = None
    user_id: str | None = None
    local_terminals: dict[str, LocalTerminal] = field(default_factory=dict)

    def mark_active(self) -> None:
        self.state = SessionStatesConnectionSessionStates.ACTIVE

    def mark_closing(self) -> None:
        self.state = SessionStatesConnectionSessionStates.CLOSING

    def mark_closed(self) -> None:
        self.state = SessionStatesConnectionSessionStates.CLOSED

    def reserve_seq(self) -> int:
        """分配下一个应用信封序号。

        `seq` 从 1 开始，逐应用信封严格递增，不跨连接复用。
        """
        self.seq += 1
        return self.seq

    def bind_auth_session(
        self,
        *,
        auth_session_id: str,
        game_account_id: str,
        user_id: str,
    ) -> None:
        self.auth_session_id = auth_session_id
        self.game_account_id = game_account_id
        self.user_id = user_id

    @property
    def is_authenticated(self) -> bool:
        return self.auth_session_id is not None

    def remember_terminal(self, request_id: str, terminal: LocalTerminal) -> None:
        self.local_terminals[request_id] = terminal

    def terminal_for(self, request_id: str) -> LocalTerminal | None:
        """返回该请求 id 的连接本地终结记录。

        调用方自行比较 hash，以区分“同 hash 重放”与“同 id 不同 hash 冲突”。
        """
        return self.local_terminals.get(request_id)


class ConnectionSessionRegistry:
    """进程内 ConnectionSession 索引。

    group 与连接索引都是运行时路由索引，不是持久事实源。
    """

    def __init__(self) -> None:
        self._sessions: dict[str, ConnectionSession] = {}

    def create(self) -> ConnectionSession:
        session = ConnectionSession(connection_session_id=uuid.uuid4().hex)
        self._sessions[session.connection_session_id] = session
        return session

    def get(self, connection_session_id: str) -> ConnectionSession | None:
        return self._sessions.get(connection_session_id)

    def discard(self, connection_session_id: str) -> None:
        self._sessions.pop(connection_session_id, None)


_REGISTRY = ConnectionSessionRegistry()


def get_connection_session_registry() -> ConnectionSessionRegistry:
    return _REGISTRY
