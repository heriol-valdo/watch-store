"""Consomme watchstore.audit.v1 (alimenté par Fluent Bit) et écrit le journal d'audit chaîné.

Un seul consommateur et une seule partition : l'ordre de la chaîne est garanti.
Offset validé APRÈS l'insertion, insertion idempotente (source_key unique) : rien n'est perdu ni doublé.

Entrée : messages JSON du topic watchstore.audit.v1 (Fluent Bit, lignes de log category=audit), groupe logs-audit,
isolation read_committed, lecture depuis le début si aucun offset n'est validé.
Sortie : une ligne par message dans audit.events (prev_hash, hash), chemin HTTP masqué par masking.mask().
Mécanisme : LOCK TABLE audit.events IN SHARE ROW EXCLUSIVE MODE dans la transaction (écrivain unique de la chaîne).
Kafka absent (profil stream arrêté) : log audit_consumer_retry, nouvel essai 10 s plus tard ; le service HTTP reste disponible.
"""
import asyncio
import json
import logging

from aiokafka import AIOKafkaConsumer
from watchstore_common.logs import log

from .audit_chain import GENESIS, entry_hash, from_log_record, source_key
from .masking import mask

logger = logging.getLogger("logs.audit")


async def append(conn, raw: bytes) -> bool:
    rec = json.loads(raw)
    entry = from_log_record(rec)
    if entry["path"]:
        entry["path"] = mask(entry["path"])
    async with conn.transaction():
        await conn.execute("LOCK TABLE audit.events IN SHARE ROW EXCLUSIVE MODE")   # un seul écrivain de la chaîne
        prev = await conn.fetchval("SELECT hash FROM audit.events ORDER BY id DESC LIMIT 1") or GENESIS
        inserted = await conn.fetchval(
            "INSERT INTO audit.events (source_key, occurred_at, service, language, action, user_sub, http_code, method, path, reason, trace_id, details, prev_hash, hash) "
            "VALUES ($1, $2::timestamptz, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12::jsonb, $13, $14) ON CONFLICT (source_key) DO NOTHING RETURNING id",
            source_key(raw), entry["occurred_at"], entry["service"], entry["language"], entry["action"], entry["user_sub"],
            entry["http_code"], entry["method"], entry["path"], entry["reason"], entry["trace_id"],
            json.dumps(entry["details"]) if entry["details"] else None, prev, entry_hash(prev, entry))
    return inserted is not None


async def run(pool, bootstrap: str, topic: str) -> None:
    while True:   # le service démarre même si Kafka n'est pas lancé (profil core) : on réessaie
        consumer = AIOKafkaConsumer(topic, bootstrap_servers=bootstrap, group_id="logs-audit", enable_auto_commit=False,
                                    auto_offset_reset="earliest", isolation_level="read_committed")
        try:
            await consumer.start()
            log(logger, logging.INFO, "audit_consumer_started", topic=topic)
            async for msg in consumer:
                async with pool.acquire() as conn:
                    await append(conn, msg.value)
                await consumer.commit()
        except Exception as e:  # noqa: BLE001
            log(logger, logging.WARNING, "audit_consumer_retry", error=str(e))
            await asyncio.sleep(10)
        finally:
            await consumer.stop()
