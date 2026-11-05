# tools/ci/ : validation des contrats

## 1. Présentation et rôle

Ce dossier contient `validate_contracts.py`, le garde-fou du principe **contract-first** : avant tout build ou test,
chaque contrat de `contracts/` doit être syntaxiquement et sémantiquement valide. Un contrat cassé arrête la CI (job
`contracts-and-secrets`), dont dépendent les jobs `python`, `php` et `front`.

Le même script est lancé à trois endroits : la CI GitHub Actions, `make test` et le hook pre-commit
`validate-contracts`.

## 2. Positionnement dans l'architecture

```mermaid
flowchart LR
  GH["GitHub Actions<br/>job contracts-and-secrets"] --> V["validate_contracts.py"]
  MK["make test"] --> V
  PC["pre-commit<br/>hook validate-contracts"] --> V
  V -->|"lecture"| OA["contracts/openapi/*.yaml"]
  V -->|"lecture"| GQ["contracts/graphql/*.graphql"]
  V -->|"code retour 0 ou 1"| GH
  GH -->|"needs"| J["jobs python, php, front"]
```

| Sens | Avec | Mode |
|---|---|---|
| Entrant | `.github/workflows/ci.yml`, `Makefile` (`test`), `.pre-commit-config.yaml` | exécution depuis la racine du dépôt |
| Sortant | fichiers `contracts/openapi/*.yaml`, `contracts/graphql/*.graphql` | lecture seule (chemins relatifs : lancer depuis la racine) |

## 3. Structure détaillée

```
tools/ci/
├── README.md
└── validate_contracts.py
```

| Fichier | Rôle |
|---|---|
| `validate_contracts.py` | Script autonome (aucune fonction exportée). **Point d'entrée** : `python tools/ci/validate_contracts.py`. |

## 4. Fonctionnement technique et fonctionnel

| Contrats | Bibliothèque | Contrôle |
|---|---|---|
| `contracts/openapi/*.yaml` (triés) | `pyyaml` + `openapi-spec-validator` (`validate`) | Document OpenAPI 3.1 conforme : structure, `$ref` résolus, schémas valides |
| `contracts/graphql/*.graphql` | `graphql-core` (`build_schema`) | SDL analysable et cohérent (types définis, directive `@auth` déclarée...) |

- Chaque erreur est attrapée (`except Exception`) : le script continue pour lister **toutes** les erreurs, puis sort
  avec le code 1 s'il y en a eu au moins une.
- Non couverts : les schémas JSON `contracts/events/event_envelope.schema.json`, `contracts/logs/log_record.schema.json`
  et `contracts/catalog/attribute_templates.json` (seul le hook pre-commit `check-json` en vérifie la syntaxe).
- La compatibilité ascendante du GraphQL n'est pas vérifiée ici mais par une autre étape du même job CI
  (`@graphql-inspector/cli diff` contre la branche cible, sur les pull requests).
- La conformité du code aux contrats est vérifiée ailleurs : modèles Pydantic régénérés et comparés (job `python`),
  types TypeScript générés puis `tsc` (job `front`).

## 5. Flux de données et interactions

```
contracts/openapi/auth.v1.yaml ──yaml.safe_load──► validate() ──► "OK  contracts/openapi/auth.v1.yaml"
...
contracts/graphql/catalog.v1.graphql ──read──► build_schema() ──► "OK  contracts/graphql/catalog.v1.graphql"
                                                     erreur ──► "ERR <fichier> : <message>"  →  exit 1
```

Aucune écriture, aucun accès réseau.

## 6. Démarrage et exécution

Prérequis : Python 3 et `pip install openapi-spec-validator graphql-core pyyaml` (dépendances installées par la CI et
par pre-commit dans son environnement isolé). Aucune variable d'environnement.

| Variable | Rôle | Défaut |
|---|---|---|
| (aucune) | Le script ne lit que des fichiers, chemins relatifs à la racine | — |

```bash
python tools/ci/validate_contracts.py     # depuis la racine du dépôt
make test                                 # tests Python puis ce script
pre-commit run validate-contracts --all-files
```

## 7. Exemples pratiques

Sortie normale :

```
OK  contracts/openapi/auth.v1.yaml
OK  contracts/openapi/dashboard.v1.yaml
OK  contracts/openapi/inventory.v1.yaml
OK  contracts/openapi/logs.v1.yaml
OK  contracts/openapi/orders.v1.yaml
OK  contracts/openapi/payments.v1.yaml
OK  contracts/graphql/catalog.v1.graphql
```

Contrat cassé (ex. type GraphQL inconnu) :

```
ERR contracts/graphql/catalog.v1.graphql : Unknown type 'Prodcut'.
$ echo $?
1
```

## 8. Guide de navigation et de maintenance

- **Nouveau type de contrat** (ex. valider les schémas JSON) : ajouter une boucle `glob` sur le même modèle, avec
  `jsonschema` par exemple, et l'ajouter aux `pip install` de `.github/workflows/ci.yml` et aux
  `additional_dependencies` de `.pre-commit-config.yaml`.
- **Nouveau contrat OpenAPI** : rien à faire ici, le motif `contracts/openapi/*.yaml` le prend automatiquement.
- Piège : lancé depuis un autre dossier, le script ne trouve aucun fichier et répond « succès » sans rien vérifier.
- Le nom du job CI qui l'exécute : `contracts-and-secrets` (voir [.github/workflows/README.md](../../.github/workflows/README.md)).

---
Liens : [README parent](../README.md) · [contracts/](../../contracts/README.md)
