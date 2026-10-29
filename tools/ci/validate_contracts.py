"""CI : tous les contrats doivent être valides avant tout build (contract-first)."""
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
