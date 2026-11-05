/*
 * EventEnvelope.java : enveloppe commune des événements Kafka (contracts/events/event_envelope.schema.json).
 * Entrée : JSON produit par l'outbox des services Python (relayé par Debezium, EventRouter) ou par le générateur
 *   de clickstream (tools/traffic-generator) ; les champs inconnus sont ignorés. Le catalogue PHP ne produit PAS
 *   cette enveloppe : watchstore.catalog.v1 porte le document MongoDB aplati par le change stream Debezium, et
 *   aucun job Flink ne lit ce topic. Champs : event_id, event_type, event_time (heure métier, base des
 *   watermarks), source, schema_version, trace_id, payload (JsonNode libre, propre à chaque type d'événement).
 * Sortie : objet lu par tous les jobs. Accesseurs sur le payload : text(champ) (null si absent),
 *   number(champ) (0 si absent) ; eventTimeMillis() fournit l'horodatage Flink.
 * Désérialisé par ParseOrDeadLetter avec Json.MAPPER ; construit à la main dans les tests unitaires.
 */
package com.watchstore.streaming.common;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.JsonNode;

import java.time.Instant;

/** Enveloppe commune (contracts/events/event_envelope.schema.json), produite par l'outbox des services Python via Debezium
 *  et par le générateur de clickstream (pas par le catalogue PHP, publié par change stream). */
@JsonIgnoreProperties(ignoreUnknown = true)
public class EventEnvelope {
    @JsonProperty("event_id") public String eventId;
    @JsonProperty("event_type") public String eventType;
    @JsonProperty("event_time") public Instant eventTime;
    @JsonProperty("source") public String source;
    @JsonProperty("schema_version") public int schemaVersion;
    @JsonProperty("trace_id") public String traceId;
    @JsonProperty("payload") public JsonNode payload;

    public EventEnvelope() {}

    public long eventTimeMillis() { return eventTime.toEpochMilli(); }

    public String text(String field) { JsonNode n = payload.get(field); return n == null || n.isNull() ? null : n.asText(); }

    public long number(String field) { JsonNode n = payload.get(field); return n == null || n.isNull() ? 0L : n.asLong(); }
}
