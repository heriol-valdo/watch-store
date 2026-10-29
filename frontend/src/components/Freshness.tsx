import { Show } from "solid-js";

/** Affiche l'âge des données : si le flux s'arrête, l'utilisateur le voit au lieu de lire des chiffres figés. */
export function Freshness(props: { seconds: number | null | undefined }) {
  return (
    <Show when={props.seconds != null} fallback={<span class="badge muted">aucune donnée</span>}>
      <span class={`badge ${props.seconds! > 120 ? "warn" : "ok"}`}>données d'il y a {props.seconds} s</span>
    </Show>
  );
}
