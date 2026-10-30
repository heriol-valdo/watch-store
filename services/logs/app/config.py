from watchstore_common.app_factory import BaseServiceSettings


class Settings(BaseServiceSettings):
    service_name: str = "logs"
    loki_url: str = "http://loki:3100"
    kafka_bootstrap: str = "kafka:9092"
    audit_topic: str = "watchstore.audit.v1"
    max_range_hours: int = 24          # une recherche ne couvre jamais plus d'une journée (protège Loki)
    max_lines: int = 500
