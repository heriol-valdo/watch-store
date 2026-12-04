/*
 * Clients typés : les chemins, paramètres et réponses viennent des contrats OpenAPI (npm run gen:api).
 * Entrées : types `paths` de ./generated/ (scripts/gen-api.mjs, depuis contracts/openapi/<service>.v1.yaml).
 * Sorties : ordersApi, inventoryApi, dashboardApi, logsApi, authApi (openapi-fetch, base /v1), apiError() et gql().
 * Middleware bearer : ajoute `Authorization: Bearer <jeton>` obtenu par accessToken() (lib/auth.ts, renouvelé si besoin).
 * La gateway Traefik route chaque appel vers le bon service selon le préfixe du chemin (/v1/orders, /v1/dashboard...).
 * gql() : POST /v1/catalog/graphql (service catalog, PHP), même jeton ; lève une Error si la réponse contient `errors`.
 * apiError() : extrait le `message` du format d'erreur commun {code, message, trace_id}.
 */
import createClient, { type Middleware } from "openapi-fetch";
import { accessToken, logout, session } from "../lib/auth";
import type { paths as OrdersPaths } from "./generated/orders";
import type { paths as InventoryPaths } from "./generated/inventory";
import type { paths as DashboardPaths } from "./generated/dashboard";
import type { paths as LogsPaths } from "./generated/logs";
import type { paths as AuthPaths } from "./generated/auth";

const bearer: Middleware = {
  async onRequest({ request }) {
    const t = await accessToken();
    if (t) request.headers.set("Authorization", `Bearer ${t}`);
    return request;
  },
  onResponse({ response }) {
    // Un jeton refusé par la gateway (expiré/révoqué) doit quitter l'espace privé immédiatement.
    if (response.status === 401 && session()) logout();
    return response;
  },
};

function make<P extends {}>(base: string) {
  const c = createClient<P>({ baseUrl: base });
  c.use(bearer);
  return c;
}

// Tous les contrats partagent la base /v1 : la gateway route vers le bon service selon le préfixe du chemin.
export const ordersApi = make<OrdersPaths>("/v1");
export const inventoryApi = make<InventoryPaths>("/v1");
export const dashboardApi = make<DashboardPaths>("/v1");
export const logsApi = make<LogsPaths>("/v1");
export const authApi = make<AuthPaths>("/v1");

/** Message lisible d'une erreur d'API ({code, message}) pour l'afficher à l'écran. */
export const apiError = (e: unknown) =>
  (e && typeof e === "object" && "message" in e ? String((e as { message: unknown }).message) : null) ?? "Erreur inattendue";

/** GraphQL du catalogue (PHP) : même jeton que les API REST. */
export async function gql<T>(query: string, variables: Record<string, unknown> = {}): Promise<T> {
  const t = await accessToken();
  const r = await fetch("/v1/catalog/graphql", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(t ? { Authorization: `Bearer ${t}` } : {}) },
    body: JSON.stringify({ query, variables }),
  });
  if (r.status === 401 && session()) logout();
  const body = await r.json();
  if (body.errors?.length) throw new Error(body.errors.map((e: { message: string }) => e.message).join(" ; "));
  return body.data as T;
}
