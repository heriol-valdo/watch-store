import { defineConfig } from "vite";
import solid from "vite-plugin-solid";

export default defineConfig({
  plugins: [solid()],
  // En développement, /api passe par le conteneur storefront (même chemin qu'en production)
  server: { port: 5174, proxy: { "/api": "http://localhost:8090" } },
  build: { target: "es2022" },
});
