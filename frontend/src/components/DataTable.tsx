import { createMemo, createSignal, For, type JSX, Show } from "solid-js";

/** Une colonne : rendu de la cellule, tri optionnel (comparateur), alignement. */
export type Column<T> = {
  key: string;
  label: string;
  render: (row: T) => JSX.Element;
  sort?: (a: T, b: T) => number;
  align?: "right";
  width?: string;
};

type Props<T> = {
  rows: T[] | undefined;
  columns: Column<T>[];
  rowKey: (row: T) => string;
  /** Texte cherché par la barre de recherche (nom, e-mail, référence…). Sans lui, pas de recherche. */
  searchText?: (row: T) => string;
  searchPlaceholder?: string;
  /** Listes déroulantes et autres filtres, à gauche de la recherche. */
  filters?: JSX.Element;
  actions?: (row: T) => JSX.Element;
  rowClass?: (row: T) => string;
  defaultSort?: { key: string; dir: "asc" | "desc" };
  pageSizes?: number[];
  empty?: string;
  loading?: boolean;
};

/** Tableau de la console : carte avec barre de filtres, recherche, tri par colonne, pagination et actions par ligne. */
export function DataTable<T>(props: Props<T>) {
  const sizes = () => props.pageSizes ?? [10, 25, 50];
  const [q, setQ] = createSignal("");
  const [size, setSize] = createSignal(sizes()[0]!);
  const [page, setPage] = createSignal(0);
  const [sort, setSort] = createSignal(props.defaultSort ?? null);

  const filtered = createMemo(() => {
    const needle = q().trim().toLowerCase();
    let rows = props.rows ?? [];
    if (needle && props.searchText) rows = rows.filter((r) => props.searchText!(r).toLowerCase().includes(needle));
    const s = sort(), col = s && props.columns.find((c) => c.key === s.key);
    if (s && col?.sort) rows = [...rows].sort((a, b) => (s.dir === "asc" ? 1 : -1) * col.sort!(a, b));
    return rows;
  });
  const pages = () => Math.max(1, Math.ceil(filtered().length / size()));
  const current = () => Math.min(page(), pages() - 1);
  const visible = () => filtered().slice(current() * size(), (current() + 1) * size());
  const toggle = (c: Column<T>) => {
    if (!c.sort) return;
    const s = sort();
    setSort(s?.key === c.key ? { key: c.key, dir: s.dir === "asc" ? "desc" : "asc" } : { key: c.key, dir: "desc" });
  };

  return (
    <div class="dt card">
      <Show when={props.filters || props.searchText}>
        <div class="dt-filters">
          {props.filters}
          <label class="select">
            <span class="sr-only">Lignes par page</span>
            <select value={size()} onChange={(e) => { setSize(Number(e.currentTarget.value)); setPage(0); }}>
              <For each={sizes()}>{(n) => <option value={n}>{n} par page</option>}</For>
            </select>
          </label>
          <Show when={props.searchText}>
            <label class="dt-search">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="m16 16 4.5 4.5" /></svg>
              <span class="sr-only">Rechercher</span>
              <input type="search" placeholder={props.searchPlaceholder ?? "Rechercher…"} value={q()} onInput={(e) => { setQ(e.currentTarget.value); setPage(0); }} />
            </label>
          </Show>
        </div>
      </Show>
      <div class="dt-scroll">
        <table>
          <thead>
            <tr>
              <For each={props.columns}>{(c) =>
                <th class={`${c.align === "right" ? "num" : ""} ${c.sort ? "sortable" : ""} ${sort()?.key === c.key ? "sorted" : ""}`} style={c.width ? { width: c.width } : {}}
                  aria-sort={sort()?.key === c.key ? (sort()!.dir === "asc" ? "ascending" : "descending") : undefined}>
                  <Show when={c.sort} fallback={c.label}>
                    <button onClick={() => toggle(c)}>{c.label}<span class="arrow" aria-hidden="true">{sort()?.key === c.key ? (sort()!.dir === "asc" ? "↑" : "↓") : "↕"}</span></button>
                  </Show>
                </th>}</For>
              <Show when={props.actions}><th class="num"><span class="sr-only">Actions</span></th></Show>
            </tr>
          </thead>
          <tbody>
            <For each={visible()} fallback={
              <tr><td class="dt-empty" colspan={props.columns.length + (props.actions ? 1 : 0)}>{props.loading ? "Chargement…" : props.empty ?? "Aucune ligne."}</td></tr>}>{(r) =>
              <tr class={props.rowClass?.(r) ?? ""}>
                <For each={props.columns}>{(c) => <td class={c.align === "right" ? "num" : ""}>{c.render(r)}</td>}</For>
                <Show when={props.actions}><td class="num"><div class="dt-actions">{props.actions!(r)}</div></td></Show>
              </tr>}</For>
          </tbody>
        </table>
      </div>
      <div class="dt-footer">
        <span>{filtered().length ? `${current() * size() + 1}–${Math.min((current() + 1) * size(), filtered().length)} sur ${filtered().length}` : "0 ligne"}</span>
        <div class="dt-pages">
          <button class="icon" disabled={current() === 0} onClick={() => setPage(current() - 1)} aria-label="Page précédente">‹</button>
          <span>{current() + 1} / {pages()}</span>
          <button class="icon" disabled={current() >= pages() - 1} onClick={() => setPage(current() + 1)} aria-label="Page suivante">›</button>
        </div>
      </div>
    </div>
  );
}

/** Liste déroulante de filtre, au style des tableaux. */
export function Select(props: { label: string; value: string; onChange: (v: string) => void; options: [string, string][] }) {
  return (
    <label class="select">
      <span class="sr-only">{props.label}</span>
      <select value={props.value} onChange={(e) => props.onChange(e.currentTarget.value)}>
        <For each={props.options}>{([v, l]) => <option value={v}>{l}</option>}</For>
      </select>
    </label>
  );
}

const initials = (s: string) => s.split(/[\s.@_-]+/).filter(Boolean).map((p) => p[0]).join("").slice(0, 2).toUpperCase();

/** Avatar à initiales + nom + ligne secondaire (e-mail, référence…). */
export function Person(props: { name: string; sub?: JSX.Element }) {
  return (
    <div class="person">
      <span class="avatar soft">{initials(props.name)}</span>
      <span><b>{props.name}</b><Show when={props.sub}><small>{props.sub}</small></Show></span>
    </div>
  );
}

const PILL_ICONS: Record<string, string> = {
  ok: "M20 6 9 17l-5-5", warn: "M12 8v5M12 16h.01", bad: "M6 6l12 12M18 6 6 18", info: "M12 7v5l3 2", muted: "M5 12h14",
};
/** Pastille de statut avec icône : tone = ok | warn | bad | info | muted. */
export function Pill(props: { tone: "ok" | "warn" | "bad" | "info" | "muted"; children: JSX.Element }) {
  return (
    <span class={`pill-status ${props.tone}`}>
      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d={PILL_ICONS[props.tone]} /></svg>
      {props.children}
    </span>
  );
}

export const ICON = {
  view: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  key: "M15 7a4 4 0 1 1-3.9 4.9L3 20v-3h3v-3h3l1.1-1.1A4 4 0 0 1 15 7zM16 9h.01",
  ban: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM5.6 5.6l12.8 12.8",
  restore: "M3 12a9 9 0 1 0 3-6.7M3 4v5h5",
  trash: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6",
  box: "M4 7l8-4 8 4v10l-8 4-8-4zM4 7l8 4 8-4M12 11v10",
  truck: "M3 6h11v10H3zM14 9h4l3 3v4h-7M7 18a2 2 0 1 0 0-.01M17 18a2 2 0 1 0 0-.01",
  done: "M20 6 9 17l-5-5",
  cancel: "M6 6l12 12M18 6 6 18",
  trace: "M3 12h4l3-7 4 14 3-7h4",
};

/** Bouton d'action en icône (bulle d'aide = libellé ; danger = rouge au survol). */
export function IconAction(props: { icon: string; label: string; onClick: () => void; danger?: boolean; disabled?: boolean }) {
  return (
    <button class={`act ${props.danger ? "danger" : ""}`} onClick={props.onClick} disabled={props.disabled} title={props.label} aria-label={props.label}>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d={props.icon} /></svg>
    </button>
  );
}
