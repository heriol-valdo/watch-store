# Swagger UI avec, en plus des contrats un par un, une documentation unique « Toutes les API ».
# Contexte de build = racine du dépôt. La fusion est refaite à chaque `make up` (build) si un contrat change.
ARG SWAGGER_UI_VERSION=v5.17.14
ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim AS merge
RUN pip install --no-cache-dir pyyaml==6.0.2
COPY contracts /contracts
COPY infra/swagger/merge_contracts.py /merge_contracts.py
RUN python /merge_contracts.py /contracts /out/watchstore.v1.json

FROM swaggerapi/swagger-ui:${SWAGGER_UI_VERSION}
COPY --from=merge /out/watchstore.v1.json /usr/share/nginx/html/all/watchstore.v1.json
