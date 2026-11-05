# Cluster Flink (Java) avec le jar des jobs WatchStore. Contexte = racine du dépôt.
# Utilisée par : flink-jobmanager, flink-taskmanager et flink-submit (docker/compose/streaming.yaml, image watchstore/flink:dev).
# Étape 1 (maven:3.9-eclipse-temurin-17) : mvn package de streaming/ (modules common et jobs) ; produit
#   jobs/target/watchstore-streaming.jar (jar « shadé »), copié dans /out. Sans streaming/pom.xml : aucun jar.
# Étape 2 (flink:FLINK_VERSION, 1.19.1-java17) : plugin s3-fs-presto activé (checkpoints dans MinIO),
#   jar placé dans /opt/flink/usrlib/, script docker/images/flink/submit-jobs.sh copié dans /opt/flink/.
# Configuration à l'exécution : FLINK_PROPERTIES et FLINK_JOBS (ancre x-flink-env de streaming.yaml).
ARG FLINK_VERSION=1.19.1-java17
FROM maven:3.9-eclipse-temurin-17 AS build
WORKDIR /build
COPY streaming/ ./
# Tant que streaming/ n'a pas de pom.xml, le cluster démarre sans job.
# Seulement le jar « shadé » (avec ses dépendances) : original-*.jar passerait en premier dans submit-jobs.sh.
RUN mkdir -p /out && if [ -f pom.xml ]; then mvn -q -B package -DskipTests && cp jobs/target/watchstore-streaming.jar /out/; fi

FROM flink:${FLINK_VERSION}
# Plugin S3 (checkpoints dans MinIO) ; le reporter Prometheus est déjà dans /opt/flink/plugins
RUN mkdir -p /opt/flink/plugins/s3-fs-presto && cp /opt/flink/opt/flink-s3-fs-presto-*.jar /opt/flink/plugins/s3-fs-presto/
COPY --from=build /out/ /opt/flink/usrlib/
COPY docker/images/flink/submit-jobs.sh /opt/flink/submit-jobs.sh
