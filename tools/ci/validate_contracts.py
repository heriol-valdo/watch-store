"""CI : tous les contrats doivent être valides avant tout build (contract-first).

Lancé depuis la racine du dépôt par : le job CI contracts-and-secrets (.github/workflows/ci.yml), `make test`
et le hook pre-commit validate-contracts (.pre-commit-config.yaml, seulement si contracts/ change).
Entrées : contracts/openapi/*.yaml (validés par openapi-spec-validator, OpenAPI 3.1) et contracts/graphql/*.graphql
(schéma construit par graphql-core build_schema). Les schémas JSON (contracts/events, contracts/logs) ne sont pas vérifiés.
Sortie : une ligne « OK  <fichier> » ou « ERR <fichier> : <erreur> » par contrat ; code retour 1 si au moins une erreur.
Dépendances : pip install openapi-spec-validator graphql-core pyyaml.
"""
import glob
import sys

import yaml
from graphql import build_schema
from openapi_spec_validator import validate

ok = True
for f in sorted(glob.glob("contracts/openapi/*.yaml")):
    try:
        validate(yaml.safe_load(open(f, encoding="utf-8")))
        print(f"OK  {f}")
    except Exception as e:  # noqa: BLE001
        ok = False
        print(f"ERR {f} : {e}")
for f in glob.glob("contracts/graphql/*.graphql"):
    try:
        build_schema(open(f, encoding="utf-8").read())
        print(f"OK  {f}")
    except Exception as e:  # noqa: BLE001
        ok = False
        print(f"ERR {f} : {e}")
sys.exit(0 if ok else 1)
