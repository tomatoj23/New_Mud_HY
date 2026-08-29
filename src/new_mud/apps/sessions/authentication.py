from __future__ import annotations

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from new_mud.apps.identity.models import AuthSession, GameAccount
from new_mud.apps.identity.tokens import AccessTokenStatus, inspect_access_token
from new_mud.contracts.generated import ProtocolErrorsAuthenticationPresence

from .protocol import RequestFailure


def resolve_auth_session(
    access_token: str,
    *,
    request_id: str,
    request_type: str,
) -> AuthSession | RequestFailure:
    """把 access token 解析到仍为 active 的 AuthSession。

    每个受保护入口都必须让 access token 解析到仍 active 的 AuthSession，
    因此 JWT 剩余寿命不能绕过撤销。失败原因对外只暴露稳定错误码，
    不区分“会话不存在”与“会话不可见”，以免泄露内部会话信息。
    """

    def failure(code: str, message: str) -> RequestFailure:
        return RequestFailure(
            code,
            message=message,
            request_id=request_id,
            request_type=request_type,
        )

    status, claims = inspect_access_token(access_token)
    if claims is None or status is AccessTokenStatus.INVALID:
        return failure(
            ProtocolErrorsAuthenticationPresence.TOKEN_INVALID.value,
            "access token 无效",
        )
    if status is AccessTokenStatus.EXPIRED:
        return failure(
            ProtocolErrorsAuthenticationPresence.TOKEN_EXPIRED.value,
            "access token 已过期，请重新获取后再次认证",
        )

    try:
        auth_session_id = uuid.UUID(str(claims["auth_session_id"]))
        claimed_user_id = str(claims["sub"])
        claimed_game_account_id = uuid.UUID(str(claims["game_account_id"]))
    except KeyError, TypeError, ValueError:
        return failure(
            ProtocolErrorsAuthenticationPresence.TOKEN_INVALID.value,
            "access token 无效",
        )

    session = (
        AuthSession.objects.select_related("user", "game_account")
        .filter(pk=auth_session_id)
        .first()
    )
    if session is None:
        return failure(
            ProtocolErrorsAuthenticationPresence.TOKEN_INVALID.value,
            "access token 无效",
        )
    if (
        session.state != AuthSession.State.ACTIVE
        or session.absolute_expires_at <= timezone.now()
        or not session.user.is_active
        or session.game_account.lifecycle != GameAccount.Lifecycle.ACTIVE
    ):
        return failure(
            ProtocolErrorsAuthenticationPresence.SESSION_REVOKED.value,
            "认证会话已失效，请重新登录",
        )
    if (
        claimed_user_id != str(session.user_id)
        or claimed_game_account_id != session.game_account_id
        or session.game_account.user_id != session.user_id
        or session.game_account.instance_id != settings.CONTENT_INSTANCE_ID
    ):
        # 跨实例不匹配的 token 与无效 token 返回同一个稳定错误，不泄露会话归属。
        return failure(
            ProtocolErrorsAuthenticationPresence.TOKEN_INVALID.value,
            "access token 无效",
        )
    return session


def auth_session_is_active(auth_session_id: str) -> bool:
    """重放前确认绑定目标仍是 active AuthSession。

    `session.authenticate` 的连接本地重放不得在会话已经失效后返回旧成功。
    """
    try:
        session = AuthSession.objects.select_related("user", "game_account").get(pk=auth_session_id)
    except AuthSession.DoesNotExist, ValidationError, ValueError:
        return False
    return (
        session.state == AuthSession.State.ACTIVE
        and session.absolute_expires_at > timezone.now()
        and session.user.is_active
        and session.game_account.lifecycle == GameAccount.Lifecycle.ACTIVE
    )
