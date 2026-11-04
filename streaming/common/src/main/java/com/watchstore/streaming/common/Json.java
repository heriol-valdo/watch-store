/*
 * Json.java : ObjectMapper Jackson unique partagé par le module common, les jobs et les tests.
 * Configuration : JavaTimeModule (java.time.Instant), dates écrites en ISO-8601 (pas en nombre),
 *   pas de conversion vers le fuseau du contexte à la lecture (event_time reste en UTC).
 * Utilisé par ParseOrDeadLetter (lecture des enveloppes), Pipelines.sinkAlerts (alertes JSON vers
 *   watchstore.alerts.v1) et les tests (construction de payloads ObjectNode).
 */
package com.watchstore.streaming.common;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;

public final class Json {
    public static final ObjectMapper MAPPER = new ObjectMapper()
            .registerModule(new JavaTimeModule())
            .disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS)
            .disable(DeserializationFeature.ADJUST_DATES_TO_CONTEXT_TIME_ZONE);

    private Json() {}
}
