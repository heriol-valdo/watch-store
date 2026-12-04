/*
 * Logistique : suivi opérationnel des commandes + taux de remplissage des entrepôts.
 * Les entrepôts affichent la capacité de stockage ; le service Orders porte les étapes de préparation et d'expédition.
 */
import { createResource, createSignal, For, onCleanup, onMount, Show } from "solid-js";
import { A } from "@solidjs/router";
import { apiError, dashboardApi, ordersApi } from "../api/client";
import { Empty, pending, SkeletonCards, Hint } from "../components/Loader";
import { hasRole } from "../lib/auth";
import { ago, euros, ORDER_STATUS, pct } from "../lib/format";

type Fill = { warehouse_id: string; units: number; capacity: number; fill_pct: number; status: string; window_start: string };
type Order = { order_id: string; order_ref: string; customer_name: string; status: string; total_cents: number; created_at: string };

const STAGES = [
  { status: "paid", title: "À préparer", detail: "Paiement confirmé · démarrer la préparation", next: "preparing", action: "Démarrer la préparation" },
  { status: "preparing", title: "En préparation", detail: "Commande en cours de préparation · marquer expédiée au départ du colis", next: "shipped", action: "Marquer expédiée" },
  { status: "shipped", title: "Expédiées", detail: "Colis remis au transporteur · confirmer la livraison à réception", next: "delivered", action: "Marquer livrée" },
] as const;

const orderList = async (status: string) =>
  ((await ordersApi.GET("/orders", { params: { query: { status: status as never, limit: 100 } as never } })).data?.items ?? []) as unknown as Order[];

/** Vue des étapes de traitement des commandes, avec les entrepôts et leur capacité en complément. */
export default function Logistics() {
  const [fill, { refetch: refetchFill }] = createResource(async () => (await dashboardApi.GET("/logistics/warehouses/fill-rate")).data as unknown as Fill[]);
  const [paid, { refetch: refetchPaid }] = createResource(() => orderList("paid"));
  const [preparing, { refetch: refetchPreparing }] = createResource(() => orderList("preparing"));
  const [shipped, { refetch: refetchShipped }] = createResource(() => orderList("shipped"));
  const [message, setMessage] = createSignal<{ ok: boolean; text: string } | null>(null);
  const canChange = hasRole("admin", "logistics");
  const stages = [paid, preparing, shipped];

  async function advance(order: Order, to: string) {
    const result = await ordersApi.PATCH("/orders/{order_id}/status", {
      params: { path: { order_id: order.order_id } }, body: { to_status: to as never },
    });
    if (result.error) setMessage({ ok: false, text: `${order.order_ref} : ${apiError(result.error)}` });
    else setMessage({ ok: true, text: `${order.order_ref} : ${ORDER_STATUS[to] ?? to}` });
    refetchPaid(); refetchPreparing(); refetchShipped();
    setTimeout(() => setMessage(null), 5000);
  }

  onMount(() => {
    const timer = setInterval(() => { refetchFill(); refetchPaid(); refetchPreparing(); refetchShipped(); }, 10_000);
    onCleanup(() => clearInterval(timer));
  });

  return (
    <section>
      <header class="pagehead">
        <div>
          <h2>Logistique <Hint text="Suivez les commandes de la préparation à la livraison. Les cartes des entrepôts indiquent leur capacité de stockage." below /></h2>
          <p>Une commande payée apparaît dans « À préparer ». Faites-la avancer ici ; les entrepôts affichent le stock disponible et leur taux de remplissage.</p>
        </div>
        <A class="label" href="/commandes">Toutes les commandes →</A>
      </header>

      <div class="fulfillment-intro" aria-label="Étapes d'une commande">
        <For each={STAGES}>{(stage, index) => <>
          <div class="fulfillment-step"><span>{index() + 1}</span><b>{stage.title}</b></div>
          <Show when={index() < STAGES.length - 1}><span class="fulfillment-arrow" aria-hidden="true">→</span></Show>
        </>}</For>
        <span class="fulfillment-arrow" aria-hidden="true">→</span>
        <div class="fulfillment-step"><span>4</span><b>Livrées</b></div>
      </div>

      <Show when={message()}>{(m) => <p class={m().ok ? "notice" : "error"} role="status">{m().text}</p>}</Show>

      <div class="fulfillment-grid" aria-busy={stages.some((r) => r.loading)}>
        <For each={STAGES}>{(stage, index) => {
          const resource = stages[index()]!;
          return <article class="card fulfillment-card">
            <header><div><h3>{stage.title}</h3><p>{stage.detail}</p></div><span class="fulfillment-count">{resource()?.length ?? 0}</span></header>
            <Show when={!pending(resource)} fallback={<p class="empty">Chargement des commandes…</p>}>
              <Show when={(resource()?.length ?? 0) > 0} fallback={<p class="empty">Aucune commande à cette étape.</p>}>
                <ul class="fulfillment-orders"><For each={resource()}>{(order) =>
                  <li>
                    <div class="fulfillment-order-main">
                      <b class="mono">{order.order_ref}</b>
                      <span>{order.customer_name}</span>
                      <small>{ago(order.created_at)} · {euros(order.total_cents)}</small>
                    </div>
                    <Show when={canChange}>
                      <button class="btn primary fulfillment-action" type="button" onClick={() => advance(order, stage.next)}>{stage.action}</button>
                    </Show>
                  </li>
                }</For></ul>
              </Show>
            </Show>
          </article>;
        }}</For>
      </div>

      <div class="warehouse-section">
        <header class="pagehead"><div><h3>Capacité des entrepôts <Hint text="Ces jauges mesurent le remplissage du stock par entrepôt. Elles ne représentent pas les commandes en préparation." below /></h3>
          <p>Les commandes en cours sont suivies dans les colonnes ci-dessus ; cette section indique le niveau de stock.</p></div></header>
        <div class="warehouses" aria-busy={fill.loading}>
          <Show when={pending(fill)}><SkeletonCards count={4} /></Show>
          <For each={fill() ?? []} fallback={<Show when={!pending(fill)}><Empty loading={false}>Pas encore de mesure de remplissage (Spark calcule les entrepôts à la minute).</Empty></Show>}>{(w) =>
          <div class={`card wh ${w.status}`}>
            <h3 title={`Entrepôt ${w.warehouse_id}`}>{w.warehouse_id}</h3>
            <div class="gauge"><div style={{ width: `${Math.min(100, w.fill_pct)}%` }} /></div>
            <p><b>{pct(w.fill_pct)}</b> · {w.units} / {w.capacity} unités</p>
            <p>{w.status === "saturation_proche" ? "Saturation proche" : "Normal"}</p>
          </div>}</For>
        </div>
      </div>
    </section>
  );
}
