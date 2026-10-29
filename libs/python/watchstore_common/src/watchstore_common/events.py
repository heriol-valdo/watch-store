"""Enveloppe commune des événements (contracts/events/event_envelope.schema.json).

La colonne outbox.payload contient l'enveloppe COMPLÈTE : Debezium la publie telle quelle,
donc Flink (Java) et PySpark lisent le même format quel que soit le producteur.
"""
import json
import uuid
from datetime import datetime, timezone

from .errors import current_trace_id


def envelope(event_type: str, source: str, payload: dict) -> tuple[uuid.UUID, str]:
    event_id = uuid.uuid4()
    doc = {"event_id": str(event_id), "event_type": event_type, "event_time": datetime.now(timezone.utc).isoformat(),
           "source": source, "schema_version": 1, "trace_id": current_trace_id(), "payload": payload}
    return event_id, json.dumps(doc, default=str)


async def write_outbox(conn, aggregate_id, event_type: str, source: str, payload: dict, *, aggregate_type: str | None = None) -> None:
    """aggregate_type choisit le topic (Debezium : watchstore.<aggregate_type>.v1) ; absent = valeur par défaut de la table."""
    event_id, doc = envelope(event_type, source, payload)
    if aggregate_type is None:
        await conn.execute("INSERT INTO outbox (event_id, aggregate_id, event_type, payload) VALUES ($1, $2, $3, $4::jsonb)",
                           event_id, aggregate_id, event_type, doc)
    else:
        await conn.execute("INSERT INTO outbox (event_id, aggregate_type, aggregate_id, event_type, payload) VALUES ($1, $2, $3, $4, $5::jsonb)",
                           event_id, aggregate_type, aggregate_id, event_type, doc)
