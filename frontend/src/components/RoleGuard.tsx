import { type JSX, Show } from "solid-js";
import { hasRole, type Role } from "../lib/auth";

/** Masque ce que le rôle ne peut pas utiliser. Confort d'affichage seulement : l'API contrôle toujours (403). */
export function RoleGuard(props: { roles: Role[]; children: JSX.Element; fallback?: JSX.Element }) {
  return <Show when={hasRole(...props.roles)} fallback={props.fallback}>{props.children}</Show>;
}
