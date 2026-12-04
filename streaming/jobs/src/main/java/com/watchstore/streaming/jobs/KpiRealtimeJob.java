/*
 * KpiRealtimeJob.java : job Flink des KPI de la Vue d'ensemble (nom watchstore-kpi-realtime).
 * Entrées : watchstore.payments.v1 (groupe flink-kpi, retard toléré 10 min) et watchstore.inventory.v1
 *   (groupe flink-kpi-stockout, retard 2 min, relu depuis le début de la rétention à chaque nouvelle soumission).
 * Traitements : fenêtre fixe d'une minute en temps métier sur tout le flux de paiements (orders_count =
 *   payment_captured, revenue_cents = somme des amount_cents capturés, payment_failures = payment_refused),
 *   publiée en continu (EarlyUpdates : toutes les 10 s tant que la minute reçoit des paiements, puis à sa clôture) ;
 *   StockoutTracker garde le dernier disponible par couple produit|entrepôt et publie stockout_rate à chaque
 *   fin de minute où le stock a bougé.
 * Sortie : analytics.kpi_windows, upsert sur (window_start, metric) ; batch_id toujours 0 (colonne réservée).
 * Lu par data/dashboard-api (/v1/dashboard/summary, /v1/dashboard/orders-hourly). Checkpoint toutes les 10 s.
 */
package com.watchstore.streaming.jobs;

import com.watchstore.streaming.common.EventEnvelope;
import com.watchstore.streaming.common.Pipelines;
import org.apache.flink.api.common.functions.AggregateFunction;
import org.apache.flink.api.common.state.MapState;
import org.apache.flink.api.common.state.MapStateDescriptor;
import org.apache.flink.api.common.state.ValueState;
import org.apache.flink.api.common.state.ValueStateDescriptor;
import org.apache.flink.configuration.Configuration;
import org.apache.flink.connector.kafka.source.enumerator.initializer.OffsetsInitializer;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.functions.KeyedProcessFunction;
import org.apache.flink.streaming.api.functions.windowing.ProcessAllWindowFunction;
import org.apache.flink.streaming.api.windowing.assigners.TumblingEventTimeWindows;
import org.apache.flink.streaming.api.windowing.triggers.Trigger;
import org.apache.flink.streaming.api.windowing.triggers.TriggerResult;
import org.apache.flink.streaming.api.windowing.windows.TimeWindow;
import org.apache.flink.util.Collector;

import java.sql.Timestamp;
import java.time.Duration;

/**
 * Chiffres du jour (onglet Vue d'ensemble) : tout ce que Flink écrit dans analytics.kpi_windows.
 * <ul>
 *   <li>payments.v1, fenêtre fixe d'une minute en temps métier : commandes payées, chiffre d'affaires, échecs de paiement
 *       (l'API Dashboard agrège par heure et par jour ; le panier moyen = CA / commandes est calculé par l'API).</li>
 *   <li>inventory.v1, instantané par minute : taux de rupture {@code stockout_rate} = part des couples produit × entrepôt
 *       dont le disponible est à 0 (valeur entre 0 et 1).</li>
 * </ul>
 * Sink idempotent : (window_start, metric) est la clé, une fenêtre rejouée réécrit la même valeur.
 */
public class KpiRealtimeJob {

    public record Kpi(long windowStart, long windowEnd, String metric, double value) {}

    public static void main(String[] args) throws Exception {
        StreamExecutionEnvironment env = Pipelines.environment(10_000);
        DataStream<EventEnvelope> payments = Pipelines.events(env, "watchstore.payments.v1", "flink-kpi", Duration.ofMinutes(10));

        // Sans EarlyUpdates, une minute n'est écrite qu'à sa clôture : quand arrive un paiement daté d'au moins 10 min
        // plus tard (retard toléré). Le CA s'affichait donc avec 10 min de retard, et jamais si le trafic s'arrêtait.
        DataStream<Kpi> kpis = payments
                .windowAll(TumblingEventTimeWindows.of(Duration.ofMinutes(1)))
                .trigger(new EarlyUpdates(Duration.ofSeconds(10)))
                .aggregate(new Totals(), new ToKpis()).name("kpi-1min");

        // Le taux de rupture dépend du DERNIER état connu de chaque couple, pas seulement des événements de la minute :
        // une nouvelle soumission du job (sans checkpoint) relit donc inventory.v1 depuis le début de la rétention
        // pour reconstruire l'état. Les fenêtres déjà écrites sont réécrites à l'identique (upsert).
        DataStream<EventEnvelope> stock = Pipelines.events(env, "watchstore.inventory.v1", "flink-kpi-stockout",
                Duration.ofMinutes(2), OffsetsInitializer.earliest());
        DataStream<Kpi> stockout = stock
                .filter(e -> e.payload.hasNonNull("available") && e.payload.hasNonNull("product_id") && e.payload.hasNonNull("warehouse_id"))
                .keyBy(e -> "all")   // agrégat global : volume faible (74 couples au seed), une seule sous-tâche suffit
                .process(new StockoutTracker()).name("stockout-rate");

        kpis.union(stockout).addSink(Pipelines.postgres(
                // batch_id : réservé (colonne héritée d'un micro-batch Spark) ; Flink n'a pas de numéro de lot, il écrit 0
                "INSERT INTO kpi_windows (window_start, window_end, metric, value, batch_id) VALUES (?,?,?,?,0) "
                        + "ON CONFLICT (window_start, metric) DO UPDATE SET value = EXCLUDED.value, computed_at = now()",
                (ps, k) -> {
                    ps.setTimestamp(1, new Timestamp(k.windowStart())); ps.setTimestamp(2, new Timestamp(k.windowEnd()));
                    ps.setString(3, k.metric()); ps.setDouble(4, k.value());
                })).name("kpi:postgres");
        env.execute("watchstore-kpi-realtime");
    }

    /** [commandes payées, CA en centimes, échecs] */
    static class Totals implements AggregateFunction<EventEnvelope, long[], long[]> {
        public long[] createAccumulator() { return new long[3]; }
        public long[] add(EventEnvelope e, long[] acc) {
            if ("payment_captured".equals(e.eventType)) { acc[0]++; acc[1] += e.number("amount_cents"); }
            else if ("payment_refused".equals(e.eventType)) { acc[2]++; }
            return acc;
        }
        public long[] getResult(long[] acc) { return acc; }
        public long[] merge(long[] a, long[] b) { return new long[]{a[0] + b[0], a[1] + b[1], a[2] + b[2]}; }
    }

    static class ToKpis extends ProcessAllWindowFunction<long[], Kpi, TimeWindow> {
        @Override
        public void process(Context ctx, Iterable<long[]> in, Collector<Kpi> out) {
            long[] t = in.iterator().next();
            TimeWindow w = ctx.window();
            out.collect(new Kpi(w.getStart(), w.getEnd(), "orders_count", t[0]));
            out.collect(new Kpi(w.getStart(), w.getEnd(), "revenue_cents", t[1]));
            out.collect(new Kpi(w.getStart(), w.getEnd(), "payment_failures", t[2]));
        }
    }

    /**
     * Déclencheur des fenêtres de paiements : résultat provisoire au plus tard {@code interval} (heure machine) après un
     * paiement, puis résultat définitif quand le watermark passe la fin de la fenêtre (comme EventTimeTrigger). Chaque
     * publication donne le total de la fenêtre depuis son début : le sink l'écrit par upsert sur (window_start, metric),
     * la dernière valeur remplace les précédentes, rien n'est compté deux fois. Une fenêtre sans nouveau paiement ne
     * republie rien. En rattrapage (relecture rapide de Kafka), la publication à la clôture garantit le total.
     */
    static class EarlyUpdates extends Trigger<Object, TimeWindow> {
        private final long intervalMs;
        /** heure machine de la publication provisoire déjà programmée (null : aucune en attente) */
        private final ValueStateDescriptor<Long> pending = new ValueStateDescriptor<>("early-update-at", Long.class);

        EarlyUpdates(Duration interval) { this.intervalMs = interval.toMillis(); }

        @Override
        public TriggerResult onElement(Object element, long timestamp, TimeWindow window, TriggerContext ctx) throws Exception {
            if (window.maxTimestamp() <= ctx.getCurrentWatermark()) return TriggerResult.FIRE;   // fenêtre déjà close
            ctx.registerEventTimeTimer(window.maxTimestamp());
            ValueState<Long> at = ctx.getPartitionedState(pending);
            if (at.value() == null) {
                long next = ctx.getCurrentProcessingTime() + intervalMs;
                ctx.registerProcessingTimeTimer(next);
                at.update(next);
            }
            return TriggerResult.CONTINUE;
        }

        @Override
        public TriggerResult onProcessingTime(long time, TimeWindow window, TriggerContext ctx) throws Exception {
            ctx.getPartitionedState(pending).clear();
            return TriggerResult.FIRE;
        }

        @Override
        public TriggerResult onEventTime(long time, TimeWindow window, TriggerContext ctx) {
            return time == window.maxTimestamp() ? TriggerResult.FIRE : TriggerResult.CONTINUE;
        }

        @Override
        public void clear(TimeWindow window, TriggerContext ctx) throws Exception {
            ctx.deleteEventTimeTimer(window.maxTimestamp());
            ValueState<Long> at = ctx.getPartitionedState(pending);
            if (at.value() != null) ctx.deleteProcessingTimeTimer(at.value());
            at.clear();
        }
    }

    /**
     * Taux de rupture. Chaque événement de stock porte l'état complet de la ligne (dont {@code available}) :
     * on garde, par couple produit|entrepôt, le disponible le plus récent (heure métier) et deux compteurs
     * [couples connus, couples à 0]. Un timer en temps métier publie la valeur à la fin de chaque minute
     * où le stock a bougé ; l'API lit la dernière valeur publiée, qui reste vraie tant que rien ne bouge.
     * Un événement plus ancien que celui déjà retenu pour le couple (désordre, rejeu) est ignoré.
     */
    static class StockoutTracker extends KeyedProcessFunction<String, EventEnvelope, Kpi> {
        /** couple -> [heure métier du dernier événement retenu, disponible] */
        private transient MapState<String, long[]> couples;
        /** [couples connus, couples dont le disponible est à 0] */
        private transient ValueState<long[]> counts;

        @Override
        public void open(Configuration parameters) {
            couples = getRuntimeContext().getMapState(
                    new MapStateDescriptor<>("couples", String.class, long[].class));
            counts = getRuntimeContext().getState(new ValueStateDescriptor<>("counts", long[].class));
        }

        @Override
        public void processElement(EventEnvelope e, Context ctx, Collector<Kpi> out) throws Exception {
            String couple = e.text("product_id") + "|" + e.text("warehouse_id");
            long time = e.eventTimeMillis();
            long available = e.number("available");
            long[] previous = couples.get(couple);
            if (previous != null && previous[0] > time) return;   // état déjà plus récent pour ce couple

            long[] c = counts.value();
            if (c == null) c = new long[2];
            boolean outNow = available <= 0;
            if (previous == null) {
                c[0]++;
                if (outNow) c[1]++;
            } else {
                boolean outBefore = previous[1] <= 0;
                if (outNow && !outBefore) c[1]++;
                else if (!outNow && outBefore) c[1]--;
            }
            couples.put(couple, new long[]{time, available});
            counts.update(c);
            long minuteEnd = (time / 60_000 + 1) * 60_000;
            ctx.timerService().registerEventTimeTimer(minuteEnd);   // une valeur par minute où le stock a bougé
        }

        @Override
        public void onTimer(long ts, OnTimerContext ctx, Collector<Kpi> out) throws Exception {
            long[] c = counts.value();
            if (c == null || c[0] == 0) return;
            double rate = Math.round(10_000.0 * c[1] / c[0]) / 10_000.0;
            out.collect(new Kpi(ts - 60_000, ts, "stockout_rate", rate));
        }
    }
}
