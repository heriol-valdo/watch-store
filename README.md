# WatchStore

Plateforme data de bout en bout pour un horloger en ligne : projet final du Bloc 1 du
Mastère Spécialisé Data & Generative AI Engineering (sujet « Market »).

Microservices dans un **monorepo** : chaque service a son dossier, son Dockerfile, ses tests et ses données.
Seuls les **contrats** (`contracts/`) sont partagés entre les langages.

| Brique | Langage | Dossier |
|---|---|---|
| Commandes, Stock, Paiement, Dashboard, Auth, Logs | Python (FastAPI) | `services/*` |
| Catalogue (GraphQL) | PHP (Symfony) | `services/catalog` |
| Temps réel | Java (Flink) | `streaming/` |
| Lakehouse | Python (PySpark, Delta) | `lake/` |
| Front (5 onglets) | TypeScript (SolidJS) | `frontend/` |

## Structure

```
watchstore/
├── contracts/     openapi/ · graphql/ · events/ · logs/     SOURCE DE VÉRITÉ, écrite avant le code
├── services/      orders/ inventory/ payments/ dashboard/ auth/ logs/   (Python)
│                  catalog/                                             (PHP)
├── libs/          python/ · php/          une bibliothèque commune par langage, rien de métier
├── streaming/     common/ · jobs/         Java, Maven multi-modules
├── lake/          jobs/ · conf/ · tests/  PySpark
├── frontend/      src/                    SolidJS
├── infra/         postgres/ mongo/ kafka/ kafka-connect/ traefik/ prometheus/ grafana/
│                  otel/ fluent-bit/ loki/ minio/ cron/
├── tools/         traffic-generator/ · chaos/ · backup/
├── tests/e2e/     parcours complets
├── docs/          adr/ · diagrams/ · security/ · planning/
└── .github/       CODEOWNERS · modèles de PR et d'issue · workflows/ (CI)
```

Chaque dossier contient un README qui dit ce qu'on y met et quel rôle en est responsable.

## Initialiser le dépôt

```bash
cd watchstore
git init -b main
git add .
git commit -m "chore: structure initiale du monorepo"
git remote add origin <url-du-depot>
git push -u origin main
git checkout -b develop && git push -u origin develop
```

Puis, sur la plateforme git : protéger `main` et `develop` (pull request obligatoire, une relecture,
CI verte), et remplacer les rôles de `.github/CODEOWNERS` par les identifiants des membres.

## Règles du monorepo

1. Un service n'importe jamais le code d'un autre service : il appelle son API ou lit ses événements.
2. Les contrats d'abord : on modifie `contracts/`, puis le code.
3. Une bibliothèque commune par langage, uniquement pour le transverse.
4. Mêmes conventions partout : `/healthz`, `/metrics`, port interne 8000, logs JSON au format
   `contracts/logs/` sur la sortie standard, erreurs `{code, message, trace_id}`.
5. Chaque service a ses données privées (son schéma PostgreSQL et son rôle).
6. Aucun secret dans le dépôt : `.env` et `secrets/` sont ignorés.

Voir [CONTRIBUTING.md](CONTRIBUTING.md) et le planning dans `docs/planning/`.
