from watchstore_common.app_factory import BaseServiceSettings


class Settings(BaseServiceSettings):
    service_name: str = "auth"
    redis_url: str = "redis://redis:6379/0"
    jwt_private_key_path: str = "/run/secrets/jwt_private.pem"
    jwt_key_id: str = "watchstore-key-1"
    jwt_access_ttl_seconds: int = 900          # 15 minutes, imposé par le sujet
    refresh_ttl_seconds: int = 86400
    login_max_attempts: int = 5                # par email + IP et par fenêtre, valeur de départ
    login_window_seconds: int = 60
