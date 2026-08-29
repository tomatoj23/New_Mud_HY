from __future__ import annotations

import os

import pytest
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.contrib.auth import get_user_model

from new_mud.apps.identity.models import GameAccount
from new_mud.apps.identity.services import login, logout
from new_mud.asgi import application

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(
        os.getenv("RUN_POSTGRES_TESTS") != "1",
        reason="requires the PostgreSQL contract-test service",
    ),
]


def issue_credentials(username: str = "session_contract_player") -> tuple[str, str]:
    user = get_user_model().objects.create_user(
        username=username,
        password="safe-session-passphrase-42",
    )
    GameAccount.objects.create(user=user, instance_id=settings.CONTENT_INSTANCE_ID)
    result = login(username=username, password="safe-session-passphrase-42")
    return result.access_token, result.refresh_token


def logout_session(credentials: tuple[str, str]) -> int:
    access_token, refresh_token = credentials
    return logout(refresh_token=refresh_token, authorization=f"Bearer {access_token}")


async def request_authentication(
    communicator: WebsocketCommunicator,
    access_token: object,
    *,
    request_id: str,
) -> dict[str, object]:
    await communicator.send_json_to(
        {
            "version": "1",
            "request_id": request_id,
            "type": "session.authenticate",
            "payload": {"access_token": access_token},
        }
    )
    return await communicator.receive_json_from()


@pytest.mark.asyncio
async def test_revoked_persistent_session_blocks_websocket_before_token_expiry() -> None:
    """撤销是数据库事实：JWT 剩余寿命不能绕过它。"""
    credentials = await database_sync_to_async(issue_credentials)()
    access_token = credentials[0]

    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True
    first = await request_authentication(communicator, access_token, request_id="req_auth_01")
    await communicator.disconnect()

    assert first["type"] == "request.succeeded"

    revoked = await database_sync_to_async(logout_session)(credentials)
    assert revoked == 1

    second = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await second.connect()
    assert connected is True
    response = await request_authentication(second, access_token, request_id="req_auth_02")
    await second.disconnect()

    assert response["type"] == "request.failed"
    assert response["payload"]["error"]["code"] == "SESSION_REVOKED"


@pytest.mark.asyncio
async def test_same_connection_replays_and_conflicts_on_request_id() -> None:
    """连接本地幂等：同 id 同 hash 可重放，同 id 不同 hash 必须冲突。"""
    access_token = (await database_sync_to_async(issue_credentials)())[0]
    communicator = WebsocketCommunicator(application, "/ws/v1/game")
    connected, _ = await communicator.connect()
    assert connected is True

    first = await request_authentication(communicator, access_token, request_id="req_auth_01")
    await communicator.receive_json_from()  # session.ready
    replay = await request_authentication(communicator, access_token, request_id="req_auth_01")
    conflict = await request_authentication(communicator, "other", request_id="req_auth_01")
    await communicator.disconnect()

    assert first["type"] == "request.succeeded"
    assert replay["type"] == "request.succeeded"
    assert replay["payload"]["result"] == first["payload"]["result"]
    assert replay["seq"] > first["seq"]
    assert conflict["payload"]["error"]["code"] == "REQUEST_ID_CONFLICT"


@pytest.mark.asyncio
async def test_multiple_runtime_connections_bind_the_same_auth_session() -> None:
    """ConnectionSession 是运行时对象，不占用 GameAccount 的持久租约。"""
    access_token = (await database_sync_to_async(issue_credentials)())[0]
    summaries: list[dict[str, object]] = []

    for request_id in ("req_conn_01", "req_conn_02"):
        communicator = WebsocketCommunicator(application, "/ws/v1/game")
        connected, _ = await communicator.connect()
        assert connected is True
        response = await request_authentication(communicator, access_token, request_id=request_id)
        result = response["payload"]["result"]
        assert isinstance(result, dict)
        summaries.append(result)
        await communicator.disconnect()

    assert summaries[0] == summaries[1]
    assert set(summaries[0]) == {"auth_session_id", "game_account_id"}
