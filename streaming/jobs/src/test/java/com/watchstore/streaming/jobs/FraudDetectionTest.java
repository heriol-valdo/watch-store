/*
 * FraudDetectionTest.java : tests unitaires des règles de FraudDetectionJob (JUnit 5).
 * Entrées : paiements payment_captured / payment_refused fabriqués à la main (client C1), seuils par défaut
 *   (fenêtre 10 min, 3 refus, 3 cartes, 6 tentatives, plafond 4 000 €, facteur 5).
 * Vérifie : Velocity + VelocityRules (refus répétés, cartes multiples, rafale, rien sous les seuils, même identifiant
 *   pour deux fenêtres glissantes contenant la même rafale) ; AbnormalAmount (harnais d'opérateur Flink) : plafond
 *   absolu, facteur sur le panier moyen après 3 paiements acceptés, refus non comptés dans l'historique.
 * Lancement : cd streaming && mvn -B verify.
 */
package com.watchstore.streaming.jobs;

import com.fasterxml.jackson.databind.node.ObjectNode;
import com.watchstore.streaming.common.Alert;
import com.watchstore.streaming.common.EventEnvelope;
import com.watchstore.streaming.common.Json;
import org.apache.flink.api.common.state.KeyedStateStore;
import org.apache.flink.api.common.typeinfo.Types;
import org.apache.flink.streaming.api.operators.KeyedProcessOperator;
import org.apache.flink.streaming.api.windowing.windows.TimeWindow;
import org.apache.flink.streaming.util.KeyedOneInputStreamOperatorTestHarness;
import org.apache.flink.util.Collector;
import org.apache.flink.util.OutputTag;
import org.junit.jupiter.api.Test;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** Fraude par client : règles de vitesse sur la fenêtre et montant anormal par rapport à l'historique du client. */
class FraudDetectionTest {
    private static final long MINUTE = 60_000;

    private static EventEnvelope payment(String type, String card, long amountCents, long at) {
        EventEnvelope e = new EventEnvelope();
        e.eventId = UUID.randomUUID().toString(); e.eventType = type; e.eventTime = Instant.ofEpochMilli(at);
        ObjectNode p = Json.MAPPER.createObjectNode();
        p.put("customer_id", "C1").put("card_fingerprint", card).put("amount_cents", amountCents);
        e.payload = p;
        return e;
    }

    /** Agrège les paiements comme la fenêtre glissante, puis applique VelocityRules sur une fenêtre [start, end[. */
    private static List<Alert> velocity(List<EventEnvelope> events, long start, long end) {
        var agg = new FraudDetectionJob.Velocity();
        FraudDetectionJob.Stats s = agg.createAccumulator();
        for (EventEnvelope e : events) s = agg.add(e, s);
        var rules = new FraudDetectionJob.VelocityRules();
        var window = new TimeWindow(start, end);
        var ctx = rules.new Context() {
            @Override public TimeWindow window() { return window; }
            @Override public long currentProcessingTime() { return end; }
            @Override public long currentWatermark() { return end; }
            @Override public KeyedStateStore windowState() { throw new UnsupportedOperationException(); }
            @Override public KeyedStateStore globalState() { throw new UnsupportedOperationException(); }
            @Override public <X> void output(OutputTag<X> tag, X value) { throw new UnsupportedOperationException(); }
        };
        List<Alert> out = new ArrayList<>();
        rules.process("C1", ctx, List.of(agg.getResult(s)), new Collector<>() {
            @Override public void collect(Alert[] alerts) { out.addAll(List.of(alerts)); }
            @Override public void close() {}
        });
        return out;
    }

    private static List<String> types(List<Alert> alerts) {
        return alerts.stream().map(a -> a.alertType).sorted().toList();
    }

    @Test
    void refusRepetes() {
        List<Alert> out = velocity(List.of(
                payment("payment_refused", "F1", 5_000, 1 * MINUTE),
                payment("payment_refused", "F1", 5_000, 2 * MINUTE),
                payment("payment_refused", "F1", 5_000, 3 * MINUTE)), 0, 10 * MINUTE);
        assertEquals(List.of("fraud_repeated_refusals"), types(out));
        assertEquals("critical", out.get(0).severity);
        assertEquals("C1", out.get(0).subjectId);
    }

    @Test
    void cartesMultiplesEtRafale() {
        List<EventEnvelope> events = new ArrayList<>();
        String[] cards = {"F1", "F2", "F3", "F1", "F2", "F3"};
        for (int i = 0; i < cards.length; i++) events.add(payment("payment_captured", cards[i], 5_000, i * MINUTE));
        List<Alert> out = velocity(events, 0, 10 * MINUTE);
        assertEquals(List.of("fraud_multiple_cards", "fraud_order_burst"), types(out));
        assertTrue(out.stream().allMatch(a -> "critical".equals(a.severity)));
    }

    @Test
    void rienSousLesSeuils() {
        List<Alert> out = velocity(List.of(
                payment("payment_refused", "F1", 5_000, 1 * MINUTE),
                payment("payment_refused", "F2", 5_000, 2 * MINUTE),
                payment("payment_captured", "F2", 5_000, 3 * MINUTE)), 0, 10 * MINUTE);
        assertTrue(out.isEmpty());
    }

    @Test
    void memeRafaleDansDeuxFenetresGlissantesMemeIdentifiant() {
        List<EventEnvelope> burst = List.of(
                payment("payment_refused", "F1", 5_000, 5 * MINUTE),
                payment("payment_refused", "F1", 5_000, 6 * MINUTE),
                payment("payment_refused", "F1", 5_000, 7 * MINUTE));
        Alert a = velocity(burst, 0, 10 * MINUTE).get(0);
        Alert b = velocity(burst, MINUTE, 11 * MINUTE).get(0);
        assertEquals(a.alertId, b.alertId);   // ON CONFLICT (alert_id) DO NOTHING : une seule alerte en base
    }

    private static KeyedOneInputStreamOperatorTestHarness<String, EventEnvelope, Alert> amountHarness() throws Exception {
        var h = new KeyedOneInputStreamOperatorTestHarness<String, EventEnvelope, Alert>(
                new KeyedProcessOperator<>(new FraudDetectionJob.AbnormalAmount()), e -> e.text("customer_id"), Types.STRING);
        h.open();
        return h;
    }

    @Test
    void montantAuDessusDuPlafond() throws Exception {
        var h = amountHarness();
        h.processElement(payment("payment_captured", "F1", 399_999, MINUTE), MINUTE);       // juste sous 4 000 € : rien
        h.processElement(payment("payment_captured", "F1", 400_000, 2 * MINUTE), 2 * MINUTE); // plafond atteint
        List<Alert> out = h.extractOutputValues();
        assertEquals(1, out.size());
        assertEquals("fraud_abnormal_amount", out.get(0).alertType);
        assertEquals("warning", out.get(0).severity);
        assertEquals("C1", out.get(0).subjectId);
        h.close();
    }

    @Test
    void facteurSurLePanierMoyenApresTroisPaiementsAcceptes() throws Exception {
        var h = amountHarness();
        h.processElement(payment("payment_captured", "F1", 10_000, MINUTE), MINUTE);
        h.processElement(payment("payment_captured", "F1", 10_000, 2 * MINUTE), 2 * MINUTE);
        h.processElement(payment("payment_refused", "F1", 90_000, 3 * MINUTE), 3 * MINUTE);   // 2 acceptés seulement : rien
        assertTrue(h.extractOutputValues().isEmpty());
        h.processElement(payment("payment_captured", "F1", 10_000, 4 * MINUTE), 4 * MINUTE);  // 3e accepté, moyenne 100 €
        h.processElement(payment("payment_captured", "F1", 50_000, 5 * MINUTE), 5 * MINUTE);  // 5 × 100 € : pas au-dessus
        assertTrue(h.extractOutputValues().isEmpty());
        // moyenne (10 000 × 3 + 50 000) / 4 = 20 000 ; 100 001 > 5 × 20 000 : alerte
        h.processElement(payment("payment_captured", "F1", 100_001, 6 * MINUTE), 6 * MINUTE);
        assertEquals(1, h.extractOutputValues().size());
        h.close();
    }
}
