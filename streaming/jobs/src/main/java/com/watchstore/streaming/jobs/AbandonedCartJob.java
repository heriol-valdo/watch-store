/*
 * AbandonedCartJob.java : job Flink « panier abandonné » (nom watchstore-abandoned-cart).
 * Entrée : watchstore.clickstream.v1 (groupe flink-abandoned-cart, retard toléré 5 min), événements
 *   add_to_cart, remove_from_cart, checkout_started produits par tools/traffic-generator (clé session_id).
 * Traitement : fenêtre de session par session_id, 30 min d'inactivité ; valeur du panier = somme de
 *   price_cents × quantity (retraits déduits).
 * Sortie : alerte « abandoned_cart » (gravité info, sujet = session_id) si aucun checkout_started et panier
 *   >= ALERT_CART_MIN_CENTS (défaut 10000, soit 100 €) ; écrite dans analytics.alerts et watchstore.alerts.v1.
 * Checkpoint toutes les 30 s (adéquation temps réel « moyenne »).
 */
package com.watchstore.streaming.jobs;

import com.watchstore.streaming.common.Alert;
import com.watchstore.streaming.common.EventEnvelope;
import com.watchstore.streaming.common.Pipelines;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.functions.windowing.ProcessWindowFunction;
import org.apache.flink.streaming.api.windowing.assigners.EventTimeSessionWindows;
import org.apache.flink.streaming.api.windowing.windows.TimeWindow;
import org.apache.flink.util.Collector;

import java.time.Duration;
import java.time.Instant;

/**
 * Panier abandonné : fenêtre de SESSION de 30 min d'inactivité (recommandation du sujet), clé session_id.
 * Alerte si la session contient un ajout au panier, pas de passage en caisse, et un panier significatif.
 */
public class AbandonedCartJob {
    static final long MIN_CART_CENTS = Long.parseLong(Pipelines.env("ALERT_CART_MIN_CENTS", "10000"));

    public static void main(String[] args) throws Exception {
        StreamExecutionEnvironment env = Pipelines.environment(30_000);   // adéquation « moyenne » : checkpoint moins fréquent
        DataStream<EventEnvelope> clicks = Pipelines.events(env, "watchstore.clickstream.v1", "flink-abandoned-cart", Duration.ofMinutes(5));
        DataStream<Alert> alerts = clicks
                .keyBy(e -> e.text("session_id"))
                .window(EventTimeSessionWindows.withGap(Duration.ofMinutes(30)))
                .process(new Detect()).name("abandoned-cart");
        Pipelines.sinkAlerts(alerts, "abandoned-cart");
        env.execute("watchstore-abandoned-cart");
    }

    static class Detect extends ProcessWindowFunction<EventEnvelope, Alert, String, TimeWindow> {
        @Override
        public void process(String session, Context ctx, Iterable<EventEnvelope> events, Collector<Alert> out) {
            long cart = 0;
            boolean checkout = false;
            for (EventEnvelope e : events) {
                switch (e.eventType) {
                    case "add_to_cart" -> cart += e.number("price_cents") * Math.max(1, e.number("quantity"));
                    case "remove_from_cart" -> cart -= e.number("price_cents") * Math.max(1, e.number("quantity"));
                    case "checkout_started" -> checkout = true;
                    default -> { }
                }
            }
            if (!checkout && cart >= MIN_CART_CENTS) {
                out.collect(Alert.of("abandoned_cart", "info", session, Long.toString(ctx.window().getStart()),
                        String.format("Panier abandonné de %.2f €", cart / 100.0), Instant.ofEpochMilli(ctx.window().getEnd())));
            }
        }
    }
}
