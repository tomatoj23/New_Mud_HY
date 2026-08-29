from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from new_mud.apps.content.registry import canonical_sha256
from new_mud.contracts.generated import (
    ProtocolApplicationCloseCodes,
    ProtocolErrorsAuthenticationPresence,
    ProtocolErrorsProtocol,
    ProtocolProtocolVersions,
    ProtocolRequestTypes,
    ProtocolTerminalTypes,
)

PROTOCOL_VERSION: Final[str] = ProtocolProtocolVersions.VALUE_1.value

# 客户端生成、幂等窗口内唯一的 opaque ASCII string。
REQUEST_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")

# 无法提取有效 request_id 时的应用关闭码。
PROTOCOL_ERROR_CLOSE_CODE: Final[int] = int(ProtocolApplicationCloseCodes.VALUE_4400.value)

KNOWN_REQUEST_TYPES: Final[frozenset[str]] = frozenset(
    member.value for member in ProtocolRequestTypes
)

# 除 session.ping 与 session.authenticate 外都要求有效 AuthSession；本集合描述
# 其中依赖活跃 Presence 的成员，认证后尚无 active Presence 时统一失败。
PRESENCE_REQUIRED_REQUEST_TYPES: Final[frozenset[str]] = frozenset(
    {
        ProtocolRequestTypes.PRESENCE_LEAVE.value,
        ProtocolRequestTypes.STATE_SYNC.value,
        ProtocolRequestTypes.ACTION_INVOKE.value,
        ProtocolRequestTypes.UI_ACTIONS_RESOLVE.value,
    }
)


class ProtocolClose(Exception):
    """无法提取 request_id，服务端不能伪造终结响应。"""

    def __init__(self, close_code: int = PROTOCOL_ERROR_CLOSE_CODE) -> None:
        super().__init__("protocol error")
        self.close_code = close_code


class RequestFailure(Exception):
    """可用 `request.failed` 终结的稳定协议错误。"""

    def __init__(
        self,
        code: str,
        *,
        message: str,
        retryable: bool = False,
        details: dict[str, object] | None = None,
        request_id: str = "",
        request_type: str = "",
    ) -> None:
        super().__init__(code)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details if details is not None else {}
        self.request_id = request_id
        self.request_type = request_type


@dataclass(frozen=True)
class ClientEnvelope:
    request_id: str
    request_type: str
    payload: dict[str, Any]
    canonical_hash: str


def _extract_request_id(raw: Any) -> str:
    """提取并验证 request_id。

    畸形到无法提取时抛出 `ProtocolClose`：服务端不能伪造 request_id，
    也不能返回无关联终结结果。
    """
    if not isinstance(raw, dict):
        raise ProtocolClose
    request_id = raw.get("request_id")
    if not isinstance(request_id, str):
        raise ProtocolClose
    if not REQUEST_ID_PATTERN.match(request_id):
        raise ProtocolClose
    return request_id


def parse_client_envelope(raw: object) -> ClientEnvelope | RequestFailure:
    """解析客户端信封。

    无法提取有效 request_id 时抛出 `ProtocolClose`；其余畸形以 `RequestFailure`
    返回，由调用方终结该请求。
    """
    request_id = _extract_request_id(raw)
    envelope: dict[str, Any] = raw if isinstance(raw, dict) else {}
    raw_type = envelope.get("type")
    request_type = raw_type if isinstance(raw_type, str) else ""

    def failure(code: str, message: str) -> RequestFailure:
        return RequestFailure(
            code,
            message=message,
            request_id=request_id,
            request_type=request_type,
        )

    if envelope.get("version") != PROTOCOL_VERSION:
        return failure(
            ProtocolErrorsProtocol.UNSUPPORTED_PROTOCOL_VERSION.value,
            "不支持的协议版本",
        )
    if not isinstance(raw_type, str):
        return failure(ProtocolErrorsProtocol.INVALID_ENVELOPE.value, "请求信封格式无效")
    payload = envelope.get("payload")
    if not isinstance(payload, dict):
        return failure(ProtocolErrorsProtocol.INVALID_ENVELOPE.value, "请求信封格式无效")
    if request_type not in KNOWN_REQUEST_TYPES:
        return failure(
            ProtocolErrorsProtocol.REQUEST_TYPE_UNSUPPORTED.value,
            "不支持的请求类型",
        )
    canonical_hash = canonical_sha256(
        {"version": PROTOCOL_VERSION, "type": request_type, "payload": payload}
    )
    return ClientEnvelope(
        request_id=request_id,
        request_type=request_type,
        payload=payload,
        canonical_hash=canonical_hash,
    )


def now_timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def terminal_envelope(
    *,
    seq: int,
    request_id: str,
    terminal_type: str,
    payload: dict[str, object],
) -> dict[str, object]:
    """终结响应：额外携带顶层 request_id。"""
    return {
        "version": PROTOCOL_VERSION,
        "seq": seq,
        "ts": now_timestamp(),
        "request_id": request_id,
        "type": terminal_type,
        "payload": payload,
    }


def succeeded(
    *,
    seq: int,
    request_id: str,
    request_type: str,
    result: dict[str, object],
) -> dict[str, object]:
    return terminal_envelope(
        seq=seq,
        request_id=request_id,
        terminal_type=ProtocolTerminalTypes.REQUEST_SUCCEEDED.value,
        payload={"request_type": request_type, "result": result},
    )


def failed(
    *,
    seq: int,
    request_id: str,
    request_type: str,
    error: RequestFailure,
) -> dict[str, object]:
    return terminal_envelope(
        seq=seq,
        request_id=request_id,
        terminal_type=ProtocolTerminalTypes.REQUEST_FAILED.value,
        payload={
            "request_type": request_type,
            "error": {
                "code": error.code,
                "message": error.message,
                "retryable": error.retryable,
                "details": error.details,
            },
        },
    )


def event(*, seq: int, event_type: str, payload: dict[str, object]) -> dict[str, object]:
    """领域事件：永远不携带 request_id。"""
    return {
        "version": PROTOCOL_VERSION,
        "seq": seq,
        "ts": now_timestamp(),
        "type": event_type,
        "payload": payload,
    }


def authentication_required(envelope: ClientEnvelope) -> RequestFailure:
    return RequestFailure(
        ProtocolErrorsAuthenticationPresence.AUTH_REQUIRED.value,
        message="当前连接尚未完成认证",
        request_id=envelope.request_id,
        request_type=envelope.request_type,
    )


def presence_required(envelope: ClientEnvelope) -> RequestFailure:
    return RequestFailure(
        ProtocolErrorsAuthenticationPresence.PRESENCE_REQUIRED.value,
        message="当前连接没有活跃的角色控制上下文",
        request_id=envelope.request_id,
        request_type=envelope.request_type,
    )


def already_authenticated(envelope: ClientEnvelope) -> RequestFailure:
    return RequestFailure(
        ProtocolErrorsAuthenticationPresence.ALREADY_AUTHENTICATED.value,
        message="当前连接已经完成认证",
        request_id=envelope.request_id,
        request_type=envelope.request_type,
    )


def payload_invalid(envelope: ClientEnvelope) -> RequestFailure:
    return RequestFailure(
        ProtocolErrorsProtocol.PAYLOAD_INVALID.value,
        message="请求 payload 不符合该请求类型的 schema",
        request_id=envelope.request_id,
        request_type=envelope.request_type,
    )


def session_revoked(envelope: ClientEnvelope) -> RequestFailure:
    return RequestFailure(
        ProtocolErrorsAuthenticationPresence.SESSION_REVOKED.value,
        message="认证会话已失效，请重新登录",
        request_id=envelope.request_id,
        request_type=envelope.request_type,
    )


def request_type_unsupported(envelope: ClientEnvelope) -> RequestFailure:
    return RequestFailure(
        ProtocolErrorsProtocol.REQUEST_TYPE_UNSUPPORTED.value,
        message="该请求类型尚未在当前连接阶段开放",
        request_id=envelope.request_id,
        request_type=envelope.request_type,
    )


def request_id_conflict(envelope: ClientEnvelope) -> RequestFailure:
    return RequestFailure(
        ProtocolErrorsProtocol.REQUEST_ID_CONFLICT.value,
        message="同一 request id 不能复用于不同的请求内容",
        request_id=envelope.request_id,
        request_type=envelope.request_type,
    )
