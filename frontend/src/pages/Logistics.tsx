/*
 * Onglet « Logistique » (route /logistique ; admin, analyst, logistics) : remplissage des entrepôts.
 * Lecture : GET /v1/logistics/warehouses/fill-rate (service Dashboard) = dernière fenêtre par entrepôt de la table
 * warehouse_fill du schéma analytics, écrite par le job Flink warehouse-fill ; rafraîchie toutes les 10 s.
 * Affiche par entrepôt : jauge fill_pct, unités / capacité, statut « saturation_proche » ou normal.
 * Premier chargement : cartes fantômes (SkeletonCards) ; aucune mesure : message vide (Empty).
 */
import { createResource, For, onCleanup, onMount, Show } from "solid-js";
import { dashboardApi } from "../api/client";
import { Empty, pending, SkeletonCards, Hint } from "../components/Loader";
import { pct } from "../lib/format";

type Fill = { warehouse_id: string; units: number; capacity: number; fill_pct: number; status: string; window_start: string };

/** Onglet 4 : taux de remplissage calculé par Flink (temps réel) et consolidé dans le lake (consumption). */
export default function Logistics() {
  const [fill, { refetch }] = createResource(async () => (await dashboardApi.GET("/logistics/warehouses/fill-rate")).data as unknown as Fill[]);
  onMount(() => { const t = setInterval(refetch, 10_000); onCleanup(() => clearInterval(t)); });
  return (
    <section>
      <h2>Logistique <Hint text="Taux de remplissage de chaque entrepôt, calculé par Flink à la minute. Au-delà de 90 % : saturation proche." below /></h2>
      <div class="warehouses" aria-busy={fill.loading}>
        <Show when={pending(fill)}><SkeletonCards count={4} /></Show>
        <For each={fill() ?? []} fallback={<Show when={!pending(fill)}><Empty loading={false}>Pas encore de mesure de remplissage (Flink calcule les entrepôts à la minute).</Empty></Show>}>{(w) =>
        <div class={`card wh ${w.status}`}>
          <h3 title={`Entrepôt ${w.warehouse_id}`}>{w.warehouse_id}</h3>
          <div class="gauge"><div style={{ width: `${Math.min(100, w.fill_pct)}%` }} /></div>
          <p><b>{pct(w.fill_pct)}</b> · {w.units} / {w.capacity} unités</p>
          <p>{w.status === "saturation_proche" ? "Saturation proche" : "Normal"}</p>
        </div>}</For></div>
    </section>
  );
}
