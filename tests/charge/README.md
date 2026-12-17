# tests/charge : test de charge, intégrité et quotas

## 1. Présentation et rôle

Ce dossier documente le **test de charge** de la plateforme et conserve ses derniers résultats. Le test mesure :

- la performance de l'API : latences p50, p95 et p99, débit ;
- l'**intégrité de la base sous charge** ;
- l'application des **quotas** ;
- les **plans d'exécution** des requêtes clés.

Le script est `tools/traffic-generator/load_test.py`. Il tourne dans l'image du générateur de trafic (httpx, asyncpg), sans nouvelle dépendance.

```bash
make up-stream          # socle + Kafka + Spark Streaming (ou make up-all)
make load-test          # paliers de 20 s à 5, 10 et 20 clients simultanés
make load-test DURATION=30 LEVELS=5,10,20,40
```

Tout passe par Traefik avec le compte technique `svc-web`, comme un vrai client :

- les lectures sur le catalogue GraphQL, servi par MongoDB ;
- les écritures sur `POST /v1/orders`, ce qui déroule la Saga complète.

Les contrôles d'intégrité lisent la base avec le rôle en lecture seule `backup_ro`.

Les commandes du test utilisent la **carte de test 0000**. La Saga s'exécute alors entièrement :

1. réservation du stock ;
2. paiement refusé ;
3. compensation (le stock est rendu) ;
4. événements dans l'outbox.

Le test se rejoue donc sans vider le stock de la démonstration. Ses commandes restent visibles dans la console au statut `payment_failed`, avec une clé d'idempotence `load-<run>-…`.

## 2. Résultats (17/12/2026)

**Environnement.**

- **Machine :** Docker Desktop sur un poste portable, machine virtuelle de 9,7 Go de RAM et 8 processeurs virtuels, une instance de chaque service, profil `stream`.
- **Paliers :** 30 s chacun.
- **Quota Traefik :** 50 requêtes par seconde en moyenne, pointe 100 (`gateway/traefik/dynamic.yml`).

### 2.1 Lectures : catalogue GraphQL (PHP + MongoDB)

| Clients simultanés | Réponses | Débit (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Erreurs 5xx |
|---|---|---|---|---|---|---|
| 5 | 855 | 28,5 | 154 | 310 | 407 | 0 % |
| 10 | 1 088 | 36,3 | 263 | 459 | 572 | 0 % |
| 20 | 1 134 | 37,8 | 497 | 799 | 1 055 | 0 % |

### 2.2 Écritures : `POST /v1/orders`, Saga complète avec compensation

| Clients simultanés | Réponses | Débit (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Erreurs 5xx |
|---|---|---|---|---|---|---|
| 5 | 312 | 10,4 | 454 | 751 | 888 | 0 % |
| 10 | 320 | 10,7 | 926 | 1 448 | 1 674 | 0 % |
| 20 | 319 | 10,6 | 1 879 | 2 774 | 3 241 | 0 % |

### 2.3 Intégrité de la base après la charge

| Contrôle | Attendu | Mesuré |
|---|---|---|
| Sagas terminées (402) retrouvées en base au statut `payment_failed` | 951 | 951 |
| Clé d'idempotence sans commande (orpheline) | 0 | 0 |
| Commandes sans ligne | 0 | 0 |
| 10 envois simultanés de la même `Idempotency-Key` | 1 commande | 1 (un 402, neuf 409 `IDEMPOTENCY_IN_PROGRESS`) |
| Stocks négatifs, ou réservé supérieur au stock | 0 | 0 |
| Lignes de stock modifiées après compensation (tout rendu) | 0 | 0 sur 74 |

### 2.4 Quotas

Une rafale de 1 000 requêtes sans jeton est envoyée par 4 clients en 7,6 s, soit 132 requêtes par seconde demandées :

- **844 réponses 429 :** Traefik les refuse avant d'atteindre les services ;
- **156 réponses 401 :** requêtes admises, puis refusées faute de jeton.

Un client authentifié qui reçoit un 429 lit `Retry-After` et rejoue. C'est ce que font le générateur de trafic et ce test.

### 2.5 Plans d'exécution (`EXPLAIN (ANALYZE, BUFFERS)`, après la charge)

| Requête | Index utilisé | Partitions lues | Durée (ms) |
|---|---|---|---|
| Commandes d'un client (onglet Commandes) | `(customer_id, created_at DESC)` | 18 / 18, un parcours d'index par partition | 1,2 |
| Commandes par statut (console) | `(status, created_at DESC)` | 18 / 18, un parcours d'index par partition | 1,1 |
| Commandes du mois | aucun (agrégat) | **5 / 18** (élagage des partitions par `created_at`) | 7,2 |
| Paiements d'une commande | `idx_pay_order` | sans objet | 0,2 |
| Dernières alertes temps réel | `idx_alerts_recent` | sans objet | 0,2 |

## 3. Lecture des résultats

- **Aucune erreur 5xx et aucune incohérence**, même au palier le plus haut. Sous concurrence :
  - les contraintes `CHECK` (`reserved <= on_hand`), le verrou optimiste du stock et la clé d'idempotence tiennent ;
  - la compensation de la Saga rend exactement le stock réservé.
- **Capacité mesurée sur ce poste :**
  - environ 37 lectures par seconde sur le catalogue ;
  - environ 10,5 commandes par seconde, soit à peu près 630 par minute. Chaque commande enchaîne 4 appels : catalogue, réservation, paiement, mise à jour.
- **Au-delà de cette capacité, le débit plafonne et la latence monte en proportion du nombre de clients** (loi de Little : 20 clients divisés par 37,8 req/s donnent environ 530 ms, le p50 mesuré est de 497 ms). Le système ralentit sans erreur ; il ne s'effondre pas.
- **La cible de latence des API de lecture (p95 < 500 ms) est tenue jusqu'à 10 clients simultanés sur le catalogue.** Au-delà, il faut ajouter des répliques. Les services sont sans état (sessions dans le JWT, état partagé dans Redis), ce qui permet le passage à l'échelle horizontal derrière Traefik.
- **Le quota (50 req/s) est au-dessus de la capacité d'une instance du catalogue.** Il protège donc les services d'un client trop gourmand sans brider l'usage normal. La valeur est conservée.
- **Les index composites servent bien les écrans :**
  - lecture des 20 premières lignes déjà triées, sans tri en mémoire (nœud `Limit` sur un parcours d'index) ;
  - le partitionnement mensuel limite la requête du mois à 5 partitions sur 18 (le mois courant, les mois futurs pré-créés et la partition par défaut).

## 4. Exactly-once après une panne (17/12/2026)

`make chaos-spark` (kill -9 du driver) pendant `make demo`, puis `make check-counts` au repos :
3 109 `payment_captured` dans Kafka et 3 109 commandes comptées par Spark, soit un **écart de 0**. Pendant le trafic,
l'écart est de quelques unités : ce sont les derniers paiements, pas encore traités par un micro-lot.
