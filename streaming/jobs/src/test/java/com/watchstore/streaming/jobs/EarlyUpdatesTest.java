/*
 * EarlyUpdatesTest.java : test unitaire de KpiRealtimeJob.EarlyUpdates (JUnit 5, TriggerTestHarness de Flink).
 * Entrées : paiements fictifs dans la fenêtre [0, 60 s), heure machine et watermark avancés à la main.
 * Vérifie : publication provisoire 10 s (heure machine) après un paiement, une seule programmée à la fois ;
 *   publication définitive quand le watermark passe la fin de la fenêtre, même sans nouveau paiement ;
 *   fenêtre sans paiement = aucune publication ; état et timers effacés à la purge.
 * Lancement : cd streaming && mvn -B verify.
 */
package com.watchstore.streaming.jobs;

import org.apache.flink.api.java.tuple.Tuple2;
import org.apache.flink.streaming.api.windowing.triggers.TriggerResult;
import org.apache.flink.streaming.api.windowing.windows.TimeWindow;
import org.apache.flink.streaming.runtime.operators.windowing.TriggerTestHarness;
import org.apache.flink.streaming.runtime.streamrecord.StreamRecord;
import org.junit.jupiter.api.Test;

import java.time.Duration;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;

/** Le chiffre d'affaires d'une minute est publié pendant la minute, pas seulement 10 min après sa fin. */
class EarlyUpdatesTest {

    private static final TimeWindow MINUTE = new TimeWindow(0, 60_000);

    private static TriggerTestHarness<Object, TimeWindow> harness() throws Exception {
        var h = new TriggerTestHarness<>(new KpiRealtimeJob.EarlyUpdates(Duration.ofSeconds(10)), new TimeWindow.Serializer());
        h.advanceProcessingTime(0);
        return h;
    }

    @Test
    void publieEnCoursDeMinuteSansAttendreLeRetardTolere() throws Exception {
        var h = harness();
        assertEquals(TriggerResult.CONTINUE, h.processElement(new StreamRecord<>("paiement", 1_000), MINUTE));
        assertEquals(TriggerResult.CONTINUE, h.processElement(new StreamRecord<>("paiement", 2_000), MINUTE));
        assertEquals(1, h.numProcessingTimeTimers(), "une seule publication provisoire programmée");

        assertEquals(List.of(), h.advanceProcessingTime(9_999));
        assertEquals(List.of(Tuple2.of(MINUTE, TriggerResult.FIRE)), h.advanceProcessingTime(10_000));
        assertEquals(List.of(), h.advanceProcessingTime(60_000), "rien de neuf : pas de nouvelle publication");

        // nouveau paiement dans la même minute : nouvelle publication provisoire 10 s plus tard
        h.processElement(new StreamRecord<>("paiement", 30_000), MINUTE);
        assertEquals(List.of(Tuple2.of(MINUTE, TriggerResult.FIRE)), h.advanceProcessingTime(70_000));

        // clôture : le watermark passe la fin de la fenêtre (retard toléré écoulé) -> publication définitive
        assertEquals(List.of(Tuple2.of(MINUTE, TriggerResult.FIRE)), h.advanceWatermark(MINUTE.maxTimestamp()));
    }

    @Test
    void paiementApresClotureEtPurge() throws Exception {
        var h = harness();
        h.processElement(new StreamRecord<>("paiement", 1_000), MINUTE);
        h.advanceWatermark(MINUTE.maxTimestamp());
        assertEquals(TriggerResult.FIRE, h.processElement(new StreamRecord<>("paiement", 5_000), MINUTE),
                "fenêtre déjà close (retard admis) : publiée tout de suite");

        h.clearTriggerState(MINUTE);
        assertEquals(0, h.numProcessingTimeTimers());
        assertEquals(0, h.numEventTimeTimers());
        assertEquals(0, h.numStateEntries());
    }
}
