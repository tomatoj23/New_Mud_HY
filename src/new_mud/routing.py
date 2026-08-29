from django.urls import path

from new_mud.apps.health.consumers import HealthConsumer
from new_mud.apps.sessions.consumers import GameConsumer

# Django's public path() stubs only model HTTP callbacks, while Channels accepts ASGI callables.
websocket_urlpatterns = [
    path("ws/v1/health/", HealthConsumer.as_asgi()),  # type: ignore[arg-type]
    # 协议目录把游戏端点冻结为 `/ws/v1/game`，不带尾斜杠。
    path("ws/v1/game", GameConsumer.as_asgi()),  # type: ignore[arg-type]
]
