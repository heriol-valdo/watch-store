/*
 * Configuration Vite de la boutique : serveur de développement et build de production (npm run build -> dist/).
 * Plugin vite-plugin-solid : compile le JSX SolidJS (jsxImportSource solid-js dans tsconfig.json) ; cible ES2022.
 * Dev : `npm run dev` sur http://localhost:5174 ; le proxy envoie /api vers http://localhost:8090, c'est-à-dire le
 * conteneur storefront (STOREFRONT_PORT par défaut), dont le Nginx relaie à son tour /api vers le service shop.
 * Il faut donc que la pile tourne (make up). Port 8090 écrit en dur : à adapter si STOREFRONT_PORT change.
 * En production, ce fichier ne sert qu'au build de docker/images/storefront/Dockerfile.
 */
import { defineConfig } from "vite";
import solid from "vite-plugin-solid";

export default defineConfig({
  plugins: [solid()],
  // En développement, /api passe par le conteneur storefront (même chemin qu'en production)
  server: { port: 5174, proxy: { "/api": "http://localhost:8090" } },
  build: { target: "es2022" },
});
