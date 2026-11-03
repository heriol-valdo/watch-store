# Boutique SolidJS : construction avec Node, service par Nginx (qui relaie /api vers le service shop).
ARG NODE_VERSION=22
ARG NGINX_VERSION=1.27-alpine
FROM node:${NODE_VERSION}-alpine AS build
WORKDIR /app/storefront
COPY storefront/package.json storefront/package-lock.json* ./
RUN npm ci || npm install
COPY storefront/ ./
RUN npm run build

FROM nginx:${NGINX_VERSION}
COPY docker/images/storefront/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/storefront/dist /usr/share/nginx/html
HEALTHCHECK --interval=10s --timeout=3s CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
