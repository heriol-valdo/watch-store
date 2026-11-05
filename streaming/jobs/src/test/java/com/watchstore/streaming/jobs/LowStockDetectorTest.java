/*
 * LowStockDetectorTest.java : test unitaire de LowStockAlertJob.LowStockDetector (JUnit 5).
 * Outil : KeyedOneInputStreamOperatorTestHarness de Flink (aucun Kafka ni PostgreSQL nécessaire).
 * Scénario : disponible 3, 2, 1, 5, 0 avec un seuil de 2 ; attendu : deux alertes (passage sous le seuil,
 *   puis rupture après réassort), la seconde en gravité critical.
 * Lancement : cd streaming && mvn -B verify.
 */
package com.watchstore.streaming.jobs;

import com.fasterxml.jackson.databind.node.ObjectNode;
import com.watchstore.streaming.common.Alert;
import com.watchstore.streaming.common.EventEnvelope;
import com.watchstore.streaming.common.Json;
import org.apache.flink.streaming.api.operators.KeyedProcessOperator;
import org.apache.flink.streaming.util.KeyedOneInputStreamOperatorTestHarness;
import org.apache.flink.api.common.typeinfo.Types;
import org.junit.jupiter.api.Test;

import java.time.Instant;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;

/** Une seule alerte par passage sous le seuil, réarmement après réassort. */
class LowStockDetectorTest {

    private static EventEnvelope event(long available) {
        EventEnvelope e = new EventEnvelope();
        e.eventId = UUID.randomUUID().toString(); e.eventType = "stock_reserved"; e.eventTime = Instant.now();
        ObjectNode p = Json.MAPPER.createObjectNode();
        p.put("product_id", "WS-000001").put("warehouse_id", "WH-REI").put("available", available).put("reorder_threshold", 2);
        e.payload = p;
        return e;
    }

    @Test
    void alerteUniqueEtRearmement() throws Exception {
        var harness = new KeyedOneInputStreamOperatorTestHarness<String, EventEnvelope, Alert>(
                new KeyedProcessOperator<>(new LowStockAlertJob.LowStockDetector()), e -> "k", Types.STRING);
        harness.open();
        harness.processElement(event(3), 1);   // au-dessus du seuil : rien
        harness.processElement(event(2), 2);   // passe sous le seuil : alerte
        harness.processElement(event(1), 3);   // déjà alerté : rien
        harness.processElement(event(5), 4);   // réassort : réarmement
        harness.processElement(event(0), 5);   // rupture : nouvelle alerte critique
        assertEquals(2, harness.extractOutputValues().size());
        assertEquals("critical", harness.extractOutputValues().get(1).severity);
        harness.close();
    }
}
