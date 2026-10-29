# infra/prometheus

Configuration (`prometheus.yml`) et règles d'enregistrement et d'alerte (`rules.yml`) : statut dégradé,
lag Kafka, chaîne de logs (`LogPipelineStalled`), jobs batch du lake (`BatchJobNotSucceeded`).

- Découverte automatique des conteneurs portant le label `prometheus.scrape=true` (job `watchstore`).
- Job dédié `pushgateway` avec `honor_labels: true` (métriques poussées par les jobs batch), exclu de la
  découverte automatique pour ne pas être collecté deux fois.
- **Pas d'Alertmanager** : aucune notification (mail, chat) n'est envoyée. Les alertes se consultent dans
  Prometheus, page `/alerts` (`http://localhost:${PROMETHEUS_PORT}/alerts`, profil `obs`), et dans Grafana
  (Alerting > Alert rules : règles de la source de données Prometheus), ou par la requête
  `ALERTS{alertstate="firing"}`.

**Responsable** : P2 (voir `docs/planning/`).
