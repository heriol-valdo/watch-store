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
