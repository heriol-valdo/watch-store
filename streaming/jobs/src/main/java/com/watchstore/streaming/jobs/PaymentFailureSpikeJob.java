/*
 * PaymentFailureSpikeJob.java : job Flink « pic d'échecs de paiement » (nom watchstore-payment-failure-spike).
 * Entrée : watchstore.payments.v1 (groupe flink-payment-spike, retard toléré 2 min), payment_captured et
 *   payment_refused.
 * Traitement : fenêtre glissante de 5 min avançant d'une minute, sur tout le flux ; compte [refus, total].
 * Sortie : alerte « payment_failure_spike » (critical, sujet « payments ») si refus >= ALERT_PAYMENT_MIN_FAILURES
 *   (défaut 5) et taux de refus >= ALERT_PAYMENT_MIN_RATIO (défaut 0.3) ; une alerte par fenêtre concernée
 *   (identifiant lié au début de fenêtre). Écrite dans analytics.alerts et watchstore.alerts.v1.
 * Checkpoint toutes les 5 s (reprise rapide). Démontrée par make demo-refus.
 */
package com.watchstore.streaming.jobs;

import com.watchstore.streaming.common.Alert;
import com.watchstore.streaming.common.EventEnvelope;
import com.watchstore.streaming.common.Pipelines;
import org.apache.flink.api.common.functions.AggregateFunction;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.functions.windowing.ProcessAllWindowFunction;
import org.apache.flink.streaming.api.windowing.assigners.SlidingEventTimeWindows;
import org.apache.flink.streaming.api.windowing.windows.TimeWindow;
import org.apache.flink.util.Collector;

import java.time.Duration;
import java.time.Instant;

/**
 * Pic d'échecs de paiement (rôle service_account / antifraude, adéquation « très forte »).
 * Fenêtre glissante de 5 min, pas d'1 min. Seuils lus dans l'environnement (streaming/alert_rules.yaml).
 */
public class PaymentFailureSpikeJob {
    static final int MIN_FAILURES = Integer.parseInt(Pipelines.env("ALERT_PAYMENT_MIN_FAILURES", "5"));
    static final double MIN_RATIO = Double.parseDouble(Pipelines.env("ALERT_PAYMENT_MIN_RATIO", "0.3"));

    public static void main(String[] args) throws Exception {
        StreamExecutionEnvironment env = Pipelines.environment(5_000);   // checkpoint plus court : reprise rapide visée
        DataStream<EventEnvelope> payments = Pipelines.events(env, "watchstore.payments.v1", "flink-payment-spike", Duration.ofMinutes(2));
        DataStream<Alert> alerts = payments
                .windowAll(SlidingEventTimeWindows.of(Duration.ofMinutes(5), Duration.ofMinutes(1)))
                .aggregate(new Count(), new Detect()).name("payment-spike");
        Pipelines.sinkAlerts(alerts, "payment-spike");
        env.execute("watchstore-payment-failure-spike");
    }

    static class Count implements AggregateFunction<EventEnvelope, long[], long[]> {
        public long[] createAccumulator() { return new long[2]; }   // [échecs, total]
        public long[] add(EventEnvelope e, long[] a) { if ("payment_refused".equals(e.eventType)) a[0]++; a[1]++; return a; }
        public long[] getResult(long[] a) { return a; }
        public long[] merge(long[] a, long[] b) { return new long[]{a[0] + b[0], a[1] + b[1]}; }
    }

    static class Detect extends ProcessAllWindowFunction<long[], Alert, TimeWindow> {
        @Override
        public void process(Context ctx, Iterable<long[]> in, Collector<Alert> out) {
            long[] c = in.iterator().next();
            double ratio = c[1] == 0 ? 0 : (double) c[0] / c[1];
            if (c[0] >= MIN_FAILURES && ratio >= MIN_RATIO) {
                out.collect(Alert.of("payment_failure_spike", "critical", "payments", Long.toString(ctx.window().getStart()),
                        String.format("%d paiements refusés sur %d en 5 min", c[0], c[1]), Instant.ofEpochMilli(ctx.window().getEnd())));
            }
        }
    }
}
