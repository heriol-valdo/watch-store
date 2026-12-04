/*
 * Appels à l'API de la boutique (service shop, relayé sous /api par Nginx). Les cookies de session suivent
 * (credentials: same-origin : cookie HttpOnly ws_session posé par shop, jamais lisible en JavaScript).
 * Types : Product (champs GraphQL du catalogue + available), Account, OrderSummary.
 * call() : préfixe /api, JSON ; 204 -> undefined ; erreur réseau -> ApiError(0, "NETWORK") ; réponse non 2xx ->
 *   ApiError(status, code, message) avec le message en français renvoyé par shop (affiché tel quel par les pages).
 * api : config, products, product, checkout, lookup, me, register, login, logout, myOrders
 *   (routes /api/... de services/shop-service/app/main.py).
 */

export type Attrs = Record<string, unknown> & { __typename: string };
export type Product = {
  productId: string; name: string; brand: string; collectionName: string | null; category: string; gender: string | null;
  description: string | null; tags: string[]; price: { cents: number }; currentPrice: { cents: number };
  images: { role: string; alt: string | null; url: string }[]; attributes: Attrs; available?: number;
};
export type Account = { email: string; first_name: string; last_name: string; created_at: string };
export type OrderSummary = { order_id: string; order_ref: string; status: string; total_cents: number; created_at: string };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`/api${path}`, { credentials: "same-origin", ...init, headers: { "Content-Type": "application/json", ...init.headers } });
  } catch {
    throw new ApiError(0, "NETWORK", "Connexion impossible. Vérifiez votre réseau et réessayez.");
  }
  if (r.status === 204) return undefined as T;
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(r.status, body.code ?? "ERROR", body.message ?? "Une erreur est survenue, réessayez dans un instant.");
  return body as T;
}

const post = <T>(path: string, data: unknown) => call<T>(path, { method: "POST", body: JSON.stringify(data) });

export const api = {
  config: () => call<{ stripe_publishable_key: string | null; payment_provider: "stripe" | "simulation" }>("/config"),
  products: (q: { category?: string; search?: string; sort?: string }) => {
    const p = new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][]);
    return call<{ items: Product[]; total: number }>(`/products?${p}`);
  },
  product: (id: string) => call<Product>(`/products/${encodeURIComponent(id)}`),
  checkout: (data: unknown) => post<{ order_id: string; order_ref: string; status: string; total_cents: number }>("/checkout", data),
  lookup: (email: string, ref: string) => call<any>(`/orders/lookup?${new URLSearchParams({ email, ref })}`),
  me: () => call<Account>("/account/me"),
  register: (d: { email: string; password: string; first_name: string; last_name: string }) => post<Account>("/account/register", d),
  login: (d: { email: string; password: string }) => post<Account>("/account/login", d),
  logout: () => post<void>("/account/logout", {}),
  myOrders: () => call<{ items: OrderSummary[] }>("/account/orders"),
};
