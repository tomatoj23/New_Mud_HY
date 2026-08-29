from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from new_mud.apps.identity.models import GameAccount
from new_mud.apps.identity.services import login, logout
from new_mud.apps.identity.tokens import encode_access_token
from new_mud.asgi import application

pytestmark = pytest.mark.django_db(transaction=True)


def issue_credentials(username: str = "session_player") -> tuple[str, str]:
    """返回 `(access_token, refresh_token)`。"""
    user = get_user_model().objects.create_user(
        username=username,
        password="safe-session-passphrase-42",
    )
    GameAccount.objects.create(user=user, instance_id=settings.CONTENT_INSTANCE_ID)
    authentication = login(username=username, password="safe-session-passphrase-42")
    return authentication.access_token, authentication.refresh_token


def issue_access_token(username: str = "session_player") -> str:
    return issue_credentials(username)[0]


def logout_session(credentials: tuple[str, str]) -> None:
    """走真实登出路径撤销会话，保持 AuthSession 与 family 状态一致。"""
    access_token, refresh_token = credentials
    revoked = logout(refresh_token=refresh_token, authorization=f"Bearer {access_token}")
    assert revoked == 1


def expired_access_token() -> str:
    """签名有效但已过期的 access token。

    在 async 测试里覆盖 settings 无法可靠恢复，因此直接构造过期 claims。
    """
    issued_at = timezone.now() - timedelta(minutes=30)
    return encode_access_token(
        {
            "aud": "new-mud-h5",
            "sub": "1",
            "auth_session_id": uuid.uuid4().hex,
            "game_account_id": uuid.uuid4().hex,
            "iat": int(issued_at.timestamp()),
            "exp": int(issued_at.timestamp()) + 60,
            "jti": uuid.uuid4().hex,
        }
    )


def move_account_to_another_instance(username: str = "session_player") -> None:
    """把账号移出当前游戏实例，模拟跨实例提交的 token。"""
    moved = GameAccount.objects.filter(user__username=username).update(
        instance_id=f"another-{settings.CONTENT_INSTANCE_ID}"
    )
    assert moved == 1


def envelope(
    request_id: str,
    request_type: str,
    payload: dict[str, object] | None = None,
) -> dict[str, object]:
    return {
        "version": "1",
        "request_id": request_id,
        "type": request_type,
        "payload": payload if payload is not None else {},
    }


@pytest.mark.asyncio
async def test_connection_accepts_ping_and_numbers_first_envelope_from_one() -> None:
    communicator = WebsocketCommunicator(application, "/ws/v1/game")

    connected, _ = await communicator.connect()
    assert connected is True

    await communicator.send_json_to(envelope("req_ping_01", "session.ping"))
    response = await communicator.receive_json_from()

    assert response["version"] == "1"
    assert response["type"] == "request.succeeded"
    assert response["request_id"] == "req_ping_01"
    assert response["seq"] == 1
    assert response["payload"]["request_type"] == "session.ping"
    await communicator.disconnect()


@pytest.mark.asyncio
async def test_unauthenticated_connection_rejects_presence_and_state_sync() -> None:
    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True

    await communicator.send_json_to(
        envelope("req_enter_01", "presence.enter", {"character_id": "character_1"})
    )
    enter_response = await communicator.receive_json_from()

    assert enter_response["type"] == "request.failed"
    assert enter_response["payload"]["error"]["code"] == "AUTH_REQUIRED"
    assert enter_response["seq"] == 1

    await communicator.send_json_to(envelope("req_sync_01", "state.sync"))
    sync_response = await communicator.receive_json_from()

    assert sync_response["type"] == "request.failed"
    assert sync_response["payload"]["error"]["code"] == "AUTH_REQUIRED"
    assert sync_response["seq"] == 2
    await communicator.disconnect()


@pytest.mark.asyncio
async def test_session_authenticate_binds_auth_session_and_emits_session_ready() -> None:
    access_token = await database_sync_to_async(issue_access_token)()
    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True

    await communicator.send_json_to(
        envelope("req_auth_01", "session.authenticate", {"access_token": access_token})
    )
    response = await communicator.receive_json_from()
    ready = await communicator.receive_json_from()
    await communicator.disconnect()

    assert response["type"] == "request.succeeded"
    assert response["request_id"] == "req_auth_01"
    assert response["seq"] == 1
    assert response["payload"]["request_type"] == "session.authenticate"
    summary = response["payload"]["result"]
    assert set(summary) == {"auth_session_id", "game_account_id"}

    # 事件永远不携带 request_id；终结先于状态事件排入。
    assert ready["type"] == "session.ready"
    assert ready["seq"] == 2
    assert "request_id" not in ready


@pytest.mark.asyncio
async def test_authenticated_connection_without_presence_rejects_state_sync() -> None:
    access_token = await database_sync_to_async(issue_access_token)()
    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True

    await communicator.send_json_to(
        envelope("req_auth_01", "session.authenticate", {"access_token": access_token})
    )
    await communicator.receive_json_from()
    await communicator.receive_json_from()

    await communicator.send_json_to(envelope("req_sync_01", "state.sync"))
    sync_response = await communicator.receive_json_from()
    await communicator.disconnect()

    assert sync_response["type"] == "request.failed"
    assert sync_response["payload"]["error"]["code"] == "PRESENCE_REQUIRED"
    assert sync_response["seq"] == 3


async def request_authentication(
    communicator: WebsocketCommunicator,
    access_token: object,
    request_id: str = "req_auth_01",
) -> dict[str, object]:
    await communicator.send_json_to(
        envelope(request_id, "session.authenticate", {"access_token": access_token})
    )
    return await communicator.receive_json_from()


@pytest.mark.asyncio
async def test_authenticate_rejects_malformed_and_expired_token() -> None:
    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True

    malformed = await request_authentication(communicator, "not-a-token")
    assert malformed["payload"]["error"]["code"] == "TOKEN_INVALID"

    expired = await request_authentication(communicator, "x.y.z", request_id="req_auth_02")
    assert expired["payload"]["error"]["code"] == "TOKEN_INVALID"
    assert expired["seq"] == 2
    await communicator.disconnect()


@pytest.mark.asyncio
async def test_authenticate_rejects_expired_token_with_stable_code() -> None:
    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True

    response = await request_authentication(communicator, expired_access_token())
    await communicator.disconnect()

    # 过期与无效必须可区分，客户端据此决定是刷新还是重新登录。
    assert response["payload"]["error"]["code"] == "TOKEN_EXPIRED"


@pytest.mark.asyncio
async def test_authenticate_rejects_revoked_session() -> None:
    credentials = await database_sync_to_async(issue_credentials)()
    await database_sync_to_async(logout_session)(credentials)
    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True

    response = await request_authentication(communicator, credentials[0])
    await communicator.disconnect()

    assert response["payload"]["error"]["code"] == "SESSION_REVOKED"


@pytest.mark.asyncio
async def test_same_connection_replays_identical_authenticate_request() -> None:
    access_token = await database_sync_to_async(issue_access_token)()
    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True

    first = await request_authentication(communicator, access_token)
    await communicator.receive_json_from()  # session.ready
    replay = await request_authentication(communicator, access_token)
    await communicator.disconnect()

    assert first["type"] == "request.succeeded"
    # 重放是同一逻辑结果：相同的绑定摘要，但分配当前连接的新 seq。
    assert replay["type"] == "request.succeeded"
    assert replay["payload"]["result"] == first["payload"]["result"]
    assert replay["seq"] > first["seq"]


@pytest.mark.asyncio
async def test_same_request_id_with_different_payload_conflicts() -> None:
    access_token = await database_sync_to_async(issue_access_token)()
    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True

    await request_authentication(communicator, access_token)
    await communicator.receive_json_from()  # session.ready
    conflict = await request_authentication(communicator, "another-token")
    await communicator.disconnect()

    assert conflict["payload"]["error"]["code"] == "REQUEST_ID_CONFLICT"


@pytest.mark.asyncio
async def test_new_connection_revalidates_same_request_id() -> None:
    credentials = await database_sync_to_async(issue_credentials)()
    access_token = credentials[0]
    first_communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await first_communicator.connect()
    assert connected is True
    await request_authentication(first_communicator, access_token)
    await first_communicator.receive_json_from()
    await first_communicator.disconnect()

    await database_sync_to_async(logout_session)(credentials)
    second_communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await second_communicator.connect()
    assert connected is True

    # 新 ConnectionSession 即使复用 request id，也必须重新校验 token。
    response = await request_authentication(second_communicator, access_token)
    await second_communicator.disconnect()

    assert response["payload"]["error"]["code"] == "SESSION_REVOKED"


@pytest.mark.asyncio
async def test_authenticate_rejects_refresh_token_payload() -> None:
    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True

    await communicator.send_json_to(
        {
            "version": "1",
            "request_id": "req_auth_01",
            "type": "session.authenticate",
            "payload": {"access_token": "a", "refresh_token": "r1.abc.1.secret"},
        }
    )
    response = await communicator.receive_json_from()
    await communicator.disconnect()

    assert response["payload"]["error"]["code"] == "PAYLOAD_INVALID"


@pytest.mark.asyncio
async def test_replay_after_revocation_does_not_return_stale_success() -> None:
    credentials = await database_sync_to_async(issue_credentials)()
    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True

    first = await request_authentication(communicator, credentials[0])
    await communicator.receive_json_from()  # session.ready
    assert first["type"] == "request.succeeded"

    await database_sync_to_async(logout_session)(credentials)
    # 同连接同 request id 的重放也不得在会话失效后返回旧成功。
    replay = await request_authentication(communicator, credentials[0])
    await communicator.disconnect()

    assert replay["type"] == "request.failed"
    assert replay["payload"]["error"]["code"] == "SESSION_REVOKED"


@pytest.mark.asyncio
async def test_authenticate_rejects_token_bound_to_another_instance() -> None:
    access_token = await database_sync_to_async(issue_access_token)()
    await database_sync_to_async(move_account_to_another_instance)()

    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True
    response = await request_authentication(communicator, access_token)
    await communicator.disconnect()

    # 跨实例不匹配与无效 token 共用稳定错误，不泄露会话归属。
    assert response["payload"]["error"]["code"] == "TOKEN_INVALID"


@pytest.mark.asyncio
async def test_invalid_request_id_closes_connection_with_protocol_error() -> None:
    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True

    await communicator.send_json_to(
        {"version": "1", "request_id": "bad request id!", "type": "session.ping", "payload": {}}
    )
    output = await communicator.receive_output()

    # 无法提取有效 request_id 时不能伪造终结响应。
    assert output["type"] == "websocket.close"
    assert output["code"] == 4400
