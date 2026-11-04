/*
 * LowStockAlertJob.java : job Flink « rupture de stock proche » (nom watchstore-low-stock-alert).
 * Entrée : watchstore.inventory.v1 (groupe flink-low-stock, retard toléré 2 min) ; chaque événement de stock
 *   porte l'état complet de la ligne (available, reorder_threshold, product_id, warehouse_id).
 * Traitement : clé produit|entrepôt, état « déjà alerté » avec TTL de 7 jours ; une alerte par passage sous
 *   le seuil (available <= reorder_threshold), réarmement quand le disponible repasse au-dessus.
 * Sortie : alerte « low_stock » (critical si available = 0, sinon warning ; sujet = product_id) dans
 *   analytics.alerts et watchstore.alerts.v1. Démontrée par make demo-rupture. Checkpoint toutes les 10 s.
 */
package com.watchstore.streaming.jobs;

import com.watchstore.streaming.common.Alert;
import com.watchstore.streaming.common.EventEnvelope;
import com.watchstore.streaming.common.Pipelines;
import org.apache.flink.api.common.state.StateTtlConfig;
import org.apache.flink.api.common.state.ValueState;
import org.apache.flink.api.common.state.ValueStateDescriptor;
import org.apache.flink.api.common.time.Time;
import org.apache.flink.configuration.Configuration;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.functions.KeyedProcessFunction;
import org.apache.flink.util.Collector;

import java.time.Duration;

/**
 * Cas d'usage principal de la démo : RUPTURE DE STOCK PROCHE.
 * Clé : (product_id, warehouse_id). État : « déjà alerté ? » pour ne lever qu'une alerte par passage sous le seuil.
 * L'alerte se réarme quand le disponible repasse au-dessus du seuil (réception d'un lot).
 */
public class LowStockAlertJob {

    public static void main(String[] args) throws Exception {
        StreamExecutionEnvironment env = Pipelines.environment(10_000);
        DataStream<EventEnvelope> stock = Pipelines.events(env, "watchstore.inventory.v1", "flink-low-stock", Duration.ofMinutes(2));
        DataStream<Alert> alerts = stock
                .filter(e -> e.payload.has("available") && e.payload.has("reorder_threshold"))
                .keyBy(e -> e.text("product_id") + "|" + e.text("warehouse_id"))
                .process(new LowStockDetector()).name("low-stock-detector");
        Pipelines.sinkAlerts(alerts, "low-stock");
        env.execute("watchstore-low-stock-alert");
    }

    public static class LowStockDetector extends KeyedProcessFunction<String, EventEnvelope, Alert> {
        private transient ValueState<Boolean> alerted;

        @Override
        public void open(Configuration parameters) {
            ValueStateDescriptor<Boolean> d = new ValueStateDescriptor<>("alerted", Boolean.class);
            d.enableTimeToLive(StateTtlConfig.newBuilder(Time.days(7)).build());   // état borné (sujet : limiter la durée de vie de l'état)
            alerted = getRuntimeContext().getState(d);
        }

        @Override
        public void processElement(EventEnvelope e, Context ctx, Collector<Alert> out) throws Exception {
            long available = e.number("available");
            long threshold = e.number("reorder_threshold");
            boolean already = Boolean.TRUE.equals(alerted.value());
            if (available <= threshold && !already) {
                String severity = available == 0 ? "critical" : "warning";
                out.collect(Alert.of("low_stock", severity, e.text("product_id"), e.eventId,
                        String.format("%s : plus que %d en stock à %s (seuil %d)", e.text("product_id"), available, e.text("warehouse_id"), threshold),
                        e.eventTime));
                alerted.update(true);
            } else if (available > threshold && already) {
                alerted.clear();   // réarmement après réassort
            }
        }
    }
}
