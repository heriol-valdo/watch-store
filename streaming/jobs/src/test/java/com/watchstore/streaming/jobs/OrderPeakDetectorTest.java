/*
 * OrderPeakDetectorTest.java : tests unitaires de OrderPeakJob.PeakDetector (JUnit 5, harnais d'opérateur Flink).
 * Entrées : séries MinuteCount fabriquées (fenêtre 5 min, référence 30 min, facteur 3, plancher 20).
 * Vérifie : une seule alerte par pic et réarmement ; aucune alerte pendant le préchauffage ;
 *   minutes sans commande comptées à 0 et plancher MIN_ORDERS respecté.
 * Lancement : cd streaming && mvn -B verify.
 */
package com.watchstore.streaming.jobs;

import com.watchstore.streaming.common.Alert;
import org.apache.flink.api.common.typeinfo.Types;
import org.apache.flink.streaming.api.operators.KeyedProcessOperator;
import org.apache.flink.streaming.util.KeyedOneInputStreamOperatorTestHarness;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** Pic de commandes : fenêtre courte de 5 min contre la moyenne des 30 min précédentes, facteur 3, plancher 20. */
class OrderPeakDetectorTest {
    private static final long MINUTE = 60_000;

    private static KeyedOneInputStreamOperatorTestHarness<String, OrderPeakJob.MinuteCount, Alert> harness() throws Exception {
        var h = new KeyedOneInputStreamOperatorTestHarness<String, OrderPeakJob.MinuteCount, Alert>(
                new KeyedProcessOperator<>(new OrderPeakJob.PeakDetector(5, 30, 3.0, 20)), m -> "orders", Types.STRING);
        h.open();
        return h;
    }

    private static void minutes(KeyedOneInputStreamOperatorTestHarness<String, OrderPeakJob.MinuteCount, Alert> h,
                                int from, int to, long orders) throws Exception {
        for (int i = from; i <= to; i++) h.processElement(new OrderPeakJob.MinuteCount(i * MINUTE, orders), i * MINUTE);
    }

    @Test
    void uneAlerteParPicEtRearmement() throws Exception {
        var h = harness();
        minutes(h, 0, 39, 10);     // trafic régulier : 50 commandes / 5 min, aucune alerte
        assertTrue(h.extractOutputValues().isEmpty());

        minutes(h, 40, 44, 60);    // rafale : alerte dès que 5 min cumulent 3 × 50 = 150 (minute 41)
        minutes(h, 45, 79, 10);    // retour au calme : réarmement
        List<Alert> out = h.extractOutputValues();
        assertEquals(1, out.size());
        assertEquals("order_peak", out.get(0).alertType);
        assertEquals("warning", out.get(0).severity);
        assertEquals(42 * MINUTE, out.get(0).eventTime.toEpochMilli());   // fin de la minute 41

        minutes(h, 80, 84, 60);    // deuxième pic : deuxième alerte
        assertEquals(2, h.extractOutputValues().size());
        h.close();
    }

    @Test
    void pasDAlertePendantLePrechauffage() throws Exception {
        var h = harness();
        minutes(h, 0, 4, 100);     // forte activité dès le démarrage, mais pas encore 35 min d'historique
        assertTrue(h.extractOutputValues().isEmpty());
        h.close();
    }

    @Test
    void minutesSansCommandeEtPlancher() throws Exception {
        var h = harness();
        h.processElement(new OrderPeakJob.MinuteCount(0, 1), 0);   // une commande, puis 40 min sans rien
        minutes(h, 40, 40, 15);    // moyenne nulle mais sous le plancher de 20 : pas d'alerte
        assertTrue(h.extractOutputValues().isEmpty());
        minutes(h, 41, 41, 10);    // 25 commandes en 5 min après le silence : pic
        assertEquals(1, h.extractOutputValues().size());
        h.close();
    }
}
