/*
 * FraudDetectionJob.java : job Flink « détection de fraude par client » (nom watchstore-fraud-detection).
 * Entrée : watchstore.payments.v1 (groupe flink-fraud, retard toléré 2 min), payment_captured et payment_refused
 *   portant un customer_id (champs lus : customer_id, card_fingerprint, amount_cents ; les autres sont ignorés).
 * Traitement : keyBy(customer_id) puis deux branches unies :
 *   - fenêtre GLISSANTE ALERT_FRAUD_WINDOW_MIN (10 min, pas d'1 min), agrégat Velocity -> VelocityRules :
 *     fraud_repeated_refusals, fraud_multiple_cards (empreintes distinctes), fraud_order_burst (toutes critiques) ;
 *   - état par client AbnormalAmount (nombre et somme des paiements acceptés) : fraud_abnormal_amount (warning).
 * Sortie : Pipelines.sinkAlerts -> analytics.alerts (subject_id = customer_id) + watchstore.alerts.v1 ; lue par le
 *   Dashboard GET /v1/fraud/customers/{id}, qui bloque le client à la caisse de la boutique après une alerte critique.
 * Variables : ALERT_FRAUD_WINDOW_MIN (10), ALERT_FRAUD_MAX_REFUSALS (3), ALERT_FRAUD_MAX_CARDS (3),
 *   ALERT_FRAUD_MAX_ATTEMPTS (6), ALERT_FRAUD_AMOUNT_CEILING_CENTS (400000), ALERT_FRAUD_AMOUNT_FACTOR (5).
 *   Checkpoint toutes les 5 s. Testé par FraudDetectionTest.
 */
package com.watchstore.streaming.jobs;

import com.watchstore.streaming.common.Alert;
import com.watchstore.streaming.common.EventEnvelope;
import com.watchstore.streaming.common.Pipelines;
import org.apache.flink.api.common.functions.AggregateFunction;
import org.apache.flink.api.common.state.ValueState;
import org.apache.flink.api.common.state.ValueStateDescriptor;
import org.apache.flink.configuration.Configuration;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.functions.KeyedProcessFunction;
import org.apache.flink.streaming.api.functions.windowing.ProcessWindowFunction;
import org.apache.flink.streaming.api.windowing.assigners.SlidingEventTimeWindows;
import org.apache.flink.streaming.api.windowing.windows.TimeWindow;
import org.apache.flink.util.Collector;

import java.time.Duration;
import java.time.Instant;
import java.util.HashSet;

/**
 * Détection de fraude PAR CLIENT sur les paiements de la boutique (topic watchstore.payments.v1, clé customer_id).
 * Quatre règles (streaming/alert_rules.yaml), alertes écrites dans analytics.alerts avec subject_id = customer_id :
 *  - fraud_repeated_refusals (critique) : au moins N refus sur la fenêtre ;
 *  - fraud_multiple_cards    (critique) : au moins N cartes différentes (empreintes) sur la fenêtre ;
 *  - fraud_order_burst       (critique) : au moins N tentatives de paiement sur la fenêtre (robot) ;
 *  - fraud_abnormal_amount   (attention) : montant au-dessus d'un plafond, ou N fois le panier moyen habituel du client.
 * Une alerte critique récente bloque le client à la caisse (Dashboard /v1/fraud/customers/{id}, lu par la boutique).
 * Identifiant d'alerte déterministe : rejouer après une panne ne duplique rien (ADR-009).
 */
public class FraudDetectionJob {
    static final Duration WINDOW = Duration.ofMinutes(Long.parseLong(Pipelines.env("ALERT_FRAUD_WINDOW_MIN", "10")));
    static final int MAX_REFUSALS = Integer.parseInt(Pipelines.env("ALERT_FRAUD_MAX_REFUSALS", "3"));
    static final int MAX_CARDS = Integer.parseInt(Pipelines.env("ALERT_FRAUD_MAX_CARDS", "3"));
    static final int MAX_ATTEMPTS = Integer.parseInt(Pipelines.env("ALERT_FRAUD_MAX_ATTEMPTS", "6"));
    static final long AMOUNT_CEILING_CENTS = Long.parseLong(Pipelines.env("ALERT_FRAUD_AMOUNT_CEILING_CENTS", "400000"));
    static final double AMOUNT_FACTOR = Double.parseDouble(Pipelines.env("ALERT_FRAUD_AMOUNT_FACTOR", "5"));

    public static void main(String[] args) throws Exception {
        StreamExecutionEnvironment env = Pipelines.environment(5_000);   // fraude : reprise rapide visée
        DataStream<EventEnvelope> payments = Pipelines.events(env, "watchstore.payments.v1", "flink-fraud", Duration.ofMinutes(2))
                .filter(e -> e.text("customer_id") != null).name("with-customer");

        DataStream<Alert> velocity = payments
                .keyBy(e -> e.text("customer_id"))
                .window(SlidingEventTimeWindows.of(WINDOW, Duration.ofMinutes(1)))
                .aggregate(new Velocity(), new VelocityRules()).name("fraud-velocity")
                .flatMap((Alert[] a, Collector<Alert> out) -> { for (Alert x : a) out.collect(x); }).returns(Alert.class);

        DataStream<Alert> amounts = payments
                .keyBy(e -> e.text("customer_id"))
                .process(new AbnormalAmount()).name("fraud-amount");

        Pipelines.sinkAlerts(velocity.union(amounts), "fraud");
        env.execute("watchstore-fraud-detection");
    }

    /** Compteurs d'une fenêtre : refus, tentatives, cartes distinctes, premier événement (sert à dédoublonner). */
    public static class Stats {
        public long refused, attempts, first = Long.MAX_VALUE;
        public HashSet<String> cards = new HashSet<>();
    }

    static class Velocity implements AggregateFunction<EventEnvelope, Stats, Stats> {
        public Stats createAccumulator() { return new Stats(); }
        public Stats add(EventEnvelope e, Stats s) {
            s.attempts++;
            if ("payment_refused".equals(e.eventType)) s.refused++;
            String fp = e.text("card_fingerprint");
            if (fp != null) s.cards.add(fp);
            s.first = Math.min(s.first, e.eventTimeMillis());
            return s;
        }
        public Stats getResult(Stats s) { return s; }
        public Stats merge(Stats a, Stats b) {
            a.refused += b.refused; a.attempts += b.attempts; a.cards.addAll(b.cards); a.first = Math.min(a.first, b.first); return a;
        }
    }

    /** Règles de vitesse. Le déclencheur est le premier événement de la rafale : les fenêtres glissantes qui
     *  contiennent la même rafale produisent le même identifiant, donc une seule alerte. */
    static class VelocityRules extends ProcessWindowFunction<Stats, Alert[], String, TimeWindow> {
        @Override
        public void process(String customer, Context ctx, Iterable<Stats> in, Collector<Alert[]> out) {
            Stats s = in.iterator().next();
            Instant at = Instant.ofEpochMilli(ctx.window().getEnd());
            String trigger = Long.toString(s.first);
            long minutes = WINDOW.toMinutes();
            java.util.List<Alert> found = new java.util.ArrayList<>();
            if (s.refused >= MAX_REFUSALS)
                found.add(Alert.of("fraud_repeated_refusals", "critical", customer, trigger,
                        String.format("%d paiements refusés en %d min pour le même client", s.refused, minutes), at));
            if (s.cards.size() >= MAX_CARDS)
                found.add(Alert.of("fraud_multiple_cards", "critical", customer, trigger,
                        String.format("%d cartes différentes essayées en %d min (test de cartes ?)", s.cards.size(), minutes), at));
            if (s.attempts >= MAX_ATTEMPTS)
                found.add(Alert.of("fraud_order_burst", "critical", customer, trigger,
                        String.format("%d tentatives de commande en %d min (robot ?)", s.attempts, minutes), at));
            if (!found.isEmpty()) out.collect(found.toArray(new Alert[0]));
        }
    }

    /** Montant anormal : plafond absolu, ou N fois le panier moyen des paiements acceptés du client (état par client). */
    static class AbnormalAmount extends KeyedProcessFunction<String, EventEnvelope, Alert> {
        private transient ValueState<long[]> history;   // [nombre de paiements acceptés, somme des montants]

        @Override
        public void open(Configuration parameters) {
            history = getRuntimeContext().getState(new ValueStateDescriptor<>("captured-history", long[].class));
        }

        @Override
        public void processElement(EventEnvelope e, Context ctx, Collector<Alert> out) throws Exception {
            long amount = e.number("amount_cents");
            long[] h = history.value() == null ? new long[2] : history.value();
            double avg = h[0] == 0 ? 0 : (double) h[1] / h[0];
            Instant at = Instant.ofEpochMilli(e.eventTimeMillis());
            if (amount >= AMOUNT_CEILING_CENTS) {
                out.collect(Alert.of("fraud_abnormal_amount", "warning", ctx.getCurrentKey(), e.eventId,
                        String.format("Commande de %.2f € au-dessus du plafond de contrôle (%.2f €)", amount / 100.0, AMOUNT_CEILING_CENTS / 100.0), at));
            } else if (h[0] >= 3 && amount > AMOUNT_FACTOR * avg) {
                out.collect(Alert.of("fraud_abnormal_amount", "warning", ctx.getCurrentKey(), e.eventId,
                        String.format("Commande de %.2f €, %.0f fois le panier moyen du client (%.2f €)", amount / 100.0, amount / avg, avg / 100.0), at));
            }
            if ("payment_captured".equals(e.eventType)) history.update(new long[]{h[0] + 1, h[1] + amount});
        }
    }
}
