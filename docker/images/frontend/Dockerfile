# Front SolidJS : construction avec Node, service par Nginx. Contexte = racine (types générés depuis contracts/).
ARG NODE_VERSION=22
ARG NGINX_VERSION=1.27-alpine
FROM node:${NODE_VERSION}-alpine AS build
WORKDIR /app/frontend
COPY contracts /app/contracts
COPY frontend/ ./
COPY docker/images/frontend/placeholder.html /placeholder.html
# Tant que le front n'existe pas encore, une page d'attente est servie : la pile démarre dès le jour 1.
RUN if [ -f package.json ]; then (npm ci || npm install) && npm run build; \
    else mkdir -p dist && cp /placeholder.html dist/index.html; fi

FROM nginx:${NGINX_VERSION}
COPY docker/images/frontend/nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/frontend/dist /usr/share/nginx/html
HEALTHCHECK --interval=10s --timeout=3s CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
