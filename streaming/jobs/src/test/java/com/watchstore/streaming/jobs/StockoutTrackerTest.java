/*
 * StockoutTrackerTest.java : test unitaire de KpiRealtimeJob.StockoutTracker (JUnit 5, harnais d'opérateur Flink).
 * Entrées : événements de stock fabriqués et watermarks posés à la main (fins de minute).
 * Vérifie : stockout_rate = couples à 0 / couples connus, publié une fois par minute où le stock a bougé
 *   (0.5 puis 0.6667) ; un événement plus ancien que l'état retenu est ignoré ; minute sans mouvement = aucune ligne.
 * Lancement : cd streaming && mvn -B verify.
 */
package com.watchstore.streaming.jobs;

import com.fasterxml.jackson.databind.node.ObjectNode;
import com.watchstore.streaming.common.EventEnvelope;
import com.watchstore.streaming.common.Json;
import org.apache.flink.api.common.typeinfo.Types;
import org.apache.flink.streaming.api.operators.KeyedProcessOperator;
import org.apache.flink.streaming.util.KeyedOneInputStreamOperatorTestHarness;
import org.junit.jupiter.api.Test;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;

/** Taux de rupture : part des couples produit × entrepôt à 0, publiée à la fin de chaque minute où le stock a bougé. */
class StockoutTrackerTest {

    private static EventEnvelope event(String product, String warehouse, long available, long timeMs) {
        EventEnvelope e = new EventEnvelope();
        e.eventId = UUID.randomUUID().toString(); e.eventType = "stock_reserved"; e.eventTime = Instant.ofEpochMilli(timeMs);
        ObjectNode p = Json.MAPPER.createObjectNode();
        p.put("product_id", product).put("warehouse_id", warehouse).put("available", available).put("reorder_threshold", 2);
        e.payload = p;
        return e;
    }

    @Test
    void tauxParMinuteEtDesordreIgnore() throws Exception {
        var harness = new KeyedOneInputStreamOperatorTestHarness<String, EventEnvelope, KpiRealtimeJob.Kpi>(
                new KeyedProcessOperator<>(new KpiRealtimeJob.StockoutTracker()), e -> "all", Types.STRING);
        harness.open();

        // minute 0 : P1 disponible, P2 en rupture -> 1/2
        harness.processElement(event("P1", "WH-REI", 5, 1_000), 1_000);
        harness.processElement(event("P2", "WH-REI", 0, 2_000), 2_000);
        harness.processWatermark(60_000);

        // minute 1 : P2 réassorti, P1 en rupture, P3 (autre entrepôt) en rupture -> 2/3
        harness.processElement(event("P2", "WH-REI", 3, 61_000), 61_000);
        harness.processElement(event("P1", "WH-REI", 0, 62_000), 62_000);
        harness.processElement(event("P3", "WH-PAR", 0, 63_000), 63_000);
        harness.processElement(event("P1", "WH-REI", 7, 61_500), 61_500);   // plus ancien que l'état retenu : ignoré
        harness.processWatermark(120_000);

        // minute 2 : aucun mouvement -> aucune ligne (l'API garde la dernière valeur)
        harness.processWatermark(180_000);

        List<KpiRealtimeJob.Kpi> out = harness.extractOutputValues();
        assertEquals(2, out.size());
        assertEquals(new KpiRealtimeJob.Kpi(0, 60_000, "stockout_rate", 0.5), out.get(0));
        assertEquals(new KpiRealtimeJob.Kpi(60_000, 120_000, "stockout_rate", 0.6667), out.get(1));
        harness.close();
    }
}
