/*
 * Compteurs « À traiter » partagés par la barre latérale (pastilles) et la Vue d'ensemble.
 * Un seul jeu de requêtes, rafraîchi toutes les 20 s, chacune seulement pour les rôles qui y ont droit :
 * GET /v1/dashboard/alerts et /v1/inventory/low-stock (tous) ; /v1/logistics/warehouses/fill-rate et
 * GET /v1/orders (status payment_failed ou pending, depuis minuit, limit 100) pour admin, analyst, logistics ;
 * GET /v1/platform/health pour admin.
 * Sortie : counts = { critical, warning (alertes de la dernière heure), lowStock, outOfStock, saturated
 * (statut saturation_proche), degraded (santé différente de ok), failedPayments, pendingOrders } et refetch.
 * Singleton créé à la première utilisation après connexion ; resetTodo() à la déconnexion.
 */
import { createResource, createRoot, onCleanup } from "solid-js";
import { dashboardApi, inventoryApi, ordersApi } from "../api/client";
import { hasRole } from "./auth";

const midnight = () => { const d = new Date(); d.setHours(0, 0, 0, 0); return d.toISOString(); };

async function ordersToday(status: string) {
  const r = await ordersApi.GET("/orders", { params: { query: { status: status as never, from: midnight(), limit: 100 } as never } });
  return r.data?.items?.length ?? 0;
}

function create() {
  const ops = hasRole("admin", "analyst", "logistics");
  const [counts, { refetch }] = createResource(async () => {
    const [alerts, low, fill, health, failed, pending] = await Promise.all([
      dashboardApi.GET("/dashboard/alerts").then((r) => (r.data ?? []) as unknown as { severity: string; detected_at: string }[]),
      inventoryApi.GET("/inventory/low-stock").then((r) => r.data ?? []),
      ops ? dashboardApi.GET("/logistics/warehouses/fill-rate").then((r) => (r.data ?? []) as unknown as { status: string }[]) : [],
      hasRole("admin") ? dashboardApi.GET("/platform/health").then((r) => (r.data ?? []) as unknown as { status: string }[]) : [],
      ops ? ordersToday("payment_failed") : 0,
      ops ? ordersToday("pending") : 0,
    ]);
    const hourAgo = Date.now() - 3_600_000;
    const recent = alerts.filter((a) => new Date(a.detected_at).getTime() >= hourAgo);
    return {
      critical: recent.filter((a) => a.severity === "critical").length,
      warning: recent.filter((a) => a.severity === "warning").length,
      lowStock: low.length,
      outOfStock: low.filter((s) => (s.available ?? 0) === 0).length,
      saturated: fill.filter((w) => w.status === "saturation_proche").length,
      degraded: health.filter((h) => h.status !== "ok").length,
      failedPayments: failed,
      pendingOrders: pending,
    };
  });
  const t = setInterval(refetch, 20_000);
  onCleanup(() => clearInterval(t));
  return { counts, refetch };
}

let shared: ReturnType<typeof create> | null = null;
let dispose: (() => void) | null = null;

/** Créé à la première utilisation après connexion ; resetTodo() à la déconnexion. */
export function todo() {
  if (!shared) shared = createRoot((d) => { dispose = d; return create(); });
  return shared;
}
export function resetTodo() { dispose?.(); shared = null; dispose = null; }
