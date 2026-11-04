/*
 * Pipelines.java : briques communes de tous les jobs Flink WatchStore (exactly-once de bout en bout, ADR-009).
 * - environment(ms) : checkpoints EXACTLY_ONCE à l'intervalle donné (pause minimale = moitié). Backend RocksDB,
 *   stockage s3://watchstore-checkpoints/flink (MinIO) et rétention à l'annulation : FLINK_PROPERTIES de
 *   docker/compose/streaming.yaml.
 * - events(...) : source Kafka (KAFKA_BOOTSTRAP, défaut kafka:9092) en read_committed, offsets validés du groupe
 *   (ou earliest), ParseOrDeadLetter + DLQ <topic>.dlq, watermarks forBoundedOutOfOrderness(retard toléré) sur
 *   event_time, idleness d'une minute.
 * - kafkaSink(...) : producteur transactionnel EXACTLY_ONCE (transaction.timeout.ms = 15 min).
 * - postgres(...) : JdbcSink vers le schéma analytics (ANALYTICS_JDBC_URL, rôle svc_analytics, ANALYTICS_DB_PWD),
 *   lots de 200 lignes ou 1 s, 3 essais ; l'idempotence vient du SQL ON CONFLICT fourni par chaque job.
 * - sinkAlerts(...) : analytics.alerts (ON CONFLICT DO NOTHING) + watchstore.alerts.v1 (préfixe <job>-alerts).
 * - env(clé, défaut) : variable d'environnement (vide = défaut), utilisée pour les seuils ALERT_*.
 */
package com.watchstore.streaming.common;

import org.apache.flink.api.common.eventtime.WatermarkStrategy;
import org.apache.flink.api.common.serialization.SimpleStringSchema;
import org.apache.flink.connector.base.DeliveryGuarantee;
import org.apache.flink.connector.jdbc.JdbcConnectionOptions;
import org.apache.flink.connector.jdbc.JdbcExecutionOptions;
import org.apache.flink.connector.jdbc.JdbcSink;
import org.apache.flink.connector.jdbc.JdbcStatementBuilder;
import org.apache.flink.connector.kafka.sink.KafkaRecordSerializationSchema;
import org.apache.flink.connector.kafka.sink.KafkaSink;
import org.apache.flink.connector.kafka.source.KafkaSource;
import org.apache.flink.connector.kafka.source.enumerator.initializer.OffsetsInitializer;
import org.apache.flink.streaming.api.CheckpointingMode;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.datastream.SingleOutputStreamOperator;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.functions.sink.SinkFunction;
import org.apache.kafka.clients.consumer.OffsetResetStrategy;

import java.sql.Timestamp;
import java.time.Duration;

/**
 * Briques communes des jobs. Garantie exactly-once de bout en bout (ADR-009) :
 * offsets Kafka dans les checkpoints, sink Kafka transactionnel (commit à deux phases),
 * sink PostgreSQL idempotent (upsert sur une clé naturelle).
 */
public final class Pipelines {
    private static final String BOOTSTRAP = env("KAFKA_BOOTSTRAP", "kafka:9092");

    private Pipelines() {}

    public static StreamExecutionEnvironment environment(long checkpointIntervalMs) {
        StreamExecutionEnvironment env = StreamExecutionEnvironment.getExecutionEnvironment();
        // backend RocksDB, stockage s3://watchstore-checkpoints et rétention : voir FLINK_PROPERTIES (docker-compose)
        env.enableCheckpointing(checkpointIntervalMs, CheckpointingMode.EXACTLY_ONCE);
        env.getCheckpointConfig().setMinPauseBetweenCheckpoints(checkpointIntervalMs / 2);
        return env;
    }

    /** Lit un topic, sépare les messages illisibles (DLQ) et pose les watermarks sur l'heure métier. */
    public static DataStream<EventEnvelope> events(StreamExecutionEnvironment env, String topic, String groupId, Duration maxLateness) {
        return events(env, topic, groupId, maxLateness, OffsetsInitializer.committedOffsets(OffsetResetStrategy.EARLIEST));
    }

    /**
     * Variante où l'on choisit d'où repart une NOUVELLE soumission du job (sans checkpoint à restaurer).
     * Par défaut : offsets validés du groupe. {@code OffsetsInitializer.earliest()} sert aux jobs dont l'état
     * doit refléter tout l'historique du topic (ex. taux de rupture) : l'état est reconstruit par relecture.
     * Une reprise sur checkpoint ignore ce réglage (les offsets sont dans le checkpoint).
     */
    public static DataStream<EventEnvelope> events(StreamExecutionEnvironment env, String topic, String groupId, Duration maxLateness,
                                                   OffsetsInitializer startingOffsets) {
        KafkaSource<String> source = KafkaSource.<String>builder()
                .setBootstrapServers(BOOTSTRAP)
                .setTopics(topic)
                .setGroupId(groupId)
                .setStartingOffsets(startingOffsets)
                .setValueOnlyDeserializer(new SimpleStringSchema())
                .setProperty("isolation.level", "read_committed")   // ne lit que les transactions validées
                .setProperty("commit.offsets.on.checkpoint", "true")
                .build();
        SingleOutputStreamOperator<EventEnvelope> parsed = env
                .fromSource(source, WatermarkStrategy.noWatermarks(), "kafka:" + topic)
                .process(new ParseOrDeadLetter()).name("parse:" + topic);
        parsed.getSideOutput(ParseOrDeadLetter.DLQ).sinkTo(kafkaSink(topic + ".dlq", groupId + "-dlq")).name("dlq:" + topic);
        return parsed.assignTimestampsAndWatermarks(
                WatermarkStrategy.<EventEnvelope>forBoundedOutOfOrderness(maxLateness)
                        .withTimestampAssigner((e, ts) -> e.eventTimeMillis())
                        .withIdleness(Duration.ofMinutes(1)));
    }

    public static KafkaSink<String> kafkaSink(String topic, String transactionalIdPrefix) {
        return KafkaSink.<String>builder()
                .setBootstrapServers(BOOTSTRAP)
                .setRecordSerializer(KafkaRecordSerializationSchema.builder()
                        .setTopic(topic).setValueSerializationSchema(new SimpleStringSchema()).build())
                .setDeliveryGuarantee(DeliveryGuarantee.EXACTLY_ONCE)
                .setTransactionalIdPrefix(transactionalIdPrefix)
                .setProperty("transaction.timeout.ms", "900000")
                .build();
    }

    public static <T> SinkFunction<T> postgres(String sql, JdbcStatementBuilder<T> binder) {
        return JdbcSink.sink(sql, binder,
                JdbcExecutionOptions.builder().withBatchSize(200).withBatchIntervalMs(1000).withMaxRetries(3).build(),
                new JdbcConnectionOptions.JdbcConnectionOptionsBuilder()
                        .withUrl(env("ANALYTICS_JDBC_URL", "jdbc:postgresql://postgres:5432/watchstore?currentSchema=analytics"))
                        .withDriverName("org.postgresql.Driver")
                        .withUsername("svc_analytics")
                        .withPassword(env("ANALYTICS_DB_PWD", ""))
                        .build());
    }

    /** Écrit les alertes dans PostgreSQL (idempotent) ET dans Kafka (transactionnel). */
    public static void sinkAlerts(DataStream<Alert> alerts, String jobName) {
        alerts.addSink(postgres(
                "INSERT INTO alerts (alert_id, alert_type, severity, subject_id, message, event_time) VALUES (?,?,?,?,?,?) "
                        + "ON CONFLICT (alert_id) DO NOTHING",
                (ps, a) -> {
                    ps.setString(1, a.alertId); ps.setString(2, a.alertType); ps.setString(3, a.severity);
                    ps.setString(4, a.subjectId); ps.setString(5, a.message); ps.setTimestamp(6, Timestamp.from(a.eventTime));
                })).name("alerts:postgres");
        alerts.map(a -> Json.MAPPER.writeValueAsString(a)).returns(String.class)
              .sinkTo(kafkaSink("watchstore.alerts.v1", jobName + "-alerts")).name("alerts:kafka");
    }

    public static String env(String key, String def) {
        String v = System.getenv(key);
        return v == null || v.isBlank() ? def : v;
    }
}
