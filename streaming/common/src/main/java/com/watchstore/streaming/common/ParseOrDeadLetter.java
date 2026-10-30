package com.watchstore.streaming.common;

import org.apache.flink.streaming.api.functions.ProcessFunction;
import org.apache.flink.util.Collector;
import org.apache.flink.util.OutputTag;

/**
 * Désérialise l'enveloppe. Un message illisible ne fait JAMAIS tomber le job :
 * il part en sortie latérale vers la dead letter queue (<topic>.dlq) avec la raison du rejet.
 */
public class ParseOrDeadLetter extends ProcessFunction<String, EventEnvelope> {
    public static final OutputTag<String> DLQ = new OutputTag<>("dlq") {};

    @Override
    public void processElement(String raw, Context ctx, Collector<EventEnvelope> out) {
        try {
            EventEnvelope e = Json.MAPPER.readValue(raw, EventEnvelope.class);
            if (e.eventId == null || e.eventTime == null || e.payload == null) {
                throw new IllegalArgumentException("champ obligatoire manquant (event_id, event_time ou payload)");
            }
            out.collect(e);
        } catch (Exception ex) {
            ctx.output(DLQ, "{\"reason\":" + Json.MAPPER.valueToTree(ex.getMessage()) + ",\"raw\":" + Json.MAPPER.valueToTree(raw) + "}");
        }
    }
}
