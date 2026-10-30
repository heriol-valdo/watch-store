// Clients typés : les chemins, paramètres et réponses viennent des contrats OpenAPI (npm run gen:api).
import createClient, { type Middleware } from "openapi-fetch";
import { accessToken } from "../lib/auth";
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
  const body = await r.json();
  if (body.errors?.length) throw new Error(body.errors.map((e: { message: string }) => e.message).join(" ; "));
  return body.data as T;
}
