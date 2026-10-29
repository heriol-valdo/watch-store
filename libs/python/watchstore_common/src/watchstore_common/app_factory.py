"""Création standard d'une application FastAPI WatchStore : mêmes conventions pour tous les services."""
from pathlib import Path

from fastapi import FastAPI
from pydantic_settings import BaseSettings, SettingsConfigDict

from . import security
from .errors import install_error_handlers
from .logs import setup_logging
from .telemetry import setup_telemetry


class BaseServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")
    service_name: str
    database_url: str = ""
    otlp_endpoint: str = "otel-collector:4317"
    jwt_public_key_path: str = "/run/secrets/jwt_public.pem"
    log_level: str = "INFO"


def create_app(settings: BaseServiceSettings, *, title: str, version: str = "1.0.0") -> FastAPI:
    setup_logging(settings.service_name, settings.log_level)
    app = FastAPI(title=title, version=version, docs_url="/docs", openapi_url="/openapi.json")
    install_error_handlers(app)
    setup_telemetry(app, settings.service_name, settings.otlp_endpoint)
    security.verifier = security.JwtVerifier(Path(settings.jwt_public_key_path).read_text())
    return app
