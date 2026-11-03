import { For, type JSX, Show } from "solid-js";
import { Dynamic } from "solid-js/web";

/** Premier chargement d'une ressource (pas les rafraîchissements, qui gardent l'ancienne valeur à l'écran). */
export const pending = (r: { state: string }) => r.state === "pending";

/** Petit cercle qui tourne, à côté d'un texte ou dans un bouton. */
export function Spinner(props: { size?: number }) {
  return <span class="spinner" style={{ "--s": `${props.size ?? 16}px` }} aria-hidden="true" />;
}

/** Bloc « Chargement… » centré, annoncé aux lecteurs d'écran. */
export function Loading(props: { label?: string; as?: "div" | "li" | "p" }) {
  return (
    <Dynamic component={props.as ?? "div"} class="loading" role="status">
      <Spinner />{props.label ?? "Chargement…"}
    </Dynamic>
  );
}

// Longueurs des lignes fantômes (en %), variées pour ressembler à du texte
const WIDTHS = [[92, 86, 64], [88, 70, 82, 40], [90, 76, 58]];

/** Loader des listes : par groupe, une pastille à droite puis des lignes de longueurs variables, qui pulsent. */
export function SkeletonList(props: { groups?: number; as?: "div" | "li" }) {
  return (
    <Dynamic component={props.as ?? "div"} class="sk-list" role="status" aria-label="Chargement…">
      <For each={Array.from({ length: props.groups ?? 2 }, (_, i) => WIDTHS[i % WIDTHS.length]!)}>{(lines) =>
        <div class="sk-group" aria-hidden="true">
          <span class="skeleton sk-pill" />
          <For each={lines}>{(w) => <span class="skeleton" style={{ width: `${w}%` }} />}</For>
        </div>}</For>
    </Dynamic>
  );
}

/** Fallback d'une liste : loader tant que la ressource n'a jamais répondu, puis le message « vide ». */
export function Empty(props: { loading: boolean; as?: "li" | "p"; children: JSX.Element }) {
  return (
    <Show when={!props.loading} fallback={<SkeletonList as={props.as === "li" ? "li" : "div"} />}>
      <Dynamic component={props.as ?? "p"} class="empty">{props.children}</Dynamic>
    </Show>
  );
}

/** Cartes fantômes à la place d'une grille pas encore chargée (catalogue, entrepôts). */
export function SkeletonCards(props: { count: number; class?: string }) {
  return (
    <>
      <span class="sr-only" role="status">Chargement…</span>
      <For each={Array.from({ length: props.count })}>{() =>
        <div class={`card skeleton-card ${props.class ?? ""}`} aria-hidden="true">
          <span class="skeleton" style={{ width: "40%", height: "28px", "align-self": "flex-end" }} />
          <span class="skeleton" style={{ width: "88%" }} />
          <span class="skeleton" style={{ width: "72%" }} />
          <span class="skeleton" style={{ width: "54%" }} />
        </div>}</For>
    </>
  );
}

/** Petit « i » rond : explication au survol ou au focus clavier. */
export function Hint(props: { text: string; below?: boolean }) {
  return <span class={`hint-i ${props.below ? "tip-below" : ""}`} tabindex="0" role="img" aria-label={props.text} data-tip={props.text}>i</span>;
}
