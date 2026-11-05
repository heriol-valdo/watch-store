/*
 * OrderPeakJob.java : job Flink « pic de commandes » (nom watchstore-order-peak).
 * Entrée : watchstore.payments.v1 (groupe flink-order-peak, retard toléré 2 min), seuls les payment_captured.
 * Traitement : comptage par fenêtre fixe d'une minute (temps métier), puis PeakDetector (clé unique) qui
 *   compare les WINDOW_MIN dernières minutes à la moyenne des BASELINE_MIN minutes précédentes.
 * Sortie : alerte « order_peak » (warning, sujet « orders ») si recent >= FACTOR × attendu et recent >= MIN_ORDERS,
 *   une seule par pic ; aucune alerte pendant le préchauffage (WINDOW_MIN + BASELINE_MIN minutes d'historique).
 * Variables : ALERT_ORDER_PEAK_WINDOW_MIN (5), ALERT_ORDER_PEAK_BASELINE_MIN (30), ALERT_ORDER_PEAK_FACTOR (3),
 *   ALERT_ORDER_PEAK_MIN_ORDERS (20). Checkpoint toutes les 10 s. Testé par OrderPeakDetectorTest.
 */
package com.watchstore.streaming.jobs;

import com.watchstore.streaming.common.Alert;
import com.watchstore.streaming.common.EventEnvelope;
import com.watchstore.streaming.common.Pipelines;
import org.apache.flink.api.common.functions.AggregateFunction;
import org.apache.flink.api.common.state.MapState;
import org.apache.flink.api.common.state.MapStateDescriptor;
import org.apache.flink.api.common.state.ValueState;
import org.apache.flink.api.common.state.ValueStateDescriptor;
import org.apache.flink.api.common.typeinfo.Types;
import org.apache.flink.configuration.Configuration;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.functions.KeyedProcessFunction;
import org.apache.flink.streaming.api.functions.windowing.ProcessAllWindowFunction;
import org.apache.flink.streaming.api.windowing.assigners.TumblingEventTimeWindows;
import org.apache.flink.streaming.api.windowing.windows.TimeWindow;
import org.apache.flink.util.Collector;

import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * Pic de commandes (streaming/alert_rules.yaml, order_peak).
 * 1. Fenêtre fixe d'une minute en temps métier : nombre de commandes payées (payment_captured), comme orders_count.
 * 2. Détecteur à état : somme des {@code WINDOW_MIN} dernières minutes (fenêtre glissante courte, pas d'1 min)
 *    comparée à la moyenne, ramenée à la même durée, des {@code BASELINE_MIN} minutes qui la précèdent.
 *    Alerte « warning » si la fenêtre courte atteint {@code FACTOR} fois la moyenne ET au moins {@code MIN_ORDERS}
 *    commandes (plancher contre les faux pics à faible trafic). Une seule alerte par pic, réarmement au retour à la normale.
 * Les minutes sans commande comptent pour 0. Pas d'alerte tant que l'historique ne couvre pas la période de référence.
 */
public class OrderPeakJob {
    static final int WINDOW_MIN = Integer.parseInt(Pipelines.env("ALERT_ORDER_PEAK_WINDOW_MIN", "5"));
    static final int BASELINE_MIN = Integer.parseInt(Pipelines.env("ALERT_ORDER_PEAK_BASELINE_MIN", "30"));
    static final double FACTOR = Double.parseDouble(Pipelines.env("ALERT_ORDER_PEAK_FACTOR", "3"));
    static final long MIN_ORDERS = Long.parseLong(Pipelines.env("ALERT_ORDER_PEAK_MIN_ORDERS", "20"));

    /** Commandes payées pendant la minute qui commence à {@code minuteStart} (epoch ms). */
    public record MinuteCount(long minuteStart, long orders) {}

    public static void main(String[] args) throws Exception {
        StreamExecutionEnvironment env = Pipelines.environment(10_000);
        DataStream<EventEnvelope> payments = Pipelines.events(env, "watchstore.payments.v1", "flink-order-peak", Duration.ofMinutes(2));
        DataStream<Alert> alerts = payments
                .filter(e -> "payment_captured".equals(e.eventType))
                .windowAll(TumblingEventTimeWindows.of(Duration.ofMinutes(1)))
                .aggregate(new Count(), new ToMinute()).name("orders-per-minute")
                .keyBy(m -> "orders")   // série unique : un seul détecteur avec son historique
                .process(new PeakDetector(WINDOW_MIN, BASELINE_MIN, FACTOR, MIN_ORDERS)).name("order-peak");
        Pipelines.sinkAlerts(alerts, "order-peak");
        env.execute("watchstore-order-peak");
    }

    static class Count implements AggregateFunction<EventEnvelope, Long, Long> {
        public Long createAccumulator() { return 0L; }
        public Long add(EventEnvelope e, Long acc) { return acc + 1; }
        public Long getResult(Long acc) { return acc; }
        public Long merge(Long a, Long b) { return a + b; }
    }

    static class ToMinute extends ProcessAllWindowFunction<Long, MinuteCount, TimeWindow> {
        @Override
        public void process(Context ctx, Iterable<Long> in, Collector<MinuteCount> out) {
            out.collect(new MinuteCount(ctx.window().getStart(), in.iterator().next()));
        }
    }

    static class PeakDetector extends KeyedProcessFunction<String, MinuteCount, Alert> {
        private static final long MINUTE = 60_000;
        private final int windowMin;
        private final int baselineMin;
        private final double factor;
        private final long minOrders;

        private transient MapState<Long, Long> perMinute;    // début de minute -> commandes payées
        private transient ValueState<Long> firstMinute;      // première minute vue : sert au préchauffage
        private transient ValueState<Boolean> inPeak;        // une seule alerte par pic

        PeakDetector(int windowMin, int baselineMin, double factor, long minOrders) {
            this.windowMin = windowMin; this.baselineMin = baselineMin; this.factor = factor; this.minOrders = minOrders;
        }

        @Override
        public void open(Configuration parameters) {
            perMinute = getRuntimeContext().getMapState(new MapStateDescriptor<>("per-minute", Types.LONG, Types.LONG));
            firstMinute = getRuntimeContext().getState(new ValueStateDescriptor<>("first-minute", Types.LONG));
            inPeak = getRuntimeContext().getState(new ValueStateDescriptor<>("in-peak", Types.BOOLEAN));
        }

        @Override
        public void processElement(MinuteCount m, Context ctx, Collector<Alert> out) throws Exception {
            long current = m.minuteStart();
            if (firstMinute.value() == null) firstMinute.update(current);
            perMinute.put(current, m.orders());

            long shortStart = current - (windowMin - 1) * MINUTE;    // fenêtre courte : [shortStart, current]
            long baseStart = shortStart - baselineMin * MINUTE;       // référence : [baseStart, shortStart[
            long recent = 0, base = 0;
            List<Long> expired = new ArrayList<>();
            for (Map.Entry<Long, Long> en : perMinute.entries()) {
                long minute = en.getKey();
                if (minute < baseStart) expired.add(minute);          // état borné : on oublie au-delà de la référence
                else if (minute >= shortStart) recent += en.getValue();
                else base += en.getValue();
            }
            for (Long minute : expired) perMinute.remove(minute);

            if (firstMinute.value() > baseStart) return;              // préchauffage : historique insuffisant

            double expected = (double) base * windowMin / baselineMin; // moyenne récente ramenée à la fenêtre courte
            boolean peak = recent >= minOrders && recent >= factor * expected;
            if (peak && !Boolean.TRUE.equals(inPeak.value())) {
                out.collect(Alert.of("order_peak", "warning", "orders", Long.toString(current),
                        String.format("Pic de commandes : %d commandes payées en %d min, contre %.1f en moyenne sur les %d min précédentes",
                                recent, windowMin, expected, baselineMin),
                        Instant.ofEpochMilli(current + MINUTE)));
                inPeak.update(true);
            } else if (!peak) {
                inPeak.clear();   // réarmement
            }
        }
    }
}
