/*
 * WarehouseFillJob.java : job Flink « taux de remplissage des entrepôts » (nom watchstore-warehouse-fill).
 * Entrée : watchstore.inventory.v1 (groupe flink-warehouse-fill, retard toléré 2 min), événements portant
 *   on_hand et capacity_units.
 * Traitement : clé warehouse_id ; état = dernier on_hand par produit et capacité ; un timer en temps métier
 *   publie à chaque fin de minute où le stock a bougé units / capacity (pourcentage à 2 décimales).
 * Sorties : analytics.warehouse_fill, upsert sur (warehouse_id, window_start), statut saturation_proche au-dessus
 *   du seuil ; alerte « warehouse_saturation » (warning) au passage au-dessus de ALERT_WAREHOUSE_PCT (défaut 90).
 * Lu par services/dashboard (/v1/logistics/warehouses/fill-rate, onglet Logistique). Checkpoint toutes les 10 s.
 */
package com.watchstore.streaming.jobs;

import com.watchstore.streaming.common.Alert;
import com.watchstore.streaming.common.EventEnvelope;
import com.watchstore.streaming.common.Pipelines;
import org.apache.flink.api.common.state.MapState;
import org.apache.flink.api.common.state.MapStateDescriptor;
import org.apache.flink.api.common.state.ValueState;
import org.apache.flink.api.common.state.ValueStateDescriptor;
import org.apache.flink.configuration.Configuration;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.datastream.SingleOutputStreamOperator;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.functions.KeyedProcessFunction;
import org.apache.flink.util.Collector;
import org.apache.flink.util.OutputTag;

import java.sql.Timestamp;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;

/**
 * Taux de remplissage par entrepôt (onglet Logistique) = unités en stock / capacité.
 * Clé warehouse_id (le topic est partitionné par entrepôt). État : unités par produit.
 * Un timer en temps métier publie une mesure par minute ; alerte au-dessus du seuil (90 % par défaut).
 */
public class WarehouseFillJob {
    static final double THRESHOLD = Double.parseDouble(Pipelines.env("ALERT_WAREHOUSE_PCT", "90"));
    static final OutputTag<Alert> ALERTS = new OutputTag<>("saturation") {};

    public record Fill(String warehouseId, long windowStart, long units, long capacity, double pct) {}

    public static void main(String[] args) throws Exception {
        StreamExecutionEnvironment env = Pipelines.environment(10_000);
        DataStream<EventEnvelope> stock = Pipelines.events(env, "watchstore.inventory.v1", "flink-warehouse-fill", Duration.ofMinutes(2));
        SingleOutputStreamOperator<Fill> fills = stock
                .filter(e -> e.payload.has("on_hand") && e.payload.has("capacity_units"))
                .keyBy(e -> e.text("warehouse_id"))
                .process(new FillTracker()).name("warehouse-fill");
        fills.addSink(Pipelines.postgres(
                "INSERT INTO warehouse_fill (warehouse_id, window_start, units, capacity, fill_pct, status) VALUES (?,?,?,?,?,?) "
                        + "ON CONFLICT (warehouse_id, window_start) DO UPDATE SET units = EXCLUDED.units, fill_pct = EXCLUDED.fill_pct, status = EXCLUDED.status",
                (ps, f) -> {
                    ps.setString(1, f.warehouseId()); ps.setTimestamp(2, new Timestamp(f.windowStart()));
                    ps.setLong(3, f.units()); ps.setLong(4, f.capacity()); ps.setDouble(5, f.pct());
                    ps.setString(6, f.pct() >= THRESHOLD ? "saturation_proche" : "normal");
                })).name("fill:postgres");
        Pipelines.sinkAlerts(fills.getSideOutput(ALERTS), "warehouse-fill");
        env.execute("watchstore-warehouse-fill");
    }

    static class FillTracker extends KeyedProcessFunction<String, EventEnvelope, Fill> {
        private transient MapState<String, Long> unitsByProduct;
        private transient ValueState<Long> capacity;
        private transient ValueState<Boolean> saturated;

        @Override
        public void open(Configuration parameters) {
            unitsByProduct = getRuntimeContext().getMapState(new MapStateDescriptor<>("units", String.class, Long.class));
            capacity = getRuntimeContext().getState(new ValueStateDescriptor<>("capacity", Long.class));
            saturated = getRuntimeContext().getState(new ValueStateDescriptor<>("saturated", Boolean.class));
        }

        @Override
        public void processElement(EventEnvelope e, Context ctx, Collector<Fill> out) throws Exception {
            unitsByProduct.put(e.text("product_id"), e.number("on_hand"));
            capacity.update(e.number("capacity_units"));
            long minuteEnd = (e.eventTimeMillis() / 60_000 + 1) * 60_000;
            ctx.timerService().registerEventTimeTimer(minuteEnd);   // une mesure par minute et par entrepôt
        }

        @Override
        public void onTimer(long ts, OnTimerContext ctx, Collector<Fill> out) throws Exception {
            long units = 0;
            for (Map.Entry<String, Long> u : unitsByProduct.entries()) units += u.getValue();
            long cap = capacity.value();
            double pct = Math.round(10_000.0 * units / cap) / 100.0;
            out.collect(new Fill(ctx.getCurrentKey(), ts - 60_000, units, cap, pct));
            boolean nowSaturated = pct >= THRESHOLD;
            if (nowSaturated && !Boolean.TRUE.equals(saturated.value())) {
                ctx.output(ALERTS, Alert.of("warehouse_saturation", "warning", ctx.getCurrentKey(), Long.toString(ts),
                        String.format("Entrepôt %s rempli à %.1f %%", ctx.getCurrentKey(), pct), Instant.ofEpochMilli(ts)));
            }
            saturated.update(nowSaturated);
        }
    }
}
