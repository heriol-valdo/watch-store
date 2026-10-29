# Architecture Decision Records

Une fiche par décision, au format demandé par le sujet (contexte, options, décision, conséquences).
Pour ajouter une décision : copier une fiche, prendre le numéro suivant, statut « Proposée », relecture en pull request.

| ADR | Décision | Volet | Statut |
|---|---|---|---|
| [ADR-001](adr-001.md) | PostgreSQL pour les commandes, le stock, le paiement et l'authentification | Volet 1 | Acceptée |
| [ADR-002](adr-002.md) | MongoDB pour le catalogue de montres | Volet 1 | Acceptée |
| [ADR-003](adr-003.md) | Un serveur PostgreSQL, un schéma et un rôle par service | Volet 1 et 3 | Acceptée |
| [ADR-004](adr-004.md) | Partitionnement des commandes par mois | Volet 1 | Acceptée |
| [ADR-005](adr-005.md) | Delta Lake sur MinIO comme format de table | Volet 2 | Acceptée |
| [ADR-006](adr-006.md) | Catalogue de données déclaratif et versionné | Volet 2 | Acceptée |
| [ADR-007](adr-007.md) | Architecture Kappa pragmatique plutôt que Lambda | Volet 2 et 4 | Acceptée |
| [ADR-008](adr-008.md) | Apache Flink en Java pour le temps réel, Spark pour le lake | Volet 4 | Acceptée |
| [ADR-009](adr-009.md) | Garantie exactly-once de bout en bout | Volet 4 | Acceptée |
| [ADR-010](adr-010.md) | Architecture polyglotte : Python, PHP et Java, reliés par des contrats | Volet 3 | Acceptée |
| [ADR-011](adr-011.md) | Traefik comme API gateway | Volet 3 | Acceptée |
| [ADR-012](adr-012.md) | Saga orchestrée par le service Commandes et patterns de résilience | Volet 3 | Acceptée |
| [ADR-013](adr-013.md) | JWT signé, RBAC, et service Auth en Python | Transverse | Acceptée (révisée) |
| [ADR-014](adr-014.md) | Ordonnancement des traitements batch par cron | Volet 2 | Proposée |
| [ADR-015](adr-015.md) | Pile d'observabilité et définition du statut « dégradé » | Volet 3 et 4 | Acceptée |
| [ADR-016](adr-016.md) | Catalogue en PHP avec un serveur GraphQL construit depuis le contrat | Volet 1 et 3 | Acceptée |
| [ADR-017](adr-017.md) | SolidJS pour le front à cinq onglets | Volet 3 | Acceptée |
| [ADR-018](adr-018.md) | Debezium pour publier les événements (outbox et change stream) | Volet 2 et 4 | Acceptée |
| [ADR-019](adr-019.md) | Un monorepo pour des microservices indépendants | Transverse | Acceptée |
| [ADR-020](adr-020.md) | Service Logs : collecte unique, stockage Loki, recherche sûre et audit chaîné | Volet 3 (transverse) | Acceptée |
