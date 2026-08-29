from django.apps import AppConfig


class SessionsConfig(AppConfig):
    # `sessions` 已被 django.contrib.sessions 占用；运行时会话使用独立 label。
    name = "new_mud.apps.sessions"
    label = "game_sessions"
