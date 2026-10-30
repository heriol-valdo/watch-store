"""Format d'erreur unique de toutes les API : {code, message, trace_id} (voir contracts/openapi)."""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from opentelemetry import trace


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        self.status, self.code, self.message, self.headers = status, code, message, headers or {}


def current_trace_id() -> str:
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else "none"


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status, headers=exc.headers,
                            content={"code": exc.code, "message": exc.message, "trace_id": current_trace_id()})
