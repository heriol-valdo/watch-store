"""Métriques Prometheus (/metrics) et traces OpenTelemetry, identiques pour tous les services Python."""
from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.asyncpg import AsyncPGInstrumentor
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_fastapi_instrumentator import Instrumentator


def setup_telemetry(app: FastAPI, service: str, otlp_endpoint: str) -> None:
    provider = TracerProvider(resource=Resource.create({"service.name": service, "service.namespace": "watchstore"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=otlp_endpoint, insecure=True)))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="healthz,metrics")
    HTTPXClientInstrumentor().instrument()
    AsyncPGInstrumentor().instrument()
    # http_requests_total{status=...} et http_request_duration_seconds : utilisés par prometheus/rules.yml
    Instrumentator(should_group_status_codes=False, excluded_handlers=["/healthz", "/metrics"]) \
        .instrument(app, metric_namespace="", metric_subsystem="").expose(app, include_in_schema=False)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict:
        return {"status": "ok", "service": service}
