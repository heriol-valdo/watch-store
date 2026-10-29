import { defineConfig } from "vite";
import solid from "vite-plugin-solid";

export default defineConfig({
  plugins: [solid()],
  // En développement, les appels /v1 passent par la gateway Traefik (même chemin qu'en production)
  server: { port: 5173, proxy: { "/v1": "http://localhost:8080" } },
  build: { target: "es2022" },
});
