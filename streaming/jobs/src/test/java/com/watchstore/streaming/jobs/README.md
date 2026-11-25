# Paquet `com.watchstore.streaming.jobs` (tests)

## 1. Présentation et rôle

Tests unitaires JUnit 5 des opérateurs à état des jobs Flink. Ils utilisent le harnais
`KeyedOneInputStreamOperatorTestHarness` de Flink : l'opérateur tourne en mémoire, on lui donne des événements
et des watermarks à la main, sans Kafka, PostgreSQL ni cluster.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  MVN["mvn -B verify<br/>(CI : job java)"] --> T["tests"]
  T -->|"harnais d'opérateur"| LS["LowStockAlertJob.LowStockDetector"]
  T --> PD["OrderPeakJob.PeakDetector"]
  T --> ST["KpiRealtimeJob.StockoutTracker"]
  T --> FD["FraudDetectionJob : Velocity, VelocityRules, AbnormalAmount"]
  T --> C["common : EventEnvelope, Json, Alert"]
```

Dépendances de test (`streaming/jobs/pom.xml`) : `junit-jupiter`, `flink-test-utils`, test-jars de
`flink-streaming-java` et `flink-runtime`.

## 3. Structure détaillée

```
jobs/
├── EarlyUpdatesTest.java
├── FraudDetectionTest.java
├── LowStockDetectorTest.java
├── OrderPeakDetectorTest.java
├── StockoutTrackerTest.java
└── README.md
```

| Fichier | Opérateur testé | Cas couverts |
|---|---|---|
| `EarlyUpdatesTest.java` | `KpiRealtimeJob.EarlyUpdates` (`TriggerTestHarness`) | publication provisoire 10 s (heure machine) après un paiement, une seule programmée à la fois ; rien sans nouveau paiement ; publication définitive à la clôture ; paiement après clôture publié tout de suite ; état et timers effacés à la purge |
| `FraudDetectionTest.java` | `FraudDetectionJob.Velocity` + `VelocityRules` (appel direct, contexte de fenêtre factice) et `FraudDetectionJob.AbnormalAmount` (harnais) | 3 refus → `fraud_repeated_refusals` ; 3 cartes et 6 tentatives → `fraud_multiple_cards` + `fraud_order_burst` ; rien sous les seuils ; même identifiant pour deux fenêtres glissantes de la même rafale ; plafond 4 000 € ; facteur 5 sur le panier moyen après 3 paiements acceptés (refus non comptés) |
| `LowStockDetectorTest.java` | `LowStockAlertJob.LowStockDetector` | disponible 3, 2, 1, 5, 0 (seuil 2) → 2 alertes, la seconde `critical` |
| `OrderPeakDetectorTest.java` | `OrderPeakJob.PeakDetector(5, 30, 3.0, 20)` | une alerte par pic et réarmement (alerte datée de la fin de la minute 41) ; rien pendant le préchauffage ; minutes vides à 0 et plancher de 20 |
| `StockoutTrackerTest.java` | `KpiRealtimeJob.StockoutTracker` | 0.5 puis 0.6667 ; événement plus ancien ignoré ; minute sans mouvement = aucune ligne |

## 4. Fonctionnement technique et fonctionnel

Chaque test construit l'opérateur dans un `KeyedProcessOperator`, ouvre le harnais avec une clé fixe
(`"k"`, `"orders"`, `"all"`), envoie `processElement(valeur, horodatage)` et, pour les timers en temps métier,
`processWatermark(ts)`. Les sorties sont lues par `extractOutputValues()`. Les événements sont des
`EventEnvelope` fabriquées avec `Json.MAPPER.createObjectNode()`.

## 5. Flux de données et interactions

Données entièrement synthétiques (identifiants `WS-000001`, `WH-REI`, `WH-PAR`, `P1`…) ; aucune entrée/sortie externe.

## 6. Démarrage et exécution

```bash
cd streaming && mvn -B verify                          # tous les tests
cd streaming && mvn -B -pl jobs -am test -Dtest=OrderPeakDetectorTest   # un seul test
```

Prérequis : JDK 17 et Maven. Aucune variable d'environnement : les seuils sont passés au constructeur dans
`OrderPeakDetectorTest` ; `FraudDetectionTest` suppose les défauts du code (ne pas lancer les tests avec des
`ALERT_FRAUD_*` posées dans l'environnement) ; les autres opérateurs n'en lisent pas.

## 7. Exemples pratiques

Sortie attendue : `Tests run: 11, Failures: 0, Errors: 0` (6 + 1 + 3 + 1 méthodes `@Test`).
Pour tester un nouvel opérateur, copier `LowStockDetectorTest` et remplacer l'opérateur et les événements.

## 8. Guide de navigation et de maintenance

- Les tests ne couvrent pas `PaymentFailureSpikeJob`, `AbandonedCartJob`, `WarehouseFillJob` ni les fenêtres
  `windowAll` : candidats pour de nouveaux tests. Pour une `ProcessWindowFunction`, voir `FraudDetectionTest`
  (agrégat appelé directement et contexte de fenêtre factice).
- Un test qui casse après un changement de règle : mettre à jour à la fois le test, `alert_rules.yaml`, `.env.example` et `docs/streaming/jobs.md`.
- Rapports Surefire : `streaming/jobs/target/surefire-reports/`.

---

Liens : [README parent (streaming/jobs)](../../../../../../../README.md) · [sources](../../../../../../main/java/com/watchstore/streaming/jobs/README.md)
