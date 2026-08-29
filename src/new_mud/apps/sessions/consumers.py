from __future__ import annotations

from typing import Any

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from new_mud.contracts.generated import ProtocolEventTypes, ProtocolRequestTypes

from . import protocol
from .authentication import auth_session_is_active, resolve_auth_session
from .runtime import ConnectionSession, LocalTerminal, get_connection_session_registry


def connection_group(connection_session_id: str) -> str:
    """`conn:{id}` 的运行时 group 名。

    Channels 的 group name 只允许 ASCII 字母数字、连字符、下划线与句点，
    因此以句点代替逻辑命名中的冒号。
    """
    return f"conn.{connection_session_id}"


class GameConsumer(AsyncJsonWebsocketConsumer):
    """/ws/v1/game 的运行时连接入口。

    连接建立后只创建运行时 ConnectionSession；它不创建 Presence，
    也不为恢复连接建立任何持久行。
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.connection_session: ConnectionSession | None = None

    async def connect(self) -> None:
        session = get_connection_session_registry().create()
        self.connection_session = session
        await self.channel_layer.group_add(
            connection_group(session.connection_session_id),
            self.channel_name,
        )
        await self.accept()
        session.mark_active()

    async def disconnect(self, code: int) -> None:
        session = self.connection_session
        if session is None:
            return
        session.mark_closing()
        await self.channel_layer.group_discard(
            connection_group(session.connection_session_id),
            self.channel_name,
        )
        session.mark_closed()
        get_connection_session_registry().discard(session.connection_session_id)
        self.connection_session = None

    async def receive_json(self, content: Any, **kwargs: Any) -> None:
        del kwargs
        session = self.connection_session
        if session is None:
            return
        try:
            outcome = protocol.parse_client_envelope(content)
        except protocol.ProtocolClose as error:
            await self.close(code=error.close_code)
            return
        if isinstance(outcome, protocol.RequestFailure):
            await self._send_failure(session, outcome)
            return
        await self._dispatch(session, outcome)

    async def _dispatch(
        self,
        session: ConnectionSession,
        envelope: protocol.ClientEnvelope,
    ) -> None:
        if envelope.request_type == ProtocolRequestTypes.SESSION_PING.value:
            failure = self._ping_payload_failure(envelope)
            if failure is not None:
                await self._send_failure(session, failure)
                return
            await self._send_succeeded(session, envelope, self._ping_result(envelope))
            return

        if envelope.request_type == ProtocolRequestTypes.SESSION_AUTHENTICATE.value:
            await self._authenticate(session, envelope)
            return

        # 其余请求都要求有效 AuthSession；Presence 与 state.sync 也不例外。
        if not session.is_authenticated:
            await self._send_failure(session, protocol.authentication_required(envelope))
            return
        if envelope.request_type in protocol.PRESENCE_REQUIRED_REQUEST_TYPES:
            await self._send_failure(session, protocol.presence_required(envelope))
            return
        # Presence 生命周期请求由后续票据交付，本票不伪造其行为。
        await self._send_failure(session, protocol.request_type_unsupported(envelope))

    def _ping_payload_failure(
        self,
        envelope: protocol.ClientEnvelope,
    ) -> protocol.RequestFailure | None:
        payload = envelope.payload
        if not payload:
            return None
        if set(payload) == {"nonce"} and isinstance(payload["nonce"], str):
            return None
        return protocol.payload_invalid(envelope)

    def _ping_result(self, envelope: protocol.ClientEnvelope) -> dict[str, object]:
        result: dict[str, object] = {"server_time": protocol.now_timestamp()}
        nonce = envelope.payload.get("nonce")
        if nonce is not None:
            result["nonce"] = nonce
        return result

    async def _authenticate(
        self,
        session: ConnectionSession,
        envelope: protocol.ClientEnvelope,
    ) -> None:
        """绑定 access token 指向的 active AuthSession。

        只接受 access token：refresh token 不进入 WebSocket，payload 只允许
        `{"access_token": ...}`。绑定成功不创建 Presence。
        """
        access_token = envelope.payload.get("access_token")
        if set(envelope.payload) != {"access_token"} or not isinstance(access_token, str):
            await self._send_failure(session, protocol.payload_invalid(envelope))
            return

        # 连接本地幂等优先：同 id 同 hash 是同一逻辑请求的重试，不是新的认证。
        record = session.terminal_for(envelope.request_id)
        if record is not None and record.canonical_hash != envelope.canonical_hash:
            await self._send_failure(session, protocol.request_id_conflict(envelope))
            return
        if (
            record is not None
            and session.is_authenticated
            and session.auth_session_id == record.auth_session_id
        ):
            # 重放必须确认该连接仍绑定到记录中的 active AuthSession。
            still_active = await database_sync_to_async(auth_session_is_active)(
                record.auth_session_id
            )
            if not still_active:
                await self._send_failure(
                    session,
                    protocol.session_revoked(envelope),
                )
                return
            # 仍绑定记录中的 AuthSession：重放成功，不重新广播 session.ready。
            await self._send_succeeded(session, envelope, dict(record.payload))
            return

        if session.is_authenticated:
            await self._send_failure(session, protocol.already_authenticated(envelope))
            return

        outcome = await database_sync_to_async(resolve_auth_session)(
            access_token,
            request_id=envelope.request_id,
            request_type=envelope.request_type,
        )
        if isinstance(outcome, protocol.RequestFailure):
            await self._send_failure(session, outcome)
            return

        auth_session_id = str(outcome.pk)
        session.bind_auth_session(
            auth_session_id=auth_session_id,
            game_account_id=str(outcome.game_account_id),
            user_id=str(outcome.user_id),
        )
        result: dict[str, object] = {
            "auth_session_id": auth_session_id,
            "game_account_id": str(outcome.game_account_id),
        }
        session.remember_terminal(
            envelope.request_id,
            LocalTerminal(
                canonical_hash=envelope.canonical_hash,
                auth_session_id=auth_session_id,
                payload=result,
            ),
        )
        await self._send_succeeded(session, envelope, result)
        await self.send_json(
            protocol.event(
                seq=session.reserve_seq(),
                event_type=ProtocolEventTypes.SESSION_READY.value,
                payload=result,
            )
        )

    async def _send_succeeded(
        self,
        session: ConnectionSession,
        envelope: protocol.ClientEnvelope,
        result: dict[str, object],
    ) -> None:
        await self.send_json(
            protocol.succeeded(
                seq=session.reserve_seq(),
                request_id=envelope.request_id,
                request_type=envelope.request_type,
                result=result,
            )
        )

    async def _send_failure(
        self,
        session: ConnectionSession,
        failure: protocol.RequestFailure,
    ) -> None:
        await self.send_json(
            protocol.failed(
                seq=session.reserve_seq(),
                request_id=failure.request_id,
                request_type=failure.request_type,
                error=failure,
            )
        )
