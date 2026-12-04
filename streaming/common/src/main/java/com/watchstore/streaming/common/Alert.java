/*
 * Alert.java : modèle d'une alerte temps réel, partagé par les six jobs d'alerte.
 * Entrées : type (low_stock, payment_failure_spike, order_peak, abandoned_cart, warehouse_saturation, fraud_*),
 *   gravité (info, warning, critical), sujet (product_id, warehouse_id, session_id, customer_id, « payments » ou « orders »),
 *   élément déclencheur (event_id ou début de fenêtre), message lisible et heure métier.
 * Sortie : objet écrit par Pipelines.sinkAlerts dans analytics.alerts (PostgreSQL) et dans watchstore.alerts.v1
 *   (Kafka, JSON Jackson : noms de champs Java tels quels, alertId, alertType, severity, subjectId, message, eventTime).
 * Règle clé : alertId = SHA-1 de « type|sujet|déclencheur », déterministe ; avec ON CONFLICT (alert_id) DO NOTHING,
 *   un rejeu après panne ne crée jamais de doublon (ADR-009).
 * Les valeurs de type et de gravité doivent respecter les CHECK de data/databases/postgres/sql/05_analytics.sql.
 */
package com.watchstore.streaming.common;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.HexFormat;

/**
 * Alerte écrite dans analytics.alerts et dans le topic watchstore.alerts.v1.
 * L'identifiant est DÉTERMINISTE (hash du type, du sujet et de l'événement déclencheur) :
 * rejouer le même événement après une panne ne crée jamais une deuxième alerte (ADR-009).
 */
public class Alert {
    public String alertId;
    public String alertType;
    public String severity;
    public String subjectId;
    public String message;
    public Instant eventTime;

    public Alert() {}

    public static Alert of(String type, String severity, String subject, String trigger, String message, Instant eventTime) {
        Alert a = new Alert();
        a.alertType = type; a.severity = severity; a.subjectId = subject; a.message = message; a.eventTime = eventTime;
        a.alertId = sha1(type + "|" + subject + "|" + trigger);
        return a;
    }

    static String sha1(String s) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-1").digest(s.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) { throw new IllegalStateException(e); }
    }
}
