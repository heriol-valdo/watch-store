import { createResource, For, onCleanup, onMount } from "solid-js";
import { dashboardApi } from "../api/client";
import { pct } from "../lib/format";

type Fill = { warehouse_id: string; units: number; capacity: number; fill_pct: number; status: string; window_start: string };

/** Onglet 4 : taux de remplissage calculé par Flink (temps réel) et consolidé dans le lake (consumption). */
export default function Logistics() {
  const [fill, { refetch }] = createResource(async () => (await dashboardApi.GET("/logistics/warehouses/fill-rate")).data as unknown as Fill[]);
  onMount(() => { const t = setInterval(refetch, 10_000); onCleanup(() => clearInterval(t)); });
  return (
    <section>
      <h2>Logistique</h2>
      <div class="warehouses"><For each={fill() ?? []}>{(w) =>
        <div class={`card wh ${w.status}`}>
          <h3>{w.warehouse_id}</h3>
          <div class="gauge"><div style={{ width: `${Math.min(100, w.fill_pct)}%` }} /></div>
          <p><b>{pct(w.fill_pct)}</b> · {w.units} / {w.capacity} unités</p>
          <p>{w.status === "saturation_proche" ? "Saturation proche" : "Normal"}</p>
        </div>}</For></div>
    </section>
  );
}
