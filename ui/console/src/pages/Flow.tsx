/*
 * Onglet « Flux & orchestration » (route /flux, rôle admin) : la chaîne de données en direct, de l'API jusqu'au lake.
 * Lecture : GET /v1/platform/pipeline (service Dashboard : Prometheus, Kafka Connect, Flink), rafraîchie toutes les 5 s.
 * Cinq étapes : API (req/s, taux d'erreur), capture Debezium (connecteurs), Kafka (débit par topic, DLQ non vides),
 * traitement (jobs Flink et checkpoints, lake-ingest Spark), lecture (analytics, dashboard, lake Delta).
 * Tableaux : retard des groupes de consommateurs (vert jusqu'à 100, orange jusqu'à 1000, rouge au-delà),
 * jobs du lake planifiés par Ofelia (dernier succès, lignes), santé de chaque service.
 * `unavailable` liste les sources injoignables (profils obs ou stream arrêtés) : les blocs concernés restent vides.
 * API_SERVICES et FLINK_READS sont des légendes écrites à la main (8 services dont shop, l'API de la boutique ;
 * les 7 jobs de streaming/jobs, nommés sans le préfixe watchstore-).
 */
import { createResource, For, onCleanup, onMount, Show } from "solid-js";
import { dashboardApi } from "../api/client";
import { ago, int } from "../lib/format";
import { DataTable, Person, Pill } from "../components/DataTable";
import { Empty, pending, Hint } from "../components/Loader";

type Pipeline = {
  services: { service: string; language: string | null; up: boolean; rps: number; error_ratio: number }[];
  topics: { topic: string; messages: number; per_second: number }[];
  consumers: { group: string; topic: string; lag: number }[];
  connectors: { name: string; state: string; tasks: string[]; type?: string }[];
  flink: { name: string; state: string; started: number; checkpoints: number; checkpoint_failures: number; last_checkpoint: number | null }[];
  lake: { job: string; schedule: string; script: string | null; last_success: number | null; rows: Record<string, number> }[];
  unavailable: string[];
};

const API_SERVICES = ["auth", "catalog", "orders", "inventory", "payments", "dashboard", "logs", "shop"];
// Qui lit quoi, pour légender chaque job (streaming/jobs, data/lakehouse/jobs)
const FLINK_READS: Record<string, string> = { "kpi-realtime": "payments", "low-stock-alert": "inventory", "payment-failure-spike": "payments",
  "abandoned-cart": "clickstream", "warehouse-fill": "inventory", "order-peak": "payments", "fraud-detection": "payments" };
const short = (topic: string) => topic.replace(/^watchstore\./, "").replace(/\.v1$/, "").replace(/\.v1\.dlq$/, " (DLQ)");

/** Onglet admin « Flux » : la chaîne complète en direct, de l'API jusqu'au lake. Rafraîchie toutes les 5 s. */
export default function Flow() {
  const [p, { refetch }] = createResource(async () => (await dashboardApi.GET("/platform/pipeline")).data as unknown as Pipeline);
  onMount(() => { const t = setInterval(refetch, 5_000); onCleanup(() => clearInterval(t)); });

  const api = () => (p()?.services ?? []).filter((s) => API_SERVICES.includes(s.service));
  const infra = () => (p()?.services ?? []).filter((s) => !API_SERVICES.includes(s.service));
  const topics = () => (p()?.topics ?? []).filter((t) => t.topic.startsWith("watchstore.") && !t.topic.endsWith(".dlq"));
  const dlq = () => (p()?.topics ?? []).filter((t) => t.topic.endsWith(".dlq") && t.messages > 0);
  const maxRate = () => Math.max(0.1, ...topics().map((t) => t.per_second));
  const rate = (name: string) => topics().find((t) => short(t.topic) === name)?.per_second ?? 0;
  const apiRps = () => api().reduce((a, s) => a + s.rps, 0);
  const busRate = () => topics().reduce((a, t) => a + t.per_second, 0);
  const flinkOk = () => (p()?.flink ?? []).filter((j) => j.state === "RUNNING").length;
  const lag = () => (p()?.consumers ?? []).reduce((a, c) => a + Math.max(0, c.lag), 0);

  return (
    <section class="flow">
      <header class="pagehead">
        <div>
          <h2>Flux & orchestration <Hint text="Le trajet d'une donnée en direct : de l'API à Kafka, puis Flink et le lake. Rafraîchi toutes les 5 s." below /></h2>
          <p>Le chemin des données en direct : une commande passe par l'API, l'outbox est capturée par Debezium, Kafka la distribue, Flink en tire les indicateurs et le lake la garde.</p>
          <span class="updated">Instantané toutes les 5 s<Show when={p()}> · {apiRps().toFixed(1)} req/s sur les API · {busRate().toFixed(1)} msg/s sur Kafka</Show></span>
        </div>
      </header>
      <Show when={p()?.unavailable.length}>
        <p class="error">Sources injoignables : {p()!.unavailable.join(", ")}. Les blocs concernés restent vides.</p>
      </Show>

      <div class="pipeline">
        <div class="stage">
          <span class="stagehead" title="Requêtes par seconde reçues par chaque API, et taux d'erreur">1 · API</span>
          <For each={api()} fallback={<Empty loading={pending(p)}>Aucune donnée.</Empty>}>{(s) =>
            <div class={`node ${s.up ? "" : "down"}`}><b>{s.service}</b><small>{s.rps.toFixed(1)} req/s{s.error_ratio > 0.01 ? ` · ${(100 * s.error_ratio).toFixed(1)} % err.` : ""}</small></div>}</For>
        </div>
        <div class={`pipe ${apiRps() > 0 ? "on" : ""}`} aria-hidden="true"><span>outbox</span></div>
        <div class="stage">
          <span class="stagehead" title="Debezium lit le WAL PostgreSQL (tables outbox) et le change stream MongoDB, puis publie dans Kafka">2 · Capture (Debezium)</span>
          <For each={p()?.connectors ?? []} fallback={<Empty loading={pending(p)}>Kafka Connect injoignable.</Empty>}>{(c) =>
            <div class={`node ${c.state === "RUNNING" && c.tasks.every((t) => t === "RUNNING") ? "" : "down"}`}>
              <b>{c.name.replace(/^watchstore-/, "")}</b><small>{c.state.toLowerCase()} · {c.tasks.length} tâche{c.tasks.length > 1 ? "s" : ""}</small></div>}</For>
          <div class="node ghost"><b>générateur</b><small>clickstream direct</small></div>
        </div>
        <div class={`pipe ${busRate() > 0 ? "on" : ""}`} aria-hidden="true"><span>publie</span></div>
        <div class="stage wide">
          <span class="stagehead" title="Débit de chaque topic Kafka (messages par seconde) et nombre total de messages">3 · Kafka</span>
          <For each={topics()} fallback={<Empty loading={pending(p)}>Aucun topic (exporteur Kafka arrêté ?).</Empty>}>{(t) =>
            <div class="topic">
              <div><b>{short(t.topic)}</b><small>{t.per_second.toFixed(1)}/s · {int(t.messages)}</small></div>
              <div class="gauge"><div style={{ width: `${Math.max(2, (100 * t.per_second) / maxRate())}%` }} /></div>
            </div>}</For>
          <Show when={dlq().length}><p class="dlq">DLQ : <For each={dlq()}>{(d) => <span>{short(d.topic)} {int(d.messages)}</span>}</For></p></Show>
        </div>
        <div class={`pipe ${busRate() > 0 ? "on" : ""}`} aria-hidden="true"><span>consomme</span></div>
        <div class="stage">
          <span class="stagehead" title="Jobs Flink (KPI, alertes, fraude) et ingestion Spark dans le lake">4 · Traitement</span>
          <For each={p()?.flink ?? []} fallback={<Empty loading={pending(p)}>Flink injoignable.</Empty>}>{(j) =>
            <div class={`node ${j.state === "RUNNING" ? "" : "down"}`}>
              <b>{j.name}</b><small>{FLINK_READS[j.name] ? `lit ${FLINK_READS[j.name]} · ` : ""}{j.state === "RUNNING" ? `${j.checkpoints} checkpoints` : j.state.toLowerCase()}{j.checkpoint_failures ? ` · ${j.checkpoint_failures} échecs` : ""}</small></div>}</For>
          <div class="node"><b>lake-ingest (Spark)</b><small>Kafka → zone raw, chaque minute</small></div>
        </div>
        <div class={`pipe ${flinkOk() > 0 ? "on" : ""}`} aria-hidden="true"><span>écrit</span></div>
        <div class="stage">
          <span class="stagehead" title="Où les résultats sont lus : schéma analytics, service Dashboard, lake Delta">5 · Lecture</span>
          <div class="node"><b>analytics</b><small>KPI · alertes · entrepôts</small></div>
          <div class="node"><b>dashboard</b><small>REST + SSE → console</small></div>
          <div class="node"><b>lake Delta</b><small>raw → staging → curated → consumption</small></div>
        </div>
      </div>

      <div class="bento">
        <article class="card">
          <h3>Retard des consommateurs <Hint text="Messages publiés mais pas encore lus par chaque groupe. Un retard qui grossit signale un job bloqué." /><span class="label">{int(lag())} messages en attente</span></h3>
          <DataTable
            rows={p()?.consumers}
            rowKey={(c) => `${c.group}/${c.topic}`}
            searchText={(c) => `${c.group} ${c.topic}`}
            searchPlaceholder="Groupe ou topic…"
            defaultSort={{ key: "lag", dir: "desc" }}
            empty="Aucun groupe de consommateurs."
            columns={[
              { key: "group", label: "Groupe", sort: (a, b) => a.group.localeCompare(b.group), render: (c) => <Person name={c.group} sub={short(c.topic)} /> },
              { key: "lag", label: "Retard", align: "right", sort: (a, b) => a.lag - b.lag,
                render: (c) => <Pill tone={c.lag > 1000 ? "bad" : c.lag > 100 ? "warn" : "ok"}>{int(c.lag)} msg</Pill> },
            ]}
          />
        </article>

        <article class="card span2">
          <h3>Jobs du lake <Hint text="Jobs PySpark planifiés : raw vers staging, curated puis consumption." /><span class="label">planifiés par Ofelia (cron)</span></h3>
          <DataTable
            rows={p()?.lake}
            rowKey={(j) => j.job}
            searchText={(j) => `${j.job} ${j.script ?? ""}`}
            searchPlaceholder="Job…"
            defaultSort={{ key: "schedule", dir: "asc" }}
            pageSizes={[25]}
            columns={[
              { key: "job", label: "Job", sort: (a, b) => a.job.localeCompare(b.job), render: (j) => <Person name={j.job} sub={j.script ?? "SQL (conteneur postgres)"} /> },
              { key: "last", label: "Dernier succès", sort: (a, b) => (a.last_success ?? 0) - (b.last_success ?? 0),
                render: (j) => j.last_success ? <Pill tone="ok">{ago(new Date(j.last_success * 1000).toISOString())}</Pill> : <Pill tone="muted">jamais</Pill> },
              { key: "schedule", label: "Planification", sort: (a, b) => a.schedule.localeCompare(b.schedule), render: (j) => <span>{j.schedule}</span> },
              { key: "rows", label: "Lignes", align: "right",
                render: (j) => <span class="mono">{Object.keys(j.rows).length ? Object.entries(j.rows).map(([k, v]) => `${k} ${int(v)}`).join(" · ") : "-"}</span> },
            ]}
          />
          <p class="kpi-sub">Pour lancer un job sans attendre la nuit : make lake-job j="staging.py orders --date AAAA-MM-JJ"</p>
        </article>

        <article class="card full">
          <h3>Santé des services <Hint text="Services qui répondent à Prometheus." /><span class="label">{(p()?.services ?? []).filter((s) => s.up).length} / {(p()?.services ?? []).length} répondent</span></h3>
          <div class="tiles">
            <For each={[...api(), ...infra()]}>{(s) =>
              <div class={`tile ${s.up && s.error_ratio <= 0.01 ? "" : "degraded"}`}>
                <span>{s.service}<small>{s.language ?? "infra"} · {s.rps.toFixed(1)} req/s</small></span>
                <em>{!s.up ? "ARRÊTÉ" : s.error_ratio > 0.01 ? `${(100 * s.error_ratio).toFixed(1)} %` : "OK"}</em>
              </div>}</For>
          </div>
        </article>
      </div>
    </section>
  );
}
