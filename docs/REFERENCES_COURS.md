# Références des cours dans le projet WatchStore

## Introduction

### Objet du document

Ce document relie les cours EFREI suivis par l'équipe au projet WatchStore. Pour chaque partie de cours (chapitre, TP, fiche), on indique :

- les **concepts du cours** concernés ;
- la ou les **technologies** utilisées dans le projet ;
- **où** elles se trouvent dans le dépôt (liens vers les fichiers) ;
- **comment** nous les avons appliquées ;
- **pourquoi** ce choix a été fait, avec un renvoi vers l'ADR (Architecture Decision Record) qui le justifie quand il existe ;
- les **écarts** par rapport au cours (ce qui a été remplacé, simplifié ou non repris).

Il s'adresse au jury et aux enseignants EFREI, ainsi qu'aux membres de l'équipe.

### Comment lire ce document

- Les chemins sont relatifs au dossier `docs/` : `../data/kafka/compose.yaml` désigne `data/kafka/compose.yaml` à la racine du dépôt.
- Les ADR sont dans [adr/](adr/README.md) ; chaque ADR présente le contexte, les options comparées, la décision et les conséquences.
- Quatre cours sont couverts, chacun dans sa section :
  1. [Data Storage Systems (SQL & NoSQL)](#1-data-storage-systems-sql--nosql)
  2. [Scalability : plateformes data, systèmes distribués, microservices, API](#2-scalability--plateformes-data-architectures-distribuées-microservices-et-api)
  3. [Real-Time Data Engineering & Distributed Processing](#3-real-time-data-engineering--distributed-processing)
  4. [Data Lake d'entreprise, Lakehouse et gouvernance](#4-data-lake-dentreprise-lakehouse-formats-et-gouvernance)
- La section [5](#5-flux-de-bout-en-bout--comment-les-cours-se-combinent) montre comment les cours se combinent dans un flux de bout en bout ; la section [6](#6-parties-des-cours-non-appliquées) liste ce qui n'a pas été appliqué, et pourquoi.

### Contrainte transverse

Une contrainte revient dans presque toutes les justifications : tout le projet tourne **en local sous Docker Compose**, sur un poste de développement, avec une **RAM bornée** et un **démarrage rapide**. C'est elle qui explique la plupart des écarts (un seul broker Kafka, replica set MongoDB à un nœud, pas de Kubernetes, pas d'Airflow, pas de cloud).

### Tableau récapitulatif

| Cours | Partie | Technologie | Où dans le projet | Rôle |
|---|---|---|---|---|
| SQL & NoSQL | Installation 1 (kit Docker) | Docker, Docker Compose | [docker-compose.yml](../docker-compose.yml), [data/databases/compose.yaml](../data/databases/compose.yaml) | Environnement reproductible, healthchecks |
| SQL & NoSQL | Modèle relationnel, DDL, normalisation | PostgreSQL | [data/databases/postgres/sql/](../data/databases/postgres/sql/01_orders.sql) | Commandes, stock, paiement, auth (ACID) |
| SQL & NoSQL | L4 transactions, concurrence | PL/pgSQL, `FOR UPDATE`, verrou optimiste | [02_inventory.sql](../data/databases/postgres/sql/02_inventory.sql), [stock_repository.py](../services/stock-service/app/repositories/stock_repository.py) | Réservation sans survente |
| SQL & NoSQL | L5 performance | Index B-tree / partiels / GIN, `EXPLAIN`, partitionnement | [demo_explain.sql](../data/databases/postgres/sql/demo_explain.sql), [01_orders.sql](../data/databases/postgres/sql/01_orders.sql) | Requêtes rapides, partitions mensuelles |
| SQL & NoSQL | L5 sécurité | Rôles PostgreSQL, utilisateurs MongoDB | [00_roles_and_schemas.sh](../data/databases/postgres/init/00_roles_and_schemas.sh) | Moindre privilège, un rôle par service |
| SQL & NoSQL | L6 distribution, cluster MongoDB | Replica set, CDC Debezium | [00_replica_and_users.js](../data/databases/mongo/init/00_replica_and_users.js) | Change streams, intégration par événements |
| SQL & NoSQL | NoSQL documents | MongoDB | [01_catalog_collection.js](../data/databases/mongo/init/01_catalog_collection.js) | Catalogue de montres |
| SQL & NoSQL | NoSQL clé-valeur | Redis | [ratelimit.py](../services/auth-service/app/security/ratelimit.py) | Compteurs, disjoncteur, cache |
| SQL & NoSQL | Recherche plein texte (concept) | `tsvector`/GIN + pgvector | [12_assistant.sql](../data/databases/postgres/sql/12_assistant.sql) | Recherche hybride de l'assistant RAG |
| Scalability | Cours 1 : plateforme data, ETL | PostgreSQL, MongoDB, MinIO, Delta, PySpark, FastAPI | [data/lakehouse/jobs/](../data/lakehouse/jobs/staging.py) | Séparation OLTP / analytique |
| Scalability | Cours 1 : 3V/5V | Kafka, MongoDB, Delta, règles qualité | [quality_rules.yaml](../data/lakehouse/conf/quality_rules.yaml) | Réponse à chaque V |
| Scalability | Cours 1 : scalabilité, disponibilité | Compose, résilience, Prometheus | [resilience.py](../libs/python/watchstore_common/src/watchstore_common/resilience.py) | Services sans état, circuit breaker |
| Scalability | Cours 1 : batch, streaming, Kappa | Spark Structured Streaming, Ofelia | [adr-007](adr/adr-007.md), [ofelia.ini](../data/cron/ofelia.ini) | Kappa pragmatique |
| Scalability | Cours 2 : distribué, partitionnement | Kafka KRaft, partitions PostgreSQL | [data/kafka/compose.yaml](../data/kafka/compose.yaml) | Ordre par clé, élagage |
| Scalability | Cours 2 : idempotence | Outbox, `event_id`, MERGE | [adr-009](adr/adr-009.md) | Exactly-once effectif |
| Scalability | Cours 2 : stockage/calcul, lakehouse | MinIO, Delta Lake | [adr-005](adr/adr-005.md) | ACID, time travel |
| Scalability | Cours 2 : data contracts, data product | `catalog.yaml`, JSON Schema | [catalog.yaml](../data/lakehouse/conf/catalog.yaml) | Gouvernance déclarative |
| Scalability | Cours 2 : IA, RAG | pgvector, Ollama | [services/assistant-service/](../services/assistant-service/README.md) | Assistant FAQ |
| Scalability | Cours 3 : microservices | Docker, schéma+rôle, monorepo | [services/README.md](../services/README.md) | Huit services autonomes |
| Scalability | Cours 3 : REST | FastAPI, Symfony | [saga.py](../services/orders-service/app/services/saga.py) | Appels synchrones |
| Scalability | Cours 3 : messaging, pub/sub | Kafka, Debezium, outbox | [adr-018](adr/adr-018.md) | Événements fiables |
| Scalability | Cours 3 : discovery, health checks | DNS Compose, Traefik, `/healthz` | [traefik.yml](../gateway/traefik/traefik.yml) | Découverte côté serveur |
| Scalability | Cours 3 : Saga | Saga orchestrée | [adr-012](adr/adr-012.md) | Cohérence distribuée |
| Scalability | Cours 4 : contract-first, idempotence | OpenAPI, codegen | [orders.v1.yaml](../contracts/openapi/orders.v1.yaml) | Contrat avant le code |
| Scalability | Cours 4 : REST, GraphQL, versioning | FastAPI, graphql-php, `/v1` | [catalog.v1.graphql](../contracts/graphql/catalog.v1.graphql) | API stables |
| Scalability | Cours 4 : API gateway | Traefik, ForwardAuth, JWT RS256 | [dynamic.yml](../gateway/traefik/dynamic.yml) | Point d'entrée unique |
| Scalability | Observabilité | Prometheus, Grafana, Loki, OTel | [observability/compose.yaml](../observability/compose.yaml) | Latence, disponibilité |
| Real-Time | Ch1 Kafka + TP1 | Apache Kafka KRaft | [topics.txt](../data/kafka/topics/topics.txt) | Bus d'événements central |
| Real-Time | Ch2 Connect / Debezium + TP2 | Kafka Connect, Debezium | [postgres-outbox.json](../data/kafka/connect/connectors/postgres-outbox.json) | CDC outbox et change stream |
| Real-Time | Ch2 Schema Registry | (non repris) JSON Schema | [event_envelope.schema.json](../contracts/events/event_envelope.schema.json) | Contrat de topic |
| Real-Time | Ch3 Structured Streaming + TP3 | PySpark Structured Streaming | [data/spark-streaming/jobs/](../data/spark-streaming/jobs/common.py) | Alertes, KPI temps réel |
| Real-Time | Ch3 Spark batch | PySpark, Delta | [curated.py](../data/lakehouse/jobs/curated.py) | Transformations du lake |
| Real-Time | Lab 4.B GraphQL | webonyx/graphql-php | [SchemaFactory.php](../services/catalog-service/src/GraphQL/SchemaFactory.php) | API catalogue |
| Real-Time | Ch4/Ch5 (plan) | Prometheus, Grafana, Ofelia | [monitoring.py](../data/spark-streaming/jobs/monitoring.py) | Supervision, ordonnancement |
| Entreprise Data | Fondamentaux Lakehouse | MinIO, Delta, Spark | [data/lakehouse/README.md](../data/lakehouse/README.md) | Lakehouse local |
| Entreprise Data | Architecture en zones | Delta, PySpark | [lake/zones.md](lake/zones.md) | raw → staging → curated → consumption |
| Entreprise Data | Ingestion multi-sources | Kafka, Debezium, JDBC, Ofelia | [raw_ingest.py](../data/lakehouse/jobs/raw_ingest.py) | CDC, streaming, batch |
| Entreprise Data | Formats analytiques | Delta (Parquet), OPTIMIZE/VACUUM | [maintenance.py](../data/lakehouse/jobs/maintenance.py) | Compaction, time travel |
| Entreprise Data | Gouvernance, qualité, sécurité | YAML, HMAC-SHA256, rôles | [quality_rules.yaml](../data/lakehouse/conf/quality_rules.yaml) | Qualité, RGPD, accès |
| Entreprise Data | TP Databricks, TP Azure, Architecture Review | (transposés) Spark OSS, ADR | [adr/README.md](adr/README.md) | Mêmes gestes, plateforme locale |

---

## 1. Data Storage Systems (SQL & NoSQL)

**Rappel du cours.** Le module (dossier `/home/kiboyou/EFREI/NoSQL_and_SQL`) comprend des fiches d'installation (1 : kit Docker ; 2 : Oracle et SQL Developer ; 3 : MySQL et Workbench ; 4 : cluster MongoDB et etcd ; 5 : Redis, Cassandra, Elasticsearch, Neo4j ; 6 : dépannage) et le projet fil rouge « festival » (projet-festival-g04). Livrables : L1 modèle et DDL avec contraintes nommées ; L2 chargement staging par SQL*Loader, nettoyage, contrôles et requêtes métier ; L3 normalisation ; L4 triggers et audit, package PL/SQL de forfait « tout ou rien », concurrence entre deux sessions ; L5 performance (index, EXPLAIN) et sécurité (rôles, GRANT) ; L6 distribution (database links, répartition) ; L6-L7 NoSQL avec MongoDB, Redis et Neo4j ; bonus objet-relationnel. Dans le dépôt du festival, les README NoSQL ne sont que des gabarits (« à remplir »).

**Position de WatchStore.** Oracle est remplacé par PostgreSQL, et seuls deux moteurs NoSQL du cours sont utilisés : MongoDB et Redis.

### 1.1 Installation 1 : kit Docker et vérification

- **Concepts du cours** : moteurs de bases lancés en conteneurs, profils, vérification par healthcheck.
- **Technologies** : Docker, Docker Compose.
- **Où dans le projet** :
  - [docker-compose.yml](../docker-compose.yml) : Compose racine, qui inclut [data/databases/compose.yaml](../data/databases/compose.yaml) (PostgreSQL, MongoDB, Redis, MinIO).
  - [data/databases/compose.yaml](../data/databases/compose.yaml) : services de bases avec healthcheck (`redis-cli ping` ; `rs.initiate` fait par le healthcheck MongoDB).
- **Comment nous l'avons appliqué** : chaque moteur tourne dans un conteneur dont la version vient de `.env` (par exemple `REDIS_VERSION`). Les dépendances entre services s'expriment avec `depends_on: condition: service_healthy` (catalog-service et auth-service attendent Redis, par exemple).
- **Pourquoi** : même approche que le kit du cours, un environnement reproductible lancé en une commande. S'ajoute la contrainte de RAM bornée et de démarrage rapide : Redis tourne donc sans persistance (`--save '' --appendonly no`).

### 1.2 Installations 2 et 3 (Oracle, MySQL) et SQL du festival (L1, L2, L3)

- **Concepts du cours** : modèle relationnel, DDL, contraintes nommées (PK, FK, CHECK, UNIQUE), chargement et nettoyage, requêtes métier, normalisation.
- **Technologie** : PostgreSQL, à la place d'Oracle et de MySQL.
- **Où dans le projet** :
  - [01_orders.sql](../data/databases/postgres/sql/01_orders.sql) : tables `customers` et `orders`, contraintes CHECK (regex sur l'email, par exemple).
  - [02_inventory.sql](../data/databases/postgres/sql/02_inventory.sql) : `warehouses`, `stock_levels` (CHECK `reserved <= on_hand`), `reservations`, `stock_movements`, vue `stock_available`.
  - [03_payments.sql](../data/databases/postgres/sql/03_payments.sql) : `payments`, avec CHECK métier (`method IN ...`, `refusal_reason` obligatoire si le paiement est refusé).
  - [04_auth.sql](../data/databases/postgres/sql/04_auth.sql) : `users`, `roles`, `user_roles`, modèle N-N normalisé (RBAC).
  - [adr-001](adr/adr-001.md) : choix de PostgreSQL pour commandes, stock, paiement et authentification.
- **Comment nous l'avons appliqué** : schéma relationnel normalisé (3NF : table d'association `user_roles`, lignes de réservation séparées). Les invariants métier sont portés par des CHECK en base ; les montants sont stockés en centimes (`bigint`). Les scripts sont numérotés et exécutés à l'initialisation ; les évolutions passent par des migrations datées (`data/databases/postgres/migrations/`).
- **Pourquoi** : [ADR-001](adr/adr-001.md), les données transactionnelles exigent des transactions ACID et l'intégrité référentielle. PostgreSQL a été préféré à Oracle et MySQL : libre, léger en conteneur, et il couvre partitionnement, CDC et pgvector.
- **Écarts** : ni Oracle, ni SQL*Loader, ni MySQL Workbench. Pas de phase de staging CSV comme dans L2 : les données arrivent par les API et par le seed (`07_seed_reference.sql`).

### 1.3 Festival L4 : triggers, forfait « tout ou rien », concurrence

- **Concepts du cours** : transactions atomiques, verrouillage pessimiste et optimiste, sessions concurrentes, procédures stockées.
- **Technologies** : PL/pgSQL, `SELECT ... FOR UPDATE`, asyncpg.
- **Où dans le projet** :
  - [02_inventory.sql](../data/databases/postgres/sql/02_inventory.sql) : verrou optimiste, colonne `version` incrémentée par la fonction `reserve_line()`.
  - [stock_repository.py](../services/stock-service/app/repositories/stock_repository.py) : `SELECT status FROM reservations ... FOR UPDATE` (verrou pessimiste).
  - [order_repository.py](../services/orders-service/app/repositories/order_repository.py) : `FOR UPDATE` / `FOR UPDATE OF o` sur les transitions de statut de commande.
  - [delivery_repository.py](../services/orders-service/app/repositories/delivery_repository.py) : verrou de ligne sur une livraison pendant la validation du code client.
  - [adr-012](adr/adr-012.md) : saga orchestrée, version distribuée du « tout ou rien ».
- **Comment nous l'avons appliqué** : le « tout ou rien » du forfait devient une réservation de stock multi-lignes dans une transaction, protégée par `version` et par `CHECK reserved <= on_hand` contre la survente. Les compensations entre services passent par la saga d'ADR-012. Les conflits concurrents se règlent par verrouillage de ligne (`FOR UPDATE`).
- **Pourquoi** : la concurrence entre deux sessions du TP correspond au pic de commandes sur une même montre. Le verrou optimiste ne bloque pas les lectures ; `FOR UPDATE` sérialise les transitions d'état critiques.
- **Écarts** : aucun trigger d'audit en base. L'audit passe par Kafka (topic `watchstore.audit.v1`) vers `audit.events` ([09_audit.sql](../data/databases/postgres/sql/09_audit.sql)), écrit par le service Logs ([ADR-020](adr/adr-020.md)).

### 1.4 Festival L5 : performance

- **Concepts du cours** : index, plans d'exécution (EXPLAIN), partitionnement.
- **Technologies** : index B-tree, partiels et GIN ; `EXPLAIN ANALYZE` ; `PARTITION BY RANGE`.
- **Où dans le projet** :
  - [demo_explain.sql](../data/databases/postgres/sql/demo_explain.sql) : `EXPLAIN (ANALYZE, BUFFERS)` avant/après l'index `idx_orders_customer_created`.
  - [01_orders.sql](../data/databases/postgres/sql/01_orders.sql) : `orders PARTITION BY RANGE (created_at)`.
  - [10_maintenance.sql](../data/databases/postgres/sql/10_maintenance.sql) : `create_future_partitions()` en `SECURITY DEFINER`.
  - [cron/create_partitions.sql](../data/databases/postgres/sql/cron/create_partitions.sql) : création planifiée des partitions.
  - [adr-004](adr/adr-004.md) : partitionnement mensuel des commandes.
- **Comment nous l'avons appliqué** :
  - index partiels : `idx_stock_low WHERE on_hand - reserved <= reorder_threshold`, `idx_resa_expiring WHERE status='active'` ;
  - index composites triés DESC : `idx_pay_status_created` ;
  - index GIN sur `tsvector` : `idx_chunks_tsv` ;
  - commandes partitionnées par mois, avec élagage de partitions.
- **Pourquoi** : [ADR-004](adr/adr-004.md), les requêtes portent surtout sur des périodes récentes et la purge ou l'archivage par partition coûte peu. Les index partiels restent petits et ciblent exactement les requêtes des écrans (stock bas, réservations à expirer).

### 1.5 Festival L5 : sécurité

- **Concepts du cours** : rôles, GRANT/REVOKE, moindre privilège.
- **Technologies** : rôles PostgreSQL, utilisateurs MongoDB.
- **Où dans le projet** :
  - [00_roles_and_schemas.sh](../data/databases/postgres/init/00_roles_and_schemas.sh) : un schéma et un rôle par service.
  - [adr-003](adr/adr-003.md) : un serveur, un schéma et un rôle par service.
  - [09_audit.sql](../data/databases/postgres/sql/09_audit.sql) : `GRANT SELECT` à `backup_ro`, accès limité de `svc_logs`.
  - [10_maintenance.sql](../data/databases/postgres/sql/10_maintenance.sql) : `REVOKE ALL ... FROM PUBLIC` sur les fonctions `SECURITY DEFINER`.
  - [00_replica_and_users.js](../data/databases/mongo/init/00_replica_and_users.js) : `svc_catalog` (readWrite sur catalog), `svc_cdc` (lecture et clusterMonitor), `backup`.
- **Comment nous l'avons appliqué** : chaque microservice a son rôle (`svc_orders`, `svc_auth`, `svc_cdc`, `backup_ro`...) limité à son schéma. `svc_cdc` ne lit que les tables outbox. Les mots de passe viennent de `.env` et des secrets.
- **Pourquoi** : [ADR-003](adr/adr-003.md), isoler les services comme s'ils avaient des bases séparées sans payer plusieurs serveurs (budget RAM), et limiter l'impact d'un service compromis.

### 1.6 Festival L6 (distribution) et Installation 4 (cluster MongoDB, etcd)

- **Concepts du cours** : données réparties, réplication, replica set, consensus.
- **Technologies** : replica set MongoDB, change stream lu par Debezium.
- **Où dans le projet** :
  - [00_replica_and_users.js](../data/databases/mongo/init/00_replica_and_users.js) : replica set à un nœud `rs0`, nécessaire aux transactions et au change stream.
  - [adr-018](adr/adr-018.md) : Debezium lit l'outbox PostgreSQL et le change stream MongoDB.
  - [08_publication_cdc.sql](../data/databases/postgres/sql/08_publication_cdc.sql) : publication logique PostgreSQL pour le CDC.
- **Comment nous l'avons appliqué** : la distribution passe par la réplication logique et les événements, pas par des database links. Debezium publie dans Kafka les changements de l'outbox et du change stream.
- **Pourquoi** : en microservices, on préfère l'intégration par événements (outbox, ADR-018) aux liens directs entre bases. Un replica set à un nœud suffit à activer les change streams sans tripler la RAM.
- **Écarts** : ni sharding, ni replica set multi-nœuds, ni etcd ; pas de haute disponibilité réelle (budget RAM local).

### 1.7 NoSQL documents : MongoDB

- **Concepts du cours** : modèle document, schéma flexible, validation JSON Schema, index.
- **Technologie** : MongoDB.
- **Où dans le projet** :
  - [01_catalog_collection.js](../data/databases/mongo/init/01_catalog_collection.js) : collection `products` avec validator, index uniques `uq_product_id` et `uq_sku`, `idx_cat_status_price`, index sparse `idx_diametre` sur `attributes.diametre_mm`.
  - [02_exemples_produits.json](../data/databases/mongo/seed/02_exemples_produits.json) : exemples de fiches de montres.
  - [services/catalog-service/compose.yaml](../services/catalog-service/compose.yaml) : le service Catalogue PHP lit `catalog.products`.
  - [adr-002](adr/adr-002.md) : justification de MongoDB pour le catalogue.
- **Comment nous l'avons appliqué** : chaque montre est un document. Ses attributs techniques sont hétérogènes, d'où le sous-document `attributes` et l'index sparse. Le validator impose un socle commun ; les index composés servent les filtres (catégorie, statut, prix).
- **Pourquoi** : [ADR-002](adr/adr-002.md), les caractéristiques varient d'une montre à l'autre et le catalogue est surtout lu : un modèle document plutôt que des colonnes EAV en SQL.

### 1.8 NoSQL clé-valeur : Redis

- **Concepts du cours** : clé-valeur en mémoire, compteurs atomiques, TTL, cache.
- **Technologie** : Redis.
- **Où dans le projet** :
  - [data/databases/compose.yaml](../data/databases/compose.yaml) : service `redis` sans persistance.
  - [ratelimit.py](../services/auth-service/app/security/ratelimit.py) : limitation des tentatives de connexion par `INCR` et fenêtre d'expiration (`LoginRateLimiter`).
  - [services.yaml](../services/catalog-service/config/services.yaml) : connexion Redis partagée pour les métriques Prometheus (promphp), le circuit breaker Ganesha et le cache du jeton de service.
- **Comment nous l'avons appliqué** : Redis porte un état partagé éphémère : compteur de tentatives de connexion, état du disjoncteur vers inventory et orders, métriques et cache de jeton du catalogue PHP.
- **Pourquoi** : le cours présente Redis comme un store clé-valeur rapide avec TTL, exactement ce qu'il faut pour des compteurs atomiques et un état partagé entre workers PHP sans état. Ces données peuvent être perdues sans dommage : la persistance est désactivée.

### 1.9 NoSQL colonnes : Cassandra (non appliqué)

- **Concepts du cours** : wide-column, écritures massives, partition key.
- **Décision** : non utilisé. Le projet n'a pas de volume d'écriture qui le justifie ; séries temporelles et historique vont dans Delta Lake sur MinIO ([ADR-005](adr/adr-005.md)) et dans les tables `kpi_windows` de PostgreSQL. Un moteur de plus alourdirait le budget RAM.

### 1.10 Recherche plein texte : Elasticsearch (concept transposé)

- **Concepts du cours** : index inversé, recherche plein texte, analyseurs.
- **Technologie retenue** : plein texte natif PostgreSQL (`tsvector`/GIN) et pgvector.
- **Où dans le projet** :
  - [12_assistant.sql](../data/databases/postgres/sql/12_assistant.sql) : colonne `tsv tsvector GENERATED (to_tsvector('french', ...))`, index GIN `idx_chunks_tsv`, colonne `embedding vector` (pgvector) pour le RAG.
  - [chunks_repository.py](../services/assistant-service/app/repositories/chunks_repository.py) : recherche hybride sur les chunks.
- **Comment** : Elasticsearch n'est pas utilisé ; l'index inversé est appliqué via la configuration `french` et un index GIN, combiné à la recherche vectorielle.
- **Pourquoi** : une seule base pour l'assistant RAG, et pas de JVM Elasticsearch gourmande en RAM.
- **Écart** : la technologie du cours n'est pas reprise, seul le concept l'est.

### 1.11 NoSQL graphes : Neo4j (non appliqué)

- **Concepts du cours** : modèle graphe, Cypher, parcours de relations.
- **Décision** : non utilisé. Aucun besoin de parcours de graphe dans le périmètre ; les relations sont simples et restent relationnelles. Neo4j pourrait servir plus tard à des recommandations, mais rien dans le dépôt ne le prévoit.

### 1.12 Bonus objet-relationnel et Installation 6 (dépannage)

- **Décision** : non utilisé. Les types objet sont spécifiques à Oracle, absent du projet ; les structures riches vont dans MongoDB. La seule extension de type est `vector` (pgvector) dans [12_assistant.sql](../data/databases/postgres/sql/12_assistant.sql), ce qui ne relève pas de l'objet-relationnel au sens du cours.

---

## 2. Scalability : plateformes data, architectures distribuées, microservices et API

**Rappel du cours.** Quatre cours (pptx) et une fiche de révision :
1. **Fondamentaux** : rôle d'une plateforme data, vocabulaire (Data Lake, Data Warehouse, ETL/ELT, BI), 3V/5V, scalabilité, performance, fraîcheur, disponibilité (SPOF, réplication, failover), batch, streaming, Lambda et Kappa.
2. **Plateformes distribuées** : consensus, réplication, partitionnement/sharding, CAP, patterns (event sourcing, idempotence), multi-région, découplage stockage/calcul, data mesh, data contracts, intégration analytique et IA.
3. **Microservices** : responsabilité unique, une base par service, déploiement indépendant, REST, gRPC, messaging, service discovery, health checks, cohérence distribuée (2PC, Saga, compensation).
4. **Design d'API** : contract-first, idempotence, REST, GraphQL, versioning, gouvernance, API gateway.

Les TP couvrent Docker/Kubernetes, Kafka (une instance puis trois brokers KRaft, partition chaude, pub/sub), RabbitMQ, REST contre gRPC sur PostgreSQL, OpenAPI/Postman/Newman, GraphQL avec Apollo et DataLoader, et une API gateway Node.js avec JWT.

### 2.1 Cours 1, sections 1-2 : rôle d'une plateforme data et vocabulaire

- **Concepts** : plateforme data dans le SI, data lake, entrepôt, BI, ETL/ELT.
- **Technologies** : PostgreSQL, MongoDB, MinIO, Delta Lake, PySpark, FastAPI.
- **Où dans le projet** :
  - [01_orders.sql](../data/databases/postgres/sql/01_orders.sql) : base opérationnelle (OLTP) des commandes.
  - [staging.py](../data/lakehouse/jobs/staging.py) : étape ETL, du brut au typé, avec dédoublonnage et pseudonymisation.
  - [curated.py](../data/lakehouse/jobs/curated.py) : modèle en étoile (`fact_orders`, `dim_products`, `dim_date`).
  - [consumption.py](../data/lakehouse/jobs/consumption.py) : tables pour la BI (`daily_sales`, `warehouse_fill_rate`).
  - [lake/zones.md](lake/zones.md) : zones raw, staging, quarantine, curated, consumption.
  - [analytics_repository.py](../data/dashboard-api/app/repositories/analytics_repository.py) : API qui expose l'analytique à la console.
- **Comment** : les services écrivent dans PostgreSQL et MongoDB (sources). Les événements vont dans Kafka ; `raw_ingest.py` les dépose dans un lake Delta sur MinIO (`s3a://watchstore-lake`). Les jobs PySpark staging, curated et consumption font un ETL par zones vers un modèle faits/dimensions, consommé par la dashboard-api et la console UI.
- **Pourquoi** : séparer l'OLTP (transactions des services) de l'analytique (historique, KPI). [ADR-001](adr/adr-001.md), [ADR-002](adr/adr-002.md) et [ADR-005](adr/adr-005.md) justifient respectivement PostgreSQL, MongoDB et Delta.

### 2.2 Cours 1, section 3 : les 3V/5V

- **Où dans le projet** :
  - Vélocité : [topics.txt](../data/kafka/topics/topics.txt) (clickstream sur 6 partitions).
  - Variété : [attribute_templates.json](../contracts/catalog/attribute_templates.json) (attributs selon le type de montre).
  - Véracité : [quality_rules.yaml](../data/lakehouse/conf/quality_rules.yaml) (règles bloquantes, quarantaine).
  - Volume : [01_orders.sql](../data/databases/postgres/sql/01_orders.sql) (partitions mensuelles).
- **Comment** : Volume → partitions mensuelles ([ADR-004](adr/adr-004.md)) et lake Delta. Vélocité → Kafka et Spark Structured Streaming. Variété → documents MongoDB et union GraphQL pour les attributs. Véracité → `quality_rules.yaml` et zone quarantine (lignes rejetées avec la colonne `_violations`). Valeur → KPI temps réel et tables de consumption.
- **Pourquoi** : le sujet mélange transactions, clics et catalogue hétérogène ; chaque V correspond à un besoin réel. Pas d'ADR dédiée ; justification via ADR-002, 004 et 005.

### 2.3 Cours 1, sections 4-5 : scalabilité, performance, fraîcheur, disponibilité (Lab 1.A)

- **Technologies** : Docker Compose, Prometheus, Grafana, circuit breaker, Redis.
- **Où dans le projet** :
  - [docker-compose.yml](../docker-compose.yml) : assemblage par `include` des compose de chaque service, avec profils (`stream`, `lake`, `obs`).
  - [resilience.py](../libs/python/watchstore_common/src/watchstore_common/resilience.py) : timeout, retry exponentiel avec gigue, circuit breaker, bulkhead.
  - [rules.yml](../observability/prometheus/rules.yml) : alertes et définition du statut « dégradé ».
  - [adr-015](adr/adr-015.md) : pile d'observabilité.
  - [Makefile](../Makefile) : cibles `chaos-stock` et `chaos-spark`.
- **Comment** : services sans état (JWT vérifié par clé publique, limitation partagée dans Redis, [ADR-013](adr/adr-013.md)), donc réplicables. Le verrou consultatif `RECONCILE_LOCK` de `saga.py` garantit qu'une seule réplique réconcilie à la fois. Les patterns de résilience ([ADR-012](adr/adr-012.md)) empêchent qu'une panne de Stock fasse tomber Commandes (démonstration : `make chaos-stock`). Mémoire JVM bornée (`KAFKA_HEAP_OPTS -Xmx512m`). Fraîcheur mesurée : un KPI est visible environ 10 s après le paiement (`kpi_realtime.py`).
- **Pourquoi** : RAM bornée et démarrage rapide sur un poste de développement, d'où Compose plutôt qu'un cluster.
- **Écarts** : ni Kubernetes ni autoscaling ; le Lab 1.A n'est pas reproduit. PostgreSQL et Kafka sont des SPOF assumés (ADR-003 : « une panne du serveur touche tous les services »).

### 2.4 Cours 1, sections 6-8 : batch, streaming, Lambda et Kappa (Lab 1.B)

- **Technologies** : Spark Structured Streaming, PySpark, Kafka, Ofelia (cron), Delta Lake.
- **Où dans le projet** :
  - [adr-007](adr/adr-007.md) : Kappa pragmatique plutôt que Lambda.
  - [adr-021](adr/adr-021.md) : Spark Structured Streaming pour le temps réel.
  - [kpi_realtime.py](../data/spark-streaming/jobs/kpi_realtime.py) : KPI par fenêtre avec watermark, upsert dans `analytics.kpi_windows`.
  - [fraud_detection.py](../data/spark-streaming/jobs/fraud_detection.py) : fenêtre glissante de 10 min par client (cartes distinctes).
  - [raw_ingest.py](../data/lakehouse/jobs/raw_ingest.py) : Kafka vers Delta raw, micro-lot chaque minute.
  - [ofelia.ini](../data/cron/ofelia.ini) : staging 00:45, curated 01:10, consumption 01:40, maintenance 03:30.
  - [adr-014](adr/adr-014.md) : ordonnancement par cron.
- **Comment** : Kafka est la source unique. Deux consommateurs lisent le même journal : Spark Structured Streaming (7 jobs, 12 requêtes, checkpoints sur `s3a://watchstore-checkpoints`) pour alertes et KPI, et PySpark pour le lake. Un batch nocturne (Ofelia) transforme les zones. Les recalculs relisent Kafka ou la zone raw.
- **Pourquoi** : ADR-007 écarte Lambda pour éviter deux codes du même calcul à réconcilier ; le batch reste pour ce qui n'est pas un événement. ADR-021 garde un seul moteur (Spark, vu en cours) pour réduire RAM et langages, au prix d'une latence en micro-lots.

### 2.5 Cours 2, section 1 : consensus, réplication, partitionnement, CAP (guides pratiques 2, Kafka trois brokers)

- **Technologies** : Kafka KRaft, partitionnement PostgreSQL, replica set MongoDB.
- **Où dans le projet** :
  - [data/kafka/compose.yaml](../data/kafka/compose.yaml) : Kafka KRaft (broker+controller), un nœud, facteur de réplication 1.
  - [topics.txt](../data/kafka/topics/topics.txt) : partitions (3 ou 6), rétention, compaction.
  - [postgres-outbox.json](../data/kafka/connect/connectors/postgres-outbox.json) : clé de message `aggregate_id`.
  - [adr-004](adr/adr-004.md) : RANGE mensuel sur `created_at` plutôt que HASH sur `customer_id`.
  - [01_orders.sql](../data/databases/postgres/sql/01_orders.sql) : `PARTITION BY RANGE`, partition DEFAULT, création dynamique.
- **Comment** : Kafka en KRaft (`KAFKA_PROCESS_ROLES broker,controller`, quorum à 1 votant). Clé `aggregate_id` : ordre garanti pour les événements d'une même commande. Commandes partitionnées par mois ; le job cron `pg-partitions` crée les partitions à l'avance et `demo_explain.sql` montre l'élagage. MongoDB en replica set `rs0` à un nœud pour le change stream.
- **Pourquoi** : ADR-004 refuse explicitement le HASH : les écrans filtrent par date, et le RANGE permet l'élagage et l'archivage par `DETACH`. C'est l'exercice « choisir une clé de partition » du cours.
- **Écarts** : pas de cluster multi-broker ni de vraie réplication (RF=1), donc consensus et compromis CAP non démontrés en pratique.

### 2.6 Cours 2, section 1.6 : patterns (event sourcing, idempotence)

- **Où dans le projet** :
  - [event_envelope.schema.json](../contracts/events/event_envelope.schema.json) : `event_id` pour dédoublonner, `event_time` comme heure métier.
  - [adr-009](adr/adr-009.md) : exactly-once effectif.
  - [saga.py](../services/orders-service/app/services/saga.py) : clés d'idempotence `resa-<order_id>` et `pay-<order_id>`.
- **Comment** : toute sortie est rejouable. PostgreSQL : upsert sur clé naturelle, identifiant d'alerte déterministe. Lake : dédoublonnage sur `event_id`. Preuve : `make chaos-spark` puis `make check-counts` (écart attendu : 0).
- **Pourquoi** : ADR-009, une commande doit être comptée une seule fois dans le CA, même après un crash.
- **Écart** : pas d'event sourcing complet : l'état reste en tables, le journal Kafka sert d'historique.

### 2.7 Cours 2, section 2 : découplage stockage/calcul, lakehouse, formats ouverts

- **Technologies** : MinIO (S3), Delta Lake, Spark, s3a.
- **Où dans le projet** : [adr-005](adr/adr-005.md) ; [minio/init.sh](../data/databases/minio/init.sh) (buckets) ; [maintenance.py](../data/lakehouse/jobs/maintenance.py) (OPTIMIZE, VACUUM) ; [time_travel_demo.py](../data/lakehouse/jobs/time_travel_demo.py) ; [data/spark/Dockerfile](../data/spark/Dockerfile) (image Spark commune).
- **Comment** : stockage (MinIO, bucket `watchstore-lake`) séparé du calcul (conteneurs Spark éphémères ou continus). Plusieurs moteurs lisent les mêmes tables Delta. Delta apporte ACID, MERGE et time travel (`make restore-lake VERSION=12`).
- **Pourquoi** : garder l'historique, éviter les fichiers à moitié écrits, pouvoir revenir en arrière (ADR-005). Iceberg écarté car il demande un catalogue supplémentaire, plus lourd en local.

### 2.8 Cours 2, section 3 : data mesh, data-as-a-product, data contracts

- **Où dans le projet** : [catalog.yaml](../data/lakehouse/conf/catalog.yaml) (owner, pii, access, refresh par jeu) ; [adr-006](adr/adr-006.md) ; [catalog_refresh.py](../data/lakehouse/jobs/catalog_refresh.py) (génère `docs/lake/out/catalog.html` avec version Delta et nombre de lignes) ; [event_envelope.schema.json](../contracts/events/event_envelope.schema.json).
- **Comment** : chaque jeu a un propriétaire de domaine (par exemple « équipe Commandes »), une classification PII, des rôles d'accès et une fréquence. Les contrats de `contracts/` sont vérifiés en CI par [validate_contracts.py](../ci/validate_contracts.py).
- **Pourquoi** : données découvrables et gouvernées.
- **Écart** : lake centralisé (une équipe, une plateforme) ; ownership déclaratif, pas un data mesh organisationnel.

### 2.9 Cours 2, section 4 : intégration analytique et IA

- **Technologies** : pgvector, Ollama (nomic-embed-text, qwen2.5), FastAPI, Loki.
- **Où dans le projet** : [assistant-service/README.md](../services/assistant-service/README.md) ; [12_assistant.sql](../data/databases/postgres/sql/12_assistant.sql) ; [fraud.py](../data/dashboard-api/app/routers/fraud.py) (fraude exposée à la console) ; [adr-020](adr/adr-020.md) (audit chaîné).
- **Comment** : la FAQ est découpée en chunks, vectorisée par nomic-embed-text dans pgvector ; la recherche combine vecteur et plein texte ; la réponse est générée par Ollama en local (« aucune donnée ne sort de la machine »). Activation : `make up-assistant` (environ 0,9 Go de RAM en plus).
- **Pourquoi** : le RAG force le modèle à répondre à partir des documents ; pgvector réutilise PostgreSQL au lieu d'ajouter une base vectorielle.
- **Écart** : ni feature store ni reverse ETL.

### 2.10 Cours 3, section 2 : principes des microservices

- **Où dans le projet** : [services/README.md](../services/README.md) (huit services : auth, orders, stock, payment, catalog, shop, logs, assistant) ; [adr-003](adr/adr-003.md) (isolation prouvée par un test « permission denied ») ; [00_roles_and_schemas.sh](../data/databases/postgres/init/00_roles_and_schemas.sh) ; [adr-019](adr/adr-019.md) (monorepo) ; [orders-service/compose.yaml](../services/orders-service/compose.yaml) ; [ci.yml](../.github/workflows/ci.yml).
- **Comment** : chaque service possède son schéma et ne peut pas lire celui des autres, ce qui évite l'anti-pattern de la base partagée. Le nom du produit est recopié dans la ligne de commande et le stock est lu par API. Chaque service a son Dockerfile et son `compose.yaml` ; `make restart s=orders` redéploie un service seul.
- **Pourquoi** : ADR-003 et ADR-019, isolation par les droits sur un seul serveur pour économiser la RAM ; plan B : sortir un schéma vers son propre serveur en changeant la chaîne de connexion.
- **Écart** : un seul pipeline CI pour le monorepo.

### 2.11 Cours 3, sections 3.1-3.3 : REST et gRPC (TP_REST_gRPC_Docker)

- **Où dans le projet** : [saga.py](../services/orders-service/app/services/saga.py) (REST vers Stock et Paiement, GraphQL vers Catalogue) ; [orders.v1.yaml](../contracts/openapi/orders.v1.yaml).
- **Comment** : toute la communication synchrone est en HTTP/JSON (REST et GraphQL), avec des clients résilients (`ResilientClient` en Python et en PHP).
- **Pourquoi** : projet polyglotte (Python et PHP, [ADR-010](adr/adr-010.md)) derrière une gateway HTTP.
- **Écart** : gRPC non utilisé, aucun `.proto`. Volume d'appels faible et Traefik route du HTTP/JSON : pas de bénéfice suffisant.

### 2.12 Cours 3, sections 3.4-3.5 : messaging et pub/sub (RabbitMQ, KAFKA)

- **Où dans le projet** : [adr-018](adr/adr-018.md) ; [postgres-outbox.json](../data/kafka/connect/connectors/postgres-outbox.json) ; [mongo-catalog.json](../data/kafka/connect/connectors/mongo-catalog.json) (topic compacté `catalog.v1`) ; [events.py](../libs/python/watchstore_common/src/watchstore_common/events.py) (`envelope()`, `write_outbox()`) ; [dead_letters.py](../data/spark-streaming/jobs/dead_letters.py) (DLQ `*.v1.dlq`).
- **Comment** : l'événement est écrit dans la table outbox dans la même transaction que la donnée métier ; Debezium lit le WAL (`wal_level=logical`) et publie dans `watchstore.<domaine>.v1`. Plusieurs consommateurs indépendants (streaming, lake) lisent le même topic, comme dans le Lab 3.B.
- **Pourquoi** : ADR-018, pas de double écriture non atomique, et aucune dépendance Kafka dans les services.
- **Écart** : RabbitMQ non utilisé ; le besoin est du pub/sub avec relecture (Kappa), couvert par Kafka seul.

### 2.13 Cours 3, section 4 : service discovery, health checks, Kubernetes

- **Où dans le projet** : [app_factory.py](../libs/python/watchstore_common/src/watchstore_common/app_factory.py) (`/healthz`, `/metrics`) ; [traefik.yml](../gateway/traefik/traefik.yml) (provider Docker) ; [data/databases/compose.yaml](../data/databases/compose.yaml) (healthchecks).
- **Comment** : découverte côté serveur, Traefik lit les labels Docker ; les services s'appellent par leur nom DNS Compose. Chaque service expose `/healthz` ; bases et Kafka ont des healthchecks Compose.
- **Pourquoi** : avec Compose, le DNS interne et le provider Docker de Traefik suffisent.
- **Écarts** : ni Kubernetes, ni Consul/Eureka ; pas de distinction liveness/readiness ; pas de healthcheck dans les `compose.yaml` des services (seulement dans `data/databases` et `data/kafka`).

### 2.14 Cours 3, section 5 : cohérence distribuée, 2PC, Saga

- **Où dans le projet** : [adr-012](adr/adr-012.md) ; [saga.py](../services/orders-service/app/services/saga.py) (étapes et `reconcile_pending`) ; [reservations.py](../services/stock-service/app/routers/reservations.py) (réservation, confirm, release idempotents).
- **Comment** : Commandes orchestre : prix au Catalogue, commande `pending`, réservation (`Idempotency-Key: resa-<id>`), paiement (`pay-<id>`). Paiement refusé → compensation qui libère la réservation (`make demo-refus`). Un job de réconciliation rejoue les étapes idempotentes sous verrou consultatif.
- **Pourquoi** : ADR-012, orchestration pour un flux lisible et démontrable ; 2PC écarté (bloquant, inadapté à HTTP), chorégraphie écartée (flux dispersé).

### 2.15 Cours 4, sections 1-2 : contract-first et idempotence (Exercice 4A)

- **Où dans le projet** : [orders.v1.yaml](../contracts/openapi/orders.v1.yaml) (`Idempotency-Key`, `IDEMPOTENCY_IN_PROGRESS`, `Retry-After`) ; [Makefile](../Makefile) (`make gen`) ; [validate_contracts.py](../ci/validate_contracts.py) ; [merge_contracts.py](../gateway/swagger/merge_contracts.py) (Swagger UI) ; table `idempotency_keys` dans [01_orders.sql](../data/databases/postgres/sql/01_orders.sql).
- **Comment** : modèles Pydantic générés depuis l'OpenAPI (datamodel-codegen) ; la CI vérifie qu'ils sont à jour. La réponse finale de `POST /v1/orders` est figée par clé d'idempotence ; un rejeu en cours renvoie une erreur avec `Retry-After`.
- **Pourquoi** : le contrat ne peut pas diverger du code. ADR-004 explique la table dédiée : un index unique sur une table partitionnée doit inclure la clé de partition.
- **Écart** : ni Postman ni Newman ; tests en pytest.

### 2.16 Cours 4, section 3 : REST

- **Où dans le projet** : [orders.py](../services/orders-service/app/routers/orders.py) (ressource `/v1/orders`) ; [saga.py](../services/orders-service/app/services/saga.py) (codes 201, 202, 402, 409, 422, 502, 503).
- **Comment** : ressources nommées par des noms (`/v1/orders`, `/v1/reservations/{id}/confirm`), codes qui reflètent le résultat de la saga ; convention commune sous `/v1`.
- **Écart** : pas de HATEOAS (`_links`) ; le front SolidJS connaît les transitions d'état.

### 2.17 Cours 4, section 4 : GraphQL (Apollo, DataLoader)

- **Où dans le projet** : [catalog.v1.graphql](../contracts/graphql/catalog.v1.graphql) (SDL, directive `@auth`, requête `productsByIds`) ; [Resolvers.php](../services/catalog-service/src/Catalog/Resolvers.php) (`productsByIds` via `findMany`) ; [adr-016](adr/adr-016.md) ; [ci.yml](../.github/workflows/ci.yml) (détection des changements cassants).
- **Comment** : serveur construit depuis le SDL. La saga récupère tous les prix en un seul appel `productsByIds` au lieu d'un appel par ligne, ce qui évite côté client le N+1 vu en cours.
- **Pourquoi** : ADR-016, contract-first et union des attributs propres à chaque type de montre.
- **Écart** : ni Apollo ni DataLoader ; service PHP (webonyx/graphql-php, Symfony, FrankenPHP) avec un résolveur groupé.

### 2.18 Cours 4, section 5 : versioning et gouvernance

- **Où dans le projet** : [dynamic.yml](../gateway/traefik/dynamic.yml) (routage `/v1/...`) ; [topics.txt](../data/kafka/topics/topics.txt) (`watchstore.*.v1`) ; [ci/README.md](../ci/README.md) (diff GraphQL contre la branche cible) ; [CODEOWNERS](../.github/CODEOWNERS).
- **Comment** : version dans l'URL et dans les noms de topics ; la CI bloque un changement GraphQL cassant (graphql-inspector) ; contrats revus via CODEOWNERS.
- **Écart** : pas encore de `/v2`, donc pas d'en-têtes `Deprecation`/`Sunset`.

### 2.19 Cours 4, section 6 : API gateway (Lab 4C)

- **Technologies** : Traefik, ForwardAuth, JWT RS256, bcrypt, Redis.
- **Où dans le projet** : [adr-011](adr/adr-011.md) (Traefik préféré à Kong et NGINX) ; [dynamic.yml](../gateway/traefik/dynamic.yml) (middlewares `forwardAuth` et `rateLimit { average: 50, burst: 100 }`) ; [adr-013](adr/adr-013.md) (JWT 15 min, refresh token, RBAC, clés d'API en bcrypt) ; [auth-service/README.md](../services/auth-service/README.md) (`/v1/auth/verify`) ; [shop-service/README.md](../services/shop-service/README.md).
- **Comment** : Traefik route par préfixe `/v1`. ForwardAuth appelle Auth, qui vérifie la signature et transmet les rôles. Le `rateLimit` est un token bucket (50 req/s, rafales de 100). Le service shop sert de backend dédié à la boutique (rôle de BFF).
- **Pourquoi** : configuration par labels Docker et métriques Prometheus natives (ADR-011) ; Auth en Python pour partager le format du jeton via `libs/python` (ADR-013).

### 2.20 Observabilité (transverse au cours 1)

- **Où dans le projet** : [observability/compose.yaml](../observability/compose.yaml) ; [collector.yml](../observability/otel/collector.yml) ; [adr-020](adr/adr-020.md).
- **Comment** : chaque service expose `/metrics` et des traces (OpenTelemetry) ; les logs JSON sont collectés par Fluent Bit vers Loki ; Grafana affiche le statut dégradé.
- **Pourquoi** : mesurer la latence et la disponibilité dont parle le cours ([ADR-015](adr/adr-015.md)).

---

## 3. Real-Time Data Engineering & Distributed Processing

**Rappel du cours.** Module de R. Bou Nader (`/home/kiboyou/EFREI/RealTime`), organisé autour du projet fil rouge FraudStream (fraude à la carte). Ch1 : Kafka. Ch2 : Kafka Connect, Debezium, Schema Registry. Ch3 : Spark et Structured Streaming. TP1-3 sur FraudStream. Lab 4.B GraphQL. Ch4 (Kafka+Spark) et Ch5 (Airflow) annoncés dans le plan.

### 3.1 Ch1 : Apache Kafka + TP1

- **Concepts** : journal append-only, topic, partition, offset, broker, réplication/ISR, rétention, compaction, ordre par clé, consumer group, lag, backpressure.
- **Technologie** : Apache Kafka (KRaft).
- **Où dans le projet** :
  - [data/kafka/compose.yaml](../data/kafka/compose.yaml) : broker `apache/kafka` KRaft mono-broker, `kafka-init`, écouteurs `PLAINTEXT kafka:9092` / `EXTERNAL localhost:29092`, heap bornée 256-512 Mo.
  - [topics.txt](../data/kafka/topics/topics.txt) : 12 topics `watchstore.<domaine>.v1` (clickstream 6 partitions 7 j ; orders/payments/inventory/shipments 3 partitions 30 j ; catalog compacté ; alerts ; audit ; 4 DLQ).
  - [create-topics.sh](../data/kafka/topics/create-topics.sh) : création idempotente (auto-création désactivée).
  - [data/kafka/README.md](../data/kafka/README.md) : rôle de Kafka comme bus.
  - [rules.yml](../observability/prometheus/rules.yml) : supervision du flux.
- **Comment** : Kafka est le bus central ; les événements arrivent dans des topics versionnés. `KAFKA_AUTO_CREATE_TOPICS_ENABLE=false` : chaque topic est déclaré avec ses partitions (6 pour le clickstream volumineux, 3 pour les domaines métier, 1 pour alerts/audit/DLQ) et sa rétention (`retention.ms` 7 j ou 30 j). `watchstore.catalog.v1` utilise `cleanup.policy=compact` (dernière version de chaque produit, clé = id) : application directe de la compaction vue en cours. La clé `aggregate_id` garantit l'ordre des événements d'une même commande ou d'un même paiement dans une partition (même principe que `card_id` dans FraudStream). Spark streaming, lake-ingest et logs lisent le même topic indépendamment, comme des consumer groups.
- **Pourquoi** : découpler producteurs et consommateurs, ne rien perdre (journal rejouable, 30 j pour les faits métier), permettre plusieurs lecteurs ([ADR-007](adr/adr-007.md), [ADR-018](adr/adr-018.md)).
- **Écarts** : pas de cluster 3 brokers, pas de réplication ni d'ISR (RF=1), pour la RAM. Les services ne produisent pas directement dans Kafka : ils passent par outbox + Debezium.

### 3.2 Ch2 : Kafka Connect et Debezium + TP2

- **Concepts** : connecteurs, tâches, workers, SMT, convertisseurs ; CDC par lecture du journal contre export périodique et double écriture ; Debezium PostgreSQL (pgoutput, slot, publication) ; change streams MongoDB ; tolérance d'erreurs.
- **Où dans le projet** :
  - [postgres-outbox.json](../data/kafka/connect/connectors/postgres-outbox.json) : `PostgresConnector` (pgoutput, publication `watchstore_outbox`, slot `watchstore_outbox_slot`) sur `orders.outbox`, `inventory.outbox`, `payments.outbox`, SMT EventRouter vers `watchstore.${routedByValue}.v1`.
  - [mongo-catalog.json](../data/kafka/connect/connectors/mongo-catalog.json) : `MongoDbConnector` sur `catalog.products`, SMT `ExtractNewDocumentState` + `RegexRouter` + `ExtractField$Key(id)`.
  - [register.sh](../data/kafka/connect/register.sh) : enregistrement via l'API REST de Connect (`connect-init`).
  - [08_publication_cdc.sql](../data/databases/postgres/sql/08_publication_cdc.sql) : publication logique.
  - [data/databases/README.md](../data/databases/README.md) : `wal_level=logical`, `max_replication_slots=8`, `max_wal_senders=8`.
  - [adr-018](adr/adr-018.md).
- **Comment** : le comparatif du cours (export périodique / double écriture / lecture du journal) est celui de l'ADR-018. Donnée et ligne outbox sont écrites dans la même transaction ; Debezium lit le WAL (slot dédié, publication créée par SQL avec `publication.autocreate.mode=disabled`) ; l'EventRouter route selon `aggregate_type`, clé `aggregate_id`, en-têtes `event_type` et `event_id`, payload JSON déployé. Côté MongoDB : `change_streams_update_full` + `ExtractNewDocumentState` (désenveloppe le before/after) + RegexRouter + extraction de clé. Utilisateur dédié `svc_cdc`, secrets via ConfigProvider `${file:/run/secrets/connect.properties:...}`, `producer.override.enable.idempotence=true`.
- **Pourquoi** : éviter la double écriture non atomique, aucun client Kafka dans les services PHP/Python, même mécanisme pour les deux bases. Le slot retient le WAL, d'où la purge des outbox par cron une fois publiées (voir [02_inventory.sql](../data/databases/postgres/sql/02_inventory.sql)).
- **Écarts** : pas d'`errors.tolerance`/DLQ côté Connect (DLQ gérée côté Spark) ; pas de connecteur sink (le lake est alimenté par Spark) ; Debezium en mode outbox plutôt qu'en CDC brut des tables métier.

### 3.3 Ch2 : Schema Registry (non appliqué tel quel)

- **Concepts** : contrat par topic, Avro, format magic byte + id, compatibilité BACKWARD, ordre de déploiement.
- **Ce qui le remplace** : [event_envelope.schema.json](../contracts/events/event_envelope.schema.json) (enveloppe `event_id`, `event_type`, `event_time`, `payload`) et [common.py](../data/spark-streaming/jobs/common.py) (`ENVELOPE`, `parse()`, messages non conformes envoyés en DLQ avec `_reason`).
- **Comment** : convertisseurs `JsonConverter` avec `schemas.enable=false`. Le principe (un contrat par topic, évolution compatible) est appliqué par une enveloppe JSON Schema versionnée, la version dans le nom du topic (`.v1`) et la validation côté consommateur.
- **Pourquoi** : un composant JVM de plus coûte de la RAM ; JSON lisible par PHP/Python sans sérialiseur spécifique ; démarche contract-first ([ADR-010](adr/adr-010.md)).
- **Écart** : pas de vérification de compatibilité à la production ; la garantie est en lecture (DLQ) et par versionnement du nom de topic.

### 3.4 Ch3 : Spark Structured Streaming + TP3

- **Concepts** : table non bornée, `readStream` Kafka, triggers, modes de sortie, watermark, fenêtres tumbling/glissantes/session, checkpoints, `foreachBatch`, exactly-once effectif, `maxOffsetsPerTrigger`, métriques de progression.
- **Où dans le projet** :
  - [common.py](../data/spark-streaming/jobs/common.py) : `kafka_stream()` (`startingOffsets=earliest`, `read_committed`, `failOnDataLoss=false`, `maxOffsetsPerTrigger=20000`), `parse()`, classe `Query`, `alert_id` déterministe SHA-1.
  - [kpi_realtime.py](../data/spark-streaming/jobs/kpi_realtime.py) : watermark 10 min, fenêtre tumbling 1 min, mode update.
  - [payment_failure_spike.py](../data/spark-streaming/jobs/payment_failure_spike.py) : fenêtre glissante 5 min / pas 1 min, watermark 2 min, mode append.
  - [abandoned_cart.py](../data/spark-streaming/jobs/abandoned_cart.py) : `session_window` 30 min par `session_id`, watermark 5 min.
  - [fraud_detection.py](../data/spark-streaming/jobs/fraud_detection.py) : règles `fraud_*` (équivalent FraudStream).
  - [dead_letters.py](../data/spark-streaming/jobs/dead_letters.py) : DLQ, trigger 60 s.
  - [monitoring.py](../data/spark-streaming/jobs/monitoring.py) : progression exportée en métriques Prometheus (:9108).
  - [run_streaming.py](../data/spark-streaming/run_streaming.py) : un driver `local[2]`, 12 requêtes.
  - [adr-021](adr/adr-021.md), [adr-009](adr/adr-009.md).
- **Comment** : 7 jobs / 12 requêtes lisent payments, inventory et clickstream. Trigger `processingTime` 10 s ; modes append et update ; watermarks (2, 5, 10 min) pour borner l'état et accepter le retard ; trois types de fenêtres. Checkpoints dans `s3a://watchstore-checkpoints/spark-streaming` (offsets + état). `foreachBatch` écrit dans PostgreSQL `analytics` par upsert sur clé naturelle et `ON CONFLICT (alert_id) DO NOTHING`, d'où l'exactly-once effectif ; les alertes vont aussi dans `watchstore.alerts.v1` (at-least-once). Pas d'UDF Python (fonctions natives `F.*`). Preuve : `make chaos-spark` puis `make check-counts`.
- **Pourquoi** : ADR-021, un seul moteur pour flux et lake, Python comme les services, moteur enseigné, un seul conteneur borné à 1,5 Go. ADR-009 : chaque commande comptée une fois.
- **Écarts** : mode `local[2]`, pas de cluster ni d'executors distribués ; sink Kafka non transactionnel (alertes et DLQ en at-least-once, dédoublonnage par `alertId`).

### 3.5 Ch3 : fondements Spark batch (MapReduce, DataFrame, shuffle)

- **Où dans le projet** : [raw_ingest.py](../data/lakehouse/jobs/raw_ingest.py) (Kafka → Delta raw, `read_committed`, trigger 1 min, partition `ingest_date`) ; [curated.py](../data/lakehouse/jobs/curated.py) (dédoublonnage par `Window.partitionBy().orderBy()`, `groupBy`) ; [consumption.py](../data/lakehouse/jobs/consumption.py) ; [adr-005](adr/adr-005.md).
- **Comment** : API DataFrame : filtres (transformations étroites), `groupBy` et fenêtres analytiques (larges, avec shuffle) pour passer de raw à consumption en Delta sur MinIO.
- **Pourquoi** : même moteur que le temps réel (ADR-021) ; le lake se reconstruit depuis Kafka (ADR-007).
- **Écarts** : pas d'implémentation MapReduce explicite ; pas de cluster YARN/Kubernetes.

### 3.6 Lab 4.B : GraphQL avec Apollo Server

- **Où dans le projet** : [catalog.v1.graphql](../contracts/graphql/catalog.v1.graphql) ; [SchemaFactory.php](../services/catalog-service/src/GraphQL/SchemaFactory.php) (`BuildSchema` depuis le SDL) ; [Resolvers.php](../services/catalog-service/src/Catalog/Resolvers.php) (snake_case MongoDB → camelCase GraphQL) ; [GraphQLController.php](../services/catalog-service/src/Controller/GraphQLController.php) ; [adr-016](adr/adr-016.md).
- **Comment** : comme au lab (typeDefs + resolvers), mais en PHP : le fichier de contrat est copié dans l'image et devient la source du serveur ; la CI compare les versions du schéma.
- **Pourquoi** : ADR-016, schema-first imposé par le contrat, unions supportées, un seul conteneur FrankenPHP.
- **Écarts** : ni Apollo Server ni DataLoader. Le N+1 est seulement limité par la requête groupée `productsByIds` (voir 2.17) ; les produits sont des documents MongoDB autonomes, avec peu de relations à résoudre.

### 3.7 Ch4 (Kafka + Spark) et Ch5 (Airflow)

- **Où dans le projet** : [monitoring.py](../data/spark-streaming/jobs/monitoring.py) ; [rules.yml](../observability/prometheus/rules.yml) ; [ofelia.ini](../data/cron/ofelia.ini) ; [adr-014](adr/adr-014.md) ; [data/dashboard-api](../data/dashboard-api/).
- **Comment** : la chaîne Kafka → Spark → topic d'alertes + tableau de bord est réalisée (`watchstore.alerts.v1`, tables `analytics.*`, API Dashboard). Supervision Prometheus/Grafana ([ADR-015](adr/adr-015.md)). Orchestration batch par cron/Ofelia.
- **Pourquoi** : ADR-014 (statut « Proposée ») : cron suffit pour quelques jobs quotidiens et évite le coût RAM d'Airflow (scheduler, webserver, base).
- **Écarts** : Airflow non utilisé. Ces chapitres n'ont pas de support dans le dossier du cours (seulement cités dans le plan).

---

## 4. Data Lake d'entreprise, Lakehouse, formats et gouvernance

**Rappel du cours.** Fondamentaux Data Lake/Lakehouse, architecture en zones (Raw, Staging, Curated, Consumption ↔ Bronze, Silver, Gold), ingestion multi-sources (batch, streaming, CDC), formats analytiques (CSV/JSON, Parquet, Delta, Iceberg, partitionnement, compaction), gouvernance, qualité et sécurité. Trois documents pratiques : TP Databricks (VéloCité), TP Azure (Retail360), projet d'évaluation Architecture Review sur Azure.

**Position de WatchStore.** Presque tout le cours est repris dans [data/lakehouse/](../data/lakehouse/README.md) : tables Delta sur MinIO, zones raw, staging, quarantine, curated, consumption, alimentées par Kafka et Debezium, transformées en PySpark, lancées par Ofelia, gouvernées par un catalogue YAML et des règles de qualité déclaratives. Tout tourne en local : ni Azure ni Databricks.

### 4.1 Fondamentaux des Data Lakes et du Lakehouse

- **Concepts** : Data Lake vs Data Warehouse vs Lakehouse ; stockage objet ; séparation stockage/calcul ; ACID sur un lake.
- **Technologies** : MinIO, Delta Lake, Apache Spark.
- **Où dans le projet** : [data/lakehouse/README.md](../data/lakehouse/README.md) ; [adr-005](adr/adr-005.md) ; [minio/init.sh](../data/databases/minio/init.sh) (buckets `watchstore-lake`, `watchstore-checkpoints`, `watchstore-media`, `watchstore-backups` versionné) ; [data/spark/Dockerfile](../data/spark/Dockerfile).
- **Comment** : MinIO est lu et écrit via s3a ; Delta ajoute une couche transactionnelle (ACID, MERGE, time travel) qui fait du lake un lakehouse. Le calcul (conteneurs `lake-ingest` et `lake-batch`) est séparé du stockage. Les tables consumption jouent le rôle d'entrepôt.
- **Pourquoi** : ADR-005, garder l'historique, éviter les fichiers à moitié écrits, revenir en arrière, recevoir du streaming. Parquet seul écarté (ni transaction ni historique), Iceberg écarté (catalogue REST, Hive ou Nessie en plus). MinIO joue le rôle d'un S3 local et gratuit.
- **Écarts** : MinIO à la place d'ADLS Gen2 ou S3 ; pas de Data Warehouse séparé.

### 4.2 Architecture en zones

- **Concepts** : Raw (source telle quelle), Staging (vérifier, isoler l'invalide), Curated (fiabiliser, dédoublonner), Consumption (exposer) ; Medallion ; nommage ; partitionnement logique.
- **Où dans le projet** :
  - [lake/zones.md](lake/zones.md) : zones, chemins, règles de passage.
  - [raw_ingest.py](../data/lakehouse/jobs/raw_ingest.py) : messages gardés tels quels avec offset, partition, `ingested_at`, partitionnés par `ingest_date`.
  - [staging.py](../data/lakehouse/jobs/staging.py) : `from_json`, typage, dédoublonnage sur `event_id`, pseudonymisation ; lignes invalides en quarantaine.
  - [curated.py](../data/lakehouse/jobs/curated.py) : `fact_orders`, `fact_order_lines`, `fact_stock_snapshots`, `fact_shipments`, `dim_date` par MERGE idempotents.
  - [consumption.py](../data/lakehouse/jobs/consumption.py) : `warehouse_fill_rate`, `daily_sales`.
  - [extract_reference.py](../data/lakehouse/jobs/extract_reference.py) : `dim_products` (MongoDB), `dim_warehouses` (PostgreSQL).
- **Comment** : chemins `s3a://watchstore-lake/<zone>/...` (par exemple `raw/kafka/<topic>/ingest_date=AAAA-MM-JJ`, `staging/<entité>/process_date=...`, `quarantine/<entité>`, `curated/<table>`, `consumption/<usage>`). Une donnée rejetée est écrite en quarantaine avec `_violations` et `rejected_at` (« la rejeter ne signifie pas la perdre »). Jobs idempotents : `replaceWhere` pour la partition du jour, MERGE sur clés naturelles.
- **Pourquoi** : raw garde la preuve de la source pour l'audit et le rejeu, et sert de mémoire au-delà de la rétention Kafka (ADR-007). Les zones séparent contrôle technique, sens métier et forme d'usage, comme dans le cours.
- **Écarts** : la zone quarantine n'est pas une zone du cours mais applique son principe d'isolement. Pas de job de rejeu de la quarantaine ; ventes par marque et bilan Black Friday pas encore faits (section « Pas encore fait » de [zones.md](lake/zones.md)). Domaines et produits de données seulement partiels (propriétaire par jeu dans le catalogue).

### 4.3 Ingestion multi-sources : batch, streaming, CDC

- **Où dans le projet** : [postgres-outbox.json](../data/kafka/connect/connectors/postgres-outbox.json) ; [mongo-catalog.json](../data/kafka/connect/connectors/mongo-catalog.json) ; [topics.txt](../data/kafka/topics/topics.txt) ; [raw_ingest.py](../data/lakehouse/jobs/raw_ingest.py) ; [ofelia.ini](../data/cron/ofelia.ini) (extract_reference 00:30, staging 00:45 à 01:00, curated 01:10, consumption 01:40) ; [adr-018](adr/adr-018.md) ; [adr-009](adr/adr-009.md).
- **Comment** : trois voies.
  1. CDC Debezium sur les outbox PostgreSQL et le change stream MongoDB vers Kafka.
  2. `raw_ingest.py` recopie en continu 8 topics vers raw (un flux par topic, `read_committed`, trigger 1 min, checkpoint par topic) ; producteur idempotent + écriture Delta en ajout seul avec checkpoints, d'où l'exactly-once.
  3. Batch nocturne des référentiels : JDBC pour `inventory.warehouses` (rôle `backup_ro`), connecteur Spark MongoDB pour `catalog.products`.
  Ofelia déclenche les jobs par `docker exec` ; chaque job pousse une métrique de succès vers la Pushgateway.
- **Pourquoi** : ADR-007 (Kappa, Kafka source unique des événements), ADR-018 (un événement n'est publié que si la transaction est validée). Les référentiels ne sont pas des événements, donc batch. Ofelia plutôt qu'Airflow : ADR-014.
- **Écarts** : pas d'orchestrateur (Azure Data Factory, Databricks Workflows) ; enchaînement par horaires et non par dépendances explicites ; ADR-014 au statut « Proposée ».

### 4.4 Formats de données analytiques

- **Où dans le projet** : [adr-005](adr/adr-005.md) ; [maintenance.py](../data/lakehouse/jobs/maintenance.py) (OPTIMIZE puis VACUUM 168 h sur toutes les tables) ; [time_travel_demo.py](../data/lakehouse/jobs/time_travel_demo.py) (historique de `curated/fact_stock_snapshots`, `versionAsOf`, `restoreToVersion`) ; [test_maintenance.py](../data/lakehouse/tests/test_maintenance.py) ; [event_envelope.schema.json](../contracts/events/event_envelope.schema.json).
- **Comment** : JSON dans Kafka (`JsonConverter` sans schéma intégré), stockage en Delta (Parquet colonnaire + `_delta_log`). Partitionnement par `ingest_date` (raw) et `process_date` (staging, faits). Le streaming minute produit beaucoup de petits fichiers, d'où OPTIMIZE chaque nuit à 03:30 ; VACUUM garde 7 jours, donc 7 jours de time travel.
- **Pourquoi** : Delta pour son intégration Spark, MERGE, time travel et écritures idempotentes ; l'ADR-005 anticipe les petits fichiers et la maintenance. Iceberg reste le plan B si un moteur SQL comme Trino devient nécessaire.
- **Écarts** : ni Avro ni Schema Registry ; Hudi non utilisé ; Iceberg évalué et écarté ; pas d'évolution de schéma Delta (`mergeSchema`) mise en avant.

### 4.5 Gouvernance, qualité et sécurité

- **Concepts** : catalogue et métadonnées ; dimensions de qualité (complétude, validité, unicité, cohérence référentielle, fraîcheur) ; quarantaine ; RGPD et pseudonymisation ; moindre privilège ; traçabilité et audit.
- **Où dans le projet** : [catalog.yaml](../data/lakehouse/conf/catalog.yaml) ; [catalog_refresh.py](../data/lakehouse/jobs/catalog_refresh.py) (page HTML générée à 04:00) ; [quality_rules.yaml](../data/lakehouse/conf/quality_rules.yaml) (`not_null`, `unique`, `range`, `allowed`, `referential`, `freshness`) ; [quality.py](../data/lakehouse/jobs/quality.py) ; [staging.py](../data/lakehouse/jobs/staging.py) (`customer_key` en HMAC-SHA256 avec `PII_HASH_SECRET`) ; [adr-006](adr/adr-006.md) ; [adr-003](adr/adr-003.md) ; [security/rbac_matrix.md](security/rbac_matrix.md) ; [adr-020](adr/adr-020.md).
- **Comment** : règles appliquées en staging et sur `dim_products`. Violation bloquante → quarantaine ; non bloquante → comptée (`warned` dans la métrique `watchstore_batch_rows`). La règle `referential` vérifie que `warehouse_id` existe dans `dim_warehouses`. `customer_id` ne quitte jamais raw ; les jeux raw sont `pii: true` avec `access: [admin]`. Le lake lit les bases avec des rôles en lecture seule (`backup_ro`, utilisateur Mongo `backup`) ; Debezium utilise `svc_cdc` avec un mot de passe lu dans `/run/secrets`. L'alerte `BatchJobNotSucceeded` se déclenche si un job n'a pas réussi depuis 26 h.
- **Pourquoi** : ADR-006, catalogue YAML léger, relu en revue et vérifié en CI, là où OpenMetadata ou DataHub sont trop lourds en local. Le HMAC avec secret empêche de retrouver un identifiant par force brute (contrairement à un hachage simple) tout en gardant une clé de jointure stable (RGPD).
- **Écarts** : le champ `access` documente sans appliquer techniquement (pas de politiques IAM par zone sur MinIO, pas d'Unity Catalog ni de Purview) ; pas de graphe de lignage ; pas de Great Expectations, le moteur de qualité est maison.

### 4.6 Fiche de révision

- **Où dans le projet** : [FLUX.md](FLUX.md) et [data/README.md](../data/README.md) jouent le rôle de synthèse transversale du volet data (voir section 5).

### 4.7 TP Databricks (VéloCité) : transposé

- **Où dans le projet** : [curated.py](../data/lakehouse/jobs/curated.py) (DataFrames, MERGE Delta en `spark-submit`) ; [run-job.sh](../data/spark/run-job.sh) (lanceur à la place d'un cluster/job Databricks).
- **Comment** : la plateforme Databricks n'est pas utilisée ; les compétences du TP (PySpark, Delta, Medallion, planification) sont transposées en Spark open source dans Docker, planifiées par Ofelia.
- **Pourquoi** : tout doit tourner en local, sans abonnement cloud, avec une RAM limitée ; pyspark 3.5.2 et delta-spark 3.2.0 offrent les mêmes API.
- **Écarts** : ni notebooks, ni Unity Catalog, ni Workflows, ni Photon.

### 4.8 TP Azure Retail360 : transposé

- **Où dans le projet** : [extract_reference.py](../data/lakehouse/jobs/extract_reference.py) (source relationnelle + source documentaire vers le lake) ; [minio/init.sh](../data/databases/minio/init.sh) (bucket `watchstore-media` pour les images).
- **Comment** : le schéma du TP (base SQL + JSON + médias vers un lake) se retrouve avec PostgreSQL, MongoDB et MinIO.
- **Écarts** : ni Azure SQL, ni ADLS, ni ADF ; aucune infrastructure cloud en code.

### 4.9 Projet d'évaluation : Architecture Review sur Azure

- **Où dans le projet** : [adr/README.md](adr/README.md), les 22 ADR.
- **Comment** : même démarche de justification : contexte, options comparées en tableau, décision, conséquences.
- **Écarts** : ni correspondance avec des services Azure, ni estimation de coûts cloud.

---

## 5. Flux de bout en bout : comment les cours se combinent

Le détail des flux est dans [FLUX.md](FLUX.md). Résumé du parcours d'une commande, avec le cours mobilisé à chaque étape :

| Étape | Ce qui se passe | Cours mobilisés |
|---|---|---|
| 1. Entrée | Le client appelle `POST /v1/orders` via Traefik ; ForwardAuth vérifie le JWT auprès d'Auth ; rate limiting | Scalability cours 4 (gateway, JWT) ; SQL & NoSQL (Redis pour les compteurs) |
| 2. Saga | Commandes récupère les prix en un appel GraphQL au Catalogue (MongoDB), crée la commande `pending`, réserve le stock (idempotent, `FOR UPDATE`, `version`), appelle Paiement ; compensation si refus | Scalability cours 3-4 (saga, idempotence, GraphQL) ; SQL & NoSQL (L4 concurrence, MongoDB) |
| 3. Persistance | Données métier et ligne outbox écrites dans la même transaction PostgreSQL (schéma et rôle par service, table partitionnée) | SQL & NoSQL (DDL, L5 performance et sécurité) ; Scalability cours 3 (une base par service) |
| 4. CDC | Debezium lit le WAL et le change stream MongoDB, publie dans `watchstore.<domaine>.v1` (clé `aggregate_id`) | Real-Time Ch1-Ch2 ; Scalability cours 3 (pub/sub) ; Entreprise Data (ingestion CDC) |
| 5. Temps réel | Spark Structured Streaming calcule KPI, alertes de fraude, pics d'échecs, paniers abandonnés ; sinks idempotents dans `analytics.*` | Real-Time Ch3 ; Scalability cours 1-2 (Kappa, exactly-once) |
| 6. Lake | `raw_ingest.py` dépose les topics en Delta raw ; le batch nocturne passe par staging (qualité, quarantaine, pseudonymisation), curated (étoile), consumption | Entreprise Data (zones, formats, gouvernance) ; Real-Time Ch3 (Spark batch) |
| 7. Consommation | dashboard-api et console UI ; assistant RAG sur PostgreSQL/pgvector | Scalability cours 1-2 (BI, IA) |
| 8. Supervision | Prometheus, Grafana, Loki, OpenTelemetry ; audit chaîné via `watchstore.audit.v1` | Scalability (observabilité) ; Entreprise Data (traçabilité) |

Les cours ne sont donc pas appliqués isolément : par exemple, la même table outbox relève du cours SQL (transaction), du cours Scalability (outbox, pub/sub), du cours Real-Time (Debezium) et du cours Entreprise Data (ingestion CDC du lake).

---

## 6. Parties des cours non appliquées

| Cours | Partie | Raison |
|---|---|---|
| SQL & NoSQL | Oracle, SQL Developer, MySQL Workbench, SQL*Loader | Remplacés par PostgreSQL (ADR-001) ; pas de staging CSV, les données arrivent par API et seed |
| SQL & NoSQL | Triggers d'audit en base | Audit par Kafka vers `audit.events` (ADR-020) |
| SQL & NoSQL | Database links, sharding, replica set multi-nœuds, etcd | Intégration par événements (ADR-018) ; budget RAM |
| SQL & NoSQL | Cassandra | Pas de volume d'écriture qui le justifie ; rôle couvert par Delta et Kafka |
| SQL & NoSQL | Elasticsearch | Concept transposé dans PostgreSQL (`tsvector`/GIN) ; évite une JVM |
| SQL & NoSQL | Neo4j | Pas de besoin de parcours de graphe |
| SQL & NoSQL | Objet-relationnel Oracle | Spécifique à Oracle |
| Scalability | Kubernetes, autoscaling, Lab 1.A | Exécution sous Docker Compose, RAM bornée |
| Scalability | Cluster Kafka multi-broker, réplication, démonstration CAP | RF=1, mono-broker (RAM) |
| Scalability | Event sourcing complet | État en tables, Kafka comme historique |
| Scalability | Multi-région | Déploiement local unique |
| Scalability | Data mesh organisationnel | Ownership déclaratif seulement (une équipe) |
| Scalability | Feature store, reverse ETL | Hors périmètre |
| Scalability | gRPC | HTTP/JSON suffisant, Traefik, projet polyglotte |
| Scalability | RabbitMQ | Kafka couvre le pub/sub avec relecture |
| Scalability | Consul/Eureka, liveness/readiness distinctes | DNS Compose et Traefik suffisent |
| Scalability | Postman/Newman | Tests en pytest |
| Scalability | HATEOAS | Le front connaît les transitions |
| Scalability | Apollo Server, DataLoader | Service GraphQL en PHP, requête groupée `productsByIds` |
| Scalability | `/v2`, en-têtes Deprecation/Sunset | Pas encore de version 2 |
| Real-Time | Schema Registry, Avro | Composant JVM en plus ; JSON Schema + DLQ en lecture |
| Real-Time | DLQ côté Connect, connecteurs sink | DLQ côté Spark ; lake alimenté par Spark |
| Real-Time | Cluster Spark (executors distribués, YARN/K8s), MapReduce explicite | Mode `local[2]` |
| Real-Time | Airflow (Ch5) | Ofelia/cron (ADR-014) |
| Entreprise Data | Databricks (notebooks, Unity Catalog, Workflows, Photon) | Spark open source local |
| Entreprise Data | Azure (SQL, ADLS, ADF), estimation de coûts cloud | Projet hors cloud, gratuit et reproductible |
| Entreprise Data | Hudi, Iceberg, `mergeSchema` | Delta retenu (ADR-005) |
| Entreprise Data | Contrôle d'accès appliqué sur le lake (IAM par zone), lignage en graphe, Great Expectations | Catalogue déclaratif (ADR-006), moteur de qualité maison |
| Entreprise Data | Rejeu de la quarantaine, ventes par marque, bilan Black Friday | Pas encore fait (voir [lake/zones.md](lake/zones.md)) |
