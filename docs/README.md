# Documentation versionnée

| Dossier | Contenu |
|---|---|
| `adr/` | 20 Architecture Decision Records |
| `diagrams/` | sources Graphviz (.dot) et images : architecture, monorepo, PostgreSQL, Saga, lake |
| `security/rbac_matrix.md` | matrice des droits et scopes des comptes techniques |
| `lake/zones.md` | zones du lakehouse et règles de passage |
| `streaming/jobs.md` | jobs Flink, fenêtres, garanties |
| `logging.md` | chaîne des logs : format, collecte, stockage, recherche, audit |

Régénérer une image : `dot -Tpng -Gdpi=200 docs/diagrams/architecture.dot -o docs/diagrams/architecture.png`.
